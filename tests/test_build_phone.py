import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import build_phone  # noqa: E402

VERSION = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))["version"]


class PhoneBuildTests(unittest.TestCase):
    def test_single_file_artifact_contains_no_optional_dependencies(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "watchinese"
            written = build_phone.build(out, demo=False)
            self.assertEqual(written, [out])
            self.assertTrue(out.is_file())

            with zipfile.ZipFile(out) as archive:
                names = archive.namelist()
            self.assertIn("__main__.py", names)
            self.assertIn("arrowwatch/tui/lite.py", names)
            self.assertIn("arrowwatch/tui/text.py", names)
            self.assertIn("arrowwatch/migrations/001_init.sql", names)
            self.assertFalse([n for n in names if "__pycache__" in n])
            self.assertFalse([n for n in names if n.startswith("tests/")])

            proc = subprocess.run([sys.executable, str(out), "--version"],
                                  capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(proc.stdout.strip(), f"watchinese {VERSION}")

    def test_artifact_runs_offline_cli_and_migrates_sqlite(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "watchinese"
            build_phone.build(out, demo=False)
            build_phone.verify(out)
            db = Path(tmp) / "verify.db"
            proc = subprocess.run(
                [sys.executable, str(out), "store", "prune", "--db", str(db),
                 "--json"], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertTrue(db.is_file())
            json.loads(proc.stdout)


if __name__ == "__main__":
    unittest.main()