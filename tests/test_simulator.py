import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from arrowwatch import events, njy, session, simulator

CAPTURE = ROOT / "tests" / "data" / "connect.jsonl"


def reply(command: int, payload: bytes = b"") -> bytes:
    return njy.build(command, payload, njy.CTRL_SYNC)


class CaptureTests(unittest.TestCase):
    def test_load_connect_capture(self):
        entries = simulator.load_capture(CAPTURE)
        self.assertEqual(len(entries), 6)
        self.assertEqual([e.command for e in entries], [62, 60, 72, 102, 79, 105])
        self.assertTrue(all(e.direction == "rx" for e in entries))

    def test_replay_events_are_deterministic_and_decoded(self):
        first = simulator.replay_events(simulator.load_capture(CAPTURE))
        second = simulator.replay_events(simulator.load_capture(CAPTURE))
        self.assertEqual([e.to_dict() for e in first],
                         [e.to_dict() for e in second])
        frames = [e for e in first if isinstance(e, events.FrameEvent)]
        decoded = [e for e in first if isinstance(e, events.Decoded)]
        self.assertEqual(len(frames), 6)
        self.assertEqual(len(decoded), 6)
        self.assertEqual(decoded[0].data["text"], "NJ-F3W-2.0.2")
        self.assertEqual(decoded[2].data["battery"], 0x48)
        self.assertEqual(decoded[5].data["live"]["heart_rate"], 72)

    def test_write_and_load_roundtrip(self):
        entries = simulator.load_capture(CAPTURE)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "copy.jsonl"
            simulator.write_capture(entries, path)
            again = simulator.load_capture(path)
        self.assertEqual([e.raw for e in entries], [e.raw for e in again])

    def test_bad_capture_line_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.jsonl"
            path.write_text('{"direction": "rx", "raw": "zz"}\n', encoding="utf-8")
            with self.assertRaises(ValueError):
                simulator.load_capture(path)


class FixedClockTests(unittest.TestCase):
    def test_clock_advances_deterministically(self):
        clock = simulator.FixedClock(start=10.0, step=0.5)
        self.assertEqual([clock(), clock(), clock()], [10.0, 10.5, 11.0])
        self.assertEqual(clock.advance(2.0), 13.5)


class ReplayTransportTests(unittest.IsolatedAsyncioTestCase):
    async def test_handshake_runs_without_ble(self):
        entries = [
            simulator.CaptureEntry(0.1, "rx", reply(njy.CMD_FIRMWARE, b"NJ-F3W-2.0.2")),
            simulator.CaptureEntry(0.2, "rx", reply(njy.CMD_PRODUCT_ID, b"F3W")),
            simulator.CaptureEntry(0.3, "rx", reply(njy.CMD_BAND_CONFIG, bytes(120))),
            simulator.CaptureEntry(0.4, "rx", reply(njy.CMD_SLEEP_DATA, b"\x01")),
        ]
        transport = simulator.ReplayTransport(entries)
        bus = events.EventBus()
        sess = session.Session(transport, bus=bus, pace_ms=0,
                               clock=simulator.FixedClock(), request_timeout=0.05)
        steps = await sess.connect()
        self.assertTrue(all(s.ok for s in steps), [s.as_dict() for s in steps])
        self.assertEqual(sess.state, session.SessionState.READY)
        self.assertEqual([p[1] for p in transport.written], [67, 62, 60, 102, 103, 79])
        decoded = [e for e in bus.history if isinstance(e, events.Decoded)]
        self.assertEqual(decoded[0].data["text"], "NJ-F3W-2.0.2")
        await sess.disconnect()

    async def test_unmatched_writes_are_recorded_not_answered(self):
        transport = simulator.ReplayTransport([])
        sess = session.Session(transport, pace_ms=0, request_timeout=0.01)
        await sess.connect(handshake=False)
        await sess.send_notification(3, "T", "hello")
        self.assertEqual(transport.written[-1][1], 11)
        await sess.disconnect()


if __name__ == "__main__":
    unittest.main()