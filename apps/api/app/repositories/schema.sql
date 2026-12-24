-- VIMPAC SQLite schema (STUB). Owner: backend-api. See docs/architecture/mvp.md section 6.
-- Machine state (normal/watch/anomaly/no_data) is derived from recent scores + sensor activity, not stored.
-- Time model: Pi has no RTC. Sample time = sequence / sample rate. Rows carry time_synced.

PRAGMA journal_mode = WAL;
PRAGMA busy_timeout = 5000;      -- TBD: tune on Pi
PRAGMA foreign_keys = ON;
PRAGMA synchronous = NORMAL;     -- reduce SD card writes; TBD: confirm durability trade-off

CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,              -- argon2/bcrypt; never plaintext
    failed_logins INTEGER NOT NULL DEFAULT 0,
    locked_until  TEXT,
    role          TEXT NOT NULL DEFAULT 'super_admin' CHECK (role IN ('user','super_admin')),
    created_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    id_hash    TEXT PRIMARY KEY,                  -- hash of session id, never the raw id
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL                      -- short-lived
);
CREATE INDEX IF NOT EXISTS idx_sessions_expires ON sessions(expires_at);
-- IP-based login rate limiting: in-memory in the API (TBD); per-user lockout uses users.failed_logins/locked_until.

CREATE TABLE IF NOT EXISTS machines (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL UNIQUE,
    active      INTEGER NOT NULL DEFAULT 0,       -- sensor currently mounted here; at most one row = 1
    detector    TEXT NOT NULL DEFAULT 'statistical' CHECK (detector IN ('statistical','ml')),
    sensitivity TEXT NOT NULL DEFAULT 'medium' CHECK (sensitivity IN ('low','medium','high')),
    consecutive_windows INTEGER,                  -- NULL = use default (TBD)
    created_at  TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_machines_one_active ON machines(active) WHERE active = 1;

CREATE TABLE IF NOT EXISTS baselines (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    machine_id   INTEGER NOT NULL REFERENCES machines(id) ON DELETE CASCADE,
    detector     TEXT NOT NULL CHECK (detector IN ('statistical','ml')),
    window_count INTEGER,                     -- NULL until ready
    state        TEXT NOT NULL DEFAULT 'collecting' CHECK (state IN ('collecting','ready','cancelled')),
    windows_collected INTEGER NOT NULL DEFAULT 0,
    params_json  TEXT,                        -- mean/std, percentile thresholds; NULL until ready
    created_at   TEXT NOT NULL,
    time_synced  INTEGER NOT NULL DEFAULT 0,
    active       INTEGER NOT NULL DEFAULT 0
);

-- One continuous reader run on one machine with fixed sample_rate/range. window_index restarts per session,
-- so a reader restart, re-activation or sample-rate change starts a new session (no key collisions).
CREATE TABLE IF NOT EXISTS capture_sessions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    machine_id  INTEGER NOT NULL REFERENCES machines(id) ON DELETE CASCADE,
    started_at  TEXT,                         -- best-effort wall clock
    time_synced INTEGER NOT NULL DEFAULT 0,
    sample_rate REAL NOT NULL,
    range_g     INTEGER NOT NULL,
    ended_at    TEXT
);
CREATE INDEX IF NOT EXISTS idx_capture_sessions_machine ON capture_sessions(machine_id, started_at);

CREATE TABLE IF NOT EXISTS feature_windows (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    machine_id   INTEGER NOT NULL REFERENCES machines(id) ON DELETE CASCADE,
    session_id   INTEGER NOT NULL REFERENCES capture_sessions(id) ON DELETE CASCADE,
    window_index INTEGER NOT NULL,            -- sequence within session
    t_start      REAL NOT NULL,               -- seconds since session start = window_index*(size-overlap)/sample_rate
    wall_time    TEXT,                        -- best-effort wall clock
    time_synced  INTEGER NOT NULL DEFAULT 0,
    sample_rate  REAL NOT NULL,
    range_g      INTEGER NOT NULL,
    features_json TEXT NOT NULL,              -- keys per contracts/features.md
    dropped_samples INTEGER NOT NULL DEFAULT 0,
    complete     INTEGER NOT NULL DEFAULT 1,  -- 0 = incomplete (overflow/dropped); never fed to a model
    UNIQUE (session_id, window_index)
);
CREATE INDEX IF NOT EXISTS idx_feature_windows_time ON feature_windows(machine_id, wall_time);
CREATE INDEX IF NOT EXISTS idx_feature_windows_session ON feature_windows(session_id, window_index);

CREATE TABLE IF NOT EXISTS anomaly_scores (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    window_id    INTEGER NOT NULL REFERENCES feature_windows(id) ON DELETE CASCADE,
    baseline_id  INTEGER REFERENCES baselines(id),
    detector     TEXT NOT NULL CHECK (detector IN ('statistical','ml')),
    score        REAL NOT NULL,
    threshold    REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_anomaly_scores_window ON anomaly_scores(window_id);

CREATE TABLE IF NOT EXISTS events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    machine_id  INTEGER NOT NULL REFERENCES machines(id) ON DELETE CASCADE,
    started_at  TEXT NOT NULL,
    ended_at    TEXT,
    time_synced INTEGER NOT NULL DEFAULT 0,
    peak_score  REAL,
    kind        TEXT NOT NULL DEFAULT 'anomaly',  -- anomaly | error
    detector    TEXT,
    sensitivity TEXT,
    false_alarm INTEGER NOT NULL DEFAULT 0,       -- user ground truth
    detail      TEXT
);
CREATE INDEX IF NOT EXISTS idx_events_started ON events(machine_id, started_at);

CREATE TABLE IF NOT EXISTS raw_captures (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id    INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
    sample_rate REAL NOT NULL,
    range_g     INTEGER NOT NULL,
    n_samples   INTEGER NOT NULL,
    start_session_id INTEGER REFERENCES capture_sessions(id),
    start_seq   INTEGER,                          -- first sample sequence number (time basis for CSV)
    time_synced INTEGER NOT NULL DEFAULT 0,
    data        BLOB NOT NULL,                    -- format TBD (e.g. interleaved x,y,z); size/count capped by retention
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_raw_captures_event ON raw_captures(event_id);

-- settings keys (TBD finalize): sensor.sample_rate_hz, sensor.range_g, retention.*  (detector/sensitivity live on machines)
CREATE TABLE IF NOT EXISTS settings (
    key        TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_log (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    at         TEXT NOT NULL,
    time_synced INTEGER NOT NULL DEFAULT 0,
    user_id    INTEGER REFERENCES users(id) ON DELETE SET NULL,
    action     TEXT NOT NULL,                     -- e.g. baseline.start, settings.update
    target     TEXT,
    detail     TEXT                               -- must never contain passwords or tokens
);
CREATE INDEX IF NOT EXISTS idx_audit_log_at ON audit_log(at);

-- Measure screens (docs/design): machines the operator measures with the "Measure" page and their saved sessions.
-- Separate from `machines` above (sensor-mounted machines of the anomaly detector); id is the operator's own code.
CREATE TABLE IF NOT EXISTS measure_machines (
    id           TEXT PRIMARY KEY,
    name         TEXT NOT NULL,
    kw           REAL NOT NULL,
    base         TEXT NOT NULL CHECK (base IN ('rigid','flex')),
    rpm          REAL,
    supply_hz    REAL,
    custom_limit REAL,
    created_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS measure_sessions (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    machine_id      TEXT NOT NULL REFERENCES measure_machines(id) ON DELETE CASCADE,
    at              TEXT NOT NULL,
    time_synced     INTEGER NOT NULL DEFAULT 0,
    duration_s      INTEGER NOT NULL,
    rms             REAL NOT NULL,                -- mm/s, mean of the strongest axis over the session
    prediction_json TEXT,                         -- {"cnn": {...}, "xgb": {...}} or NULL when no model was available
    by_user         TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_measure_sessions_machine ON measure_sessions(machine_id, at);

-- Calibration (super_admin): one stored recording of the reference sensor (Hansford HS-421T, 0-5 V velocity RMS
-- through an ADS1115). Recorded on its own, never at the same time as the main sensor; compared with
-- measure_sessions afterwards. machine_id is optional so a reading can be paired with that machine's sessions.
CREATE TABLE IF NOT EXISTS hs_readings (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    at          TEXT NOT NULL,
    time_synced INTEGER NOT NULL DEFAULT 0,
    machine_id  TEXT REFERENCES measure_machines(id) ON DELETE SET NULL,
    point       TEXT NOT NULL DEFAULT '',     -- measurement point, free text
    duration_s  REAL NOT NULL,
    samples     INTEGER NOT NULL,
    mean_mms    REAL NOT NULL,                -- velocity RMS, mean over the recording
    min_mms     REAL NOT NULL,                -- of one-second averages
    max_mms     REAL NOT NULL,
    out_of_range INTEGER NOT NULL DEFAULT 0,  -- 1 = some reading was outside the sensor's 0-5 V
    by_user     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_hs_readings_at ON hs_readings(at);
