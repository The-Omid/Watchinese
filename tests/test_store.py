import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from arrowwatch import safety, store
from arrowwatch.models import SleepNight


class StoreSchemaTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "watchinese.db"
        self.db = store.Store(self.path, clock=lambda: 1_000_000.0).connect()

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def test_schema_version_and_tables(self):
        self.assertEqual(self.db.schema_version(), 1)
        names = {row[0] for row in self.db.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        for table in store.TABLES:
            self.assertIn(table, names)
        self.assertIn("schema_version", names)

    def test_migrate_is_idempotent(self):
        self.assertEqual(self.db.migrate(), 1)
        rows = self.db.conn.execute("SELECT COUNT(*) FROM schema_version").fetchone()
        self.assertEqual(rows[0], 1)

    def test_frame_roundtrip(self):
        self.db.insert_frame(1.5, "rx", "bc3e030c...", 62, 3, True)
        row = self.db.frames()[0]
        self.assertEqual(row["direction"], "rx")
        self.assertEqual(row["cmd"], 62)
        self.assertEqual(row["checksum_ok"], 1)

    def test_health_sleep_steps_workout_notification(self):
        self.db.insert_health("heart_rate", 72, ts=10.0)
        self.db.insert_sleep(SleepNight(day="2026-12-10", start_ts=1, end_ts=2,
                                        deep_min=30, light_min=60, awake_min=5))
        self.db.insert_steps(10, 500, 12.5, 300)
        self.db.insert_workout({"start_ts": 5, "sport_type": 4, "kcal": 12.0,
                                "hs": 3, "xl": 2})
        self.db.insert_notification("Alice: ", "hello", 3, 3, True, ts=10.0)
        self.assertEqual(self.db.rows("health")[0]["value1"], 72)
        self.assertEqual(self.db.rows("sleep")[0]["deep_min"], 30)
        self.assertEqual(self.db.rows("steps")[0]["steps"], 500)
        self.assertEqual(self.db.rows("workouts")[0]["sport_type"], 4)
        self.assertEqual(self.db.rows("notifications")[0]["body"], "hello")

    def test_settings_json_roundtrip(self):
        self.db.set_setting("theme", {"name": "mono"})
        self.assertEqual(self.db.get_setting("theme"), {"name": "mono"})
        self.db.set_setting("theme", {"name": "neon"})
        self.assertEqual(self.db.get_setting("theme"), {"name": "neon"})
        self.assertIsNone(self.db.get_setting("absent"))

    def test_export_redacts_notification_text_by_default(self):
        self.db.insert_notification("Alice: ", "secret", 3, 3, True, ts=10.0)
        out = self.db.export_json()
        self.assertEqual(out["notifications"][0]["title"], safety.REDACTED)
        self.assertEqual(out["notifications"][0]["body"], safety.REDACTED)
        raw = self.db.export_json(include_content=True)
        self.assertEqual(raw["notifications"][0]["body"], "secret")

    def test_write_json(self):
        path = Path(self.tmp.name) / "export.json"
        self.db.write_json(path)
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(data["schema_version"], 1)
        self.assertIn("frames", data)

    def test_export_csv(self):
        self.db.insert_health("spo2", 98, ts=10.0)
        path = Path(self.tmp.name) / "health.csv"
        self.db.export_csv("health", path)
        text = path.read_text(encoding="utf-8")
        self.assertIn("kind", text)
        self.assertIn("spo2", text)

    def test_prune_old_rows(self):
        self.db.insert_health("heart_rate", 70, ts=10.0)
        self.db.insert_health("heart_rate", 71, ts=990.0)
        self.db.insert_notification("T", "old", 3, 3, True, ts=5.0)
        deleted = self.db.prune(days=1)  # cutoff = 1_000_000 - 86400
        self.assertEqual(deleted["health"], 2)
        self.assertEqual(self.db.rows("health"), [])
        self.assertEqual(deleted["notifications"], 1)

    def test_prune_all_notifications(self):
        self.db.insert_notification("T", "keep", 3, 3, True, ts=999999.0)
        self.assertEqual(self.db.prune(all_notifications=True)["notifications"], 1)
        self.assertEqual(self.db.rows("notifications"), [])


if __name__ == "__main__":
    unittest.main()