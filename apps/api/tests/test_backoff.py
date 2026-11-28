"""Login backoff (M3), owner CLI commands and audit gaps (M4)."""

from __future__ import annotations

import dataclasses
import json

import pytest
from fastapi.testclient import TestClient

from app import manage
from app.interfaces import Services, WifiNotImplemented
from app.main import create_app
from app.manage import create_user
from app.repositories import loginguard
from tests.conftest import API, ORIGIN, PASSWORD

BAD = "-".join(["wrong", "value", "here"])


class Clock:
    def __init__(self) -> None:
        self.t = 1_000_000.0

    def __call__(self) -> float:
        return self.t


def _make(settings, peer="198.51.100.1", **kw):
    s = dataclasses.replace(settings, login_rate_limit=10_000, **kw)
    app = create_app(s, Services())
    clock = Clock()
    app.state.ctx.clock = clock
    c = TestClient(app, client=(peer, 40000), headers={"Origin": ORIGIN})
    create_user(app.state.ctx.db, "alice", PASSWORD)
    return c, clock, app.state.ctx.db


def _login(c, password=PASSWORD, user="alice"):
    return c.post(f"{API}/auth/login", json={"username": user, "password": password})


def _fail(c, n):
    return [_login(c, BAD).status_code for _ in range(n)]


def test_backoff_schedule_and_cap(settings):
    c, clock, db = _make(settings, login_backoff_max_seconds=300)
    assert _fail(c, 5) == [401] * 5  # 5th failure starts the first wait of 1s
    expected = [1, 2, 4, 8, 16, 32, 64, 128, 256, 300, 300]
    for wait in expected:
        # during the wait even the correct password is refused, and the refusal is not counted
        clock.t += wait - 0.5
        assert _login(c).status_code == 401
        clock.t += 0.6  # wait elapsed: the wrong password is processed and counted, which doubles the wait
        assert _login(c, BAD).status_code == 401
    with db.read() as conn:
        state = loginguard.get(conn, "alice", "198.51.100.1")
    assert state["c"] == 5 + len(expected)
    assert state["n"] - clock.t == pytest.approx(300, abs=0.01)  # capped


def test_no_wait_before_threshold(settings):
    c, clock, _ = _make(settings)
    assert _fail(c, 4) == [401] * 4
    assert _login(c).status_code == 200  # correct password still works immediately


def test_success_resets_counter(settings):
    c, clock, db = _make(settings)
    _fail(c, 5)
    clock.t += 1.1
    assert _login(c).status_code == 200
    with db.read() as conn:
        assert loginguard.get(conn, "alice", "198.51.100.1") is None
    _fail(c, 4)  # counting restarts from zero: no wait after 4
    assert _login(c).status_code == 200


def test_attempt_during_wait_does_not_extend_it(settings):
    c, clock, db = _make(settings)
    _fail(c, 5)
    for _ in range(20):
        assert _login(c, BAD).status_code == 401
    with db.read() as conn:
        assert loginguard.get(conn, "alice", "198.51.100.1")["c"] == 5
    clock.t += 1.1
    assert _login(c).status_code == 200


def test_other_ip_not_affected(settings):
    c, clock, db = _make(settings)
    _fail(c, 8)
    other = TestClient(c.app, client=("203.0.113.50", 1), headers={"Origin": ORIGIN})
    assert _login(other).status_code == 200  # the owner at another IP logs in at once
    assert _login(c).status_code == 401  # the attacker's pair is still waiting


def test_trusted_proxy_header_ip_keys_the_counter(settings):
    c, clock, db = _make(settings, peer="172.18.0.2", trusted_proxies=("172.18.0.0/16",))
    h_attacker, h_owner = {"CF-Connecting-IP": "203.0.113.1"}, {"CF-Connecting-IP": "203.0.113.2"}
    for _ in range(6):
        c.post(f"{API}/auth/login", json={"username": "alice", "password": BAD}, headers=h_attacker)
    r = c.post(f"{API}/auth/login", json={"username": "alice", "password": PASSWORD}, headers=h_owner)
    assert r.status_code == 200


def test_responses_indistinguishable(settings):
    c, clock, _ = _make(settings)
    wrong = _login(c, BAD)
    unknown = _login(c, BAD, user="nobody")
    _fail(c, 6)
    waiting = _login(c)  # correct password during the wait
    for _ in range(6):
        _login(c, BAD, user="nobody")
    waiting_unknown = _login(c, BAD, user="nobody")
    bodies = [r.json() for r in (wrong, unknown, waiting, waiting_unknown)]
    assert all(r.status_code == 401 for r in (wrong, unknown, waiting, waiting_unknown))
    assert all(b == bodies[0] for b in bodies)
    assert "set-cookie" not in waiting.headers


def test_failed_logins_audited_aggregated_without_password(settings):
    c, clock, db = _make(settings)
    for _ in range(4):
        _login(c, BAD)
    _login(c, BAD, user="nobody")
    with db.read() as conn:
        rows = [
            tuple(r)
            for r in conn.execute(
                "SELECT target, detail, user_id FROM audit_log WHERE action = 'auth.login_failed' ORDER BY id"
            )
        ]
    assert len(rows) == 2  # one aggregated row per (username, IP), not one per attempt
    assert rows[0][0] == "alice" and json.loads(rows[0][1]) == {"failures_in_window": 4} and rows[0][2] is not None
    assert rows[1][0] == "nobody" and rows[1][2] is None
    assert BAD not in str(rows)
    clock.t += 301  # new window => new row
    _login(c, BAD)
    with db.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM audit_log WHERE action = 'auth.login_failed'").fetchone()[0] == 3


def test_audit_target_is_sanitized(settings):
    c, clock, db = _make(settings)
    _login(c, BAD, user="x\nINJECT: y")
    with db.read() as conn:
        target = conn.execute("SELECT target FROM audit_log WHERE action = 'auth.login_failed'").fetchone()[0]
    assert "\n" not in target and ":" not in target


def test_login_does_not_hold_write_transaction_while_hashing(settings, monkeypatch):
    c, clock, db = _make(settings)
    import app.api.routes.auth as auth_routes

    real = auth_routes.verify_password

    def checking(pw, stored):
        with db.transaction():  # would block/raise if login still held BEGIN IMMEDIATE
            pass
        return real(pw, stored)

    monkeypatch.setattr(auth_routes, "verify_password", checking)
    assert _login(c).status_code == 200


def test_set_password_during_inflight_login_leaves_no_session(settings, monkeypatch):
    c, _, db = _make(settings)
    import app.api.routes.auth as auth_routes

    real = auth_routes.verify_password
    new_pw = " ".join(["owner", "changed", "this"])

    def verify_then_owner_changes_password(pw, stored):
        ok = real(pw, stored)  # old password verified successfully ...
        manage.set_password(db, "alice", new_pw)  # ... then the owner runs set-password before login commits
        return ok

    monkeypatch.setattr(auth_routes, "verify_password", verify_then_owner_changes_password)
    r = _login(c)
    assert r.status_code == 401 and "set-cookie" not in r.headers
    with db.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM audit_log WHERE action = 'auth.login'").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM audit_log WHERE action = 'auth.login_failed'").fetchone()[0] == 0
    monkeypatch.setattr(auth_routes, "verify_password", real)
    assert _login(c, new_pw).status_code == 200


def test_cli_bad_env_gives_clean_error_not_traceback(monkeypatch, capsys):
    monkeypatch.setenv("VIMPAC_ALLOWED_ORIGINS", "*")
    assert manage.main(["unlock", "alice"]) == 1
    err = capsys.readouterr().err
    assert "configuration" in err and "Traceback" not in err


def test_retention_purges_stale_failure_state(settings):
    c, clock, db = _make(settings)
    _fail(c, 5)
    with db.transaction() as conn:
        assert loginguard.purge_stale(conn, clock.t) == 0
        assert loginguard.purge_stale(conn, clock.t + 7200) == 1


# ---- owner CLI ----


def test_unlock_clears_state_and_audits(settings):
    c, clock, db = _make(settings)
    _fail(c, 7)
    assert _login(c).status_code == 401
    manage.unlock(db, "alice")
    assert _login(c).status_code == 200
    with db.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM audit_log WHERE action = 'auth.unlock'").fetchone()[0] == 1


def test_revoke_sessions_and_audit(settings):
    c, _, db = _make(settings)
    assert _login(c).status_code == 200
    assert c.get(f"{API}/auth/me").status_code == 200
    assert manage.revoke_sessions(db, "alice") == 1
    assert c.get(f"{API}/auth/me").status_code == 401
    with db.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM audit_log WHERE action = 'auth.revoke_sessions'").fetchone()[0] == 1


def test_set_password_changes_hash_revokes_sessions_and_never_audits_password(settings):
    c, _, db = _make(settings)
    assert _login(c).status_code == 200
    new_pw = " ".join(["brand", "new", "passphrase"])
    manage.set_password(db, "alice", new_pw)
    assert c.get(f"{API}/auth/me").status_code == 401
    assert _login(c).status_code == 401  # old password
    assert _login(c, new_pw).status_code == 200
    with db.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM audit_log WHERE action = 'users.set_password'").fetchone()[0] == 1
        dump = str([tuple(r) for r in conn.execute("SELECT * FROM audit_log")])
        assert new_pw not in dump and PASSWORD not in dump and BAD not in dump


def test_set_password_policy_and_unknown_user(settings):
    _, _, db = _make(settings)
    with pytest.raises(ValueError):
        manage.set_password(db, "alice", "short")
    with pytest.raises(manage.UnknownUser):
        manage.set_password(db, "ghost", PASSWORD)
    with pytest.raises(manage.UnknownUser):
        manage.unlock(db, "ghost")
    with pytest.raises(manage.UnknownUser):
        manage.revoke_sessions(db, "ghost")


def test_cli_main_dispatch(settings, monkeypatch, capsys):
    _, _, db = _make(settings)
    monkeypatch.setenv("VIMPAC_DB_PATH", db.path)
    assert manage.main(["unlock", "alice"]) == 0
    assert manage.main(["revoke-sessions", "alice"]) == 0
    assert manage.main(["unlock", "ghost"]) == 1
    assert manage.main(["bogus", "alice"]) == 2
    pw = " ".join(["cli", "set", "passphrase"])
    monkeypatch.setattr("getpass.getpass", lambda prompt="": pw)
    assert manage.main(["set-password", "alice"]) == 0
    out = capsys.readouterr()
    assert pw not in out.out and pw not in out.err


def test_session_revoked_after_user_delete(settings):
    c, _, db = _make(settings)
    create_user(db, "bob1", PASSWORD)
    assert _login(c, user="bob1").status_code == 200
    # delete bob via alice in a second client
    a = TestClient(c.app, client=("203.0.113.9", 1), headers={"Origin": ORIGIN})
    assert _login(a).status_code == 200
    bob_id = [u["id"] for u in a.get(f"{API}/users").json() if u["username"] == "bob1"][0]
    assert a.delete(f"{API}/users/{bob_id}").status_code == 204
    assert c.get(f"{API}/auth/me").status_code == 401


# ---- M4: wifi connect audited before and after ----


def test_wifi_connect_audited_before_and_after_even_on_failure(settings):
    class Wifi:
        def status(self):
            raise AssertionError

        def scan(self):
            return []

        def connect(self, ssid, password):
            with db_ref[0].read() as conn:  # the attempt row must already be committed here
                rows = [
                    r[0] for r in conn.execute("SELECT detail FROM audit_log WHERE action = 'network.wifi_connect'")
                ]
            seen.extend(rows)
            raise WifiNotImplemented()

    seen: list[str] = []
    s = dataclasses.replace(settings, login_rate_limit=10_000)
    app = create_app(s, Services(wifi=Wifi()))
    db_ref = [app.state.ctx.db]
    create_user(app.state.ctx.db, "alice", PASSWORD)
    c = TestClient(app, headers={"Origin": ORIGIN})
    _login(c)
    secret = "-".join(["wifi", "secret", "value"])
    r = c.post(f"{API}/network/wifi/connect", json={"ssid": "ap", "password": secret})
    assert r.status_code == 501
    assert seen == ["attempt"]
    with db_ref[0].read() as conn:
        rows = [
            tuple(x)
            for x in conn.execute(
                "SELECT action, target, detail FROM audit_log WHERE action LIKE 'network.%' ORDER BY id"
            )
        ]
    assert rows == [("network.wifi_connect", "ap", "attempt"), ("network.wifi_connect.result", "ap", "not_implemented")]
    assert secret not in str(rows)
