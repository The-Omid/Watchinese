"""SQLite persistence for frames, health, activity, notifications and settings.

Migrations are ordered ``NNN_*.sql`` files next to this module and tracked in a
``schema_version`` table. Exports redact notification text unless the caller
passes ``include_content=True``; ``prune`` is the opt-in cleanup path.
"""

from __future__ import annotations

import csv
import json
import sqlite3
import time
from pathlib import Path
from typing import Any, Callable, Iterable

from . import safety

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"
DEFAULT_DB = "watchinese.db"
TABLES = ("frames", "health", "sleep", "steps", "workouts", "notifications",
          "settings")


class Store:
    def __init__(self, path: str | Path = DEFAULT_DB, *,
                 clock: Callable[[], float] = time.time) -> None:
        self.path = Path(path)
        self.clock = clock
        self.conn: sqlite3.Connection | None = None

    # --- lifecycle -----------------------------------------------------
    def connect(self) -> "Store":
        if str(self.path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.path))
        self.conn.row_factory = sqlite3.Row
        self.migrate()
        return self

    def close(self) -> None:
        if self.conn is not None:
            self.conn.close()
            self.conn = None

    def __enter__(self) -> "Store":
        return self.connect()

    def __exit__(self, *exc_info) -> None:
        self.close()

    def _db(self) -> sqlite3.Connection:
        if self.conn is None:
            raise RuntimeError("store is not connected")
        return self.conn

    # --- migrations ----------------------------------------------------
    def migrate(self) -> int:
        db = self._db()
        db.execute(
            "CREATE TABLE IF NOT EXISTS schema_version "
            "(version INTEGER NOT NULL, applied_ts REAL NOT NULL)")
        row = db.execute("SELECT MAX(version) FROM schema_version").fetchone()
        current = row[0] or 0
        for version, name in _migration_files():
            if version <= current:
                continue
            db.executescript(_read_migration(name))
            db.execute("INSERT INTO schema_version(version, applied_ts) VALUES (?, ?)",
                       (version, self.clock()))
            db.commit()
            current = version
        return current

    def schema_version(self) -> int:
        row = self._db().execute("SELECT MAX(version) FROM schema_version").fetchone()
        return int(row[0] or 0)

    # --- writes --------------------------------------------------------
    def insert_frame(self, ts: float, direction: str, raw_hex: str,
                     cmd: int, ctrl: int, checksum_ok: bool) -> None:
        if direction not in ("tx", "rx"):
            raise ValueError("direction must be tx or rx")
        db = self._db()
        db.execute(
            "INSERT INTO frames(ts, direction, cmd, ctrl, raw_hex, checksum_ok) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (ts, direction, cmd, ctrl, raw_hex, int(bool(checksum_ok))))
        db.commit()

    def insert_health(self, kind: str, value1: int | None,
                      value2: int | None = None, source: str = "ble",
                      ts: float | None = None) -> None:
        db = self._db()
        db.execute("INSERT INTO health(ts, kind, value1, value2, source) "
                   "VALUES (?, ?, ?, ?, ?)",
                   (self.clock() if ts is None else ts, kind, value1, value2, source))
        db.commit()

    def insert_sleep(self, night) -> None:
        db = self._db()
        db.execute(
            "INSERT INTO sleep(day, start_ts, end_ts, deep_min, light_min, awake_min) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (night.day, night.start_ts, night.end_ts, night.deep_min,
             night.light_min, night.awake_min))
        db.commit()

    def insert_steps(self, ts: int, steps: int, calories: float = 0,
                     distance: float = 0) -> None:
        db = self._db()
        db.execute("INSERT INTO steps(ts, steps, calories, distance) "
                   "VALUES (?, ?, ?, ?)", (ts, steps, calories, distance))
        db.commit()

    def insert_workout(self, workout: dict | Any) -> None:
        get = workout.get if isinstance(workout, dict) else lambda k: getattr(workout, k, None)
        db = self._db()
        db.execute(
            "INSERT INTO workouts(start_ts, sport_type, duration, kcal, distance, "
            "steps, xl, hs) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (get("start_ts"), get("sport_type") or 0, get("duration") or 0,
             get("kcal") or 0, get("distance") or 0, get("steps") or 0,
             get("xl"), get("hs")))
        db.commit()

    def insert_notification(self, title: str, body: str, app_type: int,
                            wire_id: int, ok: bool = True,
                            ts: float | None = None) -> None:
        db = self._db()
        db.execute(
            "INSERT INTO notifications(ts, title, body, app_type, wire_id, ok) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (self.clock() if ts is None else ts, title, body, app_type,
             wire_id, int(bool(ok))))
        db.commit()

    def set_setting(self, key: str, value: Any) -> None:
        db = self._db()
        db.execute(
            "INSERT INTO settings(key, value_json) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json",
            (key, json.dumps(value)))
        db.commit()

    def get_setting(self, key: str, default: Any = None) -> Any:
        row = self._db().execute("SELECT value_json FROM settings WHERE key=?",
                                 (key,)).fetchone()
        return default if row is None else json.loads(row[0])

    # --- reads ---------------------------------------------------------
    def rows(self, table: str, limit: int | None = None,
             ascending: bool = True) -> list[dict]:
        if table not in TABLES:
            raise ValueError(f"unknown table {table!r}")
        order = "ASC" if ascending else "DESC"
        sql = f"SELECT * FROM {table} ORDER BY rowid {order}"
        if limit is not None:
            sql += f" LIMIT {int(limit)}"
        return [dict(row) for row in self._db().execute(sql)]

    def frames(self, limit: int = 100, ascending: bool = True) -> list[dict]:
        return self.rows("frames", limit=limit, ascending=ascending)

    # --- export --------------------------------------------------------
    def export_json(self, *, include_content: bool = False) -> dict[str, Any]:
        out: dict[str, Any] = {"schema_version": self.schema_version(),
                               "exported_at": self.clock()}
        for table in TABLES:
            rows = self.rows(table)
            if table == "notifications" and not include_content:
                rows = [safety.redact_mapping(r) for r in rows]
            out[table] = rows
        return out

    def write_json(self, path: str | Path, *,
                   include_content: bool = False) -> Path:
        path = Path(path)
        path.write_text(json.dumps(self.export_json(include_content=include_content),
                                   indent=2), encoding="utf-8")
        return path

    def export_csv(self, table: str, path: str | Path, *,
                   include_content: bool = False) -> Path:
        if table not in TABLES:
            raise ValueError(f"unknown table {table!r}")
        path = Path(path)
        rows = self.rows(table)
        if table == "notifications" and not include_content:
            rows = [safety.redact_mapping(r) for r in rows]
        columns = list(rows[0].keys()) if rows else _columns(table)
        with path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=columns)
            writer.writeheader()
            writer.writerows(rows)
        return path

    # --- prune ---------------------------------------------------------
    def prune(self, days: int = 30, *, all_notifications: bool = False) -> dict:
        """Delete data older than ``days``; optionally wipe all notifications."""
        cutoff = self.clock() - days * 86400
        db = self._db()
        deleted = {}
        deleted["frames"] = db.execute("DELETE FROM frames WHERE ts < ?",
                                       (cutoff,)).rowcount
        deleted["health"] = db.execute("DELETE FROM health WHERE ts < ?",
                                       (cutoff,)).rowcount
        deleted["sleep"] = db.execute(
            "DELETE FROM sleep WHERE end_ts IS NOT NULL AND end_ts < ?",
            (cutoff,)).rowcount
        deleted["steps"] = db.execute("DELETE FROM steps WHERE ts < ?",
                                      (cutoff,)).rowcount
        deleted["workouts"] = db.execute(
            "DELETE FROM workouts WHERE start_ts IS NOT NULL AND start_ts < ?",
            (cutoff,)).rowcount
        if all_notifications:
            deleted["notifications"] = db.execute(
                "DELETE FROM notifications").rowcount
        else:
            deleted["notifications"] = db.execute(
                "DELETE FROM notifications WHERE ts < ?", (cutoff,)).rowcount
        db.commit()
        return deleted


def _migration_files() -> list[tuple[int, str]]:
    """Migration names from disk, or from the package when running as a zipapp."""
    if MIGRATIONS_DIR.is_dir():
        names = [path.name for path in sorted(MIGRATIONS_DIR.glob("*.sql"))]
    else:
        from importlib.resources import files
        root = files("arrowwatch") / "migrations"
        names = sorted(entry.name for entry in root.iterdir()
                       if entry.name.endswith(".sql"))
    out = []
    for name in names:
        prefix = name.split("_", 1)[0]
        if prefix.isdigit():
            out.append((int(prefix), name))
    return out


def _read_migration(name: str) -> str:
    path = MIGRATIONS_DIR / name
    if path.is_file():
        return path.read_text(encoding="utf-8")
    from importlib.resources import files
    return (files("arrowwatch") / "migrations" / name).read_text(encoding="utf-8")


def _columns(table: str) -> list[str]:
    return {
        "frames": ["id", "ts", "direction", "cmd", "ctrl", "raw_hex", "checksum_ok"],
        "health": ["ts", "kind", "value1", "value2", "source"],
        "sleep": ["day", "start_ts", "end_ts", "deep_min", "light_min", "awake_min"],
        "steps": ["ts", "steps", "calories", "distance"],
        "workouts": ["start_ts", "sport_type", "duration", "kcal", "distance",
                     "steps", "xl", "hs"],
        "notifications": ["ts", "title", "body", "app_type", "wire_id", "ok"],
        "settings": ["key", "value_json"],
    }[table]