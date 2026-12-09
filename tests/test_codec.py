import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from arrowwatch import fitpro


HR_SAMPLE = bytes.fromhex("cd001115010e000c2af800010000312c62755447")
HR_SAMPLE_2 = bytes.fromhex("cd001115010e000c2b04000100014394625c4853")


class PacketTests(unittest.TestCase):
    def test_build_matches_known_set_time(self):
        packet = fitpro.build_packet(0x12, 0x01, bytes.fromhex("a58373db"))
        self.assertEqual(packet.hex(), "cd00091201010004a58373db")

    def test_length_field(self):
        packet = fitpro.build_packet(0x12, 0x18, b"\x01")
        self.assertEqual(packet.hex(), "cd0006120118000101")
        frame = fitpro.parse_packet(packet)
        assert frame
        self.assertEqual(frame.length, 6)
        self.assertEqual(frame.payload, b"\x01")

    def test_parse_hr_sample(self):
        frame = fitpro.parse_packet(HR_SAMPLE)
        assert frame
        self.assertEqual(frame.group, 0x15)
        self.assertEqual(frame.command, 0x0E)
        decoded = fitpro.decode_heart_rate(frame)
        assert decoded
        self.assertEqual(decoded["heart_rate"], 71)
        self.assertEqual(decoded["pressure_high"], 0x75)
        self.assertEqual(decoded["pressure_low"], 0x54)
        self.assertEqual(decoded["seconds"], 0x312C)
        self.assertIsNone(decoded["spo2"])

    def test_ack_size(self):
        frame = fitpro.parse_packet(HR_SAMPLE)
        assert frame
        ack = fitpro.build_ack(frame)
        self.assertEqual(ack.hex(), "dc00051501001401")
        parsed = fitpro.parse_packet(ack)
        assert parsed
        self.assertEqual(parsed.kind, "ack")
        self.assertEqual(parsed.group, 0x15)
        self.assertEqual(parsed.acked_length, 0x14)

    def test_assembler_chunked(self):
        assembler = fitpro.FrameAssembler()
        out = []
        for i in range(0, len(HR_SAMPLE), 7):
            out += assembler.feed(HR_SAMPLE[i:i + 7])
        self.assertEqual(len(out), 1)
        self.assertEqual(fitpro.decode_heart_rate(out[0])["heart_rate"], 71)

    def test_assembler_glued(self):
        assembler = fitpro.FrameAssembler()
        out = assembler.feed(HR_SAMPLE + HR_SAMPLE_2)
        self.assertEqual(len(out), 2)
        self.assertEqual(fitpro.decode_heart_rate(out[1])["heart_rate"], 0x53)

    def test_resync_on_garbage(self):
        assembler = fitpro.FrameAssembler()
        out = assembler.feed(b"\x00\xff\x13" + HR_SAMPLE)
        self.assertEqual(len(out), 1)

    def test_notification_roundtrip(self):
        packet = fitpro.make_notification("whatsapp", "Alice", "Hi", "Test body")
        frame = fitpro.parse_packet(packet)
        assert frame
        self.assertEqual(frame.group, 0x12)
        self.assertEqual(frame.command, 0x12)
        self.assertEqual(frame.payload[0], 0x08)
        decoded = fitpro.decode_notification(frame)
        assert decoded
        self.assertEqual(decoded["sender"], "Alice")
        self.assertEqual(decoded["subject"], "Hi")
        self.assertEqual(decoded["body"], "Test body")

    def test_heart_rate_request(self):
        self.assertEqual(fitpro.make_heart_rate_request(True).hex(), "cd0006120118000101")
        self.assertEqual(fitpro.make_heart_rate_request(False).hex(), "cd0006120118000100")

    def test_set_time_roundtrip(self):
        from datetime import datetime
        dt = datetime(2026, 12, 9, 20, 31, 22)
        payload = fitpro.make_set_time_payload(dt)
        self.assertEqual(len(payload), 4)
        v = int.from_bytes(payload, "big")
        self.assertEqual(v & 0x3F, 22)
        self.assertEqual((v >> 6) & 0x3F, 31)
        self.assertEqual((v >> 12) & 0x1F, 20)
        self.assertEqual((v >> 17) & 0x1F, 9)
        self.assertEqual((v >> 22) & 0x0F, 12)
        self.assertEqual(2000 + ((v >> 26) & 0x3F), 2026)


if __name__ == "__main__":
    unittest.main()