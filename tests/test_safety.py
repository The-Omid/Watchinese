import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from arrowwatch import safety


class OtaGateTests(unittest.TestCase):
    def test_ota_commands_are_blocked(self):
        for cmd in (200, 201, 202):
            with self.subTest(cmd=cmd):
                with self.assertRaises(safety.BlockedCommand):
                    safety.assert_safe_command(cmd)

    def test_safe_commands_pass(self):
        for cmd in (0, 11, 29, 62, 72, 90, 108, 120):
            with self.subTest(cmd=cmd):
                self.assertEqual(safety.assert_safe_command(cmd), cmd)

    def test_non_byte_ids_are_rejected(self):
        for bad in (-1, 256, "200", None):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    safety.assert_safe_command(bad)

    def test_blocked_command_is_a_value_error(self):
        self.assertTrue(issubclass(safety.BlockedCommand, ValueError))
        self.assertTrue(safety.is_blocked(201))
        self.assertFalse(safety.is_blocked(199))


class RedactionTests(unittest.TestCase):
    def test_personal_text_is_redacted_by_default(self):
        record = {"command": 11, "title": "Alice: ", "content": "secret"}
        out = safety.redact_mapping(record)
        self.assertEqual(out["command"], 11)
        self.assertEqual(out["title"], safety.REDACTED)
        self.assertEqual(out["content"], safety.REDACTED)

    def test_include_content_opts_in(self):
        record = {"title": "Alice: ", "content": "secret"}
        self.assertEqual(safety.redact_mapping(record, include_content=True), record)

    def test_empty_text_stays_empty(self):
        self.assertEqual(safety.redact_text(""), "")
        self.assertEqual(safety.redact_text("x", include_content=True), "x")


if __name__ == "__main__":
    unittest.main()