"""Firebase sign-in check and server-address publishing (sentinel/cloud.py)."""
import base64
import datetime as dt
import json
import time
from pathlib import Path

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.x509.oid import NameOID
from fastapi.testclient import TestClient

import api.main as main

ROOT = Path(__file__).resolve().parents[1]
from sentinel import cloud

PROJECT = "biosentinel-test"


@pytest.fixture(scope="module")
def signer():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "test")])
    now = dt.datetime.now(dt.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(1).not_valid_before(now - dt.timedelta(days=1)).not_valid_after(now + dt.timedelta(days=1))
            .sign(key, hashes.SHA256()))
    return key, {"kid1": cert.public_bytes(serialization.Encoding.PEM).decode()}


def make_token(key, kid="kid1", **overrides):
    t = int(time.time())
    claims = {"aud": PROJECT, "iss": f"https://securetoken.google.com/{PROJECT}", "sub": "user-123",
              "iat": t, "auth_time": t, "exp": t + 3600, **overrides}
    enc = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()  # noqa: E731
    head, body = enc({"alg": "RS256", "kid": kid}), enc(claims)
    sig = key.sign(f"{head}.{body}".encode(), padding.PKCS1v15(), hashes.SHA256())
    return f"{head}.{body}.{base64.urlsafe_b64encode(sig).rstrip(b'=').decode()}"


def test_accepts_a_valid_token(signer):
    key, certs = signer
    claims = cloud.verify_id_token(make_token(key), PROJECT, certs=certs)
    assert claims["sub"] == "user-123"


@pytest.mark.parametrize("overrides, kid, reason", [
    ({"aud": "someone-else"}, "kid1", "another app"),
    ({"exp": int(time.time()) - 7200}, "kid1", "expired"),
    ({"sub": ""}, "kid1", "no user"),
    ({}, "unknown", "unknown signing key"),
])
def test_rejects_bad_tokens(signer, overrides, kid, reason):
    key, certs = signer
    with pytest.raises(cloud.AuthError, match=reason):
        cloud.verify_id_token(make_token(key, kid=kid, **overrides), PROJECT, certs=certs)


def test_rejects_a_tampered_token(signer):
    key, certs = signer
    head, body, sig = make_token(key).split(".")
    forged = base64.urlsafe_b64encode(json.dumps({"aud": PROJECT, "sub": "admin"}).encode()).rstrip(b"=").decode()
    with pytest.raises(cloud.AuthError, match="signature"):
        cloud.verify_id_token(f"{head}.{forged}.{sig}", PROJECT, certs=certs)
    with pytest.raises(cloud.AuthError, match="malformed"):
        cloud.verify_id_token("not-a-token", PROJECT, certs=certs)


def test_api_requires_sign_in_when_configured(monkeypatch, signer):
    key, certs = signer
    monkeypatch.setenv("FIREBASE_PROJECT_ID", PROJECT)
    monkeypatch.setattr(cloud, "_google_certs", lambda: certs)

    class FakeText:
        available = True

        def score(self, passages):
            return [0.1] * len(passages)

    monkeypatch.setitem(main._text, "scorer", FakeText())
    monkeypatch.setitem(main._state, "pipeline", None)
    client = TestClient(main.app)
    body = {"file": ("note.txt", b"word " * 200)}
    assert client.post("/analyze", files=body).status_code == 401
    assert client.post("/analyze", files=body, headers={"Authorization": "Bearer junk"}).status_code == 401
    ok = client.post("/analyze", files=body, headers={"Authorization": f"Bearer {make_token(key)}"})
    assert ok.status_code == 200 and ok.json()["media"] == "document"
    monkeypatch.setenv("SENTINEL_REQUIRE_AUTH", "0")
    assert client.post("/analyze", files=body).status_code == 200


def test_publishes_the_address_to_firestore():
    calls = {}

    class Res:
        def __init__(self, code, body):
            self.status_code, self._body, self.text = code, body, json.dumps(body)

        def json(self):
            return self._body

    def post(url, json=None, timeout=None):
        calls["post"] = (url, json)
        return Res(200, {"idToken": "tok", "localId": "server-uid"})

    def patch(url, json=None, headers=None, timeout=None):
        calls["patch"] = (url, json, headers)
        return Res(200, {})

    s = {"FIREBASE_API_KEY": "key", "FIREBASE_PROJECT_ID": PROJECT,
         "SENTINEL_SERVER_EMAIL": "server@x.invalid", "SENTINEL_SERVER_PASSWORD": "pw"}
    cloud.publish_server_url("https://abc.trycloudflare.com", s, post=post, patch=patch)
    url, body, headers = calls["patch"]
    assert f"projects/{PROJECT}/databases/(default)/documents/config/server" in url
    assert body["fields"]["url"]["stringValue"] == "https://abc.trycloudflare.com"
    assert body["fields"]["online"]["booleanValue"] is True
    assert headers["Authorization"] == "Bearer tok"
    cloud.publish_server_url(None, s, post=post, patch=patch)
    assert "url" not in calls["patch"][1]["fields"] and calls["patch"][1]["fields"]["online"]["booleanValue"] is False


def test_publishes_the_cloud_copy_address_without_touching_the_main_address():
    calls = {}

    class Res:
        status_code, text = 200, "{}"

        def json(self):
            return {"idToken": "tok", "localId": "server-uid"}

    def post(url, json=None, timeout=None):
        return Res()

    def patch(url, json=None, headers=None, timeout=None):
        calls["patch"] = (url, json)
        return Res()

    s = {"FIREBASE_API_KEY": "key", "FIREBASE_PROJECT_ID": PROJECT,
         "SENTINEL_SERVER_EMAIL": "server@x.invalid", "SENTINEL_SERVER_PASSWORD": "pw"}
    cloud.publish_fallback_url("https://owner-biosentinel-ai.hf.space", s, post=post, patch=patch)
    url, body = calls["patch"]
    assert url.endswith("?updateMask.fieldPaths=fallback_url")     # url/online/updated_at stay as they are
    assert body == {"fields": {"fallback_url": {"stringValue": "https://owner-biosentinel-ai.hf.space"}}}


def test_tunnel_service_ignores_cloudflares_own_address():
    import importlib.util
    spec = importlib.util.spec_from_file_location("tunnel_service", ROOT / "tools" / "tunnel_service.py")
    ts = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ts)
    err = 'ERR failed to request quick Tunnel: Post "https://api.trycloudflare.com/tunnel": 429 Too Many Requests'
    assert ts.URL_RE.search(err) is None
    assert ts.URL_RE.search("|  https://sound-yours-parts-hewlett.trycloudflare.com  |").group(0) == \
        "https://sound-yours-parts-hewlett.trycloudflare.com"
