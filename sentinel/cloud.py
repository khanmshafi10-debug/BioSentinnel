"""Firebase link for the BioSentinel app: who may use this server, and where it can be reached.

1. **Sign-in check** - the app sends a Firebase ID token with each upload.  ``verify_id_token`` checks it the way
   Firebase documents (RS256 signature against Google's published certificates, audience = project id, issuer,
   expiry) using only ``cryptography`` and ``requests``, so no extra SDK or service-account key is needed.
2. **Address publishing** - ``publish_server_url`` writes the PC's current public tunnel address to the Firestore
   document ``config/server``, which signed-in apps read to find the server.  It signs in as a dedicated server
   account (email/password in ``.env``); Firestore rules allow only that account to write the document.

Settings (``.env`` or environment):
    FIREBASE_PROJECT_ID        enables the sign-in check when set
    FIREBASE_API_KEY           the app's public Web API key (used to sign in the server account)
    SENTINEL_SERVER_EMAIL / SENTINEL_SERVER_PASSWORD   the server account
    SENTINEL_REQUIRE_AUTH=0    turns the sign-in check off (local testing only)
"""
from __future__ import annotations

import base64
import json
import os
import re
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

_ROOT = Path(__file__).resolve().parents[1]
CERTS_URL = "https://www.googleapis.com/robot/v1/metadata/x509/securetoken@system.gserviceaccount.com"
_certs: dict = {"keys": {}, "expires": 0.0}
_certs_lock = threading.Lock()
CLOCK_SKEW = 60            # seconds of tolerance for small clock differences


class AuthError(Exception):
    """The request has no valid Firebase sign-in (shown to the user as is)."""


def settings() -> dict[str, str]:
    """``.env`` values overridden by the environment."""
    out: dict[str, str] = {}
    f = _ROOT / ".env"
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip().strip('"').strip("'")
    out.update({k: v for k, v in os.environ.items() if k.startswith(("FIREBASE_", "SENTINEL_"))})
    return out


def auth_required() -> str | None:
    """The Firebase project id whose users may use this server, or None when the check is off."""
    s = settings()
    if s.get("SENTINEL_REQUIRE_AUTH", "1") == "0":
        return None
    return s.get("FIREBASE_PROJECT_ID") or None


def _b64(part: str) -> bytes:
    return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))


def _google_certs(fetch=requests.get) -> dict[str, str]:
    with _certs_lock:
        if _certs["keys"] and time.time() < _certs["expires"]:
            return _certs["keys"]
        res = fetch(CERTS_URL, timeout=10)
        res.raise_for_status()
        m = re.search(r"max-age=(\d+)", res.headers.get("Cache-Control", ""))
        _certs["keys"] = res.json()
        _certs["expires"] = time.time() + (int(m.group(1)) if m else 3600)
        return _certs["keys"]


def verify_id_token(token: str, project_id: str, now: float | None = None, certs: dict[str, str] | None = None) -> dict:
    """Return the token's claims, or raise ``AuthError``."""
    from cryptography import x509
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding

    try:
        head_b64, body_b64, sig_b64 = token.split(".")
        header = json.loads(_b64(head_b64))
        claims = json.loads(_b64(body_b64))
        signature = _b64(sig_b64)
    except (ValueError, json.JSONDecodeError) as e:
        raise AuthError("malformed sign-in token") from e
    if header.get("alg") != "RS256":
        raise AuthError("unexpected token algorithm")
    keys = certs if certs is not None else _google_certs()
    pem = keys.get(header.get("kid", ""))
    if pem is None:
        raise AuthError("unknown signing key")
    try:
        x509.load_pem_x509_certificate(pem.encode()).public_key().verify(
            signature, f"{head_b64}.{body_b64}".encode(), padding.PKCS1v15(), hashes.SHA256())
    except InvalidSignature as e:
        raise AuthError("invalid token signature") from e
    t = time.time() if now is None else now
    if claims.get("aud") != project_id or claims.get("iss") != f"https://securetoken.google.com/{project_id}":
        raise AuthError("token is for another app")
    if not claims.get("sub"):
        raise AuthError("token has no user")
    if float(claims.get("exp", 0)) < t - CLOCK_SKEW:
        raise AuthError("sign-in expired")
    if float(claims.get("iat", 0)) > t + CLOCK_SKEW or float(claims.get("auth_time", 0)) > t + CLOCK_SKEW:
        raise AuthError("token issued in the future")
    return claims


def check_request(authorization: str | None) -> dict | None:
    """Claims of the signed-in caller; None when the check is off.  Raises ``AuthError``."""
    project = auth_required()
    if project is None:
        return None
    if not authorization or not authorization.lower().startswith("bearer "):
        raise AuthError("sign in to the BioSentinel app to use this server")
    return verify_id_token(authorization.split(" ", 1)[1].strip(), project)


# ------------------------------------------------------------------------------------------- publishing
IDENTITY = "https://identitytoolkit.googleapis.com/v1/accounts"


def server_sign_in(s: dict[str, str], post=requests.post) -> tuple[str, str]:
    """Sign in the server account; returns (id_token, uid)."""
    res = post(f"{IDENTITY}:signInWithPassword?key={s['FIREBASE_API_KEY']}",
               json={"email": s["SENTINEL_SERVER_EMAIL"], "password": s["SENTINEL_SERVER_PASSWORD"],
                     "returnSecureToken": True}, timeout=15)
    if res.status_code != 200:
        raise AuthError(f"server account sign-in failed: {res.text[:200]}")
    body = res.json()
    return body["idToken"], body["localId"]


def publish_server_url(url: str | None, s: dict[str, str] | None = None, post=requests.post,
                       patch=requests.patch) -> None:
    """Write ``config/server`` = {url, online, updated_at}.  ``url=None`` marks the server offline."""
    s = s or settings()
    token, _ = server_sign_in(s, post)
    doc = (f"https://firestore.googleapis.com/v1/projects/{s['FIREBASE_PROJECT_ID']}/databases/(default)/"
           "documents/config/server")
    fields = {"online": {"booleanValue": url is not None},
              "updated_at": {"timestampValue": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")}}
    if url is not None:
        fields["url"] = {"stringValue": url}
    mask = "&".join(f"updateMask.fieldPaths={k}" for k in fields)
    res = patch(f"{doc}?{mask}", json={"fields": fields}, headers={"Authorization": f"Bearer {token}"}, timeout=15)
    if res.status_code not in (200, 201):
        raise AuthError(f"publishing the server address failed: {res.status_code} {res.text[:200]}")


def publish_fallback_url(url: str | None, s: dict[str, str] | None = None, post=requests.post,
                         patch=requests.patch) -> None:
    """Write ``config/server.fallback_url``: the always-on cloud copy apps use while this PC is offline."""
    s = s or settings()
    token, _ = server_sign_in(s, post)
    doc = (f"https://firestore.googleapis.com/v1/projects/{s['FIREBASE_PROJECT_ID']}/databases/(default)/"
           "documents/config/server")
    fields = {"fallback_url": {"stringValue": url} if url else {"nullValue": None}}
    res = patch(f"{doc}?updateMask.fieldPaths=fallback_url", json={"fields": fields},
                headers={"Authorization": f"Bearer {token}"}, timeout=15)
    if res.status_code not in (200, 201):
        raise AuthError(f"publishing the cloud address failed: {res.status_code} {res.text[:200]}")
