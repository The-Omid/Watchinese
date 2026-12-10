import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import watchinese  # noqa: E402
from arrowwatch import njy  # noqa: E402


class ParserTests(unittest.TestCase):
    def parse(self, argv):
        return watchinese.build_parser().parse_args(argv)

    def test_notify_accepts_named_app_type(self):
        args = self.parse(["notify", "--body", "hi", "--type", "whatsapp"])
        self.assertEqual(args.type, 10)

    def test_notify_defaults_to_sms_and_requires_body(self):
        args = self.parse(["notify", "--body", "hi"])
        self.assertEqual(args.type, 3)
        with self.assertRaises(SystemExit):
            self.parse(["notify"])

    def test_activity_modes_and_csv(self):
        args = self.parse(["activity", "--steps", "--sleep", "--csv"])
        self.assertTrue(args.steps and args.sleep and args.csv)

    def test_settings_set_is_repeatable(self):
        args = self.parse(["settings", "--set", "units=metric",
                           "--set", "step_goal=8000"])
        self.assertEqual(args.set, ["units=metric", "step_goal=8000"])

    def test_cards_qr(self):
        args = self.parse(["cards", "qr", "--content", "hello", "--type", "10"])
        self.assertEqual((args.kind, args.content, args.type), ("qr", "hello", 10))

    def test_store_prune(self):
        args = self.parse(["store", "prune", "--days", "7",
                           "--all-notifications"])
        self.assertEqual((args.action, args.days, args.all_notifications),
                         ("prune", 7, True))

    def test_capabilities_fetch_is_opt_in(self):
        args = self.parse(["capabilities"])
        self.assertFalse(args.fetch)
        args = self.parse(["capabilities", "--fetch", "--yes"])
        self.assertTrue(args.fetch and args.yes)

    def test_replay_and_scan(self):
        self.assertEqual(self.parse(["replay", "x.jsonl"]).file, "x.jsonl")
        self.assertEqual(self.parse(["scan", "--json"]).json, True)


class SettingsBuilderTests(unittest.TestCase):
    def test_every_key_builds_a_valid_frame(self):
        pairs = ["time=now", "units=imperial", "time_format=12", "temp=f",
                 "language=5", "step_goal=8000", "raise_wrist=on", "dnd=off",
                 "sedentary=on:60", "drink=off:120", "all_day_hr=on",
                 "unbind=yes"]
        for pair in pairs:
            with self.subTest(pair=pair):
                (key, packet), = watchinese._settings_packets([pair])
                frame = njy.parse(packet)
                self.assertIsNotNone(frame)
                self.assertTrue(frame.checksum_ok)
                self.assertEqual(key, pair.split("=", 1)[0])

    def test_unknown_key_is_rejected(self):
        with self.assertRaises(ValueError):
            watchinese._settings_packets(["firmware=on"])

    def test_alarm_pair_parsing(self):
        index, alarm = watchinese._alarm_pair("alarm=2,on,3,127,6,5")
        self.assertEqual(index, 2)
        self.assertEqual(alarm, {"enabled": True, "type": 3, "cycle": 127,
                                 "hour": 6, "minute": 5})
        with self.assertRaises(ValueError):
            watchinese._alarm_pair("alarm=9,on,1,0,7,30")

    def test_activity_rows_flatten(self):
        decoded = {
            "steps": {"hours": [{"hour": 0, "steps": 10,
                                 "calories": 1.0, "distance": 6}]},
            "sleep": {"day": "2026-12-10", "deep_min": 30, "light_min": 60,
                      "awake_min": 5},
            "sport": {"hours": [{"hour": 0, "steps": 5, "calories": 0.5}]},
            "workouts": [{"sport_type": 4, "kcal": 12.0}],
        }
        rows = watchinese._activity_rows(["steps", "sleep", "sport", "workouts"],
                                         decoded)
        self.assertEqual(len(rows), 4)
        self.assertEqual({row["mode"] for row in rows},
                         {"steps", "sleep", "sport", "workouts"})


if __name__ == "__main__":
    unittest.main()