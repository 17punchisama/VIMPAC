from __future__ import annotations

import re

import pytest
from fastapi.routing import APIRoute
from starlette.websockets import WebSocketDisconnect

from app.manage import create_user
from tests.conftest import API, PASSWORD

PUBLIC = {("POST", f"{API}/auth/login"), ("GET", f"{API}/health")}


def test_health_is_public_and_matches_contract(app_client):
    r = app_client.get(f"{API}/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}


def test_every_http_route_requires_auth_except_login_and_health(app_client):
    checked = 0
    for route in app_client.app.routes:
        if not isinstance(route, APIRoute):
            continue
        path = re.sub(r"\{[^}]+\}", "1", route.path)
        for method in route.methods - {"HEAD", "OPTIONS"}:
            if (method, path) in PUBLIC:
                continue
            r = app_client.request(method, path, json={} if method in {"POST", "PUT", "PATCH"} else None)
            assert r.status_code == 401, (method, path, r.status_code)
            assert r.json()["code"] == "unauthorized"
            checked += 1
    assert checked >= 25


def test_docs_and_openapi_not_exposed(app_client):
    for p in ("/docs", "/redoc", "/openapi.json"):
        assert app_client.get(p).status_code == 404


def test_websocket_requires_session(app_client):
    with pytest.raises(WebSocketDisconnect):
        with app_client.websocket_connect(f"{API}/live"):
            pass


def test_websocket_accepts_with_session(logged_in):
    with logged_in.websocket_connect(f"{API}/live"):
        pass  # accepted; the null live source sends nothing


def test_login_me_logout_flow(logged_in):
    me = logged_in.get(f"{API}/auth/me")
    assert me.status_code == 200 and me.json()["username"] == "alice"
    assert "password" not in me.text
    assert logged_in.post(f"{API}/auth/logout").status_code == 204
    assert logged_in.get(f"{API}/auth/me").status_code == 401


def test_cookie_flags_default(app_client, db):
    create_user(db, "alice", PASSWORD)
    r = app_client.post(f"{API}/auth/login", json={"username": "alice", "password": PASSWORD})
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie


def test_cookie_secure_when_enabled(make_client):
    c = make_client(cookie_secure=True)
    create_user(c.app.state.ctx.db, "alice", PASSWORD)
    r = c.post(f"{API}/auth/login", json={"username": "alice", "password": PASSWORD})
    cookie = r.headers["set-cookie"].lower()
    assert "secure" in cookie and "httponly" in cookie and "samesite=strict" in cookie


def test_secure_is_the_default_and_env_can_turn_it_off():
    from app.core.config import Settings

    assert Settings().cookie_secure is True and Settings.from_env({}).cookie_secure is True
    assert Settings.from_env({"VIMPAC_COOKIE_SECURE": "false"}).cookie_secure is False


def test_session_stored_hashed_and_passwords_hashed(app_client, db):
    create_user(db, "alice", PASSWORD)
    r = app_client.post(f"{API}/auth/login", json={"username": "alice", "password": PASSWORD})
    sid = r.cookies.get("vimpac_session")
    with db.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM sessions WHERE id_hash = ?", (sid,)).fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 1
        assert PASSWORD not in conn.execute("SELECT password_hash FROM users").fetchone()[0]


def test_wrong_password_and_unknown_user_look_the_same(app_client, db):
    create_user(db, "alice", PASSWORD)
    a = app_client.post(f"{API}/auth/login", json={"username": "alice", "password": "nope-nope-nope"})
    b = app_client.post(f"{API}/auth/login", json={"username": "nobody", "password": "nope-nope-nope"})
    assert a.status_code == b.status_code == 401 and a.json() == b.json()


def test_lockout_after_repeated_failures_blocks_even_correct_password(app_client, db):
    create_user(db, "alice", PASSWORD)
    for _ in range(5):
        assert app_client.post(f"{API}/auth/login", json={"username": "alice", "password": "bad-bad-bad"}).status_code == 401
    r = app_client.post(f"{API}/auth/login", json={"username": "alice", "password": PASSWORD})
    assert r.status_code == 401
    with db.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM audit_log WHERE action = 'auth.lockout'").fetchone()[0] == 1


def test_login_rate_limit_per_ip(make_client, db):
    c = make_client(login_rate_limit=3)
    codes = [c.post(f"{API}/auth/login", json={"username": "x", "password": "y"}).status_code for _ in range(5)]
    assert codes[:3] == [401, 401, 401] and codes[3:] == [429, 429]
    assert "Retry-After" in c.post(f"{API}/auth/login", json={"username": "x", "password": "y"}).headers


def test_global_rate_limit(make_client):
    c = make_client(api_rate_limit=3)
    codes = [c.get(f"{API}/health").status_code for _ in range(5)]
    assert codes == [200, 200, 200, 429, 429]


def test_expired_session_rejected(logged_in, db):
    with db.transaction() as conn:
        conn.execute("UPDATE sessions SET expires_at = '2000-01-01T00:00:00.000000Z'")
    assert logged_in.get(f"{API}/auth/me").status_code == 401


def test_validation_error_does_not_echo_password(app_client):
    secret = "-".join(["PlainText", "Value", "12345"])  # runtime-assembled
    r = app_client.post(f"{API}/auth/login", json={"username": "a", "password": secret, "extra": 1})
    assert r.status_code == 422
    assert secret not in r.text and r.json()["code"] == "validation_error"


def test_users_create_list_delete_and_last_user_protected(logged_in, db):
    r = logged_in.post(f"{API}/users", json={"username": "Bob", "password": "another long password"})
    assert r.status_code == 201 and r.json()["username"] == "bob" and "password" not in r.text
    assert logged_in.post(f"{API}/users", json={"username": "bob", "password": "another long password"}).status_code == 409
    assert logged_in.post(f"{API}/users", json={"username": "carol", "password": "short"}).status_code == 422
    users = logged_in.get(f"{API}/users").json()
    assert {u["username"] for u in users} == {"alice", "bob"}
    ids = {u["username"]: u["id"] for u in users}
    assert logged_in.delete(f"{API}/users/{ids['bob']}").status_code == 204
    assert logged_in.delete(f"{API}/users/{ids['alice']}").status_code == 409
    assert logged_in.delete(f"{API}/users/9999").status_code == 404
    with db.read() as conn:
        actions = [r[0] for r in conn.execute("SELECT action FROM audit_log ORDER BY id")]
    assert "users.create" in actions and "users.delete" in actions
    assert PASSWORD not in str(actions)


def test_unhandled_error_hides_internals(logged_in):
    ctx = logged_in.app.state.ctx

    class Boom:
        def active_model(self):
            raise RuntimeError("secret internal path /data/x")

    ctx.services.models = Boom()
    from fastapi.testclient import TestClient

    c = TestClient(logged_in.app, raise_server_exceptions=False)
    c.cookies.update(logged_in.cookies)
    r = c.get(f"{API}/models/active")
    assert r.status_code == 500 and "secret" not in r.text and r.json()["code"] == "internal_error"
