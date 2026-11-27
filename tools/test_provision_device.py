"""Tests for provision-device.py using a fake Cloudflare client (no network)."""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import tempfile
import unittest
import unittest.mock
from pathlib import Path
from typing import Any

_spec = importlib.util.spec_from_file_location("provision_device", Path(__file__).with_name("provision-device.py"))
pd = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pd)  # type: ignore[union-attr]

SECRET_TOKEN = "example-fake-tunnel-value-for-tests-only"  # not a real credential


class FakeClient:
    def __init__(self) -> None:
        self.tunnels: dict[str, dict[str, Any]] = {}
        self.cnames: dict[str, str] = {}
        self.creates = 0

    def find_tunnel(self, name: str):
        return self.tunnels.get(name)

    def create_tunnel(self, name: str):
        self.creates += 1
        self.tunnels[name] = {"id": f"id-{name}"}
        return self.tunnels[name]

    def put_tunnel_config(self, tunnel_id: str, host: str, service: str) -> None:
        assert service == "http://app:8000"

    def upsert_cname(self, host: str, target: str) -> None:
        self.cnames[host] = target

    def get_tunnel_token(self, tunnel_id: str) -> str:
        return SECRET_TOKEN


class NameValidation(unittest.TestCase):
    def test_valid(self) -> None:
        self.assertEqual(pd.validate_name("pump-x1"), "pump-x1")

    def test_invalid(self) -> None:
        for bad in ("ab", "a" * 33, "Pump", "pump_x", "-pump", "pump-", "pump.x", ""):
            with self.assertRaises(pd.ProvisionError, msg=bad):
                pd.validate_name(bad)


class DryRun(unittest.TestCase):
    def test_default_is_dry_run_and_needs_no_credentials(self) -> None:
        env = {k: v for k, v in os.environ.items() if not k.startswith("CLOUDFLARE_")}
        buf = io.StringIO()
        with tempfile.TemporaryDirectory() as d, unittest.mock.patch.dict(os.environ, env, clear=True), \
                contextlib.redirect_stdout(buf):
            code = pd.main(["pump-x", "--env-out", str(Path(d) / ".env"), "--registry", str(Path(d) / "r.json")])
            self.assertFalse((Path(d) / ".env").exists())
            self.assertFalse((Path(d) / "r.json").exists())
        self.assertEqual(code, 0)
        self.assertIn("dry-run", buf.getvalue())

    def test_apply_without_credentials_fails(self) -> None:
        with unittest.mock.patch.dict(os.environ, {}, clear=True), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(pd.main(["pump-x", "--apply"]), 2)


class Apply(unittest.TestCase):
    def test_idempotent_and_writes_only_two_keys(self) -> None:
        client = FakeClient()
        with tempfile.TemporaryDirectory() as d:
            env, reg = Path(d) / ".env", Path(d) / "devices.json"
            env.write_text("APP_ENV=production\nDEVICE_ID=old\nSESSION_SECRET=keepme\n", encoding="utf-8")
            pd.provision("pump-x", client, env, reg)
            pd.provision("pump-x", client, env, reg)
            self.assertEqual(client.creates, 1)  # second run reuses the tunnel
            lines = env.read_text(encoding="utf-8").splitlines()
            self.assertEqual(lines.count("DEVICE_ID=pump-x"), 1)
            self.assertIn("SESSION_SECRET=keepme", lines)
            self.assertIn("APP_ENV=production", lines)
            self.assertIn(f"CLOUDFLARED_TUNNEL_TOKEN={SECRET_TOKEN}", lines)
            self.assertEqual(client.cnames["pump-x.vimpac.site"], "id-tunnel-pump-x.cfargotunnel.com")
            registry_text = reg.read_text(encoding="utf-8")
            self.assertNotIn(SECRET_TOKEN, registry_text)
            self.assertEqual(json.loads(registry_text)["pump-x"]["tunnel_name"], "tunnel-pump-x")

    def test_token_not_printed(self) -> None:
        out, err = io.StringIO(), io.StringIO()
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            pd.provision("pump-x", FakeClient(), Path(d) / ".env", Path(d) / "r.json")
        self.assertNotIn(SECRET_TOKEN, out.getvalue() + err.getvalue())


if __name__ == "__main__":
    unittest.main()
