import struct
import sys
import unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from arrowwatch import decoders, njy


def frame(command: int, payload: bytes) -> njy.Frame:
    return njy.Frame(raw=b"", command=command, control=3, payload=payload,
                     checksum=0, checksum_ok=True)


def le32(*values) -> bytes:
    return b"".join(struct.pack("<I", v) for v in values)


def le16(*values) -> bytes:
    return b"".join(struct.pack("<H", v) for v in values)


class CodecFrameTests(unittest.TestCase):
    def test_text_commands(self):
        for cmd, text in ((60, b"F3W"), (62, b"NJ-F3W-2.0.2"),
                          (61, b"TP1"), (63, b"U5B_1.5")):
            out = decoders.decode_frame(frame(cmd, text))
            self.assertEqual(out["text"], text.decode())

    def test_battery_voltage_and_status(self):
        out = decoders.decode_frame(frame(72, bytes.fromhex("47e20e0000")))
        self.assertEqual(out["battery"], 0x47)
        self.assertEqual(out["voltage_mv"], 3810)
        self.assertEqual(out["battery_status"], 0)

    def test_datetime_echo_requests_resync(self):
        out = decoders.decode_frame(frame(67, b"\x00\x00\x00\x00"))
        self.assertTrue(out["resync_requested"])

    def test_notification_decodes(self):
        packet = njy.make_notification(9, "Alice", "hello")
        parsed = njy.parse(packet)
        assert parsed
        out = decoders.decode_frame(parsed)
        self.assertEqual(out["msg_id"], 4)
        self.assertEqual(out["title"], "Alice: ")
        self.assertEqual(out["content"], "hello")


class LiveHealthTests(unittest.TestCase):
    def test_heart_rate(self):
        self.assertEqual(decoders.decode_frame(frame(92, b"\x48"))["heart_rate"], 72)

    def test_live_bp_is_systolic_first(self):
        out = decoders.decode_frame(frame(93, bytes([120, 80])))
        self.assertEqual((out["systolic"], out["diastolic"]), (120, 80))

    def test_spo2(self):
        self.assertEqual(decoders.decode_frame(frame(94, b"\x62"))["spo2"], 98)

    def test_ecg_sample_and_end(self):
        sample = decoders.decode_frame(frame(120, bytes([0, 0x40])))
        self.assertEqual(sample["ecg_status"], "sample")
        self.assertEqual(sample["ecg_value"], 0x40)
        ended = decoders.decode_frame(frame(120, bytes([3, 0])))
        self.assertEqual(ended["ecg_status"], "ended")

    def test_combined_live_uses_clean_le32_steps(self):
        payload = le32(0x00010203, 1000, 500) + bytes([70, 98, 120, 80, 64])
        out = decoders.decode_frame(frame(105, payload))["live"]
        self.assertEqual(out["steps"], 0x00010203)
        self.assertEqual(out["kcal"], 100.0)
        self.assertEqual(out["distance"], 50.0)
        self.assertEqual(out["heart_rate"], 70)
        self.assertEqual(out["spo2"], 98)
        self.assertEqual((out["systolic"], out["diastolic"]), (120, 80))
        self.assertEqual(out["ecg_value"], 64)


class HistoryTests(unittest.TestCase):
    def test_hourly_steps(self):
        payload = bytearray(96)
        struct.pack_into("<H", payload, 0, 100)
        struct.pack_into("<H", payload, 2, 50)
        struct.pack_into("<H", payload, 4 * 7, 700)
        struct.pack_into("<H", payload, 4 * 7 + 2, 120)
        hours = decoders.decode_frame(frame(74, bytes(payload)))["hours"]
        self.assertEqual(len(hours), 24)
        self.assertEqual(hours[0]["steps"], 100)
        self.assertEqual(hours[0]["calories"], 5.0)
        self.assertEqual(hours[0]["distance"], 60)
        self.assertEqual(hours[7]["steps"], 700)
        self.assertEqual(hours[7]["calories"], 12.0)

    def test_day_histories(self):
        payload = bytes([0] * 8 + [72, 0, 0, 80])
        out = decoders.decode_frame(frame(95, payload))["samples"]
        self.assertEqual([s["heart_rate"] for s in out], [72, 80])
        self.assertEqual(out[0]["time"], "04:00")

    def test_bp_day_pairs_diastolic_first_and_zero_filtered(self):
        out = decoders.decode_frame(frame(107, bytes([80, 120, 80, 0])))["samples"]
        self.assertEqual(len(out), 1)
        self.assertEqual((out[0]["diastolic"], out[0]["systolic"]), (80, 120))

    def test_sport_history(self):
        payload = bytearray(116)
        struct.pack_into("<I", payload, 0, 1700000000)
        struct.pack_into("<I", payload, 4, 5000)
        struct.pack_into("<I", payload, 8, 1230)
        struct.pack_into("<I", payload, 12, 450)
        struct.pack_into("<I", payload, 16, 36000)
        struct.pack_into("<H", payload, 20, 300)
        struct.pack_into("<H", payload, 68, 100)
        day = decoders.decode_frame(frame(75, bytes(payload)))["day"]
        self.assertEqual(day["timestamp"], 1700000000)
        self.assertEqual(day["steps"], 5000)
        self.assertEqual(day["distance"], 123.0)
        self.assertEqual(day["kcal"], 45.0)
        self.assertEqual(day["duration"], 3600.0)
        self.assertEqual(day["hours"][0], {"hour": 0, "steps": 300,
                                           "calories": 10.0})

    def test_sport_history_no_data(self):
        out = decoders.decode_frame(frame(75, b"\x01"))["day"]
        self.assertIsNone(out)

    def test_sleep_night(self):
        payload = bytearray(28)
        struct.pack_into("<I", payload, 12, 1700000000 + 28800)
        struct.pack_into("<I", payload, 16, 1700028800 + 28800)
        payload[20:28] = bytes([1, 30, 2, 60, 0, 10, 3, 5])
        sleep = decoders.decode_frame(frame(79, bytes(payload)))["sleep"]
        self.assertEqual(sleep["light_min"], 30)
        self.assertEqual(sleep["deep_min"], 60)
        self.assertEqual(sleep["awake_min"], 10)
        self.assertEqual(sleep["start_ts"], 1700000000)
        self.assertEqual(len(sleep["stages"]), 4)

    def test_workout_record(self):
        payload = bytearray(32)
        payload[0] = 4
        payload[1] = 2
        struct.pack_into("<I", payload, 8, 1700000000 + 28800)
        struct.pack_into("<I", payload, 12, 11)
        struct.pack_into("<I", payload, 16, 22)
        struct.pack_into("<I", payload, 20, 1230)
        struct.pack_into("<I", payload, 24, 4570)
        out = decoders.decode_frame(frame(80, bytes(payload)))["workouts"]
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["sport_type"], 4)
        self.assertEqual(out[0]["xl"], 2)
        self.assertEqual(out[0]["start_ts"], 1700000000)
        self.assertEqual(out[0]["hs"], 11)
        self.assertEqual(out[0]["bs"], 22)
        self.assertEqual(out[0]["kcal"], 123.0)
        self.assertEqual(out[0]["lc"], 457.0)

    def test_live_sport(self):
        payload = le32(1000, 1500, 2000, 3600000)
        out = decoders.decode_frame(frame(81, payload))["sport"]
        self.assertEqual(out["steps"], 1000)
        self.assertEqual(out["distance"], 150.0)
        self.assertEqual(out["kcal"], 200.0)
        self.assertEqual(out["duration_raw"], 3600000)


class ConfigAndEventTests(unittest.TestCase):
    def test_device_config_offsets(self):
        payload = bytearray(120)
        payload[14:17] = bytes([5, 3, 9])
        payload[18:22] = bytes([1, 2, 3, 10])
        payload[112] = 7
        cfg = decoders.decode_frame(frame(102, bytes(payload)))["config"]
        self.assertEqual(cfg["language"], 5)
        self.assertEqual(cfg["dial_id"], 3)
        self.assertEqual(cfg["dial_count"], 9)
        self.assertEqual(cfg["time_24h"], 1)
        self.assertEqual(cfg["unit_system"], 2)
        self.assertEqual(cfg["temp_unit"], 3)
        self.assertEqual(cfg["display_time"], 10)
        self.assertEqual(cfg["hand_on"], 7)

    def test_device_fun_reads_only_two_bytes(self):
        payload = bytearray(56)
        payload[14] = 1
        payload[15] = 2
        out = decoders.decode_frame(frame(121, bytes(payload)))
        self.assertEqual(out["is_photo_video"], 1)
        self.assertEqual(out["key_is_no_time"], 2)

    def test_watch_call_mac(self):
        out = decoders.decode_frame(frame(122, bytes([0x24, 6, 0x11, 0x50, 1, 0xA7])))
        self.assertEqual(out["mac"], "24:06:11:50:01:a7")

    def test_alarm_slots(self):
        payload = b"\xff" + bytes([1, 1, 0, 7, 30]) + bytes(15)
        out = decoders.decode_frame(frame(90, payload))["alarms"]
        self.assertEqual(len(out), 4)
        self.assertEqual(out[0], {"index": 0, "enabled": True, "type": 1,
                                  "cycle": 0, "hour": 7, "minute": 30})
        self.assertFalse(out[1]["enabled"])

    def test_qr_ack_uses_length_byte(self):
        self.assertTrue(decoders.decode_frame(frame(108, b"\x00"))["success"])
        self.assertFalse(decoders.decode_frame(frame(108, b"\x00\x01"))["success"])

    def test_photo_and_phone_events(self):
        self.assertEqual(decoders.decode_frame(frame(100, b"\x01"))["photo_state"],
                         "shutter")
        self.assertTrue(decoders.decode_frame(frame(106, b"\x01"))["find_phone"])
        self.assertTrue(decoders.decode_frame(frame(111, b"\x00"))["watch_hung_up"])


if __name__ == "__main__":
    unittest.main()