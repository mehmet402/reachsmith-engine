"""Giris, CSRF, guvenlik basliklari ve serve.py korumasi."""
import re

import pytest
from werkzeug.security import generate_password_hash

import serve
from webui.auth import check_password, users_from_env
from tests.test_webui import FakeRunner


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("COOKIE_SECURE", "0")  # test istemcisi http kullanir
    from webui.app import create_app
    url = f"sqlite:///{tmp_path / 't.db'}"
    users = {"berat": "dogru-sifre", "ali": generate_password_hash("ali-sifre")}
    return create_app(url, runner=FakeRunner(), root=tmp_path, profiles_dir=tmp_path, users=users)


def token(client, path="/giris"):
    html = client.get(path).get_data(as_text=True)
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


def login(client, user, pw):
    return client.post("/giris", data={"username": user, "password": pw, "csrf_token": token(client)})


def test_pages_require_login(app):
    c = app.test_client()
    r = c.get("/gecmis")
    assert r.status_code == 302 and "/giris" in r.headers["Location"]
    assert c.get("/is/x/durum").status_code == 401
    assert c.get("/saglik").status_code == 200


def test_login_plain_and_hashed(app):
    c = app.test_client()
    assert login(c, "berat", "yanlis").status_code == 401
    r = login(c, "Berat", "dogru-sifre")
    assert r.status_code == 302
    assert c.get("/gecmis").status_code == 200
    c2 = app.test_client()
    assert login(c2, "ali", "ali-sifre").status_code == 302


def test_post_without_csrf_rejected(app):
    c = app.test_client()
    login(c, "berat", "dogru-sifre")
    assert c.post("/haric", data={"content": "x.com"}).status_code == 400
    assert c.post("/haric", data={"content": "x.com", "csrf_token": token(c, "/haric")}).status_code == 200


def test_bruteforce_lock(app):
    c = app.test_client()
    for _ in range(5):
        login(c, "berat", "yanlis")
    r = login(c, "berat", "dogru-sifre")
    assert r.status_code == 401 and "Çok fazla" in r.get_data(as_text=True)


def test_open_redirect_blocked(app):
    c = app.test_client()
    r = c.post("/giris", data={"username": "berat", "password": "dogru-sifre", "next": "//evil.com",
                               "csrf_token": token(c)})
    assert r.headers["Location"] == "/"


def test_logout_and_headers(app):
    c = app.test_client()
    login(c, "berat", "dogru-sifre")
    r = c.get("/")
    assert r.headers["X-Frame-Options"] == "DENY" and "berat" in r.get_data(as_text=True)
    c.post("/cikis", data={"csrf_token": token(c, "/")})
    assert c.get("/").status_code == 302


def test_users_from_env():
    env = {"APP_USERS": "Berat:a, ali:scrypt:32768:8:1$x$y", "APP_PASSWORD": "ortak"}
    assert users_from_env(env) == {"berat": "a", "ali": "scrypt:32768:8:1$x$y", "ekip": "ortak"}
    assert users_from_env({}) == {}
    with pytest.raises(ValueError):
        users_from_env({"APP_USERS": "sifresiz"})
    assert check_password(generate_password_hash("z"), "z") and not check_password("a", "b")


def test_serve_refuses_public_without_users(monkeypatch):
    for k in ("APP_USERS", "APP_PASSWORD"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("HOST", "0.0.0.0")
    assert serve.main() == 2
