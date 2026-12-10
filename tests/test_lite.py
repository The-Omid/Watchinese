import asyncio
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from arrowwatch import events, njy, simulator  # noqa: E402
from arrowwatch.session import Session  # noqa: E402
from arrowwatch.tui import lite, text  # noqa: E402

CAPTURE = ROOT / "tests" / "data" / "connect.jsonl"


def widths(lines):
    return [text.display_width(line) for line in lines]


class TextHelperTests(unittest.TestCase):
    def test_clip_respects_display_width(self):
        self.assertEqual(text.clip("abcdef", 4), "abcd")
        self.assertEqual(text.clip("中文ab", 5), "中文a")
        self.assertEqual(text.display_width("中文ab"), 6)

    def test_pad_is_exact_width(self):
        for value in ("", "abc", "中文", "x" * 40):
            padded = text.pad(value, 10)
            self.assertEqual(text.display_width(padded), 10)

    def test_control_characters_are_removed(self):
        self.assertEqual(text.clean("a\nb\tc\x1b"), "a b c ")

    def test_bars_always_fills_width(self):
        self.assertEqual(len(text.bars([], 12)), 12)
        self.assertEqual(len(text.bars([1, 2, 3], 12)), 12)


class LiteRenderTests(unittest.TestCase):
    def test_dashboard_fits_a_phone_terminal(self):
        app = lite.LiteApp()
        lines = app.render(40, 14)
        self.assertEqual(len(lines), 14)
        self.assertTrue(all(width <= 40 for width in widths(lines)))
        joined = "\n".join(lines)
        self.assertIn("WATCHINESE", joined)
        self.assertIn("OTA 200/201/202 blocked", joined)

    def test_dashboard_fits_the_smallest_size(self):
        app = lite.LiteApp()
        lines = app.render(20, 8)
        self.assertEqual(len(lines), 8)
        self.assertTrue(all(width <= 20 for width in widths(lines)))

    def test_keys_open_and_leave_screens(self):
        app = lite.LiteApp()
        app.handle_key("?")
        self.assertEqual(app.screen, "help")
        self.assertIn("GLOBAL KEYS", "\n".join(app.render(80, 24)))
        app.handle_key("ESC")
        self.assertEqual(app.screen, "dashboard")
        app.handle_key("x")
        self.assertIn("200", "\n".join(app.render(80, 24)))
        for key, screen in (("p", "inspector"), ("r", "replay"),
                            ("n", "notifications"), ("h", "health")):
            app.handle_key(key)
            self.assertEqual(app.screen, screen, key)
            app.handle_key("ESC")

    def test_quit_key(self):
        app = lite.LiteApp()
        self.assertTrue(app.handle_key("q"))
        self.assertTrue(app.quit)
        self.assertFalse(app.handle_key("CTRL-C"))

    def test_events_update_the_dashboard(self):
        bus = events.EventBus()
        app = lite.LiteApp(bus=bus)
        bus.publish(events.Connected(address="AA:BB", name="AR415PRO"))
        bus.publish(events.StateChanged(old="CONNECTING", new="READY"))
        bus.publish(events.FrameEvent(direction="rx", raw_hex="bc3e03",
                                      command=62, control=3, name="firmware"))
        bus.publish(events.Decoded(command=62, name="firmware",
                                   data={"text": "NJ-F3W-2.0.2"}))
        bus.publish(events.Decoded(command=72, name="battery",
                                   data={"battery": 81}))
        bus.publish(events.Decoded(
            command=105, name="sync",
            data={"live": {"heart_rate": 72, "spo2": 98,
                           "systolic": 120, "diastolic": 80}}))
        self.assertEqual(app.state["link"], "READY")
        self.assertEqual(app.state["firmware"], "NJ-F3W-2.0.2")
        self.assertEqual(app.state["battery"], 81)
        self.assertEqual(app.state["health"]["heart_rate"], 72)
        rendered = "\n".join(app.render(80, 24))
        self.assertIn("NJ-F3W-2.0.2", rendered)
        self.assertIn("81%", rendered)
        self.assertIn("72 bpm", rendered)
        app.close()

    def test_notification_preview_and_offline_not_sent(self):
        app = lite.LiteApp()
        app.handle_key("n")
        for char in "hello":
            app.handle_key(char)
        self.assertEqual(app.body_input, "hello")
        rendered = "\n".join(app.render(80, 24))
        self.assertIn("FRAME bc0b", rendered)
        app.handle_key("ENTER")
        self.assertIn("NOT SENT (no link)", app.notes[-1])
        self.assertIn("bc0b", app.notes[-1])

    def test_offline_ecg_and_sync_explain_the_missing_link(self):
        app = lite.LiteApp()
        app.handle_key("h")
        app.handle_key("e")
        self.assertIn("no link", app.notes[-1])
        app.handle_key("y")
        self.assertIn("no link", app.notes[-1])

    def test_replay_loads_a_capture_without_ble(self):
        app = lite.LiteApp()
        app.handle_key("r")
        app.replay_path = str(CAPTURE)
        app.handle_key("ENTER")
        self.assertTrue(app.frames)
        self.assertIn("replayed", app.notes[-1])
        self.assertIn("no BLE", app.notes[-1])
        rendered = "\n".join(app.render(100, 30))
        self.assertIn("REPLAY", rendered)

    def test_replay_rejects_a_bad_path(self):
        app = lite.LiteApp()
        app.handle_key("r")
        app.replay_path = "does-not-exist.jsonl"
        app.handle_key("ENTER")
        self.assertIn("replay:", app.notes[-1])
        self.assertFalse(app.frames)


class LiteSessionTests(unittest.TestCase):
    def test_simulated_connect_and_notification_send(self):
        bus = events.EventBus()
        session = Session(simulator.ReplayTransport(
            simulator.load_capture(CAPTURE)),
            bus=bus, pace_ms=0, request_timeout=0.2)
        pending = []
        app = lite.LiteApp(session=session, bus=bus, simulated=True,
                           submit=pending.append)

        async def scenario():
            app.handle_key("d")
            self.assertTrue(pending)
            await pending.pop()
            self.assertEqual(app.state["link"], "READY")

            app.handle_key("n")
            for char in "hi":
                app.handle_key(char)
            app.handle_key("ENTER")
            self.assertTrue(pending)
            await pending.pop()

        try:
            asyncio.run(scenario())
        finally:
            app.close()
        self.assertTrue(app.notification_history)
        self.assertIn("SENT", app.notes[-1])


class LiteBridgeTests(unittest.TestCase):
    def test_bridge_events_feed_the_same_state(self):
        app = lite.LiteApp(bridge="192.0.2.10:8765")
        app._apply_bridge_event({"kind": "link.connected",
                                 "data": {"address": "AA:BB",
                                          "name": "AR415PRO"}})
        app._apply_bridge_event({"kind": "link.state",
                                 "data": {"new": "READY"}})
        app._apply_bridge_event({"kind": "device.firmware",
                                 "data": {"text": "NJ-F3W-2.0.2"}})
        app._apply_bridge_event({"kind": "device.battery",
                                 "data": {"percent": 77}})
        app._apply_bridge_event({
            "kind": "device.config", "command": 102,
            "raw_hex": "bc660300",
            "data": {"metric": True}})
        app._apply_bridge_event({
            "kind": "health.live",
            "data": {"heart_rate": 72, "spo2": 98,
                     "systolic": 120, "diastolic": 80}})
        app._apply_bridge_event({
            "kind": "health.heart_rate_day", "command": njy.CMD_HR_DAY,
            "data": {"samples": [{"index": 2, "heart_rate": 71}]}})
        app._apply_bridge_event({
            "kind": "pc.notification_sent",
            "data": {"title": "t", "body": "b", "app_type": 9}})
        self.assertEqual(app.state["address"], "AA:BB")
        self.assertEqual(app.state["link"], "READY")
        self.assertEqual(app.state["firmware"], "NJ-F3W-2.0.2")
        self.assertEqual(app.state["battery"], 77)
        self.assertEqual(app.state["health"]["heart_rate"], 72)
        self.assertEqual(app.day_samples[njy.CMD_HR_DAY][0]["heart_rate"], 71)
        self.assertEqual(app.notification_history[-1]["wire_id"], 4)
        self.assertEqual(app.frames[-1]["cmd"], 102)
        rendered = "\n".join(app.render(80, 24))
        self.assertIn("77%", rendered)
        self.assertIn("72 bpm", rendered)

    def test_sync_and_info_use_bridge_reads(self):
        pending = []
        app = lite.LiteApp(bridge="192.0.2.10:8765", submit=pending.append)
        app.bridge_state = "UP"
        queue = asyncio.Queue()
        app._bridge_out = queue

        async def drain():
            for coro in pending:
                await coro
            pending.clear()

        app.handle_key("y")
        asyncio.run(drain())
        app.handle_key("i")
        asyncio.run(drain())
        sent = []
        while not queue.empty():
            sent.append(queue.get_nowait())
        self.assertEqual([item["command"] for item in sent],
                         [105, 95, 96, 107, 72, 62, 60, 102])

    def test_notification_and_find_go_through_the_bridge(self):
        pending = []
        app = lite.LiteApp(bridge="192.0.2.10:8765", submit=pending.append)
        app.bridge_state = "UP"
        app._bridge_out = asyncio.Queue()

        async def drain():
            for coro in pending:
                await coro
            pending.clear()

        app.handle_key("n")
        for char in "hello":
            app.handle_key(char)
        app.handle_key("ENTER")
        asyncio.run(drain())
        item = app._bridge_out.get_nowait()
        self.assertEqual(item["type"], "notify")
        self.assertEqual((item["body"], item["app_type"]), ("hello", 3))

        app.handle_key("ESC")
        app.handle_key("f")
        asyncio.run(drain())
        item = app._bridge_out.get_nowait()
        self.assertEqual(item["type"], "find")

    def test_bridge_read_is_refused_when_down(self):
        app = lite.LiteApp(bridge="192.0.2.10:8765")
        app.handle_key("y")
        self.assertIn("no link", app.notes[-1])
        self.assertIn("bridge", app.notes[-1])


class LiteBridgeIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_worker_connects_sends_and_receives(self):
        received = asyncio.Queue()
        stop = asyncio.Event()

        async def handler(reader, writer):
            writer.write(b'{"type":"hello","ok":true,"auth":false}\n')
            await writer.drain()
            received.put_nowait(json.loads(await reader.readline()))
            writer.write(b'{"type":"event","kind":"device.battery",'
                         b'"data":{"percent":55},"ts":1.0,"command":72,'
                         b'"name":"battery","raw_hex":"bc4803"}\n')
            await writer.drain()
            await stop.wait()
            writer.close()

        server = await asyncio.start_server(handler, "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        app = lite.LiteApp(bridge=f"127.0.0.1:{port}")

        def submit(coro):
            asyncio.create_task(coro)

        app.submit = submit
        worker = asyncio.create_task(app._bridge_worker())
        try:
            for _ in range(100):
                if app.bridge_available:
                    break
                await asyncio.sleep(0.02)
            self.assertTrue(app.bridge_available)
            self.assertTrue(app.bridge_send(
                {"type": "notify", "title": "PC", "body": "hi",
                 "app_type": 3}))
            sent = await asyncio.wait_for(received.get(), 2)
            self.assertEqual(sent, {"type": "notify", "title": "PC",
                                    "body": "hi", "app_type": 3})
            for _ in range(100):
                if app.state["battery"] == 55:
                    break
                await asyncio.sleep(0.02)
            self.assertEqual(app.state["battery"], 55)
            self.assertEqual(app.frames[-1]["raw"], "bc4803")
        finally:
            stop.set()
            app.close()
            worker.cancel()
            await asyncio.gather(worker, return_exceptions=True)
            server.close()
            await server.wait_closed()


class KeyDecoderTests(unittest.TestCase):
    def test_arrows_escape_and_utf8(self):
        keys = lite._decode_posix(b"\x1b[A\x1b[Bq\xc3\xa9\x7f")
        self.assertEqual(keys, ["UP", "DOWN", "q", "é", "BACKSPACE"])

    def test_control_and_enter(self):
        self.assertEqual(lite._decode_posix(b"\r\t\x03"),
                         ["ENTER", "TAB", "CTRL-C"])


if __name__ == "__main__":
    unittest.main()