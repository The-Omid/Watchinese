import asyncio
import sys
import unittest
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from arrowwatch import events, group, njy, safety  # noqa: E402
from arrowwatch.session import SessionState  # noqa: E402


class FakeSession:
    """Session-shaped object with no BLE and no handshake traffic."""

    def __init__(self, address: str, bus=None):
        self.address = address
        self.bus = bus or events.EventBus()
        self.state = SessionState.DISCONNECTED
        self.written: list[bytes] = []
        self.requests: list[int] = []
        self.fail_write = False
        self.fail_request = False

    async def connect(self, handshake: bool = True):
        self.state = SessionState.READY
        self.bus.publish(events.StateChanged(old="DISCONNECTED", new="READY"))
        self.bus.publish(events.Connected(address=self.address, name="AR415PRO"))
        return []

    async def disconnect(self):
        self.state = SessionState.DISCONNECTED
        self.bus.publish(events.Disconnected(reason="closed"))

    async def write_frame(self, packet: bytes):
        if self.fail_write:
            raise RuntimeError("write failed")
        frame = njy.parse(packet)
        self.written.append(packet)
        self.bus.publish(events.FrameEvent(
            ts=0, direction="tx", raw_hex=packet.hex(),
            command=frame.command, control=frame.control,
            payload_hex=frame.payload.hex(), name=frame.name))
        return frame

    async def request(self, command: int, payload: bytes = b"\x00",
                      control: int = njy.CTRL_READ, timeout=None):
        if self.fail_request:
            raise asyncio.TimeoutError()
        self.requests.append(command)
        return njy.parse(njy.build(command, b"\x01", njy.CTRL_SYNC))


@dataclass
class Adv:
    address: str
    name: str = "AR415PRO"
    rssi: int = -40
    manufacturer_data: dict = field(default_factory=lambda: {"48316": "bcbc"})
    service_uuids: list = field(default_factory=list)


class GroupTests(unittest.IsolatedAsyncioTestCase):
    async def test_add_connect_and_attribution(self):
        seen = []
        grp = group.WatchGroup(on_event=lambda addr, ev: seen.append((addr, ev)))
        sess = FakeSession("AA:BB")
        target = await grp.add("AA:BB", "AR415PRO", session=sess, connect=True)
        self.assertTrue(target.ready)
        self.assertEqual(len(grp.ready_targets), 1)
        self.assertEqual(grp.primary.address, "AA:BB")
        self.assertTrue(any(isinstance(ev, events.Connected)
                            for _addr, ev in seen))

    async def test_broadcast_reaches_all_and_collects_errors(self):
        grp = group.WatchGroup()
        one = FakeSession("AA")
        two = FakeSession("BB")
        await grp.add("AA", session=one, connect=True)
        await grp.add("BB", session=two, connect=True)
        packet = njy.make_notification(3, "T", "B")
        results = await grp.broadcast(packet)
        self.assertEqual(len(results), 2)
        self.assertTrue(all(result.ok for result in results))
        self.assertEqual(len(one.written), 1)
        self.assertEqual(len(two.written), 1)
        two.fail_write = True
        results = await grp.broadcast(packet)
        self.assertFalse(all(result.ok for result in results))
        self.assertEqual(sum(1 for result in results if result.ok), 1)

    async def test_broadcast_blocks_ota_before_any_write(self):
        grp = group.WatchGroup()
        sess = FakeSession("AA")
        await grp.add("AA", session=sess, connect=True)
        with self.assertRaises(safety.BlockedCommand):
            await grp.broadcast(njy.build(200, b"\x01", njy.CTRL_WRITE))
        self.assertEqual(sess.written, [])

    async def test_request_all_isolates_a_failure(self):
        grp = group.WatchGroup()
        good = FakeSession("AA")
        bad = FakeSession("BB")
        bad.fail_request = True
        await grp.add("AA", session=good, connect=True)
        await grp.add("BB", session=bad, connect=True)
        results = await grp.request_all(njy.CMD_SYNC_REQUEST)
        self.assertIsInstance(results["AA"], njy.Frame)
        self.assertIsInstance(results["BB"], asyncio.TimeoutError)

    async def test_scan_once_deduplicates_and_filters(self):
        grp = group.WatchGroup(name_filter="AR415",
                               session_factory=lambda address: FakeSession(address))
        advertisements = [Adv("AA"), Adv("AA"), Adv("BB", name="Phone")]

        async def scan(_timeout):
            return advertisements

        added = await grp.scan_once(scan_func=scan)
        self.assertEqual(len(added), 1)
        self.assertEqual(len(grp.targets), 1)
        self.assertIn("aa", grp.targets)
        again = await grp.scan_once(scan_func=scan)
        self.assertEqual(again, [])
        self.assertEqual(len(grp.targets), 1)

    async def test_max_watches_is_enforced(self):
        grp = group.WatchGroup(max_watches=1,
                               session_factory=lambda address: FakeSession(address))
        advertisements = [Adv("AA"), Adv("BB")]

        async def scan(_timeout):
            return advertisements

        await grp.scan_once(scan_func=scan)
        self.assertEqual(len(grp.targets), 1)

    async def test_remove_disconnects(self):
        grp = group.WatchGroup()
        sess = FakeSession("AA")
        await grp.add("AA", session=sess, connect=True)
        self.assertTrue(await grp.remove("AA"))
        self.assertEqual(grp.targets, {})
        self.assertEqual(sess.state, SessionState.DISCONNECTED)


class FilterTests(unittest.TestCase):
    def test_name_and_njy_fingerprint(self):
        self.assertTrue(group.is_watch_advertisement(Adv("AA")))
        self.assertFalse(group.is_watch_advertisement(Adv("AA", name="Phone")))
        no_fingerprint = Adv("AA", manufacturer_data={})
        self.assertFalse(group.is_watch_advertisement(no_fingerprint))
        self.assertTrue(group.is_watch_advertisement(no_fingerprint,
                                                     require_njy=False))
        service = Adv("AA", manufacturer_data={},
                      service_uuids=["000001ff-3c17-d293-8e48-14fe2e4da212"])
        self.assertTrue(group.is_watch_advertisement(service))


if __name__ == "__main__":
    unittest.main()