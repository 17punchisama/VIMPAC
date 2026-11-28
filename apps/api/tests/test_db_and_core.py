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
