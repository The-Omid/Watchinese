import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from arrowwatch import config


class ConfigTests(unittest.TestCase):
    def test_defaults_are_safe(self):
        cfg = config.Config()
        self.assertFalse(cfg.watch.auto_find_watch)
        self.assertFalse(cfg.network.allow_vendor_lookup)
        self.assertTrue(cfg.ui.animation)
        self.assertEqual(cfg.ui.theme, "watchinese-neon")
        self.assertEqual(cfg.watch.name, "AR415")

    def test_loads_toml_sections(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "watchinese.toml"
            path.write_text(
                "[watch]\nname = 'AR415'\nscan_timeout = 3.5\naddress = 'AA:BB'\n"
                "[ui]\ntheme = 'mono'\nanimation = false\n"
                "[store]\npath = 'state.db'\n",
                encoding="utf-8")
            cfg = config.load_config(path)
            self.assertEqual(cfg.watch.scan_timeout, 3.5)
            self.assertEqual(cfg.watch.address, "AA:BB")
            self.assertEqual(cfg.ui.theme, "mono")
            self.assertFalse(cfg.ui.animation)
            self.assertEqual(cfg.store.path, "state.db")
            self.assertEqual(cfg.source, str(path))

    def test_missing_explicit_file_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(config.ConfigError):
                config.load_config(Path(tmp) / "nope.toml")

    def test_implicit_file_is_optional(self):
        cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            try:
                cfg = config.load_config()
                self.assertIsNone(cfg.source)
            finally:
                os.chdir(cwd)

    def test_unknown_key_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "watchinese.toml"
            path.write_text("[watch]\nmagic = 1\n", encoding="utf-8")
            with self.assertRaises(config.ConfigError):
                config.load_config(path)

    def test_unknown_section_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "watchinese.toml"
            path.write_text("[nonsense]\nx = 1\n", encoding="utf-8")
            with self.assertRaises(config.ConfigError):
                config.load_config(path)

    def test_auto_find_watch_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "watchinese.toml"
            path.write_text("[watch]\nauto_find_watch = true\n", encoding="utf-8")
            with self.assertRaises(config.ConfigError):
                config.load_config(path)


if __name__ == "__main__":
    unittest.main()