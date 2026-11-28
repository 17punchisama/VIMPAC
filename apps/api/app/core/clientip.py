"""Client address resolution behind the Cloudflare tunnel.

Only the TCP peer is trusted by default. CF-Connecting-IP is used solely when the peer is inside the
configured trusted-proxy networks (VIMPAC_TRUSTED_PROXIES). X-Forwarded-For is never read.
"""

from __future__ import annotations

import ipaddress
from collections.abc import Iterable, Mapping, Sequence

IPNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network
IPAddress = ipaddress.IPv4Address | ipaddress.IPv6Address

# Anything broader than these is refused: it would trust (almost) every peer and make the header spoofable.
_MIN_PREFIX_V4 = 8
_MIN_PREFIX_V6 = 32


def parse_trusted_proxies(items: Iterable[str]) -> tuple[IPNetwork, ...]:
    nets: list[IPNetwork] = []
    for raw in items:
        text = raw.strip()
        if not text:
            continue
        try:
            net = ipaddress.ip_network(text, strict=False)
        except ValueError:
            raise ValueError("VIMPAC_TRUSTED_PROXIES contains an entry that is not a valid CIDR or IP") from None
        floor = _MIN_PREFIX_V4 if net.version == 4 else _MIN_PREFIX_V6
        if net.prefixlen < floor:
            raise ValueError(
                f"VIMPAC_TRUSTED_PROXIES entry /{net.prefixlen} is too broad (IPv{net.version} minimum is /{floor}); "
                "list only the proxy's own subnet"
            )
        nets.append(net)
    return tuple(nets)


def _normalize(addr: IPAddress) -> IPAddress:
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        return addr.ipv4_mapped
    return addr


def _bucket(addr: IPAddress) -> str:
    """Rate-limit/backoff key: IPv4 per address, IPv6 per /64 (one subscriber owns a whole /64, so the full
    address would let a single attacker mint unlimited keys)."""
    if isinstance(addr, ipaddress.IPv6Address):
        return str(ipaddress.IPv6Network((int(addr) >> 64 << 64, 64)))
    return str(addr)


def resolve_client_ip(peer: str | None, cf_header_values: Sequence[str], trusted: Sequence[IPNetwork]) -> str:
    """Return the key to use for rate limiting / backoff. Falls back to the peer address.
    IPv6 addresses are grouped by /64 (IPv4-mapped IPv6 is treated as IPv4)."""
    if not peer:
        return "unknown"
    try:
        peer_ip = _normalize(ipaddress.ip_address(peer))
    except ValueError:
        return peer  # not an IP (e.g. test client); never trust the header then
    if not any(peer_ip in net for net in trusted if net.version == peer_ip.version):
        return _bucket(peer_ip)
    if len(cf_header_values) != 1 or "," in cf_header_values[0]:
        return _bucket(peer_ip)
    try:
        return _bucket(_normalize(ipaddress.ip_address(cf_header_values[0].strip())))
    except ValueError:
        return _bucket(peer_ip)


def client_ip_from_headers(peer: str | None, headers: Mapping[str, str] | object, trusted: Sequence[IPNetwork]) -> str:
    getlist = getattr(headers, "getlist", None)
    values = getlist("cf-connecting-ip") if getlist else []
    return resolve_client_ip(peer, values, trusted)
