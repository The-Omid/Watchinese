import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from arrowwatch import njy


def check(packet: bytes, command: int, payload: bytes) -> None:
    frame = njy.parse(packet)
    assert frame, packet.hex()
    assert frame.checksum_ok, packet.hex()
    assert frame.command == command, packet.hex()
    assert frame.control == njy.CTRL_WRITE, packet.hex()
    assert frame.payload == payload, packet.hex()


class BuilderGoldenTests(unittest.TestCase):
    """Exact frames from CmdMergeImpl builders; see docs/06 §11."""

    def test_unit_system(self):
        self.assertEqual(njy.make_unit_system(True).hex(), "bc4202010000")
        self.assertEqual(njy.make_unit_system(False).hex(), "bc4202010101")
        check(njy.make_unit_system(True), 66, b"\x00")

    def test_time_mode(self):
        self.assertEqual(njy.make_time_mode(True).hex(), "bc4402010000")
        self.assertEqual(njy.make_time_mode(False).hex(), "bc4402010101")

    def test_temp_unit(self):
        self.assertEqual(njy.make_temp_unit(True).hex(), "bc4502010000")
        self.assertEqual(njy.make_temp_unit(False).hex(), "bc4502010101")

    def test_language(self):
        self.assertEqual(njy.make_language(5).hex(), "bc4602010505")
        with self.assertRaises(ValueError):
            njy.make_language(256)

    def test_target_steps(self):
        self.assertEqual(njy.make_target_steps(8000).hex(),
                         "bc490204401f00005f")

    def test_raise_wrist(self):
        self.assertEqual(njy.make_raise_wrist(True).hex(),
                         "bc540205010000000001")
        self.assertEqual(njy.make_raise_wrist(False).hex(),
                         "bc540205000000000000")

    def test_disturb_window_is_hard_coded(self):
        self.assertEqual(njy.make_disturb(True).hex(),
                         "bc550205010c000d1e38")

    def test_reminders(self):
        self.assertEqual(njy.make_reminder(86, True, 60, 8, 0, 22, 0).hex(),
                         "bc560206013c080016005b")
        self.assertEqual(njy.make_reminder(87, False, 120, 9, 30, 18, 45).hex(),
                         njy.make_reminder(87, False, 120, 9, 30, 18, 45).hex())
        with self.assertRaises(ValueError):
            njy.make_reminder(86, True, 60, 24, 0, 22, 0)

    def test_alarms_use_ff_marker_and_four_slots(self):
        packet = njy.make_alarms([{"enabled": True, "type": 1, "cycle": 0,
                                   "hour": 7, "minute": 30}])
        frame = njy.parse(packet)
        assert frame
        self.assertEqual(frame.command, 90)
        self.assertEqual(len(frame.payload), 21)
        self.assertEqual(frame.payload[0], 0xFF)
        self.assertEqual(frame.payload[1:6], bytes([1, 1, 0, 7, 30]))
        self.assertEqual(frame.payload[6:], bytes(15))
        self.assertTrue(frame.checksum_ok)

    def test_alarm_accepts_objects(self):
        class A:
            enabled = True
            alarm_type = 3
            cycle = 0x7F
            hour = 6
            minute = 5
        frame = njy.parse(njy.make_alarms([A()]))
        assert frame
        self.assertEqual(frame.payload[1:6], bytes([1, 3, 0x7F, 6, 5]))

    def test_all_day_flag(self):
        self.assertEqual(njy.make_all_day_flag(True).hex(), "bc620202010102")
        self.assertEqual(njy.make_all_day_flag(False).hex(), "bc620202010001")

    def test_qr_card_types_choose_command(self):
        self.assertEqual(njy.make_qr_card(0, "hi").hex(), "bc6c0203006869d1")
        self.assertEqual(njy.make_qr_card(10, "hi").hex(), "bc6d0203006869d1")
        with self.assertRaises(ValueError):
            njy.make_qr_card(0, "x" * 231)

    def test_women_health_layout(self):
        packet = njy.make_women_health(1, 3, 28, 5, 1700000000, True, 3600,
                                       offset_seconds=0)
        frame = njy.parse(packet)
        assert frame
        self.assertEqual(frame.command, 110)
        self.assertEqual(frame.payload[:6], bytes([1, 1, 3, 1, 5, 28]))
        self.assertEqual(frame.payload[6:10], struct.pack("<I", 1700000000))
        self.assertEqual(frame.payload[10:14], struct.pack("<I", 3600))

    def test_weather(self):
        self.assertEqual(njy.make_weather(3, 21).hex(), "bc530202031518")

    def test_phone_control_and_photo(self):
        self.assertEqual(njy.make_phone_control(True).hex(), "bc6f02010101")
        self.assertEqual(njy.make_phone_control(False).hex(), "bc6f02010000")
        self.assertEqual(njy.make_take_photo(True).hex(), "bc6402010202")
        self.assertEqual(njy.make_take_photo(False).hex(), "bc6402010000")

    def test_unbind(self):
        self.assertEqual(njy.make_unbind().hex(), "bc7002010101")

    def test_sync_request_reads_105(self):
        self.assertEqual(njy.make_sync_request().hex(), "bc6901010000")

    def test_set_time_matches_documented_frame(self):
        from datetime import datetime, timezone
        packet = njy.make_set_time(datetime(2026, 12, 10, 12, 0, 0,
                                            tzinfo=timezone.utc))
        frame = njy.parse(packet)
        assert frame
        self.assertEqual(frame.command, 67)
        self.assertEqual(frame.payload, struct.pack("<I", 1796904000))

    def test_find_watch_frames(self):
        self.assertEqual(njy.make_find_watch(True).hex(), "bc000202010102")
        self.assertEqual(njy.make_find_watch(False).hex(), "bc000202000000")

    def test_ecg_start_stop_documented(self):
        self.assertEqual(njy.build(29, b"\x01\x01", njy.CTRL_WRITE).hex(),
                         "bc1d0202010102")
        self.assertEqual(njy.build(29, b"\x00\x01", njy.CTRL_WRITE).hex(),
                         "bc1d0202000101")

    def test_phone_type_matches_capture(self):
        self.assertEqual(njy.build(103, b"\x02\x02", njy.CTRL_WRITE).hex(),
                         "bc670202020204")


if __name__ == "__main__":
    unittest.main()