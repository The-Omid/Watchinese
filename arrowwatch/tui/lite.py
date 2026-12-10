"""Zero-dependency console for Termux/Android tmux and minimal terminals.

The Textual app in ``arrowwatch/tui/app.py`` is the desktop console. This file
is the stdlib-only fallback used by ``watchinese tui --lite`` and by the
single-file build from ``tools/build_phone.py``:

* no Textual, no bleak and no curses imports at module scope,
* plain ASCII output sized to the terminal (40x14 works),
* keys are read with ``termios`` on POSIX or ``msvcrt`` on Windows,
* the app logic is pure, so tests drive ``handle_key``/``render`` directly.

Android has no BLE API for Termux, so the phone build is offline-first: use
``--simulate FILE``, the replay screen, or the PC bridge
(``docs/11-interface-hooks-and-pc-bridge.md``). Setup is in
``docs/12-android-tmux.md``.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import sys
import time
from collections import deque
from datetime import datetime
from typing import Callable

from .. import bridge as bridge_proto
from .. import config as config_mod
from .. import decoders, events, njy, safety, simulator
from ..session import BleTransport, Session, SessionState
from .text import bars, pad, short

APP_TYPES = ((1, "in-call"), (2, "missed"), (3, "SMS"), (7, "QQ"),
             (9, "WeChat"), (10, "WhatsApp"), (11, "Gmail"), (15, "Twitter"),
             (16, "Facebook"), (17, "Messenger"), (20, "KakaoTalk"))

HELP_TEXT = """\
WATCHINESE LITE - zero-dependency console
Runs with the Python standard library only. No pip packages, no Textual.

GLOBAL KEYS
  q  quit                     ?  this help
  g  dashboard                Esc  back to the dashboard
  d  connect (needs bleak)    y  sync 105 + 95/96/107
  i  device info (72/62/60/102)   f  find watch (explicit alert)
  n  notifications (cmd 11)   h  health
  p  protocol inspector       r  replay a JSONL capture
  x  blocked commands

SCROLLING
  Up/Down, PgUp/PgDn, Home/End scroll the current screen.

NOTIFICATIONS (n)
  Tab moves between Title, Body and App type.
  Up/Down changes the app type. Enter sends. Body is capped at 120 UTF-8
  bytes. The preview shows the exact cmd-11 frame. Without a link it says
  NOT SENT and still prints the frame; it never pretends the watch acted.

REPLAY (r)
  Type a path, Enter loads the capture and publishes its events (no BLE).
  The bundled demo is connect.jsonl next to the phone binary.

PHONE / PC BRIDGE (real watch from the phone)
  Termux cannot reach Android's BLE stack. BLE stays on the PC; the phone
  talks to it over the LAN.

  On the PC:
    watchinese bridge --listen 0.0.0.0:8765 --token SECRET --allow-find --poll 30
  On the phone:
    watchinese tui --lite --bridge <PC-IP>:8765 --bridge-token SECRET

  The phone then receives live events (health 105, battery, firmware, button
  pushes) and can send notifications (n) and find-watch (f). Reads (y/i) are
  restricted to the bridge's read-only allowlist. The token is sent in clear
  text over TCP; use a trusted LAN or an SSH tunnel.
  --simulate FILE still works with no PC and no watch.

SAFETY
  cmd 200/201/202 (dial/contact transfer) and firmware writes are refused by
  the core guard before any byte is queued. Find-watch is opt-in (f).

DOCS
  docs/12-android-tmux.md            phone build and tmux setup
  docs/06-njy-protocol.md            wire format and builders
  docs/09-capabilities.md            wired / partial / blocked matrix
  docs/05-roadmap-and-risks.md       the firmware brick-risk gate
"""

BLOCKED_TEXT = """\
BLOCKED BY POLICY

  cmd 200  OTA_START   begins a firmware/dial/contact transfer
  cmd 201  OTA_DATA    writes 220-byte transfer chunks
  cmd 202  OTA_END     commits the transfer

  The image/type format is not reversed and a failed commit can leave the
  watch unbootable. Firmware update for this branch is a Realtek DFU path,
  not an NJY frame, and it is also blocked.

  What would change this: a captured transfer, the type field, a verified
  recovery path and a recovery image. Until then safety.assert_safe_command
  raises BlockedCommand before the transport sees a byte.

  Read-only alternatives: info 72/60-63, health 74/75/79/80/95/96/107,
  config 102, alarms 90.

  See docs/05-roadmap-and-risks.md.
"""

KEYBARS = {
    "dashboard": "d connect  y sync  i info  f find  n notes  h health  "
                 "p inspect  r replay  x blocked  ? help  q quit",
    "notifications": "Tab field  Up/Down type  Enter send  Esc back",
    "health": "y refresh 105/95/96/107  e ECG start  E ECG stop  Esc back",
    "inspector": "Up/Down scroll  c clear  Esc back  ? help  q quit",
    "replay": "type a path  Enter load+publish  Esc back",
    "help": "Up/Down scroll  Esc back  q quit",
    "blocked": "Esc back  q quit  ? help",
}

def _initial_state() -> dict:
    return {
        "link": "DISCONNECTED",
        "watch": "-",
        "address": "-",
        "product": "-",
        "battery": None,
        "firmware": "-",
        "tx": 0,
        "rx": 0,
        "clock": datetime.now().strftime("%H:%M:%S"),
        "health": {},
        "handshake": [],
        "device_config": None,
    }


def _stamp(ts: float) -> str:
    try:
        return datetime.fromtimestamp(ts).strftime("%H:%M:%S")
    except (OverflowError, OSError, ValueError):
        return "--:--:--"


class LiteApp:
    """Screen state, key handling and rendering with no terminal dependency."""

    def __init__(self, *, session: Session | None = None,
                 bus: events.EventBus | None = None, simulated: bool = False,
                 submit: Callable | None = None,
                 clock: Callable[[], str] | None = None,
                 bridge: str | None = None,
                 bridge_token: str | None = None) -> None:
        self.session = session
        self.bus = bus
        self.simulated = simulated
        self.submit = submit
        self.clock = clock or (lambda: datetime.now().strftime("%H:%M:%S"))
        self.bridge_target = bridge
        self.bridge_token = bridge_token
        self.bridge_state = "OFF"           # OFF / CONNECTING / UP / RETRY
        self._bridge_closing = False
        self._bridge_writer = None
        self._bridge_out: asyncio.Queue | None = None
        self._bridge_loop: asyncio.AbstractEventLoop | None = None
        self.day_samples: dict[int, list] = {}
        self.state = _initial_state()
        if session is not None:
            self.state["link"] = session.state.value
        self.frames: list[dict] = []
        self.decoded: list[dict] = []
        self.notification_history: list[dict] = []
        self.history: dict[int, bytes] = {}
        self.ecg_samples: list[int] = []
        self.notes: deque[str] = deque(maxlen=300)
        self.screen = "dashboard"
        self.scroll = 0
        self.focus = "body"
        self.title_input = ""
        self.body_input = ""
        self.type_index = 2                 # SMS (3)
        self.replay_path = self._default_capture()
        self.dirty = True
        self.quit = False
        if bus is not None:
            bus.subscribe(self.on_event)

    # --- lifecycle -----------------------------------------------------
    @staticmethod
    def _default_capture() -> str:
        for candidate in ("connect.jsonl", "tests/data/connect.jsonl"):
            if os.path.isfile(candidate):
                return candidate
        return "tests/data/connect.jsonl"

    def close(self) -> None:
        self._bridge_closing = True
        loop, writer = self._bridge_loop, self._bridge_writer
        if loop is not None and writer is not None:
            loop.call_soon_threadsafe(writer.close)
        if self.bus is not None:
            self.bus.unsubscribe(self.on_event)

    def note(self, text: str) -> None:
        self.notes.append(str(text))
        self.dirty = True

    def tick(self) -> None:
        self.state["clock"] = self.clock()
        self.dirty = True

    # --- event reducer (mirrors the Textual app) -----------------------
    def on_event(self, event: events.Event) -> None:
        state = self.state
        if isinstance(event, events.StateChanged):
            state["link"] = event.new
        elif isinstance(event, events.Connected):
            state["watch"] = event.name or "AR415PRO"
            state["address"] = event.address or "-"
        elif isinstance(event, events.Disconnected):
            state["link"] = "DISCONNECTED"
            if event.reason:
                self.note(f"link lost: {event.reason}")
        elif isinstance(event, events.FrameEvent):
            if event.direction == "tx":
                state["tx"] += 1
            else:
                state["rx"] += 1
            self.frames.append({"ts": event.ts, "direction": event.direction,
                                "cmd": event.command, "name": event.name,
                                "raw": event.raw_hex,
                                "checksum_ok": event.checksum_ok})
            del self.frames[:-500]
        elif isinstance(event, events.Decoded):
            data = event.data
            self.decoded.append(data)
            del self.decoded[:-200]
            if event.command == njy.CMD_FIRMWARE and data.get("text"):
                state["firmware"] = data["text"]
            elif event.command == njy.CMD_PRODUCT_ID and data.get("text"):
                state["product"] = data["text"]
            elif event.command == njy.CMD_BATTERY and data.get("battery") is not None:
                state["battery"] = data["battery"]
            elif event.command == njy.CMD_BAND_CONFIG:
                state["device_config"] = data.get("config")
            elif event.command == njy.CMD_SYNC_REQUEST:
                live = data.get("live") or {}
                if live.get("heart_rate"):
                    state["health"]["heart_rate"] = live["heart_rate"]
                if live.get("spo2"):
                    state["health"]["spo2"] = live["spo2"]
                if live.get("systolic") or live.get("diastolic"):
                    state["health"]["blood_pressure"] = {
                        "systolic": live.get("systolic"),
                        "diastolic": live.get("diastolic")}
                if live.get("ecg_value"):
                    state["health"]["ecg"] = {"status": "snapshot",
                                              "value": live["ecg_value"]}
        elif isinstance(event, events.HealthPush):
            state["health"][event.metric] = event.sample
            if event.metric == "ecg":
                value = event.sample.get("value")
                if isinstance(value, int):
                    self.ecg_samples.append(value)
                    del self.ecg_samples[:-400]
        elif isinstance(event, events.NotificationSent):
            self.notification_history.append({
                "ts": event.ts, "title": event.title, "body": event.body,
                "app_type": event.app_type, "wire_id": event.wire_id})
            del self.notification_history[:-100]
        elif isinstance(event, events.ErrorEvent):
            self.note(event.message)
        self.dirty = True

    # --- PC bridge client (phone -> PC BLE) -----------------------------
    @property
    def bridge_available(self) -> bool:
        return self.bridge_state == "UP"

    def bridge_send(self, obj: dict) -> bool:
        if not self.bridge_available:
            return False
        self._run(self._bridge_put(dict(obj)))
        return True

    async def _bridge_put(self, obj: dict) -> None:
        if self._bridge_out is not None:
            await self._bridge_out.put(obj)

    def _bridge_start(self) -> None:
        if not self.bridge_target:
            return
        self.bridge_state = "CONNECTING"
        self._run(self._bridge_worker())

    async def _bridge_worker(self) -> None:
        host, port = bridge_proto.parse_listen(self.bridge_target)
        self._bridge_loop = asyncio.get_running_loop()
        backoff = 1.0
        while not self._bridge_closing:
            try:
                reader, writer = await asyncio.open_connection(host, port)
            except Exception as exc:
                self.bridge_state = "RETRY"
                self.note(f"bridge {host}:{port} unavailable: {exc}")
                await asyncio.sleep(backoff)
                backoff = min(30.0, backoff * 2)
                continue
            backoff = 1.0
            self._bridge_writer = writer
            out: asyncio.Queue = asyncio.Queue()
            self._bridge_out = out
            pump = asyncio.create_task(self._bridge_pump(writer, out))
            self.bridge_state = "UP"
            self.dirty = True
            self.note(f"bridge {host}:{port} connected (BLE runs on the PC)")
            try:
                if self.bridge_token:
                    writer.write((json.dumps({
                        "type": "hello", "token": self.bridge_token}) +
                        "\n").encode("utf-8"))
                    await writer.drain()
                while not self._bridge_closing:
                    line = await reader.readline()
                    if not line:
                        break
                    self._bridge_line(line)
            except asyncio.IncompleteReadError as exc:
                self.note(f"bridge closed: {exc}")
            except Exception as exc:
                self.note(f"bridge lost: {exc}")
            finally:
                pump.cancel()
                writer.close()
                try:
                    await writer.wait_closed()
                except Exception:
                    pass
                self._bridge_writer = None
                self._bridge_out = None
                if not self._bridge_closing:
                    self.bridge_state = "RETRY"
                    self.dirty = True
            if not self._bridge_closing:
                self.note("bridge disconnected; retrying")
                await asyncio.sleep(backoff)

    @staticmethod
    async def _bridge_pump(writer, out) -> None:
        while True:
            obj = await out.get()
            try:
                writer.write((json.dumps(obj, ensure_ascii=False) +
                              "\n").encode("utf-8"))
                await writer.drain()
            except Exception:
                return

    def _bridge_line(self, line: bytes) -> None:
        try:
            obj = json.loads(line.decode("utf-8", "replace"))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            self.note(f"bridge: bad line: {exc}")
            return
        if not isinstance(obj, dict):
            return
        kind = obj.get("type")
        if kind == "event":
            self._apply_bridge_event(obj)
        elif kind == "hello":
            self.note("bridge: authenticated" if obj.get("auth")
                      else "bridge: hello")
        elif kind == "result":
            action = obj.get("action") or "request"
            if obj.get("ok"):
                self.note(f"bridge: {action} ok")
            else:
                self.note(f"bridge: {action} failed: {obj.get('error')}")
        elif kind in ("pong", "status"):
            self.note(f"bridge: {kind}")
        elif kind == "error":
            message = str(obj.get("error"))
            self.note(f"bridge: {message}")
            if "bad token" in message:
                # The token comes from argv/config; retrying cannot fix it.
                self._bridge_closing = True
                self.bridge_state = "ERROR"
                self.dirty = True

    def _apply_bridge_event(self, obj: dict) -> None:
        kind = str(obj.get("kind") or "")
        data = obj.get("data") if isinstance(obj.get("data"), dict) else {}
        try:
            ts = float(obj.get("ts") or time.time())
        except (TypeError, ValueError):
            ts = time.time()
        command = obj.get("command")
        raw = str(obj.get("raw_hex") or "")
        if raw and isinstance(command, int):
            self.frames.append({
                "ts": ts, "direction": "rx", "cmd": command,
                "name": str(obj.get("name") or ""), "raw": raw,
                "checksum_ok": True})
            del self.frames[:-500]
        state = self.state
        health = state["health"]
        if kind == "link.connected":
            state["watch"] = data.get("name") or state["watch"]
            state["address"] = data.get("address") or state["address"]
            self.note("PC link connected")
        elif kind == "link.disconnected":
            state["link"] = "DISCONNECTED"
            self.note("PC link lost: " + str(data.get("reason") or ""))
        elif kind == "link.state":
            state["link"] = str(data.get("new") or state["link"])
        elif kind == "link.error":
            self.note("PC link error: " + str(data.get("message") or ""))
        elif kind == "device.battery":
            if data.get("percent") is not None:
                state["battery"] = data["percent"]
        elif kind == "device.product":
            state["product"] = data.get("product") or state["product"]
        elif kind == "device.firmware":
            state["firmware"] = data.get("text") or state["firmware"]
        elif kind == "device.ui_version":
            state["ui_version"] = data.get("text")
        elif kind == "device.config":
            state["device_config"] = data
        elif kind == "health.live":
            if data.get("heart_rate"):
                health["heart_rate"] = data["heart_rate"]
            if data.get("spo2"):
                health["spo2"] = data["spo2"]
            if data.get("systolic") or data.get("diastolic"):
                health["blood_pressure"] = {
                    "systolic": data.get("systolic"),
                    "diastolic": data.get("diastolic")}
            if data.get("ecg_value"):
                health["ecg"] = {"status": "snapshot",
                                 "value": data["ecg_value"]}
        elif kind == "health.heart_rate":
            if data.get("heart_rate") is not None:
                health["heart_rate"] = data["heart_rate"]
        elif kind == "health.spo2":
            if data.get("spo2") is not None:
                health["spo2"] = data["spo2"]
        elif kind == "health.blood_pressure":
            health["blood_pressure"] = {
                "systolic": data.get("systolic"),
                "diastolic": data.get("diastolic")}
        elif kind == "health.ecg":
            health["ecg"] = {"status": data.get("status"),
                             "value": data.get("value")}
            if isinstance(data.get("value"), int):
                self.ecg_samples.append(data["value"])
                del self.ecg_samples[:-400]
        elif kind in ("health.heart_rate_day", "health.spo2_day",
                      "health.blood_pressure_day"):
            cmd = {"health.heart_rate_day": njy.CMD_HR_DAY,
                   "health.spo2_day": njy.CMD_SPO2_DAY,
                   "health.blood_pressure_day": njy.CMD_BP_DAY}[kind]
            self.day_samples[cmd] = list(data.get("samples") or [])
        elif kind == "pc.notification_sent":
            app_type = int(data.get("app_type") or 3)
            self.notification_history.append({
                "ts": ts, "title": str(data.get("title") or ""),
                "body": str(data.get("body") or ""), "app_type": app_type,
                "wire_id": njy.translate_message_id(app_type)})
            del self.notification_history[:-100]
            self.note("notification: SENT (via bridge)")
        elif kind.startswith("watch."):
            self.note(f"watch: {kind.split('.', 1)[1]} {json.dumps(data)}")
        elif kind:
            self.note(f"bridge event {kind} {short(json.dumps(data), 100)}")
        self.dirty = True

    # --- key handling ---------------------------------------------------
    def _open(self, name: str) -> None:
        self.screen = name
        self.scroll = 0
        self.dirty = True

    def handle_key(self, key: str) -> bool:
        """Apply one key. Returns False when the app should quit."""
        if key in ("CTRL-C", "CTRL-D"):
            return False
        if key == "ESC" and self.screen != "dashboard":
            self._open("dashboard")
            return True

        if self.screen in ("notifications", "replay"):
            self._input_key(key)
            return True

        if key in ("UP", "DOWN", "PGUP", "PGDN", "HOME", "END"):
            self._scroll(key)
            return True

        if key in ("e", "E") and self.screen == "health":
            self._ecg(key == "e")
            return True

        action = {
            "q": self._quit,
            "?": lambda: self._open("help"),
            "g": lambda: self._open("dashboard"),
            "x": lambda: self._open("blocked"),
            "p": lambda: self._open("inspector"),
            "r": lambda: self._open("replay"),
            "n": lambda: self._open("notifications"),
            "h": lambda: self._open("health"),
            "d": self._connect,
            "y": self._sync,
            "i": self._device_info,
            "f": self._find,
        }.get(key)
        if action is not None:
            action()
        return True

    def _quit(self) -> None:
        self.quit = True

    def _scroll(self, key: str) -> None:
        step = 1
        if key == "PGUP":
            step, key = 10, "UP"
        elif key == "PGDN":
            step, key = 10, "DOWN"
        elif key == "HOME":
            self.scroll = 0
            self.dirty = True
            return
        elif key == "END":
            self.scroll = 10 ** 6
            self.dirty = True
            return
        self.scroll = max(0, self.scroll + (step if key == "DOWN" else -step))
        self.dirty = True

    def _input_key(self, key: str) -> None:
        if key == "BACKSPACE":
            if self.screen == "replay":
                self.replay_path = self.replay_path[:-1]
            elif self.focus == "title":
                self.title_input = self.title_input[:-1]
            elif self.focus == "body":
                self.body_input = self.body_input[:-1]
        elif key == "TAB" and self.screen == "notifications":
            order = ("title", "body", "type")
            self.focus = order[(order.index(self.focus) + 1) % len(order)]
        elif key == "ENTER":
            if self.screen == "notifications":
                self._send_notification()
            else:
                self._replay()
        elif key in ("UP", "DOWN") and self.screen == "notifications" \
                and self.focus == "type":
            step = 1 if key == "DOWN" else -1
            self.type_index = (self.type_index + step) % len(APP_TYPES)
        elif key in ("UP", "DOWN", "PGUP", "PGDN", "HOME", "END"):
            self._scroll(key)
        elif len(key) == 1 and ord(key) >= 32:
            if self.screen == "replay":
                self.replay_path += key
            elif self.focus == "title":
                self.title_input += key
            elif self.focus == "body":
                self.body_input += key
        self.dirty = True

    # --- actions --------------------------------------------------------
    def _local_ready(self) -> bool:
        return (self.session is not None
                and self.session.state is SessionState.READY)

    def _no_link(self) -> None:
        if self.bridge_target:
            self.note(f"no link: bridge is {self.bridge_state}; "
                      "BLE runs on the PC")
        else:
            self.note("no link: run the PC bridge and pass --bridge HOST:PORT, "
                      "or use --simulate FILE (Termux has no BLE)")

    def _run(self, coro) -> None:
        if self.submit is None:
            coro.close()
            self.note("no event loop running")
            return
        self.submit(coro)

    def _bridge_read(self, commands) -> None:
        for command in commands:
            self.bridge_send({"type": "read", "command": command})
        self.note("bridge: requested read-only " +
                  ", ".join(str(command) for command in commands))

    def _connect(self) -> None:
        if self.session is not None:
            self.note("connecting...")
            self._run(self._connect_worker())
        elif self.bridge_available:
            self.bridge_send({"type": "status"})
            self.note("bridge is UP; BLE runs on the PC")
        else:
            self._no_link()

    async def _connect_worker(self) -> None:
        try:
            steps = await self.session.connect()
            self.state["handshake"] = [s.as_dict() for s in steps]
            failed = [s.step for s in steps if not s.ok]
            text = f"{len(steps) - len(failed)}/{len(steps)} handshake steps"
            if failed:
                text += " (no reply: " + ", ".join(failed) + ")"
            self.note(text)
            for cmd in (njy.CMD_BATTERY, njy.CMD_SYNC_REQUEST):
                try:
                    await self.session.request(cmd, timeout=2.0)
                except Exception:
                    pass
        except Exception as exc:
            self.note(f"connect failed: {exc}")

    def _sync(self) -> None:
        if self._local_ready():
            self._run(self._sync_worker())
        elif self.bridge_available:
            self._bridge_read((njy.CMD_SYNC_REQUEST, njy.CMD_HR_DAY,
                               njy.CMD_SPO2_DAY, njy.CMD_BP_DAY))
        else:
            self._no_link()

    async def _sync_worker(self) -> None:
        jobs = ((njy.CMD_SYNC_REQUEST, "live 105"),
                (njy.CMD_HR_DAY, "HR day 95"),
                (njy.CMD_SPO2_DAY, "SpO2 day 96"),
                (njy.CMD_BP_DAY, "BP day 107"))
        for cmd, label in jobs:
            try:
                frame = await self.session.request(cmd, timeout=3.0)
                if cmd in (njy.CMD_HR_DAY, njy.CMD_SPO2_DAY, njy.CMD_BP_DAY):
                    self.history[cmd] = frame.payload
                self.note(f"{label}: {len(frame.payload)} B")
            except Exception as exc:
                self.note(f"{label}: {exc}")

    def _device_info(self) -> None:
        if self._local_ready():
            self._run(self._device_info_worker())
        elif self.bridge_available:
            self._bridge_read((njy.CMD_BATTERY, njy.CMD_FIRMWARE,
                               njy.CMD_PRODUCT_ID, njy.CMD_BAND_CONFIG))
        else:
            self._no_link()

    async def _device_info_worker(self) -> None:
        jobs = ((njy.CMD_BATTERY, "battery"), (njy.CMD_FIRMWARE, "firmware"),
                (njy.CMD_PRODUCT_ID, "product"),
                (njy.CMD_BAND_CONFIG, "config"))
        read = 0
        for cmd, label in jobs:
            try:
                await self.session.request(cmd, timeout=3.0)
                read += 1
            except Exception as exc:
                self.note(f"{label}: {exc}")
        self.note(f"device info refreshed ({read}/4 read-only queries)")

    def _find(self) -> None:
        if self._local_ready():
            self._run(self._find_worker())
        elif self.bridge_available:
            self.bridge_send({"type": "find", "seconds": 2.0, "on": True})
            self.note("bridge: find-watch requested (PC needs --allow-find)")
        else:
            self._no_link()

    async def _find_worker(self) -> None:
        on = njy.make_find_watch(True)
        off = njy.make_find_watch(False)
        safety.assert_safe_command(njy.parse(on).command)
        safety.assert_safe_command(njy.parse(off).command)
        try:
            await self.session.write_frame(on)
            self.note(f"find-watch ON {on.hex()} (2 s)")
            await _sleep(2.0)
            await self.session.write_frame(off)
            self.note(f"find-watch OFF {off.hex()}")
        except Exception as exc:
            self.note(f"find failed: {exc}")

    # --- notifications --------------------------------------------------
    def _notification_frame(self) -> tuple[bytes | None, str]:
        app_type = APP_TYPES[self.type_index][0]
        try:
            return njy.make_notification(app_type, self.title_input,
                                         self.body_input), ""
        except ValueError as exc:
            return None, str(exc)

    def _send_notification(self) -> None:
        packet, error = self._notification_frame()
        if packet is None:
            self.note(error)
            return
        frame = njy.parse(packet)
        safety.assert_safe_command(frame.command)
        app_type = APP_TYPES[self.type_index][0]
        if self._local_ready():
            self._run(self._send_worker(
                packet, app_type, self.title_input, self.body_input))
            return
        if self.bridge_available:
            self.bridge_send({"type": "notify", "title": self.title_input,
                              "body": self.body_input, "app_type": app_type})
            self.note(f"notification: queued to bridge {packet.hex()}")
            return
        self.note(f"notification: NOT SENT (no link) {packet.hex()}")

    async def _send_worker(self, packet: bytes, app_type: int,
                           title: str, body: str) -> None:
        frame = njy.parse(packet)
        safety.assert_safe_command(frame.command)
        try:
            await self.session.write_frame(packet)
        except Exception as exc:
            self.note(f"notification: NOT SENT ({exc}) {packet.hex()}")
            return
        self.on_event(events.NotificationSent(
            ts=time.time(), title=title, body=body, app_type=app_type,
            wire_id=frame.payload[0], frame_hex=packet.hex()))
        self.note(f"notification: SENT {packet.hex()}")

    # --- ECG ------------------------------------------------------------
    def _ecg(self, start: bool) -> None:
        if self._local_ready():
            self._run(self._ecg_worker(start))
        elif self.bridge_available:
            self.note("ECG start/stop is a write; the bridge relays read-only "
                      "commands. Run it on the PC.")
        else:
            self._no_link()

    async def _ecg_worker(self, start: bool) -> None:
        packet = njy.build(29, bytes([1 if start else 0, 1]), njy.CTRL_WRITE)
        safety.assert_safe_command(29)
        try:
            await self.session.write_frame(packet)
            self.note(("ECG start" if start else "ECG stop") + f" sent {packet.hex()}")
        except Exception as exc:
            self.note(f"ECG failed: {exc}")

    # --- replay ---------------------------------------------------------
    def _replay(self) -> None:
        try:
            entries = simulator.load_capture(self.replay_path)
        except (OSError, ValueError) as exc:
            self.note(f"replay: {exc}")
            return
        count = 0
        for event in simulator.replay_events(entries, include_tx=True):
            self.on_event(event)
            count += 1
        self.note(f"replayed {len(entries)} line(s), {count} event(s); no BLE")
        self.scroll = max(0, len(self.frames) - 8)

    # --- rendering ------------------------------------------------------
    def _status_line(self) -> str:
        state = self.state
        sim = "SIM " if self.simulated else ""
        bridge = (f" | bridge {self.bridge_state}"
                  if self.bridge_target else "")
        return (f"WATCHINESE {sim}| {state['link']:<12} | "
                f"{short(state['watch'], 20):<20} | {state['clock']} | "
                f"TX {state['tx']} RX {state['rx']}{bridge}")

    def render(self, width: int, height: int) -> list[str]:
        """Exactly ``height`` lines of ``width`` display columns."""
        width = max(20, int(width))
        height = max(8, int(height))
        body_h = height - 3
        body = self._screen_lines(width, body_h)
        if len(body) < body_h:
            body += [""] * (body_h - len(body))
        note = self.notes[-1] if self.notes else ""
        rows = [self._status_line(), *body[:body_h],
                ("> " + note) if note else "", self._keybar()]
        rows = [pad(row, width) for row in rows[:height]]
        rows += [pad("", width) for _ in range(height - len(rows))]
        return rows

    def _keybar(self) -> str:
        if self.screen == "notifications":
            return KEYBARS["notifications"]
        return KEYBARS.get(self.screen, KEYBARS["dashboard"])

    def _screen_lines(self, width: int, height: int) -> list[str]:
        if self.screen == "help":
            return self._window(HELP_TEXT.splitlines(), height)
        if self.screen == "blocked":
            return self._window(BLOCKED_TEXT.splitlines(), height)
        if self.screen == "notifications":
            return self._notification_lines(width, height)
        if self.screen == "health":
            return self._window(self._health_lines(), height)
        if self.screen == "inspector":
            return self._window(self._inspector_lines(), height)
        if self.screen == "replay":
            return self._window(self._replay_lines(), height)
        return self._window(self._dashboard_lines(), height)

    def _window(self, lines: list[str], height: int) -> list[str]:
        if len(lines) <= height:
            self.scroll = 0
            return list(lines)
        self.scroll = max(0, min(self.scroll, len(lines) - height))
        return lines[self.scroll:self.scroll + height]

    def _dashboard_lines(self) -> list[str]:
        s = self.state
        handshake = s.get("handshake") or []
        if handshake:
            ok = sum(1 for step in handshake if step.get("ok"))
            failed = [step["step"] for step in handshake if not step.get("ok")]
            hs = f"{ok}/{len(handshake)} ok"
            if failed:
                hs += " (no reply: " + ", ".join(failed) + ")"
        else:
            hs = "-"
        battery = s["battery"]
        health = s.get("health") or {}
        bp = health.get("blood_pressure") or {}
        ecg = health.get("ecg") or {}
        lines = [
            "IDENTITY",
            f"  name     {s['watch']}",
            f"  address  {s['address']}",
            f"  firmware {s['firmware']}",
            f"  product  {s['product']}",
            f"  battery  {'--' if battery is None else str(battery) + '%'}",
            "LINK",
            f"  state    {s['link']}   handshake {hs}",
            f"  bridge   {self.bridge_state}"
            + (f"  {self.bridge_target}" if self.bridge_target else ""),
            "  guard    SAFE (OTA 200/201/202 blocked)",
            f"  frames   {s['tx']} tx / {s['rx']} rx",
            "HEALTH",
            f"  HR {health.get('heart_rate', '--')} bpm  "
            f"SpO2 {health.get('spo2', '--')} %  "
            f"BP {bp.get('systolic', '--')}/{bp.get('diastolic', '--')}  "
            f"ECG {ecg.get('status', '--')} {ecg.get('value', '')}",
            "RECENT FRAMES",
        ]
        if not self.frames:
            lines.append("  none yet - press r and replay a capture")
        else:
            for entry in self.frames[-5:]:
                flag = "" if entry["checksum_ok"] else " BAD-CHECKSUM"
                lines.append(f"  {_stamp(entry['ts'])} {entry['direction'].upper()} "
                             f"{entry['name']:<14} cmd={entry['cmd']:<3} "
                             f"{short(entry['raw'], 32)}{flag}")
        lines += [
            "",
            "QUICK ACTIONS",
            "  d connect  y sync  i device info  f find watch",
            "  n notifications  h health  p inspector  r replay",
            "  ? help  x blocked commands  q quit",
            "",
            "Termux has no BLE API: press r to replay, or run the PC bridge",
            "for live events (docs/11-interface-hooks-and-pc-bridge.md).",
        ]
        return lines

    def _notification_lines(self, width: int, height: int) -> list[str]:
        app_type, name = APP_TYPES[self.type_index]
        wire = njy.translate_message_id(app_type)
        marker = lambda field: ">" if self.focus == field else " "  # noqa: E731
        frame, error = self._notification_frame()
        size = len(self.body_input.encode("utf-8"))
        lines = [
            "NOTIFICATIONS (cmd 11)",
            f"{marker('title')} Title:   {self.title_input or '(optional)'}",
            f"{marker('body')} Body:    {self.body_input or '(required)'}",
            f"{marker('type')} Type:    {name} (app {app_type} -> wire {wire})",
            f"  body size {size}/120 UTF-8 bytes"
            + ("  OVER LIMIT" if size > 120 else ""),
            "",
        ]
        if frame is None:
            lines += ["  FRAME: not built", f"  {error}"]
        else:
            parsed = njy.parse(frame)
            lines += [
                f"  FRAME {frame.hex()}",
                f"  wire id {parsed.payload[0]}  title {parsed.payload[1]} B  "
                f"body {parsed.payload[2]} B",
            ]
        lines += ["", "SESSION HISTORY"]
        if not self.notification_history:
            lines.append("  no notifications sent this session")
        else:
            for item in self.notification_history[-6:]:
                lines.append(f"  {_stamp(item['ts'])} type {item['app_type']:>2} -> "
                             f"wire {item['wire_id']:>2}  "
                             f"{short(item['title'], 16)} | "
                             f"{short(item['body'], 24)}")
        lines += ["", "Tab field  Up/Down type  Enter send  Esc back"]
        return lines

    def _health_lines(self) -> list[str]:
        health = self.state.get("health") or {}
        bp = health.get("blood_pressure") or {}
        ecg = health.get("ecg") or {}
        lines = [
            "HEALTH",
            f"  heart rate {health.get('heart_rate', '--')} bpm",
            f"  SpO2       {health.get('spo2', '--')} %",
            f"  blood pres {bp.get('systolic', '--')}/{bp.get('diastolic', '--')}",
            f"  ECG        {ecg.get('status', '--')} {ecg.get('value', '')}",
            "",
            "  y  refresh the live block (105) and day histories (95/96/107)",
            "  e  start ECG (29)   E  stop ECG",
            "",
            "DAY HISTORIES",
        ]
        found = False
        for cmd, label in ((njy.CMD_HR_DAY, "HR"),
                           (njy.CMD_SPO2_DAY, "SpO2"),
                           (njy.CMD_BP_DAY, "BP")):
            samples = self.day_samples.get(cmd)
            if not samples and self.history.get(cmd):
                samples = decoders.day_samples(cmd, self.history[cmd])
            if not samples:
                continue
            found = True
            if cmd == njy.CMD_BP_DAY:
                values = [sample.get("systolic", 0) for sample in samples]
            elif cmd == njy.CMD_HR_DAY:
                values = [sample.get("heart_rate", 0) for sample in samples]
            else:
                values = [sample.get("spo2", 0) for sample in samples]
            if values:
                lines.append(f"  {label:<4} {bars(values, 32)}  peak {max(values)}")
            else:
                lines.append(f"  {label:<4} no non-zero slots")
        if not found:
            lines.append("  none yet - press y with a link")
        if self.ecg_samples:
            lines += ["", "ECG SAMPLES",
                      "  " + bars(self.ecg_samples, 48)]
        lines += [
            "",
            "The phone cannot start HR/SpO2/BP measurement on NJY; only ECG",
            "(29) has a start command. Enable all-day HR (98) in Settings.",
        ]
        return lines

    def _inspector_lines(self) -> list[str]:
        lines = [f"PROTOCOL INSPECTOR ({len(self.frames)} frames, "
                 f"scroll {self.scroll})", ""]
        if not self.frames:
            lines.append("  no frames yet - replay a capture (r) or connect (d)")
        else:
            for entry in self.frames:
                flag = "" if entry["checksum_ok"] else " !BAD-CK"
                lines.append(f"  {_stamp(entry['ts'])} {entry['direction'].upper()} "
                             f"{entry['name']:<14} cmd=0x{entry['cmd']:02x} "
                             f"{entry['raw']}{flag}")
        lines += ["", "LAST DECODED"]
        if self.decoded:
            lines.append(short(json.dumps(self.decoded[-1], sort_keys=True), 400))
        else:
            lines.append("  none")
        lines += ["", "c  clear  Up/Down scroll  Esc back"]
        return lines

    def _replay_lines(self) -> list[str]:
        lines = [
            "REPLAY (offline JSONL)",
            f"  path: {self.replay_path}_",
            "",
            "  Enter loads the capture and publishes its events. No BLE is used.",
            "",
        ]
        if not self.frames:
            lines.append("  Nothing replayed yet in this session.")
        else:
            lines.append(f"  {len(self.frames)} frame(s) in the inspector; "
                         "press p to browse")
            for entry in self.frames[-8:]:
                lines.append(f"  {_stamp(entry['ts'])} {entry['direction'].upper()} "
                             f"{entry['name']:<14} {entry['raw']}")
        lines += ["", "Type a path, Enter load+publish, Esc back."]
        return lines


async def _sleep(seconds: float) -> None:
    import asyncio
    await asyncio.sleep(seconds)


# --- terminal I/O ----------------------------------------------------------

class _Terminal:
    """Alt-screen ANSI surface with cbreak/raw single-key input."""

    def __init__(self) -> None:
        self._fd = None
        self._saved = None
        self._windows = os.name != "posix"

    def __enter__(self) -> "_Terminal":
        self._fd = sys.stdin.fileno()
        if not self._windows:
            import termios
            import tty
            self._saved = termios.tcgetattr(self._fd)
            tty.setcbreak(self._fd)
        else:
            self._enable_windows_vt()
        sys.stdout.write("\x1b[?1049h\x1b[?25l\x1b[2J")
        sys.stdout.flush()
        return self

    def __exit__(self, *exc_info) -> None:
        try:
            sys.stdout.write("\x1b[?25h\x1b[?1049l")
            sys.stdout.flush()
        finally:
            if self._saved is not None:
                import termios
                termios.tcsetattr(self._fd, termios.TCSADRAIN, self._saved)

    @staticmethod
    def _enable_windows_vt() -> None:
        try:
            import ctypes
            kernel32 = ctypes.windll.kernel32
            handle = kernel32.GetStdHandle(-11)
            mode = ctypes.c_uint()
            if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
                kernel32.SetConsoleMode(handle, mode.value | 0x0004)
        except Exception:
            pass

    def size(self) -> tuple[int, int]:
        size = shutil.get_terminal_size((80, 24))
        return max(20, size.columns), max(8, size.lines)

    def read_keys(self, timeout: float) -> list[str]:
        if self._windows:
            return self._read_windows(timeout)
        return self._read_posix(timeout)

    def _read_posix(self, timeout: float) -> list[str]:
        import select
        ready, _, _ = select.select([self._fd], [], [], timeout)
        if not ready:
            return []
        try:
            data = os.read(self._fd, 64)
        except OSError:
            return []
        return _decode_posix(data)

    @staticmethod
    def _read_windows(timeout: float) -> list[str]:
        import msvcrt
        deadline = time.monotonic() + timeout
        keys: list[str] = []
        while time.monotonic() < deadline:
            if not msvcrt.kbhit():
                time.sleep(0.02)
                continue
            char = msvcrt.getwch()
            if char in ("\x00", "\xe0"):
                code = msvcrt.getwch()
                name = {"H": "UP", "P": "DOWN", "K": "LEFT", "M": "RIGHT",
                        "I": "PGUP", "Q": "PGDN", "G": "HOME", "O": "END",
                        "S": "DELETE"}.get(code)
                if name:
                    keys.append(name)
            elif char in ("\r", "\n"):
                keys.append("ENTER")
            elif char in ("\x08", "\x7f"):
                keys.append("BACKSPACE")
            elif char == "\t":
                keys.append("TAB")
            elif char == "\x03":
                keys.append("CTRL-C")
            elif char == "\x1b":
                keys.append("ESC")
            else:
                keys.append(char)
        return keys

    def draw(self, lines: list[str]) -> None:
        out = ["\x1b[H"]
        for index, line in enumerate(lines):
            out.append(line)
            out.append("\x1b[K")
            if index != len(lines) - 1:
                out.append("\r\n")
        out.append("\x1b[J")
        sys.stdout.write("".join(out))
        sys.stdout.flush()


def _decode_posix(data: bytes) -> list[str]:
    keys: list[str] = []
    index = 0
    sequences = {
        b"\x1b[A": "UP", b"\x1bOA": "UP",
        b"\x1b[B": "DOWN", b"\x1bOB": "DOWN",
        b"\x1b[C": "RIGHT", b"\x1bOC": "RIGHT",
        b"\x1b[D": "LEFT", b"\x1bOD": "LEFT",
        b"\x1b[5~": "PGUP", b"\x1b[6~": "PGDN",
        b"\x1b[H": "HOME", b"\x1bOH": "HOME",
        b"\x1b[F": "END", b"\x1bOF": "END",
        b"\x1b[3~": "DELETE",
    }
    while index < len(data):
        matched = False
        for sequence, name in sequences.items():
            if data.startswith(sequence, index):
                keys.append(name)
                index += len(sequence)
                matched = True
                break
        if matched:
            continue
        byte = data[index]
        if byte == 0x1B:
            keys.append("ESC")
            index += 1
        elif byte in (10, 13):
            keys.append("ENTER")
            index += 1
        elif byte in (8, 127):
            keys.append("BACKSPACE")
            index += 1
        elif byte == 9:
            keys.append("TAB")
            index += 1
        elif byte == 3:
            keys.append("CTRL-C")
            index += 1
        elif byte < 32:
            index += 1
        else:
            length = 1
            if byte & 0xE0 == 0xC0:
                length = 2
            elif byte & 0xF0 == 0xE0:
                length = 3
            elif byte & 0xF8 == 0xF0:
                length = 4
            chunk = data[index:index + length]
            try:
                keys.append(chunk.decode("utf-8"))
            except UnicodeDecodeError:
                pass
            index += length
    return keys


def _run_terminal(app: LiteApp) -> int:
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        print("watchinese --lite needs an interactive terminal; run it inside "
              "tmux.", file=sys.stderr)
        return 1
    terminal = _Terminal()
    last_tick = 0.0
    with terminal:
        app.dirty = True
        try:
            while not app.quit:
                for key in terminal.read_keys(0.2):
                    if not app.handle_key(key):
                        app.quit = True
                        break
                now = time.monotonic()
                if now - last_tick >= 1.0:
                    app.tick()
                    last_tick = now
                if app.dirty:
                    width, height = terminal.size()
                    terminal.draw(app.render(width, height))
                    app.dirty = False
        except KeyboardInterrupt:
            pass
    return 0


class _LoopThread:
    """One asyncio loop in a daemon thread; UI submissions race-free."""

    def __init__(self) -> None:
        import asyncio
        import threading
        self.loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._run, name="watchinese-lite",
                                        daemon=True)
        self._thread.start()

    def _run(self) -> None:
        self.loop.run_forever()

    def submit(self, coro) -> None:
        import asyncio
        future = asyncio.run_coroutine_threadsafe(coro, self.loop)

        def _report(done) -> None:
            try:
                done.result()
            except Exception:
                pass

        future.add_done_callback(_report)

    def close(self) -> None:
        self.loop.call_soon_threadsafe(self.loop.stop)
        self._thread.join(timeout=2.0)


def run_lite(simulate: str | None = None, theme: str | None = None,
             animation: bool = True, cfg: config_mod.Config | None = None,
             fixed_clock: bool = False, script: str | None = None,
             bridge: str | None = None,
             bridge_token: str | None = None) -> int:
    """Launch the stdlib-only console. ``theme``/``animation`` are accepted
    for CLI compatibility; the lite UI is always plain and ASCII."""
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        print("watchinese --lite needs an interactive terminal; run it inside "
              "tmux.", file=sys.stderr)
        return 1
    cfg = cfg or config_mod.load_config()
    simulate = simulate or script
    bridge = bridge or cfg.ui.bridge
    bridge_token = bridge_token or cfg.ui.bridge_token
    bus = events.EventBus()
    session = None
    if simulate:
        entries = simulator.load_capture(simulate)
        session = Session(
            simulator.ReplayTransport(entries), bus=bus,
            clock=simulator.FixedClock() if fixed_clock else time.time)
    elif cfg.watch.address:
        session = Session(BleTransport(cfg.watch.address), bus=bus,
                          clock=simulator.FixedClock() if fixed_clock else time.time)
    app = LiteApp(session=session, bus=bus, simulated=bool(simulate),
                  bridge=bridge, bridge_token=bridge_token)
    loop = None
    try:
        if session is not None or bridge:
            loop = _LoopThread()
            app.submit = loop.submit
        if session is not None:
            if simulate:
                app.submit(app._connect_worker())
            else:
                app.note(f"BLE address {cfg.watch.address}; press d to connect")
        if bridge:
            app._bridge_start()
        if session is None and not bridge:
            app.note("offline: no watch.address, --bridge or --simulate capture")
        return _run_terminal(app)
    finally:
        app.close()
        if loop is not None:
            loop.close()