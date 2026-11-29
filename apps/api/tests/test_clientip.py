"""Conditional trust of CF-Connecting-IP (trusted proxies only); X-Forwarded-For is never used."""

from __future__ import annotations

import dataclasses

import pytest
from fastapi.testclient import TestClient

from app.core.clientip import parse_trusted_proxies, resolve_client_ip
from app.core.config import Settings
from app.interfaces import Services
from app.main import create_app
from tests.conftest import API, ORIGIN

PROXY_NET = parse_trusted_proxies(["172.18.0.0/16", "fd00:1::/64"])


def test_trusted_peer_with_valid_header_uses_header():
    assert resolve_client_ip("172.18.0.2", ["203.0.113.7"], PROXY_NET) == "203.0.113.7"


def test_trusted_peer_header_whitespace_is_stripped():
    assert resolve_client_ip("172.18.0.2", [" 203.0.113.7 "], PROXY_NET) == "203.0.113.7"


@pytest.mark.parametrize(
    "bad", [["not-an-ip"], ["203.0.113.7, 198.51.100.1"], ["203.0.113.7", "198.51.100.1"], [], [""], ["1.2.3.4:80"]]
)
def test_trusted_peer_with_bad_or_missing_header_falls_back_to_peer(bad):
    assert resolve_client_ip("172.18.0.2", bad, PROXY_NET) == "172.18.0.2"


def test_untrusted_peer_ignores_spoofed_header():
    assert resolve_client_ip("198.51.100.9", ["203.0.113.7"], PROXY_NET) == "198.51.100.9"


def test_empty_config_trusts_nobody():
    assert parse_trusted_proxies([]) == ()
    assert parse_trusted_proxies(["", " "]) == ()
    assert resolve_client_ip("172.18.0.2", ["203.0.113.7"], ()) == "172.18.0.2"
    assert Settings.from_env({}).trusted_proxies == ()


def test_ipv6_peer_and_header():
    assert resolve_client_ip("fd00:1::5", ["2001:db8::1"], PROXY_NET) == "2001:db8::/64"
    assert resolve_client_ip("fd00:2::5", ["2001:db8::1"], PROXY_NET) == "fd00:2::/64"
    assert resolve_client_ip("fd00:1::5", ["203.0.113.7"], PROXY_NET) == "203.0.113.7"  # v6 proxy, v4 client


def test_ipv4_mapped_peer_matches_ipv4_network():
    assert resolve_client_ip("::ffff:172.18.0.2", ["203.0.113.7"], PROXY_NET) == "203.0.113.7"


def test_ipv6_clients_are_grouped_by_slash_64():
    a = resolve_client_ip("172.18.0.2", ["2001:db8:1:2::1"], PROXY_NET)
    b = resolve_client_ip("172.18.0.2", ["2001:db8:1:2:ffff:ffff:ffff:ffff"], PROXY_NET)
    c = resolve_client_ip("172.18.0.2", ["2001:db8:1:3::1"], PROXY_NET)
    assert a == b == "2001:db8:1:2::/64"
    assert c != a


def test_untrusted_ipv6_peer_is_grouped_too():
    assert resolve_client_ip("2001:db8:9:9::5", [], PROXY_NET) == resolve_client_ip("2001:db8:9:9::6", [], PROXY_NET)


def test_ipv4_stays_per_address_and_mapped_ipv6_is_ipv4():
    assert resolve_client_ip("198.51.100.9", [], PROXY_NET) == "198.51.100.9"
    assert resolve_client_ip("198.51.100.10", [], PROXY_NET) == "198.51.100.10"
    assert resolve_client_ip("::ffff:198.51.100.9", [], PROXY_NET) == "198.51.100.9"
    assert resolve_client_ip("172.18.0.2", ["::ffff:203.0.113.7"], PROXY_NET) == "203.0.113.7"


def test_login_rate_limit_shared_across_a_slash_64(settings):
    c = _client(settings, "172.18.0.2", login_rate_limit=2, trusted_proxies=("172.18.0.0/16",))
    codes = [_login(c, {"CF-Connecting-IP": f"2001:db8:5:5::{i:x}"}) for i in range(1, 5)]
    assert codes == [401, 401, 429, 429]


def test_non_ip_peer_never_trusts_header():
    assert resolve_client_ip("testclient", ["203.0.113.7"], PROXY_NET) == "testclient"
    assert resolve_client_ip(None, ["203.0.113.7"], PROXY_NET) == "unknown"


@pytest.mark.parametrize("bad", ["0.0.0.0/0", "::/0", "10.0.0.0/7", "2000::/16", "garbage", "172.18.0.0/16, nope"])
def test_over_broad_or_malformed_config_refused(bad):
    with pytest.raises(ValueError) as exc:
        Settings.from_env({"VIMPAC_TRUSTED_PROXIES": bad})
    assert "VIMPAC_TRUSTED_PROXIES" in str(exc.value)


def test_env_parsing_accepts_list_and_single_ip():
    s = Settings.from_env({"VIMPAC_TRUSTED_PROXIES": "172.18.0.0/16, 10.1.2.3"})
    assert s.trusted_proxies == ("172.18.0.0/16", "10.1.2.3/32")


def _client(settings, peer, **kw):
    s = dataclasses.replace(settings, **kw)
    return TestClient(create_app(s, Services()), client=(peer, 40000), headers={"Origin": ORIGIN})


def _login(c, headers=None):
    return c.post(f"{API}/auth/login", json={"username": "x", "password": "y"}, headers=headers or {}).status_code


def test_login_rate_limit_keyed_by_header_for_trusted_proxy(settings):
    c = _client(settings, "172.18.0.2", login_rate_limit=2, trusted_proxies=("172.18.0.0/16",))
    a, b = {"CF-Connecting-IP": "203.0.113.1"}, {"CF-Connecting-IP": "203.0.113.2"}
    assert [_login(c, a), _login(c, a), _login(c, a)] == [401, 401, 429]
    assert _login(c, b) == 401  # a different internet client is not locked out by the first one


def test_spoofed_header_from_untrusted_peer_cannot_evade_limit(settings):
    c = _client(settings, "198.51.100.9", login_rate_limit=2, trusted_proxies=("172.18.0.0/16",))
    codes = [_login(c, {"CF-Connecting-IP": f"203.0.113.{i}"}) for i in range(4)]
    assert codes == [401, 401, 429, 429]


def test_x_forwarded_for_is_never_used(settings):
    c = _client(settings, "172.18.0.2", login_rate_limit=2, trusted_proxies=("172.18.0.0/16",))
    codes = [_login(c, {"X-Forwarded-For": f"203.0.113.{i}"}) for i in range(4)]
    assert codes == [401, 401, 429, 429]  # all keyed by the peer
    c2 = _client(settings, "198.51.100.9", login_rate_limit=2)
    assert [_login(c2, {"X-Forwarded-For": f"203.0.113.{i}"}) for i in range(3)] == [401, 401, 429]


def test_global_rate_limit_uses_resolved_ip(settings):
    c = _client(settings, "172.18.0.2", api_rate_limit=2, trusted_proxies=("172.18.0.0/16",))
    h1, h2 = {"CF-Connecting-IP": "203.0.113.1"}, {"CF-Connecting-IP": "203.0.113.2"}
    assert [c.get(f"{API}/health", headers=h1).status_code for _ in range(3)] == [200, 200, 429]
    assert c.get(f"{API}/health", headers=h2).status_code == 200
