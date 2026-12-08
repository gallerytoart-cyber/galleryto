"""Scrypt passwords, expiring server sessions, IP limits, and proxy-aware origin checks."""
import hashlib
import hmac
import ipaddress
import logging
import re
import secrets
import sqlite3
import time
from collections import defaultdict, deque
from urllib.parse import urlsplit
from fastapi import HTTPException

COOKIE = "galleryto_session"
TTL = 14 * 86400

def fail(code, status=400, **params):
    raise HTTPException(status, detail={"code": code, "params": params})

def hash_password(password):
    if len(password) < 10 or len(password) > 1024:
        raise ValueError("password_length")
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return salt.hex() + ":" + digest.hex()

def verify_password(password, encoded):
    if len(password) > 1024:
        return False
    try:
        salt, expected = encoded.split(":")
        actual = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1).hex()
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False

def peer(request):
    return request.client.host if request.client else ""

FORWARDING_HEADERS = ("x-forwarded-for", "x-forwarded-proto", "x-forwarded-host", "x-real-ip", "forwarded")

def client_ip(request):
    """Rate-limit identity. Behind the trusted proxy (Caddy) use the client address it reports: Caddy ignores
    forwarded headers sent by clients, so the last X-Forwarded-For entry is the real peer. Otherwise use the socket."""
    direct = peer(request)
    if direct in request.app.state.config.trusted_proxies:
        forwarded = request.headers.get("x-forwarded-for", "").split(",")[-1].strip()
        try:
            return str(ipaddress.ip_address(forwarded))
        except ValueError:
            pass
    return direct

def loopback(request):
    # A loopback socket with forwarding headers means a reverse proxy on this machine is relaying internet
    # traffic (e.g. nginx -> 127.0.0.1:8801). Such requests are NOT local and get no loopback exemptions.
    if any(h in request.headers for h in FORWARDING_HEADERS):
        return False
    try:
        return ipaddress.ip_address(peer(request)).is_loopback
    except ValueError:
        return False

def secure(request):
    # Uvicorn proxy headers are disabled; a forwarded scheme is never trusted by default.
    return request.url.scheme == "https" or (peer(request) in request.app.state.config.trusted_proxies
                                             and request.headers.get("x-forwarded-proto") == "https")

def same_origin(request):
    origin = request.headers.get("origin") or request.headers.get("referer")
    if not origin:
        fail("csrf", 403)
    u = urlsplit(origin)
    expected_scheme = "https" if secure(request) else "http"
    if u.scheme != expected_scheme or u.netloc.lower() != request.headers.get("host", "").lower():
        fail("csrf", 403)

class RateLimiter:
    def __init__(self):
        self.hits = defaultdict(deque)
    def check(self, key, minute=5, hour=30):
        now = time.time()
        hits = self.hits[key]
        while hits and hits[0] < now - 3600:
            hits.popleft()
        if len(hits) >= hour or sum(t > now - 60 for t in hits) >= minute:
            fail("rate_limit", 429)
        hits.append(now)
        if len(self.hits) > 10000:
            for old in list(self.hits):
                if not self.hits[old] or self.hits[old][-1] < now - 3600:
                    del self.hits[old]

class Auth:
    def __init__(self, path):
        self.path = path
        with self.db() as db:
            db.executescript("""CREATE TABLE IF NOT EXISTS sessions
                (id TEXT PRIMARY KEY, expires REAL, admin INTEGER, invite TEXT);
                CREATE TABLE IF NOT EXISTS invites (id TEXT PRIMARY KEY, cap INTEGER, active INTEGER);
                CREATE TABLE IF NOT EXISTS usage (device TEXT, day TEXT, count INTEGER,
                  PRIMARY KEY(device,day));""")
    def db(self):
        class Connection(sqlite3.Connection):
            def __exit__(self, *args):
                try:
                    return super().__exit__(*args)
                finally:
                    self.close()
        connection = sqlite3.connect(self.path, timeout=20, factory=Connection)
        connection.row_factory = sqlite3.Row
        return connection
    def new(self, response, request, admin=False, invite=None):
        token = secrets.token_urlsafe(32)
        sid = hashlib.sha256(token.encode()).hexdigest()
        with self.db() as db:
            db.execute("INSERT INTO sessions VALUES (?,?,?,?)", (sid, time.time()+TTL, int(admin), invite))
            db.execute("DELETE FROM sessions WHERE expires < ?", (time.time(),))
        response.set_cookie(COOKIE, token, max_age=TTL, httponly=True, secure=secure(request), samesite="strict")
        return dict(id=sid, admin=int(admin), invite=invite)
    def session(self, request):
        with self.db() as db:
            row = db.execute("SELECT * FROM sessions WHERE id=? AND expires>?",
                             (hashlib.sha256(request.cookies.get(COOKIE, "").encode()).hexdigest(), time.time())).fetchone()
        return dict(row) if row else None
    def require(self, request, admin=False):
        s = self.session(request)
        if not s or (admin and not s["admin"]):
            fail("login_required", 401)
        if not s["admin"]:
            mode = request.app.state.config.values["access_mode"]
            if mode == "private":
                fail("login_required", 401)
            if mode == "invite":
                with self.db() as db:
                    row = db.execute("SELECT * FROM invites WHERE id=? AND active=1", (s["invite"],)).fetchone()
                if not row:
                    fail("invite_required", 403)
        return s
    def consume(self, session, cap):
        if session["admin"]:
            return
        day = time.strftime("%Y-%m-%d", time.gmtime())
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            keys = [(session["id"], cap)]
            if session["invite"]:
                invite = db.execute("SELECT * FROM invites WHERE id=? AND active=1", (session["invite"],)).fetchone()
                if not invite:
                    fail("invite_required", 403)
                keys.append(("invite:" + session["invite"], invite["cap"]))
            for key, limit in keys:
                used = db.execute("SELECT count FROM usage WHERE device=? AND day=?", (key, day)).fetchone()
                if used and used[0] >= limit:
                    fail("daily_cap", 429)
            for key, _ in keys:
                db.execute("INSERT INTO usage VALUES (?,?,1) ON CONFLICT(device,day) DO UPDATE SET count=count+1", (key,day))

class RedactingFilter(logging.Filter):
    def filter(self, record):
        msg = record.getMessage()
        msg = re.sub(r"sk-[A-Za-z0-9_-]{8,}", "[REDACTED]", msg)
        msg = re.sub(r"(?i)(authorization[^:=\r\n]*[:=]\s*)[^\r\n]+", r"\1[REDACTED]", msg)
        record.msg, record.args = msg, ()
        record.exc_info = None
        record.exc_text = None
        return True

def install_logging():
    for name in ("httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)
    root = logging.getLogger()
    if not root.handlers:
        root.addHandler(logging.StreamHandler())
    for logger in (root, logging.getLogger("uvicorn"), logging.getLogger("uvicorn.error"), logging.getLogger("uvicorn.access")):
        for handler in logger.handlers:
            handler.addFilter(RedactingFilter())
