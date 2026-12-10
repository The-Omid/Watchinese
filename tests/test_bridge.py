import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from arrowwatch import bridge, decoders, events, njy, safety  # noqa: E402


def make_frame(command: int, payload: bytes):
    return njy.parse(njy.build(command, payload, njy.CTRL_SYNC))


class NormalizeTests(unittest.TestCase):
    def test_camera_shutter(self):
        frame = make_frame(njy.CMD_TAKE_PHOTO, b"\x01")
        decoded = decoders.decode_frame(frame)
        event, = bridge.normalize_decoded(decoded, ts=1.0,
                                          raw_hex=frame.raw.hex())
        self.assertEqual(event.kind, "watch.camera")
        self.assertEqual(event.data["state"], "shutter")
        self.assertEqual(event.command, 100)
        self.assertEqual(event.ts, 1.0)

    def test_find_phone_button(self):
        frame = make_frame(njy.CMD_FIND_PHONE, b"\x01")
        event, = bridge.normalize_decoded(decoders.decode_frame(frame))
        self.assertEqual(event.kind, "watch.find_phone")
        self.assertTrue(event.data["pressed"])

    def test_call_hangup(self):
        frame = make_frame(njy.CMD_PHONE_CTRL, b"\x00")
        event, = bridge.normalize_decoded(decoders.decode_frame(frame))
        self.assertEqual(event.kind, "watch.call_control")
        self.assertEqual(event.data["action"], "hang_up")

    def test_heart_rate(self):
        frame = make_frame(njy.CMD_HR, b"\x48")
        event, = bridge.normalize_decoded(decoders.decode_frame(frame))
        self.assertEqual(event.kind, "health.heart_rate")
        self.assertEqual(event.data["heart_rate"], 72)

    def test_combined_105_snapshot(self):
        payload = ((100).to_bytes(4, "little")
                   + (50).to_bytes(4, "little")
                   + (10).to_bytes(4, "little")
                   + bytes([70, 98, 120, 80, 5]))
        frame = make_frame(njy.CMD_SYNC_REQUEST, payload)
        event, = bridge.normalize_decoded(decoders.decode_frame(frame))
        self.assertEqual(event.kind, "health.live")
        self.assertEqual(event.data["steps"], 100)
        self.assertEqual(event.data["heart_rate"], 70)
        self.assertEqual(event.data["systolic"], 120)

    def test_unknown_command_is_ignored(self):
        decoded = {"command": 121, "type": "device_fun", "raw_len": 56,
                   "is_photo_video": 1, "key_is_no_time": 0}
        event, = bridge.normalize_decoded(decoded)
        self.assertEqual(event.kind, "device.functions")
        self.assertEqual(event.data["raw_len"], 56)

    def test_session_events_map_to_link_events(self):
        connected = events.Connected(address="AA", name="AR415PRO")
        event, = bridge.normalize_event(connected)
        self.assertEqual(event.kind, "link.connected")
        self.assertEqual(event.data["address"], "AA")


class RuleTests(unittest.TestCase):
    def test_rule_match_uses_event_data(self):
        rule = bridge.HookRule(on="health.heart_rate", action="log",
                               when={"heart_rate": 72})
        event = bridge.BridgeEvent("health.heart_rate",
                                   data={"heart_rate": 72})
        self.assertTrue(rule.matches(event))
        self.assertFalse(rule.matches(
            bridge.BridgeEvent("health.heart_rate", data={"heart_rate": 71})))

    def test_load_rules_validates_action(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "hooks.json"
            path.write_text(json.dumps({"hooks": [
                {"on": "*", "action": "log"}]}), encoding="utf-8")
            rules = bridge.load_rules(path)
            self.assertEqual(len(rules), 1)
            path.write_text(json.dumps({"hooks": [
                {"on": "*", "action": "rm-rf"}]}), encoding="utf-8")
            with self.assertRaises(ValueError):
                bridge.load_rules(path)

    def test_safe_frame_blocks_ota(self):
        with self.assertRaises(safety.BlockedCommand):
            bridge.safe_frame(njy.build(200, b"\x01", njy.CTRL_WRITE))


class ActionTests(unittest.IsolatedAsyncioTestCase):
    async def test_notify_is_rate_limited(self):
        sent = []
        now = [0.0]

        async def notify(title, body, app_type):
            sent.append((title, body, app_type))

        runner = bridge.ActionRunner(notify=notify, clock=lambda: now[0],
                                     notify_min_interval=10)
        rule = bridge.HookRule(on="*", action="notify",
                               params={"title": "HR", "body": "{heart_rate}"})
        event = bridge.BridgeEvent("health.heart_rate",
                                   data={"heart_rate": 72})
        first = await runner.run(rule, event)
        second = await runner.run(rule, event)
        self.assertTrue(first["ok"])
        self.assertFalse(second["ok"])
        self.assertEqual(second["error"], "rate limited")
        self.assertEqual(sent, [("HR", "72", 3)])
        now[0] = 11
        third = await runner.run(rule, event)
        self.assertTrue(third["ok"])
        self.assertEqual(len(sent), 2)

    async def test_notify_loop_guard(self):
        sent = []

        async def notify(title, body, app_type):
            sent.append(title)

        runner = bridge.ActionRunner(notify=notify)
        rule = bridge.HookRule(on="*", action="notify",
                               params={"body": "hi"})
        result = await runner.run(
            rule, bridge.BridgeEvent("pc.notification_sent"))
        self.assertFalse(result["ok"])
        self.assertIn("loop guard", result["error"])
        self.assertEqual(sent, [])

    async def test_exec_requires_allow_exec(self):
        runner = bridge.ActionRunner(allow_exec=False)
        rule = bridge.HookRule(on="*", action="exec",
                               params={"argv": [sys.executable, "-c", "print(1)"]})
        result = await runner.run(rule, bridge.BridgeEvent("test"))
        self.assertFalse(result["ok"])
        self.assertIn("--allow-exec", result["error"])

    async def test_exec_runs_without_a_shell(self):
        runner = bridge.ActionRunner(allow_exec=True)
        rule = bridge.HookRule(
            on="*", action="exec",
            params={"argv": [sys.executable, "-c", "print('bridge-ok')"]})
        result = await runner.run(rule, bridge.BridgeEvent("test"))
        self.assertTrue(result["ok"], result)
        self.assertIn("bridge-ok", result["stdout"])

    async def test_webhook_rejects_non_http(self):
        runner = bridge.ActionRunner(allow_exec=False)
        rule = bridge.HookRule(on="*", action="webhook",
                               params={"url": "file:///etc/passwd"})
        result = await runner.run(rule, bridge.BridgeEvent("test"))
        self.assertFalse(result["ok"])
        self.assertIn("http", result["error"])

    async def test_webhook_posts_event_json(self):
        calls = []

        class Response:
            status = 200
            def read(self, size=-1):
                return b'{"ok":true}'
            def __enter__(self):
                return self
            def __exit__(self, *exc):
                return False

        def opener(request, timeout=0):
            calls.append((request.full_url, request.data, timeout))
            return Response()

        runner = bridge.ActionRunner(webhook_opener=opener)
        rule = bridge.HookRule(on="*", action="webhook",
                               params={"url": "http://127.0.0.1/hook",
                                       "timeout": 3})
        result = await runner.run(
            rule, bridge.BridgeEvent("watch.camera", data={"state": "shutter"}))
        self.assertTrue(result["ok"])
        self.assertEqual(calls[0][0], "http://127.0.0.1/hook")
        self.assertIn(b"watch.camera", calls[0][1])
        self.assertEqual(calls[0][2], 3)


class ControlTests(unittest.IsolatedAsyncioTestCase):
    def test_notify_control(self):
        command = bridge.parse_control_command(
            '{"type":"notify","title":"Hi","body":"There"}')
        self.assertEqual(command["type"], "notify")
        self.assertEqual(command["app_type"], 3)

    def test_find_is_opt_in(self):
        with self.assertRaises(bridge.ControlError):
            bridge.parse_control_command('{"type":"find"}')
        command = bridge.parse_control_command('{"type":"find","seconds":1}',
                                               allow_find=True)
        self.assertEqual(command["seconds"], 1.0)

    def test_read_is_limited_to_read_only_commands(self):
        command = bridge.parse_control_command(
            '{"type":"read","command":105}')
        self.assertEqual(command["type"], "read")
        self.assertEqual(command["command"], njy.CMD_SYNC_REQUEST)
        for bad in ('{"type":"read","command":11}',     # notification write
                    '{"type":"read","command":200}',    # OTA
                    '{"type":"read","command":999}',
                    '{"type":"read"}',
                    '{"type":"read","command":105,"timeout":0}'):
            with self.subTest(bad=bad):
                with self.assertRaises(bridge.ControlError):
                    bridge.parse_control_command(bad)

    def test_day_history_commands_are_exported(self):
        payload = bytearray(96)
        payload[2] = 72
        decoded = decoders.decode_frame(
            make_frame(njy.CMD_HR_DAY, bytes(payload)))
        items = bridge.normalize_decoded(decoded, raw_hex="bc5f")
        self.assertEqual([item.kind for item in items],
                         ["health.heart_rate_day"])
        sample = items[0].data["samples"][0]
        self.assertEqual((sample["index"], sample["heart_rate"]), (2, 72))

    def test_parse_listen(self):
        self.assertEqual(bridge.parse_listen(""), ("127.0.0.1", 8765))
        self.assertEqual(bridge.parse_listen("localhost:9000"),
                         ("localhost", 9000))
        with self.assertRaises(ValueError):
            bridge.parse_listen("host:70000")

    async def test_server_relays_a_read_only_request(self):
        reads = []

        async def read(command, timeout):
            reads.append((command, timeout))

        server = bridge.BridgeServer(read=read)
        await server.start("127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        try:
            await asyncio.wait_for(reader.readline(), 2)  # hello
            writer.write(b'{"type":"read","command":105}\n')
            await writer.drain()
            result = json.loads(await asyncio.wait_for(reader.readline(), 2))
            self.assertTrue(result["ok"])
            self.assertEqual(result["action"], "read")
            self.assertEqual(reads, [(njy.CMD_SYNC_REQUEST, 5.0)])
        finally:
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass
            await server.stop()

    async def test_server_without_read_reports_no_link(self):
        server = bridge.BridgeServer()
        await server.start("127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        try:
            await asyncio.wait_for(reader.readline(), 2)  # hello
            writer.write(b'{"type":"read","command":105}\n')
            await writer.drain()
            result = json.loads(await asyncio.wait_for(reader.readline(), 2))
            self.assertFalse(result["ok"])
            self.assertIn("no watch link", result["error"])
        finally:
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass
            await server.stop()

    async def test_server_hello_notify_and_broadcast(self):
        sent = []

        async def notify(title, body, app_type):
            sent.append((title, body, app_type))

        server = bridge.BridgeServer(notify=notify, allow_find=False)
        await server.start("127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        try:
            hello = json.loads(await asyncio.wait_for(reader.readline(), 2))
            self.assertEqual(hello["type"], "hello")
            writer.write(b'{"type":"notify","title":"PC","body":"hello"}\n')
            await writer.drain()
            result = json.loads(await asyncio.wait_for(reader.readline(), 2))
            self.assertTrue(result["ok"])
            self.assertEqual(sent, [("PC", "hello", 3)])
            await server.broadcast(bridge.BridgeEvent(
                "watch.camera", data={"state": "shutter"}))
            event = json.loads(await asyncio.wait_for(reader.readline(), 2))
            self.assertEqual(event["type"], "event")
            self.assertEqual(event["kind"], "watch.camera")
        finally:
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass
            await server.stop()


if __name__ == "__main__":
    unittest.main()