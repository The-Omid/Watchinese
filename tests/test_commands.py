import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from arrowwatch import commands, njy, safety


class RegistryTests(unittest.TestCase):
    def test_keys_match_ids(self):
        for cmd, spec in commands.COMMANDS.items():
            self.assertEqual(cmd, spec.cmd)

    def test_names_are_unique(self):
        names = [s.name for s in commands.COMMANDS.values()]
        self.assertEqual(len(names), len(set(names)))

    def test_categories_and_capabilities_are_known(self):
        for spec in commands.COMMANDS.values():
            self.assertIn(spec.category, commands.CATEGORIES, spec.name)
            self.assertIn(spec.capability, commands.CAPABILITIES, spec.name)

    def test_every_row_cites_evidence(self):
        for spec in commands.COMMANDS.values():
            self.assertTrue(spec.evidence.strip(), spec.name)

    def test_control_is_read_write_or_sync(self):
        for spec in commands.COMMANDS.values():
            self.assertIn(spec.ctrl, (njy.CTRL_READ, njy.CTRL_WRITE, njy.CTRL_SYNC),
                          spec.name)

    def test_exactly_the_ota_range_is_blocked(self):
        blocked = {s.cmd for s in commands.specs(capability="blocked")}
        self.assertEqual(blocked, set(safety.BLOCKED_COMMANDS))
        for cmd in blocked:
            self.assertIsNone(commands.COMMANDS[cmd].build)
            self.assertIsNone(commands.COMMANDS[cmd].decode)

    def test_guard_agrees_with_registry(self):
        for spec in commands.COMMANDS.values():
            if spec.capability == "blocked":
                with self.assertRaises(safety.BlockedCommand):
                    safety.assert_safe_command(spec.cmd)
            else:
                self.assertEqual(safety.assert_safe_command(spec.cmd), spec.cmd)

    def test_zero_arg_builders_emit_valid_frames(self):
        for spec in commands.COMMANDS.values():
            if spec.build is None:
                continue
            try:
                packet = spec.build()
            except TypeError:
                continue  # builder needs arguments; covered by test_builders
            self.assertEqual(packet[0], njy.MAGIC, spec.name)
            frame = njy.parse(packet)
            self.assertIsNotNone(frame, spec.name)
            self.assertTrue(frame.checksum_ok, spec.name)
            self.assertEqual(frame.command, spec.cmd, spec.name)

    def test_read_entries_have_read_builders(self):
        for spec in commands.specs(capability="wired"):
            if spec.ctrl == njy.CTRL_READ and spec.name not in ("history_sport",):
                self.assertIsNotNone(spec.build, spec.name)


if __name__ == "__main__":
    unittest.main()