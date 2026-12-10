-- 001 - initial schema (watchinese.db, gitignored)
CREATE TABLE IF NOT EXISTS schema_version (
    version    INTEGER NOT NULL,
    applied_ts REAL    NOT NULL
);

CREATE TABLE IF NOT EXISTS frames (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          REAL    NOT NULL,
    direction   TEXT    NOT NULL CHECK (direction IN ('tx', 'rx')),
    cmd         INTEGER NOT NULL,
    ctrl        INTEGER NOT NULL,
    raw_hex     TEXT    NOT NULL,
    checksum_ok INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX IF NOT EXISTS idx_frames_ts ON frames(ts);
CREATE INDEX IF NOT EXISTS idx_frames_cmd ON frames(cmd);

CREATE TABLE IF NOT EXISTS health (
    ts      REAL    NOT NULL,
    kind    TEXT    NOT NULL,
    value1  INTEGER,
    value2  INTEGER,
    source  TEXT    NOT NULL DEFAULT 'ble'
);
CREATE INDEX IF NOT EXISTS idx_health_ts ON health(ts);
CREATE INDEX IF NOT EXISTS idx_health_kind ON health(kind);

CREATE TABLE IF NOT EXISTS sleep (
    day       TEXT,
    start_ts  INTEGER,
    end_ts    INTEGER,
    deep_min  INTEGER NOT NULL DEFAULT 0,
    light_min INTEGER NOT NULL DEFAULT 0,
    awake_min INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS steps (
    ts        INTEGER NOT NULL,
    steps     INTEGER NOT NULL DEFAULT 0,
    calories  REAL    NOT NULL DEFAULT 0,
    distance  REAL    NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS workouts (
    start_ts  INTEGER,
    sport_type INTEGER NOT NULL DEFAULT 0,
    duration  INTEGER NOT NULL DEFAULT 0,
    kcal      REAL    NOT NULL DEFAULT 0,
    distance  REAL    NOT NULL DEFAULT 0,
    steps     INTEGER NOT NULL DEFAULT 0,
    xl        INTEGER,
    hs        INTEGER
);

CREATE TABLE IF NOT EXISTS notifications (
    ts       REAL    NOT NULL,
    title    TEXT    NOT NULL DEFAULT '',
    body     TEXT    NOT NULL DEFAULT '',
    app_type INTEGER NOT NULL DEFAULT 3,
    wire_id  INTEGER NOT NULL DEFAULT 0,
    ok       INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX IF NOT EXISTS idx_notifications_ts ON notifications(ts);

CREATE TABLE IF NOT EXISTS settings (
    key        TEXT PRIMARY KEY,
    value_json TEXT NOT NULL
);