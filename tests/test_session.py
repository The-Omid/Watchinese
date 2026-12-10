import asyncio
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from arrowwatch import events, njy, safety, session


def reply(command: int, payload: bytes = b"") -> bytes:
    return njy.build(command, payload, njy.CTRL_SYNC)


class FakeTransport:
    address = "FAKE:00"
    name = "Fake AR415PRO"

    def __init__(self, responses: dict[int, list[bytes]] | None = None) -> None:
        self.responses = responses or {}
        self.written: list[bytes] = []
        self.connected = False
        self.connect_count = 0
        self.on_disconnect = None
        self.callback = None

    async def connect(self) -> None:
        self.connected = True
        self.connect_count += 1

    async def start_notify(self, callback) -> None:
        self.callback = callback

    async def stop_notify(self) -> None:
        self.callback = None

    async def write(self, packet: bytes) -> None:
        self.written.append(packet)
        command = packet[1]
        queued = self.responses.get(command)
        if queued and self.callback:
            self.callback(queued.pop(0))

    async def disconnect(self) -> None:
        self.connected = False

    def feed(self, raw: bytes) -> None:
        assert self.callback
        self.callback(raw)

    def drop(self, reason: str = "test drop") -> None:
        self.connected = False
        if self.on_disconnect:
            self.on_disconnect(reason)


def handshake_responses() -> dict[int, list[bytes]]:
    config = bytes(120)
    return {
        njy.CMD_FIRMWARE: [reply(njy.CMD_FIRMWARE, b"NJ-F3W-2.0.2")],
        njy.CMD_PRODUCT_ID: [reply(njy.CMD_PRODUCT_ID, b"F3W")],
        njy.CMD_BAND_CONFIG: [reply(njy.CMD_BAND_CONFIG, config)],
        njy.CMD_SLEEP_DATA: [reply(njy.CMD_SLEEP_DATA, b"\x01")],
    }


class SessionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.bus = events.EventBus()
        self.transport = FakeTransport(handshake_responses())
        self.session = session.Session(self.transport, bus=self.bus, pace_ms=0,
                                       request_timeout=0.1)

    async def asyncTearDown(self):
        if self.session.state.value != "DISCONNECTED":
            await self.session.disconnect()

    async def test_connect_runs_ordered_handshake(self):
        steps = await self.session.connect()
        self.assertEqual(self.session.state, session.SessionState.READY)
        self.assertEqual([s.step for s in steps],
                         ["time", "firmware", "product", "config",
                          "phone_type", "sleep"])
        self.assertTrue(all(s.ok for s in steps))
        commands = [packet[1] for packet in self.transport.written]
        self.assertEqual(commands, [67, 62, 60, 102, 103, 79])
        states = [e.new for e in self.bus.history
                  if isinstance(e, events.StateChanged)]
        self.assertEqual(states, ["CONNECTING", "SUBSCRIBING", "HANDSHAKING",
                                  "READY"])

    async def test_frames_are_decoded_and_published(self):
        await self.session.connect()
        before = self.session.rx_count
        self.transport.feed(reply(njy.CMD_HR, b"\x48"))
        self.assertEqual(self.session.rx_count, before + 1)
        decoded = [e for e in self.bus.history if isinstance(e, events.Decoded)]
        self.assertEqual(decoded[-1].data["heart_rate"], 72)
        health = [e for e in self.bus.history if isinstance(e, events.HealthPush)]
        self.assertEqual(health[-1].metric, "heart_rate")

    async def test_request_timeout_emits_error(self):
        await self.session.connect(handshake=False)
        with self.assertRaises(asyncio.TimeoutError):
            await self.session.request(njy.CMD_BATTERY, timeout=0.01)
        errors = [e for e in self.bus.history if isinstance(e, events.ErrorEvent)]
        self.assertTrue(any(e.command == njy.CMD_BATTERY for e in errors))

    async def test_blocked_command_never_reaches_transport(self):
        await self.session.connect(handshake=False)
        before = len(self.transport.written)
        packet = njy.build(200, b"", njy.CTRL_WRITE)
        with self.assertRaises(safety.BlockedCommand):
            await self.session.write_frame(packet)
        self.assertEqual(len(self.transport.written), before)

    async def test_timeout_does_not_leave_a_waiter(self):
        await self.session.connect(handshake=False)
        with self.assertRaises(asyncio.TimeoutError):
            await self.session.request(njy.CMD_BATTERY, timeout=0.01)
        self.assertFalse(self.session._waiters.get(njy.CMD_BATTERY))

    async def test_disconnect_degrades_and_reconnect_does_not_replay(self):
        await self.session.connect()
        await self.session.send_notification(3, "T", "hello")
        self.assertTrue(any(packet[1] == 11 for packet in self.transport.written))

        self.transport.drop()
        self.assertEqual(self.session.state, session.SessionState.DEGRADED)
        self.assertTrue(any(isinstance(e, events.Disconnected)
                            for e in self.bus.history))

        self.transport.written.clear()
        ok = await self.session.reconnect(attempts=1)
        self.assertTrue(ok)
        self.assertEqual(self.session.state, session.SessionState.READY)
        self.assertFalse(any(packet[1] == 11 for packet in self.transport.written))

    async def test_write_from_disconnected_is_refused(self):
        with self.assertRaises(session.SessionNotReady):
            await self.session.write_frame(njy.make_set_time())


class HandshakeFailureTests(unittest.IsolatedAsyncioTestCase):
    async def test_missing_reply_marks_step_failed_but_connects(self):
        transport = FakeTransport({})
        sess = session.Session(transport, pace_ms=0, request_timeout=0.01)
        steps = await sess.connect()
        self.assertEqual(sess.state, session.SessionState.READY)
        failed = {s.step for s in steps if not s.ok}
        self.assertEqual(failed, {"firmware", "product", "config", "sleep"})
        await sess.disconnect()


if __name__ == "__main__":
    unittest.main()