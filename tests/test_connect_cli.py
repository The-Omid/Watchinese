import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

try:
    import connect_test
except ImportError:  # bleak is in requirements.txt; keep tests runnable without it
    connect_test = None


class PackageScriptTests(unittest.TestCase):
    def setUp(self):
        data = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
        self.scripts = data["scripts"]

    def test_notify_never_plays_find_watch(self):
        self.assertIn("--no-find", self.scripts["notify"])

    def test_find_watch_has_its_own_command(self):
        self.assertIn("--find", self.scripts["find"])
        self.assertIn("--no-notify-connected", self.scripts["find"])


@unittest.skipIf(connect_test is None, "bleak is not installed")
class ConnectCliTests(unittest.TestCase):
    def test_find_watch_is_off_by_default(self):
        args = connect_test.build_parser().parse_args([])
        self.assertFalse(args.find)

    def test_find_watch_flag_enables_it(self):
        args = connect_test.build_parser().parse_args(["--find"])
        self.assertTrue(args.find)

    def test_notify_defaults_to_sms_type(self):
        args = connect_test.build_parser().parse_args([])
        self.assertEqual(args.msg_id, 3)
        self.assertTrue(args.notify_connected)


if __name__ == "__main__":
    unittest.main()