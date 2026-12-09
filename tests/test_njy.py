import sys
import unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from arrowwatch import njy


class NjyTests(unittest.TestCase):
    def test_read_packet(self):
        self.assertEqual(njy.read(njy.CMD_FIRMWARE).hex(), "bc3e01010000")

    def test_device_info_response(self):
        raw = bytes.fromhex("bc3e030c4e4a2d4633572d322e302e32b2")
        frame = njy.parse(raw)
        assert frame
        self.assertTrue(frame.checksum_ok)
        self.assertEqual(frame.command, 62)
        self.assertEqual(frame.control, 3)
        self.assertEqual(frame.payload.decode(), "NJ-F3W-2.0.2")
        self.assertEqual(njy.decode(frame)["text"], "NJ-F3W-2.0.2")

    def test_product_response(self):
        raw = bytes.fromhex("bc3c0303463357d0")
        frame = njy.parse(raw)
        assert frame
        self.assertTrue(frame.checksum_ok)
        self.assertEqual(njy.decode(frame)["text"], "F3W")

    def test_battery_response(self):
        raw = bytes.fromhex("bc48030548e20e000038")
        frame = njy.parse(raw)
        assert frame
        self.assertTrue(frame.checksum_ok)
        self.assertEqual(njy.decode(frame)["battery"], 0x48)

    def test_notification_layout(self):
        packet = njy.make_notification(1, "Test", "hello")
        frame = njy.parse(packet)
        assert frame
        self.assertEqual(frame.command, 11)
        self.assertEqual(frame.control, 2)
        self.assertEqual(frame.payload[0], 1)
        self.assertEqual(frame.payload[1], 4)      # len("Test") == 4
        self.assertEqual(frame.payload[2], 5)      # len("hello")
        self.assertTrue(packet[7:].startswith(b"Test: hello"))

    def test_set_time(self):
        dt = datetime(2026, 12, 10, 12, 0, 0, tzinfo=timezone(timedelta(hours=3, minutes=30)))
        payload = njy.set_time_payload(dt)
        self.assertEqual(len(payload), 4)
        self.assertEqual(int.from_bytes(payload, "little"), int(dt.timestamp()) + 12600)

    def test_assembler_chunked(self):
        raw = bytes.fromhex("bc3e030c4e4a2d4633572d322e302e32b2")
        asm = njy.FrameAssembler()
        out = []
        for i in range(0, len(raw), 5):
            out += asm.feed(raw[i:i + 5])
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0].payload.decode(), "NJ-F3W-2.0.2")

    def test_ecg_sample(self):
        raw = bytes.fromhex("bc780302004040")
        frame = njy.parse(raw)
        assert frame
        self.assertTrue(frame.checksum_ok)
        decoded = njy.decode(frame)
        self.assertEqual(decoded["ecg_status"], "sample")
        self.assertEqual(decoded["ecg_value"], 0x40)

    def test_day_samples(self):
        payload = bytes([0] * 8 + [72, 0, 0, 80])
        frame = njy.Frame(raw=b"", command=njy.CMD_HR_DAY, control=3,
                          payload=payload, checksum=0, checksum_ok=True)
        samples = njy.decode(frame)["samples"]
        self.assertEqual([s["heart_rate"] for s in samples], [72, 80])
        self.assertEqual(samples[0]["time"], "04:00")


if __name__ == "__main__":
    unittest.main()