"""Static dashboard serving: the deliberate unauthenticated exception (see app/web_static.py)."""

from __future__ import annotations

import asyncio
import os

import pytest

from app.core.config import Settings
from app.manage import create_user
from tests.conftest import API, ORIGIN, PASSWORD

OUTSIDE = "outside-marker-content"


@pytest.fixture
def web(make_client, web_dir):
    return make_client(web_dir=str(web_dir))


def test_index_and_assets_served_without_session(web):
    r = web.get("/")
    assert r.status_code == 200 and "<title>VIMPAC</title>" in r.text
    assert r.headers["content-type"].startswith("text/html")
    js = web.get("/assets/index-ABC123.js")
    assert js.status_code == 200 and js.headers["content-type"].startswith("text/javascript")
    css = web.get("/assets/index-ABC123.css")
    assert css.status_code == 200 and css.headers["content-type"].startswith("text/css")
    assert web.get("/index.html").status_code == 200


def test_cache_headers(web):
    assert web.get("/").headers["cache-control"] == "no-cache"
    assert web.get("/index.html").headers["cache-control"] == "no-cache"
    assert web.get("/assets/index-ABC123.js").headers["cache-control"] == "public, max-age=31536000, immutable"
    assert web.get("/some/page").headers["cache-control"] == "no-cache"


def test_security_headers_on_static_and_api(web):
    for r in (web.get("/"), web.get("/assets/index-ABC123.js"), web.get(f"{API}/health"), web.get(f"{API}/nope")):
        h = r.headers
        assert h["x-content-type-options"] == "nosniff"
        assert h["x-frame-options"] == "DENY"
        assert h["referrer-policy"] == "no-referrer"
        assert "frame-ancestors 'none'" in h["content-security-policy"]
    csp = web.get("/").headers["content-security-policy"]
    assert "default-src 'self'" in csp and "unsafe-inline" not in csp and "unsafe-eval" not in csp
    assert web.get(f"{API}/health").headers["cache-control"] == "no-store"


def test_spa_fallback_for_page_like_paths(web):
    for p in ("/machines", "/a/b/c", "/login", "/%E0%B8%97%E0%B8%94%E0%B8%AA%E0%B8%AD%E0%B8%9A"):
        r = web.get(p)
        assert r.status_code == 200 and "<title>VIMPAC</title>" in r.text, p


def test_missing_files_and_directories_are_404_json(web):
    for p in ("/assets/missing.js", "/missing.js", "/assets/", "/assets", "/favicon.ico"):
        r = web.get(p)
        assert r.status_code == 404 and r.json()["code"] == "not_found", p


def test_api_paths_are_not_shadowed(web):
    for p in (f"{API}/nope", f"{API}/machines/1/nope", "/api", "/api/", "/api/v2/x", "/API/v1/x", "/live", "/live/x"):
        r = web.get(p)
        assert r.status_code == 404 and r.json()["code"] == "not_found", p
        assert "text/html" not in r.headers["content-type"]
    # real API routes still behave as before
    assert web.get(f"{API}/health").json() == {"status": "ok"}
    assert web.get(f"{API}/auth/me").status_code == 401
    # unknown API path with a state-changing method keeps the JSON 404, not 405
    assert web.post(f"{API}/nope", json={}).status_code == 404
    # authenticated unknown API path is still a JSON 404
    create_user(web.app.state.ctx.db, "alice", PASSWORD)
    body = {"username": "alice", "password": PASSWORD}
    assert web.post(f"{API}/auth/login", json=body).status_code == 200
    r = web.get(f"{API}/nope")
    assert r.status_code == 404 and r.json()["code"] == "not_found"
    assert web.get(f"{API}/auth/me").status_code == 200


TRAVERSAL = [
    "/../secret.txt",
    "/assets/../../secret.txt",
    "/assets/%2e%2e/%2e%2e/secret.txt",
    "/%2e%2e/secret.txt",
    "/%2e%2e%2fsecret.txt",
    "/..%2fsecret.txt",
    "/assets/..%2f..%2fsecret.txt",
    "/%252e%252e/secret.txt",
    "/..%5csecret.txt",
    "/assets/..\\..\\secret.txt",
    "/\\..\\secret.txt",
    "/%2e%2e%5csecret.txt",
    "//secret.txt",
    "///etc/passwd",
    "/%2fetc/passwd",
    "/..%00/secret.txt",
    "/secret.txt%00.js",
    "/assets/./../../secret.txt",
    "/.vite/manifest.json",
    "/assets/.%2e/.%2e/secret.txt",
    "/C:/Windows/win.ini",
    "/C:%5CWindows%5Cwin.ini",
    "/%c0%ae%c0%ae/secret.txt",
    "/..;/secret.txt",
]


@pytest.mark.parametrize("path", TRAVERSAL)
def test_traversal_never_leaks(web, path):
    r = web.get(path)
    assert OUTSIDE not in r.text and "root:" not in r.text and "[fonts]" not in r.text.lower(), path
    assert r.text != "{}"  # dotfile manifest is not served
    assert r.status_code in (200, 400, 404), (path, r.status_code)
    if r.status_code == 200:  # only ever the SPA shell
        assert "<title>VIMPAC</title>" in r.text, path


def test_traversal_with_raw_asgi_paths(web):
    # httpx normalises "../" in URLs, so also send unnormalised targets straight through the ASGI scope
    async def call(path: str) -> tuple[int, bytes]:
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": path,
            "raw_path": path.encode("latin-1", "replace"),
            "query_string": b"",
            "headers": [(b"host", b"x")],
            "client": ("127.0.0.1", 1),
            "server": ("x", 80),
        }
        out: list[dict] = []

        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(m):
            out.append(m)

        await web.app(scope, receive, send)
        status = next(m["status"] for m in out if m["type"] == "http.response.start")
        return status, b"".join(m.get("body", b"") for m in out if m["type"] == "http.response.body")

    for p in (
        "/../secret.txt",
        "/assets/../../secret.txt",
        "/..\\secret.txt",
        "//secret.txt",
        "/\x00",
        "/a/../../secret.txt",
    ):
        status, body = asyncio.run(call(p))
        assert OUTSIDE.encode() not in body, p
        assert status in (200, 404), (p, status)


def test_symlink_escaping_dir_is_not_served(web, web_dir, tmp_path):
    link = web_dir / "assets" / "leak.js"
    try:
        os.symlink(tmp_path / "secret.txt", link)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks not permitted on this platform")
    r = web.get("/assets/leak.js")
    assert r.status_code == 404 and OUTSIDE not in r.text
    try:
        os.symlink(tmp_path, web_dir / "assets" / "outside", target_is_directory=True)
    except (OSError, NotImplementedError):
        return
    assert OUTSIDE not in web.get("/assets/outside/secret.txt").text


def test_symlink_inside_dir_is_served(web, web_dir):
    try:
        os.symlink(web_dir / "assets" / "index-ABC123.js", web_dir / "assets" / "alias.js")
    except (OSError, NotImplementedError):
        pytest.skip("symlinks not permitted on this platform")
    assert web.get("/assets/alias.js").status_code == 200


def test_head_supported_without_body(web):
    r = web.head("/")
    assert r.status_code == 200 and r.content == b"" and r.headers["cache-control"] == "no-cache"
    a = web.head("/assets/index-ABC123.js")
    assert a.status_code == 200 and a.content == b"" and "immutable" in a.headers["cache-control"]


def test_write_methods_refused_on_static(web):
    for method in ("POST", "PUT", "PATCH", "DELETE"):
        r = web.request(method, "/", json={})
        assert r.status_code == 405 and r.headers["allow"] == "GET, HEAD", method
        assert web.request(method, "/assets/index-ABC123.js").status_code == 405, method


def test_origin_check_unaffected_for_static_posts(web):
    r = web.post("/", json={}, headers={"Origin": "https://evil.test"})
    assert r.status_code == 403 and r.json()["code"] == "forbidden_origin"
    assert web.post("/", json={}, headers={"Origin": ORIGIN}).status_code == 405
    r = web.post(f"{API}/auth/login", json={"username": "x", "password": "y"}, headers={"Origin": "https://evil.test"})
    assert r.status_code == 403


def test_no_cors_headers_on_static(web):
    r = web.options("/", headers={"Origin": "https://evil.test"})
    assert "access-control-allow-origin" not in r.headers


@pytest.mark.parametrize("value", [None, "", "relative/dir"])
def test_static_off_when_unset_or_missing(make_client, value):
    c = make_client() if value is None else make_client(web_dir=value)
    r = c.get("/")
    assert r.status_code == 404 and r.json()["code"] == "not_found"
    assert c.get("/assets/index-ABC123.js").status_code == 404
    assert c.get(f"{API}/health").status_code == 200


def test_static_off_when_dir_has_no_index(make_client, tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    c = make_client(web_dir=str(empty))
    assert c.get("/").status_code == 404
    assert c.get(f"{API}/health").status_code == 200
    assert make_client(web_dir=str(tmp_path / "does-not-exist")).get("/").status_code == 404


def test_index_symlink_leaving_dir_turns_static_off(make_client, tmp_path):
    root = tmp_path / "w2"
    root.mkdir()
    (tmp_path / "other.html").write_text("x", encoding="utf-8")
    try:
        os.symlink(tmp_path / "other.html", root / "index.html")
    except (OSError, NotImplementedError):
        pytest.skip("symlinks not permitted on this platform")
    assert make_client(web_dir=str(root)).get("/").status_code == 404


def test_web_dir_read_from_env():
    assert Settings.from_env({"VIMPAC_WEB_DIR": "/app/web"}).web_dir == "/app/web"
    assert Settings.from_env({}).web_dir == ""
