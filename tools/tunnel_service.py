"""Keeps this PC's AI server reachable from anywhere for the BioSentinel app.

    .venv\\Scripts\\python.exe tools\\tunnel_service.py               run (started at login by sentinel_tunnel.bat)
    .venv\\Scripts\\python.exe tools\\tunnel_service.py --setup       create the server account once

What it does, in a loop:
1. starts a free Cloudflare quick tunnel (tools/bin/cloudflared.exe, no Cloudflare account) to
   http://127.0.0.1:8000 and reads the https://<random>.trycloudflare.com address it prints;
2. waits until /health answers through that address, then publishes it to Firestore ``config/server``
   (sentinel/cloud.py), where signed-in apps look it up;
3. checks the public address every minute and re-publishes it every 5 minutes as a heartbeat (apps treat a
   heartbeat older than ~12 minutes as "server PC offline");
4. if the tunnel breaks it marks the server offline at once, restarts the tunnel and publishes the new address.
   If Cloudflare refuses to create a tunnel (rate limit, no internet) it waits 30 s, 1, 2, 4 ... up to 10 minutes
   between tries instead of hammering it.

Only one copy runs at a time (a second copy waits as a standby and takes over if the first one dies).

The quick-tunnel address changes on every restart; apps follow it automatically.  Anyone can reach the address,
but /analyze only accepts signed-in BioSentinel users (FIREBASE_PROJECT_ID in .env).
"""
from __future__ import annotations

import re
import secrets
import socket
import subprocess
import sys
import threading
import time
from collections import deque
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sentinel import cloud  # noqa: E402

CLOUDFLARED = ROOT / "tools" / "bin" / "cloudflared.exe"
LOCAL = "http://127.0.0.1:8000"
LOG = ROOT / "logs" / "tunnel_service.log"
# The address cloudflared prints in its banner.  api.trycloudflare.com is Cloudflare's own endpoint, which
# appears in the error printed when a quick tunnel cannot be created; it is never our address.
URL_RE = re.compile(r"https://(?!api\.)[a-z0-9-]+\.trycloudflare\.com")
HEARTBEAT = 300          # seconds between re-publishing the address
WATCHDOG_EVERY = 60      # seconds between end-to-end checks of the public address
WATCHDOG_FAILS = 3       # failed checks in a row before the tunnel is restarted
RETRY_MIN, RETRY_MAX = 30, 600   # back-off between failed tunnel attempts (seconds)
LOCK_PORT = 47231        # held while this service runs, so a second copy cannot start a second tunnel


def log(msg: str) -> None:
    LOG.parent.mkdir(exist_ok=True)
    with LOG.open("a", encoding="utf-8") as f:
        print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}", file=f)


def wait_local_api(stop: threading.Event) -> None:
    while not stop.is_set():
        try:
            if requests.get(f"{LOCAL}/health", timeout=3).status_code == 200:
                return
        except requests.RequestException:
            pass
        stop.wait(5)


def wait_public(url: str, timeout: float = 90) -> bool:
    """Quick-tunnel DNS can take a few seconds to resolve after the address is printed."""
    end = time.time() + timeout
    while time.time() < end:
        try:
            if requests.get(f"{url}/health", timeout=8).status_code == 200:
                return True
        except requests.RequestException:
            pass
        time.sleep(3)
    return False


def run_tunnel(stop: threading.Event) -> bool:
    """Run one tunnel until it stops.  Returns True if its address was published (it worked)."""
    proc = subprocess.Popen([str(CLOUDFLARED), "tunnel", "--url", LOCAL, "--no-autoupdate"],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                            errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    url = None
    published_at = 0.0
    recent: deque[str] = deque(maxlen=6)                           # cloudflared's last lines, for the log
    try:
        for line in proc.stdout:                                   # cloudflared logs to stderr (merged)
            if stop.is_set():
                break
            recent.append(line.strip())
            m = URL_RE.search(line)
            if m and url is None:
                url = m.group(0)
                log(f"tunnel address {url}")
                if wait_public(url):
                    cloud.publish_server_url(url)
                    published_at = time.time()
                    log("published to Firebase")
                    threading.Thread(target=heartbeat, args=(url, proc, stop), daemon=True).start()
                else:
                    log("tunnel did not become reachable; restarting it")
                    break
    finally:
        if proc.poll() is None:
            proc.terminate()
        log(f"tunnel stopped (published {'yes' if published_at else 'no'})")
        if not published_at:
            errors = [ln for ln in recent if re.search(r"\bERR\b|error|failed|429", ln, re.I)]
            if errors:
                log("cloudflared said: " + " | ".join(errors)[-600:])
        if published_at:
            mark_offline()                                         # apps stop using the dead address at once
    return bool(published_at)


def mark_offline() -> None:
    try:
        cloud.publish_server_url(None)
        log("marked offline")
    except Exception as e:                                         # noqa: BLE001 - no internet: apps time out anyway
        log(f"could not mark offline: {e}")


def single_instance() -> socket.socket | None:
    """Bind a fixed local port as a lock; the OS frees it when this process dies."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", LOCK_PORT))
    except OSError:
        sock.close()
        return None
    return sock


def heartbeat(url: str, proc: subprocess.Popen, stop: threading.Event) -> None:
    """Every minute, check the public address end to end; re-publish every HEARTBEAT seconds.

    A quick tunnel can stay "running" after the PC loses its connection while Cloudflare answers 530 for good.
    After WATCHDOG_FAILS failed checks in a row the tunnel is restarted, which gives a new, published address.
    """
    fails = 0
    last_publish = time.time()
    while not stop.wait(WATCHDOG_EVERY) and proc.poll() is None:
        try:
            ok = requests.get(f"{url}/health", timeout=10).status_code == 200
        except requests.RequestException:
            ok = False
        fails = 0 if ok else fails + 1
        if fails >= WATCHDOG_FAILS:
            log(f"tunnel stopped answering ({fails} failed checks); restarting it")
            proc.terminate()
            return
        if ok and time.time() - last_publish >= HEARTBEAT:
            try:
                cloud.publish_server_url(url)
                last_publish = time.time()
            except Exception as e:                                 # noqa: BLE001 - keep the tunnel running
                log(f"heartbeat failed: {e}")


def setup() -> None:
    """Create the server account (once) and store its credentials in .env."""
    s = cloud.settings()
    for key in ("FIREBASE_API_KEY", "FIREBASE_PROJECT_ID"):
        if not s.get(key):
            sys.exit(f"{key} is missing from .env")
    if s.get("SENTINEL_SERVER_EMAIL") and s.get("SENTINEL_SERVER_PASSWORD"):
        _, uid = cloud.server_sign_in(s)
        print(f"Server account already set up. uid={uid}")
        return
    email = f"server-{secrets.token_hex(4)}@biosentinel-server.invalid"
    password = secrets.token_urlsafe(32)
    res = requests.post(f"{cloud.IDENTITY}:signUp?key={s['FIREBASE_API_KEY']}",
                        json={"email": email, "password": password, "returnSecureToken": True}, timeout=15)
    if res.status_code != 200:
        sys.exit(f"Could not create the server account: {res.text[:300]}")
    with (ROOT / ".env").open("a", encoding="utf-8") as f:
        f.write(f"\n# BioSentinel server account (publishes the tunnel address; keep private)\n"
                f"SENTINEL_SERVER_EMAIL={email}\nSENTINEL_SERVER_PASSWORD={password}\n")
    print(f"Created server account. uid={res.json()['localId']}")


def main() -> None:
    if "--setup" in sys.argv:
        setup()
        return
    if not CLOUDFLARED.exists():
        sys.exit(f"missing {CLOUDFLARED}")
    s = cloud.settings()
    missing = [k for k in ("FIREBASE_PROJECT_ID", "FIREBASE_API_KEY", "SENTINEL_SERVER_EMAIL",
                           "SENTINEL_SERVER_PASSWORD") if not s.get(k)]
    if missing:
        log(f"not configured ({', '.join(missing)} missing in .env); checking again in 5 minutes")
        time.sleep(300)
        return
    lock = single_instance()
    if lock is None:                                               # another copy is running; stand by
        time.sleep(60)
        return
    stop = threading.Event()
    log("tunnel service started")
    delay = RETRY_MIN
    try:
        while True:
            wait_local_api(stop)
            try:
                worked = run_tunnel(stop)
            except Exception as e:                                 # noqa: BLE001 - never give up
                log(f"error: {e}")
                worked = False
            if worked:
                delay = RETRY_MIN
                time.sleep(5)
            else:
                log(f"trying again in {delay} s")
                time.sleep(delay)
                delay = min(delay * 2, RETRY_MAX)
    except KeyboardInterrupt:
        stop.set()
    finally:
        mark_offline()
        lock.close()


if __name__ == "__main__":
    main()
