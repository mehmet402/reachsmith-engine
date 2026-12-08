"""Giris (login) ve sunucu guvenligi.

Kullanicilar SADECE ortam degiskenlerinden gelir, koda/repoya yazilmaz:
  APP_USERS="berat:sifre1,ali:sifre2"   kisi basina hesap (onerilen)
  APP_PASSWORD="ortak-sifre"            tek ortak sifre (kullanici adi: ekip)
Sifre yerine werkzeug hash'i de yazilabilir (scrypt:... / pbkdf2:...):
  python -c "from werkzeug.security import generate_password_hash as g; print(g('sifre'))"

Hic kullanici tanimli degilse giris kapali olur; bu yalniz kendi bilgisayarinda
(127.0.0.1) calistirmak icindir. serve.py, kullanici yoksa disariya acilmayi reddeder.
"""
from __future__ import annotations

import hmac
import os
import secrets
import threading
import time

from flask import Flask, abort, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

HASH_PREFIXES = ("scrypt:", "pbkdf2:")
MAX_FAILS = 5            # bu kadar hatali denemeden sonra...
LOCK_SECONDS = 15 * 60   # ...15 dakika kilit
SHARED_USER = "ekip"


def users_from_env(environ=os.environ) -> dict[str, str]:
    users: dict[str, str] = {}
    for item in (environ.get("APP_USERS") or "").split(","):
        item = item.strip()
        if not item:
            continue
        name, sep, pw = item.partition(":")
        name, pw = name.strip().lower(), pw.strip()
        if not sep or not name or not pw:
            raise ValueError("APP_USERS bicimi: kullanici:sifre,kullanici2:sifre2")
        users[name] = pw
    shared = (environ.get("APP_PASSWORD") or "").strip()
    if shared:
        users.setdefault(SHARED_USER, shared)
    return users


def check_password(stored: str, given: str) -> bool:
    if stored.startswith(HASH_PREFIXES):
        try:
            return check_password_hash(stored, given)
        except ValueError:
            return False
    return hmac.compare_digest(stored.encode(), given.encode())


class Throttle:
    """Kaba kuvvet korumasi: IP basina hatali deneme sayaci (bellekte)."""

    def __init__(self):
        self.fails: dict[str, list[float]] = {}
        self.lock = threading.Lock()

    def blocked(self, key: str) -> bool:
        now = time.time()
        with self.lock:
            recent = [t for t in self.fails.get(key, []) if now - t < LOCK_SECONDS]
            self.fails[key] = recent
            return len(recent) >= MAX_FAILS

    def fail(self, key: str) -> None:
        with self.lock:
            self.fails.setdefault(key, []).append(time.time())

    def reset(self, key: str) -> None:
        with self.lock:
            self.fails.pop(key, None)


def _flag(name: str, default: bool) -> bool:
    v = os.environ.get(name)
    return default if v is None else v.strip().lower() in ("1", "true", "yes", "on", "evet")


def setup_security(app: Flask, users: dict[str, str] | None = None) -> None:
    users = users_from_env() if users is None else users
    app.config["AUTH_USERS"] = users
    auth_on = bool(users)
    app.config["AUTH_ON"] = auth_on

    secret = (os.environ.get("APP_SECRET_KEY") or "").strip()
    if auth_on and len(secret) < 32:
        # Kalici anahtar yoksa her yeniden baslatmada herkes cikis yapar; calisir ama uyar.
        app.logger.warning("APP_SECRET_KEY yok/kisa: rastgele anahtar kullaniliyor (yeniden baslatinca oturumlar kapanir).")
    app.secret_key = secret if len(secret) >= 32 else secrets.token_hex(32)
    app.config.update(
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=_flag("COOKIE_SECURE", default=auth_on),
        SESSION_COOKIE_NAME="reachsmith_oturum",
        PERMANENT_SESSION_LIFETIME=60 * 60 * 24 * 14,
        MAX_CONTENT_LENGTH=5 * 1024 * 1024,
    )
    if _flag("BEHIND_PROXY", default=False):
        from werkzeug.middleware.proxy_fix import ProxyFix
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)  # type: ignore[method-assign]

    throttle = Throttle()
    app.extensions["throttle"] = throttle
    public = {"login", "static", "health"}

    def csrf_token() -> str:
        if "csrf" not in session:
            session["csrf"] = secrets.token_urlsafe(32)
        return session["csrf"]

    @app.context_processor
    def _auth_ctx():
        return {"csrf_token": csrf_token, "auth_on": auth_on, "current_user": session.get("user")}

    @app.before_request
    def _guard():
        if request.endpoint in public:
            pass
        elif auth_on and session.get("user") not in users:
            session.pop("user", None)
            if request.method == "GET" and not request.path.endswith("/durum"):
                return redirect(url_for("login", next=request.full_path.rstrip("?")))
            abort(401)
        if request.method == "POST":
            sent = request.form.get("csrf_token", "")
            if not sent or not hmac.compare_digest(sent, session.get("csrf", "")):
                abort(400, "Form süresi doldu; sayfayı yenileyip tekrar dene.")
        return None

    @app.after_request
    def _headers(resp):
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        resp.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if app.config["SESSION_COOKIE_SECURE"]:
            resp.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
        if resp.mimetype == "text/html":
            resp.headers.setdefault("Cache-Control", "no-store")
        return resp

    @app.get("/saglik")
    def health():
        return {"ok": True}

    @app.route("/giris", methods=["GET", "POST"])
    def login():
        if not auth_on:
            return redirect(url_for("index"))
        error = ""
        nxt = request.values.get("next") or ""
        if not nxt.startswith("/") or nxt.startswith("//"):
            nxt = url_for("index")
        if request.method == "POST":
            key = request.remote_addr or "?"
            name = (request.form.get("username") or SHARED_USER).strip().lower()
            if throttle.blocked(key):
                error = "Çok fazla hatalı deneme. 15 dakika sonra tekrar dene."
            elif name in users and check_password(users[name], request.form.get("password") or ""):
                throttle.reset(key)
                session.clear()
                session.permanent = True
                session["user"] = name
                return redirect(nxt)
            else:
                throttle.fail(key)
                error = "Kullanıcı adı veya şifre yanlış."
            return render_template("login.html", error=error, next=nxt,
                                   shared_only=set(users) == {SHARED_USER}), 401
        return render_template("login.html", error=error, next=nxt, shared_only=set(users) == {SHARED_USER})

    @app.post("/cikis")
    def logout():
        session.clear()
        return redirect(url_for("login") if auth_on else url_for("index"))

