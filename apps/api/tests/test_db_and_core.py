from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from app.core.config import Settings
from app.core.ratelimit import RateLimiter
from app.core.security import hash_password, verify_password
from app.repositories import data
from app.repositories.db import SCHEMA_PATH, Database

REPO_ROOT = Path(__file__).resolve().parents[3]


def test_packaged_schema_matches_contract():
    contract = REPO_ROOT / "contracts" / "db-schema.sql"
    if not contract.exists():
        pytest.skip("contracts/ not available")
    assert SCHEMA_PATH.read_text(encoding="utf-8") == contract.read_text(encoding="utf-8")


def test_migrate_is_idempotent_and_sets_wal(tmp_path):
    db = Database(str(tmp_path / "x.db"))
    db.migrate()
    db.migrate()
    with db.read() as conn:
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert conn.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
        names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"users", "sessions", "machines", "audit_log", "events", "feature_windows"} <= names


def test_transaction_rolls_back_on_error(tmp_path):
    db = Database(str(tmp_path / "x.db"))
    db.migrate()
    with pytest.raises(RuntimeError):
        with db.transaction() as conn:
            data.set_setting(conn, "k", 1)
            raise RuntimeError
    with db.read() as conn:
        assert data.get_setting(conn, "k") is None


def test_password_hash_roundtrip():
    h = hash_password("s3cret-password")
    assert "s3cret" not in h
    assert verify_password("s3cret-password", h)
    assert not verify_password("wrong", h)
    assert not verify_password("x", "garbage")
    assert hash_password("a") != hash_password("a")  # salted


def test_rate_limiter_window():
    now = [0.0]
    rl = RateLimiter(2, 10, clock=lambda: now[0])
    assert rl.allow("a") and rl.allow("a") and not rl.allow("a")
    assert rl.allow("b")
    now[0] = 11
    assert rl.allow("a")


def test_rate_limiter_many_keys_is_fast_and_bounded():
    import time

    now = [0.0]
    rl = RateLimiter(10, 300, clock=lambda: now[0], max_keys=5_000)
    t0 = time.perf_counter()
    for i in range(40_000):
        now[0] += 0.001  # all keys stay inside the window: nothing expires, only the cap bounds memory
        assert rl.allow(f"k{i}")
    assert time.perf_counter() - t0 < 5.0  # was 119 s for 30,000 keys with the O(n) prune
    assert len(rl) <= 5_000


def test_rate_limiter_sweeps_expired_keys_and_keeps_live_ones():
    now = [0.0]
    rl = RateLimiter(2, 10, clock=lambda: now[0], max_keys=1000)
    for i in range(100):
        rl.allow(f"old{i}")
    now[0] = 9.0
    rl.allow("live")
    now[0] = 12.0  # old keys expired (window 10) and the sweep interval has passed
    rl.allow("live")
    assert len(rl) == 1
    assert rl.allow("live") is False  # the live key kept its counter (2 hits in window)


def test_rate_limiter_evicts_least_recently_used_at_cap():
    rl = RateLimiter(1, 100, clock=lambda: 0.0, max_keys=3)
    for k in ("a", "b", "c"):
        assert rl.allow(k)
    assert rl.allow("a") is False  # refreshes a
    assert rl.allow("d")  # evicts b
    assert len(rl) == 3
    assert rl.allow("b")  # b was forgotten
    assert rl.allow("a") is False  # a survived


def test_settings_from_env_and_no_default_secret():
    s = Settings.from_env({"VIMPAC_DB_PATH": "/x.db", "DEVICE_ID": "line1", "VIMPAC_COOKIE_SECURE": "true"})
    assert s.db_path == "/x.db" and s.domain == "line1.vimpac.site" and s.cookie_secure
    assert Settings.from_env({}).time_synced is False


def test_retention_deletes_old_rows_but_keeps_users_and_audit(tmp_path):
    db = Database(str(tmp_path / "x.db"))
    db.migrate()
    with db.transaction() as conn:
        conn.execute("INSERT INTO machines (name, created_at) VALUES ('m', 'x')")
        conn.execute("INSERT INTO capture_sessions (machine_id, sample_rate, range_g) VALUES (1, 500, 4)")
        for idx, t in enumerate(["2000-01-01T00:00:00.000000Z", "2999-01-01T00:00:00.000000Z"]):
            conn.execute(
                "INSERT INTO feature_windows (machine_id, session_id, window_index, t_start, wall_time, sample_rate,"
                " range_g, features_json) VALUES (1, 1, ?, 0, ?, 500, 4, '{}')",
                (idx, t),
            )
        conn.execute("INSERT INTO anomaly_scores (window_id, detector, score, threshold) VALUES (1, 'ml', 1, 2)")
        conn.execute(
            "INSERT INTO events (machine_id, started_at, ended_at) VALUES (1, '2000-01-01T00:00:00.000000Z', 'e')"
        )
        conn.execute("INSERT INTO audit_log (at, action) VALUES ('2000-01-01T00:00:00.000000Z', 'a')")
    with db.transaction() as conn:
        out = data.run_retention(conn, 30, 200)
    assert out["feature_windows"] == 1 and out["events"] == 1
    with db.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM feature_windows").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM anomaly_scores").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0] == 1


def _audit_db(tmp_path):
    db = Database(str(tmp_path / "a.db"))
    db.migrate()
    return db


def _insert_audit(conn, n, action, at="2000-01-01T00:00:00.000000Z", synced=1):
    conn.executemany("INSERT INTO audit_log (at, time_synced, action) VALUES (?, ?, ?)", [(at, synced, action)] * n)


def _audit_count(db, where="1=1"):
    with db.read() as conn:
        return conn.execute(f"SELECT COUNT(*) FROM audit_log WHERE {where}").fetchone()[0]  # noqa: S608 - test only


def test_audit_login_failed_cap_never_evicts_machine_command_audit(tmp_path):
    db = _audit_db(tmp_path)
    with db.transaction() as conn:
        _insert_audit(conn, 5, "baseline.start", at="2999-01-01T00:00:00.000000Z")
        _insert_audit(conn, 50, "auth.login_failed", at="2999-01-01T00:00:00.000000Z")
    with db.transaction() as conn:
        out = data.run_retention(conn, 30, 200, login_failed_max_rows=10)
    assert out["audit_login_failed"] == 40
    assert _audit_count(db, "action = 'auth.login_failed'") == 10
    assert _audit_count(db, "action = 'baseline.start'") == 5
    with db.read() as conn:  # the newest login_failed rows are the ones kept
        ids = [r[0] for r in conn.execute("SELECT id FROM audit_log WHERE action = 'auth.login_failed'")]
    assert min(ids) == 46


def test_audit_total_cap_keeps_newest_rows(tmp_path):
    db = _audit_db(tmp_path)
    with db.transaction() as conn:
        _insert_audit(conn, 30, "wifi.connect", at="2999-01-01T00:00:00.000000Z")
    with db.transaction() as conn:
        out = data.run_retention(conn, 30, 200, audit_max_rows=12)
    assert out["audit_capped"] == 18 and _audit_count(db) == 12
    with db.read() as conn:
        assert conn.execute("SELECT MIN(id) FROM audit_log").fetchone()[0] == 19


def test_audit_age_rule_only_for_synced_rows_and_keeps_newest(tmp_path):
    db = _audit_db(tmp_path)
    with db.transaction() as conn:
        _insert_audit(conn, 1500, "x.old_synced", synced=1)
        _insert_audit(conn, 10, "x.old_unsynced", synced=0)  # clock may have been wrong: age rule must not apply
        _insert_audit(conn, 20, "x.recent", at="2999-01-01T00:00:00.000000Z")
    with db.transaction() as conn:
        data.run_retention(conn, 30, 200)
    assert _audit_count(db, "action = 'x.old_unsynced'") == 10
    assert _audit_count(db, "action = 'x.recent'") == 20
    # 1530 rows: the newest 1000 (ids 531..1530) always stay, so 970 of the old synced rows remain
    assert _audit_count(db, "action = 'x.old_synced'") == 970
    assert _audit_count(db) == 1000


def test_loginfail_state_count_is_bounded(tmp_path):
    import time

    from app.repositories import loginguard

    db = _audit_db(tmp_path)
    now = time.time()
    with db.transaction() as conn:
        for i in range(50):
            loginguard.put(conn, f"u{i}", "1.2.3.4", {"c": 1}, now - 100 + i)  # i larger = more recent
    with db.transaction() as conn:
        out = data.run_retention(conn, 30, 200, loginfail_max_keys=20)
    assert out["login_failures"] == 30
    with db.read() as conn:
        assert loginguard.get(conn, "u49", "1.2.3.4") is not None
        assert loginguard.get(conn, "u0", "1.2.3.4") is None


def test_audit_limits_are_configurable_by_env():
    s = Settings.from_env(
        {
            "VIMPAC_AUDIT_RETENTION_DAYS": "10",
            "VIMPAC_AUDIT_MAX_ROWS": "20",
            "VIMPAC_AUDIT_LOGIN_FAILED_MAX_ROWS": "5",
            "VIMPAC_LOGINFAIL_MAX_KEYS": "7",
        }
    )
    assert (s.audit_retention_days, s.audit_max_rows, s.audit_login_failed_max_rows, s.loginfail_max_keys) == (
        10,
        20,
        5,
        7,
    )


def test_retention_caps_raw_capture_count(tmp_path):
    db = Database(str(tmp_path / "x.db"))
    db.migrate()
    with db.transaction() as conn:
        conn.execute("INSERT INTO machines (name, created_at) VALUES ('m', 'x')")
        conn.execute("INSERT INTO events (machine_id, started_at) VALUES (1, '2999-01-01T00:00:00.000000Z')")
        for _ in range(5):
            conn.execute(
                "INSERT INTO raw_captures (event_id, sample_rate, range_g, n_samples, data, created_at)"
                " VALUES (1, 500, 4, 1, x'00', '2999-01-01T00:00:00.000000Z')"
            )
    with db.transaction() as conn:
        data.run_retention(conn, 30, 2)
    with db.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM raw_captures").fetchone()[0] == 2


def test_foreign_keys_enforced(tmp_path):
    db = Database(str(tmp_path / "x.db"))
    db.migrate()
    with pytest.raises(sqlite3.IntegrityError):
        with db.transaction() as conn:
            conn.execute("INSERT INTO sessions (id_hash, user_id, created_at, expires_at) VALUES ('h', 99, 'a', 'b')")
