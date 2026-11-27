#!/usr/bin/env python3
"""Provision one VIMPAC device (Cloudflare Tunnel + DNS) from the DEVELOPER machine.

Runs on the developer machine ONLY. Never copy this file into the Pi image.
See docs/architecture/mvp.md section 7.

Safety rules:
  * Default is --dry-run: no network access, the token is not even read.
  * --apply is required to touch Cloudflare. Credentials come from the user's own environment
    variables (CLOUDFLARE_API_TOKEN, CLOUDFLARE_ACCOUNT_ID, CLOUDFLARE_ZONE_ID). They are never
    accepted as arguments, printed, logged, written to .env or stored in the registry.
  * Only DEVICE_ID and CLOUDFLARED_TUNNEL_TOKEN (the per-device tunnel token) are written to the
    Pi's .env.
  * Idempotent: tunnel name is derived from the device name (tunnel-<name>), DNS is upserted.

STATUS: the Cloudflare API calls below have NOT been run against the real API (the project rule
forbids it until the user asks). Verify the endpoints against Cloudflare's documentation and try
on a throwaway name before the first real --apply.
Standard library only (no new dependencies).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Protocol

DOMAIN_SUFFIX = "vimpac.site"
ORIGIN_SERVICE = "http://app:8000"  # cloudflared -> app only
NAME_RE = re.compile(r"^[a-z0-9-]{3,32}$")
API_BASE = "https://api.cloudflare.com/client/v4"
DEFAULT_REGISTRY = Path("data/devices.json")  # data/ is gitignored


class ProvisionError(Exception):
    """User-facing error. Messages must never contain credentials."""


def validate_name(name: str) -> str:
    if not NAME_RE.fullmatch(name):
        raise ProvisionError("device name must be 3-32 characters of a-z, 0-9 and '-'")
    if name.startswith("-") or name.endswith("-"):
        raise ProvisionError("device name must not start or end with '-'")
    return name


def tunnel_name(name: str) -> str:
    return f"tunnel-{name}"


def hostname(name: str) -> str:
    return f"{name}.{DOMAIN_SUFFIX}"


class CloudflareClient(Protocol):
    def find_tunnel(self, name: str) -> dict[str, Any] | None: ...
    def create_tunnel(self, name: str) -> dict[str, Any]: ...
    def put_tunnel_config(self, tunnel_id: str, host: str, service: str) -> None: ...
    def upsert_cname(self, host: str, target: str) -> None: ...
    def get_tunnel_token(self, tunnel_id: str) -> str: ...


class HttpCloudflareClient:
    """Thin Cloudflare v4 client. UNTESTED against the real API (see module docstring)."""

    def __init__(self, token: str, account_id: str, zone_id: str) -> None:
        self._token = token
        self._account = account_id
        self._zone = zone_id

    def _call(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(API_BASE + path, data=data, method=method)
        req.add_header("Authorization", f"Bearer {self._token}")
        req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310 (fixed https base)
                payload = json.load(resp)
        except urllib.error.HTTPError as exc:
            # Deliberately do not include headers/body: they may echo credentials.
            raise ProvisionError(f"Cloudflare API {method} {path} failed with HTTP {exc.code}") from None
        except urllib.error.URLError as exc:
            raise ProvisionError(f"Cloudflare API unreachable: {exc.reason}") from None
        if not payload.get("success", False):
            raise ProvisionError(f"Cloudflare API {method} {path} reported failure")
        return payload.get("result")

    def find_tunnel(self, name: str) -> dict[str, Any] | None:
        res = self._call("GET", f"/accounts/{self._account}/cfd_tunnel?name={name}&is_deleted=false")
        return res[0] if res else None

    def create_tunnel(self, name: str) -> dict[str, Any]:
        return self._call("POST", f"/accounts/{self._account}/cfd_tunnel",
                          {"name": name, "config_src": "cloudflare"})

    def put_tunnel_config(self, tunnel_id: str, host: str, service: str) -> None:
        cfg = {"config": {"ingress": [{"hostname": host, "service": service},
                                      {"service": "http_status:404"}]}}
        self._call("PUT", f"/accounts/{self._account}/cfd_tunnel/{tunnel_id}/configurations", cfg)

    def upsert_cname(self, host: str, target: str) -> None:
        existing = self._call("GET", f"/zones/{self._zone}/dns_records?type=CNAME&name={host}")
        record = {"type": "CNAME", "name": host, "content": target, "proxied": True}
        if existing:
            self._call("PUT", f"/zones/{self._zone}/dns_records/{existing[0]['id']}", record)
        else:
            self._call("POST", f"/zones/{self._zone}/dns_records", record)

    def get_tunnel_token(self, tunnel_id: str) -> str:
        return self._call("GET", f"/accounts/{self._account}/cfd_tunnel/{tunnel_id}/token")


def plan(name: str) -> list[str]:
    return [
        f"ensure tunnel '{tunnel_name(name)}' exists (create only if missing)",
        f"set tunnel ingress: {hostname(name)} -> {ORIGIN_SERVICE} (everything else 404)",
        f"upsert proxied CNAME {hostname(name)} -> <tunnel-id>.cfargotunnel.com",
        "fetch the per-device tunnel token (never printed)",
        "write DEVICE_ID and CLOUDFLARED_TUNNEL_TOKEN into the target .env (mode 0600)",
        "record the device (no secrets) in the registry file",
    ]


def update_env_file(path: Path, values: dict[str, str]) -> None:
    """Set only the given keys; keep every other line; write atomically with mode 0600."""
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    remaining = dict(values)
    out: list[str] = []
    for line in lines:
        key = line.split("=", 1)[0].strip()
        if "=" in line and not line.lstrip().startswith("#") and key in remaining:
            out.append(f"{key}={remaining.pop(key)}")
        else:
            out.append(line)
    out.extend(f"{k}={v}" for k, v in remaining.items())
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".env.tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("\n".join(out) + "\n")
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def record_device(registry: Path, name: str, tunnel_id: str) -> None:
    data: dict[str, Any] = {}
    if registry.exists():
        data = json.loads(registry.read_text(encoding="utf-8"))
    data[name] = {"hostname": hostname(name), "tunnel_name": tunnel_name(name), "tunnel_id": tunnel_id}
    registry.parent.mkdir(parents=True, exist_ok=True)
    registry.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def provision(name: str, client: CloudflareClient, env_out: Path, registry: Path) -> str:
    """Idempotent apply. Returns the tunnel id (never the token)."""
    tunnel = client.find_tunnel(tunnel_name(name)) or client.create_tunnel(tunnel_name(name))
    tunnel_id = tunnel["id"]
    client.put_tunnel_config(tunnel_id, hostname(name), ORIGIN_SERVICE)
    client.upsert_cname(hostname(name), f"{tunnel_id}.cfargotunnel.com")
    token = client.get_tunnel_token(tunnel_id)
    update_env_file(env_out, {"DEVICE_ID": name, "CLOUDFLARED_TUNNEL_TOKEN": token})
    record_device(registry, name, tunnel_id)
    return tunnel_id


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Provision a VIMPAC device (developer machine only).")
    ap.add_argument("name", help="device name, 3-32 chars of a-z 0-9 -")
    ap.add_argument("--env-out", type=Path, default=Path("provisioned") / ".env",
                    help="Pi .env to update (default: ./provisioned/.env; copy to the Pi yourself)")
    ap.add_argument("--registry", type=Path, default=DEFAULT_REGISTRY)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", default=True, help="default: print the plan only")
    mode.add_argument("--apply", action="store_true", help="really call Cloudflare (needs env credentials)")
    args = ap.parse_args(argv)

    try:
        name = validate_name(args.name)
        if not args.apply:
            print(f"[dry-run] device '{name}' -> https://{hostname(name)}")
            for step in plan(name):
                print(f"  - {step}")
            print("No network access was made. Re-run with --apply to execute.")
            return 0
        creds = {k: os.environ.get(k, "") for k in
                 ("CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_ZONE_ID")}
        missing = [k for k, v in creds.items() if not v]
        if missing:
            raise ProvisionError("missing environment variables: " + ", ".join(missing))
        client = HttpCloudflareClient(creds["CLOUDFLARE_API_TOKEN"], creds["CLOUDFLARE_ACCOUNT_ID"],
                                      creds["CLOUDFLARE_ZONE_ID"])
        tunnel_id = provision(name, client, args.env_out, args.registry)
        print(f"provisioned '{name}' (tunnel {tunnel_id}); wrote {args.env_out}")
        return 0
    except ProvisionError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
