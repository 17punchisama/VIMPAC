"""ADR 0004 option 1: exact-match Origin check on state-changing requests and on /live."""

from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.core.config import Settings
from tests.conftest import API, ORIGIN, PASSWORD

STATE_CHANGING = [
    ("POST", "/auth/login", {"username": "alice", "password": PASSWORD}),
    ("POST", "/users", {"username": "bob1", "password": "x" * 12}),
    ("PUT", "/sensors/config", {"sample_rate_hz": 250, "range_g": 2}),
    ("PATCH", "/machines/1", {"name": "n"}),
    ("DELETE", "/machines/1", None),
    ("POST", "/auth/logout", None),
]


@pytest.mark.parametrize(
    "origin", ["https://evil.test", "https://dash.test.evil.test", "http://dash.test", "null", "*"]
)
@pytest.mark.parametrize("method,path,body", STATE_CHANGING)
def test_foreign_origin_rejected_with_403(logged_in, method, path, body, origin):
    r = logged_in.request(method, f"{API}{path}", json=body, headers={"Origin": origin})
    assert r.status_code == 403 and r.json()["code"] == "forbidden_origin"


@pytest.mark.parametrize("method,path,body", STATE_CHANGING)
def test_missing_origin_rejected_with_403(logged_in, method, path, body):
    c = TestClient(logged_in.app)  # no default Origin header
    c.cookies.update(logged_in.cookies)
    r = c.request(method, f"{API}{path}", json=body)
    assert r.status_code == 403 and r.json()["code"] == "forbidden_origin"


def test_foreign_origin_does_not_perform_the_action(logged_in):
    mid = logged_in.post(f"{API}/machines", json={"name": "m1"}).json()["id"]
    r = logged_in.delete(f"{API}/machines/{mid}", headers={"Origin": "https://evil.test"})
    assert r.status_code == 403
    assert logged_in.get(f"{API}/machines/{mid}").status_code == 200


def test_matching_origin_accepted_case_insensitively(logged_in):
    r = logged_in.post(f"{API}/machines", json={"name": "m1"}, headers={"Origin": ORIGIN.upper()})
    assert r.status_code == 201


def test_safe_methods_do_not_need_origin(logged_in):
    c = TestClient(logged_in.app)
    c.cookies.update(logged_in.cookies)
    assert c.get(f"{API}/auth/me").status_code == 200
    assert c.get(f"{API}/health").status_code == 200


def test_sibling_subdomain_not_accepted(make_client):
    c = make_client(allowed_origins=("https://line1.vimpac.site",))
    body = {"username": "a", "password": "b"}
    r = c.post(f"{API}/auth/login", json=body, headers={"Origin": "https://line2.vimpac.site"})
    assert r.status_code == 403
    r = c.post(f"{API}/auth/login", json=body, headers={"Origin": "https://line1.vimpac.site"})
    assert r.status_code == 401  # passed the origin check, wrong credentials


def test_no_configured_origins_fails_closed(make_client):
    c = make_client(allowed_origins=(), device_id="")
    c.headers.pop("Origin", None)
    assert (
        c.post(f"{API}/auth/login", json={"username": "a", "password": "b"}, headers={"Origin": ORIGIN}).status_code
        == 403
    )


def test_device_id_gives_default_origin(make_client):
    c = make_client(allowed_origins=(), device_id="line1")
    r = c.post(
        f"{API}/auth/login", json={"username": "a", "password": "b"}, headers={"Origin": "https://line1.vimpac.site"}
    )
    assert r.status_code == 401


def test_device_id_with_capitals_is_lowercased_in_default_origin(make_client):
    c = make_client(allowed_origins=(), device_id="Line1")
    assert Settings(device_id="Line1").effective_allowed_origins() == ("https://line1.vimpac.site",)
    r = c.post(
        f"{API}/auth/login", json={"username": "a", "password": "b"}, headers={"Origin": "https://line1.vimpac.site"}
    )
    assert r.status_code == 401


def test_middleware_403_and_429_are_no_store(make_client):
    c = make_client(api_rate_limit=3)
    bad = c.post(f"{API}/auth/login", json={"username": "a", "password": "b"}, headers={"Origin": "https://x.test"})
    assert bad.status_code == 403 and bad.headers["cache-control"] == "no-store"
    for _ in range(2):  # the rejected POST above also counted against the limit of 3
        c.get(f"{API}/health")
    last = c.get(f"{API}/health")
    assert last.status_code == 429 and last.headers["cache-control"] == "no-store"


def test_env_parsing_is_exact_and_rejects_wildcards():
    s = Settings.from_env({"VIMPAC_ALLOWED_ORIGINS": " https://A.vimpac.site , http://vimpac.local "})
    assert s.allowed_origins == ("https://a.vimpac.site", "http://vimpac.local")
    for bad in ("*", "https://*.vimpac.site", "vimpac.site", "https://a.vimpac.site/path"):
        with pytest.raises(ValueError):
            Settings.from_env({"VIMPAC_ALLOWED_ORIGINS": bad})


def test_live_rejects_foreign_and_missing_origin(logged_in):
    for headers in ({"Origin": "https://evil.test"}, {}):
        c = TestClient(logged_in.app)
        c.cookies.update(logged_in.cookies)
        with pytest.raises(WebSocketDisconnect) as exc:
            with c.websocket_connect(f"{API}/live", headers=headers):
                pass
        assert exc.value.code == 1008


def _upgrade(app, cookies, origin):
    """Drive the ASGI app directly to see exactly what the server sends for a WebSocket upgrade."""

    async def run():
        sent = []
        cookie = "; ".join(f"{k}={v}" for k, v in cookies.items())
        hdrs = [(b"cookie", cookie.encode()), (b"host", b"testserver")]
        if origin:
            hdrs.append((b"origin", origin.encode()))
        scope = {
            "type": "websocket",
            "path": f"{API}/live",
            "raw_path": f"{API}/live".encode(),
            "query_string": b"",
            "headers": hdrs,
            "scheme": "ws",
            "server": ("testserver", 80),
            "client": ("1.2.3.4", 1),
            "subprotocols": [],
            "http_version": "1.1",
            "root_path": "",
            "asgi": {"version": "3.0"},
        }
        queue = [{"type": "websocket.connect"}]

        async def receive():
            return queue.pop(0) if queue else {"type": "websocket.disconnect", "code": 1000}

        async def send(msg):
            sent.append(msg)

        await app(scope, receive, send)
        return sent

    return asyncio.run(run())


def test_live_rejection_happens_before_accept(logged_in):
    # A websocket.close before websocket.accept makes ASGI servers answer the upgrade with HTTP 403.
    for origin in ("https://evil.test", None):
        sent = _upgrade(logged_in.app, logged_in.cookies, origin)
        assert (
            sent[0] == {"type": "websocket.close", "code": 1008, "reason": ""} or sent[0]["type"] == "websocket.close"
        )
        assert sent[0]["code"] == 1008
    sent = _upgrade(logged_in.app, logged_in.cookies, ORIGIN)
    assert sent[0]["type"] == "websocket.accept"


def test_live_accepts_matching_origin_and_session(logged_in):
    with logged_in.websocket_connect(f"{API}/live", headers={"Origin": ORIGIN}):
        pass
