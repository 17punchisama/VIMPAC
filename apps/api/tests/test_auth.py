from __future__ import annotations

import re

import pytest
from fastapi.routing import APIRoute
from starlette.websockets import WebSocketDisconnect

from app.manage import create_user
from app.web_static import STATIC_ROUTE_PATH
from tests.conftest import API, PASSWORD

PUBLIC = {("POST", f"{API}/auth/login"), ("GET", f"{API}/health")}
# Reviewed allowlist of unauthenticated routes besides PUBLIC: only the static dashboard catch-all (the login screen
# must load without a session; the bundle holds no data). Anything else answering without a cookie fails below.
STATIC_ALLOWLIST = {STATIC_ROUTE_PATH}


def test_health_is_public_and_matches_contract(app_client):
    r = app_client.get(f"{API}/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}


def test_every_http_route_requires_auth_except_allowlist(make_client, web_dir):
    # static serving is ON here so the catch-all is part of app.routes
    client = make_client(web_dir=str(web_dir))
    checked = 0
    static_seen = set()
    for route in client.app.routes:
        if not isinstance(route, APIRoute):
            continue
        if route.path in STATIC_ALLOWLIST:
            static_seen.add(route.path)
            continue
        path = re.sub(r"\{[^}]+\}", "1", route.path)
        for method in route.methods - {"HEAD", "OPTIONS"}:
            if (method, path) in PUBLIC:
                continue
            r = client.request(method, path, json={} if method in {"POST", "PUT", "PATCH"} else None)
            assert r.status_code == 401, (method, path, r.status_code)
            assert r.json()["code"] == "unauthorized"
            checked += 1
    assert checked >= 25
    assert static_seen == STATIC_ALLOWLIST  # the allowlist entry really exists (no stale allowlist)


def test_static_off_leaves_no_unauthenticated_extra_route(app_client):
    # without VIMPAC_WEB_DIR the catch-all is not registered at all
    assert all(getattr(r, "path", None) != STATIC_ROUTE_PATH for r in app_client.app.routes)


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
    assert (
        logged_in.post(f"{API}/users", json={"username": "bob", "password": "another long password"}).status_code == 409
    )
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
