"""Data screens: notifications, health, activity, settings, cards, inspector.

Every write is previewed as an exact frame hex and sent through
``common.send_packet`` (which enforces the OTA guard). When there is no link a
screen says the frame was **not sent**; it never implies the watch acted.
"""

from __future__ import annotations

import json
import time
from datetime import datetime
from pathlib import Path

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.widgets import Button, Input, Select, Static

from .. import decoders, njy, safety, simulator
from ..session import SessionState
from .common import ThemedScreen, bars, send_packet, short
from .widgets.keybar import KeyBar
from .widgets.status_bar import StatusBar

APP_TYPES = [
    ("In-call (1)", 1), ("Missed call (2)", 2), ("SMS (3)", 3),
    ("QQ (7)", 7), ("WeChat (9)", 9), ("WhatsApp (10)", 10),
    ("Gmail (11 -> 0)", 11), ("Twitter (15)", 15),
    ("Facebook (16)", 16), ("Messenger (17)", 17), ("KakaoTalk (20)", 20),
]


def _int(value: str, name: str) -> int:
    try:
        return int(value.strip())
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be an integer") from exc


class NotificationsScreen(ThemedScreen):
    BINDINGS = [Binding("escape", "app.pop_screen", "Back")]

    def compose(self) -> ComposeResult:
        yield StatusBar(id="status")
        with Vertical(id="body"):
            yield Static("COMPOSE (cmd 11)", classes="panel-title")
            yield Input(placeholder="Title (optional)", id="note-title")
            yield Input(placeholder="Body (required, 120 UTF-8 bytes max)",
                        id="note-body")
            yield Select(APP_TYPES, value=3, id="note-type", allow_blank=False)
            yield Static("", id="note-counter")
            yield Static("", id="note-preview")
            with Horizontal():
                yield Button("Send", id="note-send", variant="primary")
                yield Button("Connected template", id="note-template")
                yield Button("Clear", id="note-clear")
            yield Static("SESSION HISTORY", classes="panel-title")
            yield Static("", id="note-history")
        yield KeyBar(id="keybar")

    def on_mount(self) -> None:
        self.apply_theme()
        self.refresh_panels()

    def _values(self) -> tuple[int, str, str]:
        app_type = self.query_one("#note-type", Select).value
        if not isinstance(app_type, int):
            app_type = 3
        return (int(app_type),
                self.query_one("#note-title", Input).value,
                self.query_one("#note-body", Input).value)

    def _frame(self) -> tuple[bytes | None, str]:
        app_type, title, body = self._values()
        try:
            return njy.make_notification(app_type, title, body), ""
        except ValueError as exc:
            return None, str(exc)

    def refresh_panels(self) -> None:
        self.update_status()
        _, _, body = self._values()
        size = len(body.encode("utf-8"))
        self.query_one("#note-counter", Static).update(
            f"{size}/120 UTF-8 bytes" + ("  OVER LIMIT" if size > 120 else ""))
        frame, error = self._frame()
        if frame is None:
            self.query_one("#note-preview", Static).update(
                f"FRAME: not built\n{error}")
        else:
            parsed = njy.parse(frame)
            assert parsed
            self.query_one("#note-preview", Static).update(
                f"FRAME {frame.hex()}\n"
                f"wire id {parsed.payload[0]}  title {parsed.payload[1]} B  "
                f"body {parsed.payload[2]} B")
        history = getattr(self.app, "notification_history", [])
        lines = ["No notifications sent this session."] if not history else []
        for item in history[-8:]:
            stamp = datetime.fromtimestamp(item["ts"]).strftime("%H:%M:%S")
            lines.append(f"{stamp} type {item['app_type']:>2} -> "
                         f"wire {item['wire_id']:>2}  {short(item['title'], 20)}"
                         f" | {short(item['body'], 32)}")
        self.query_one("#note-history", Static).update("\n".join(lines))

    def on_input_changed(self, event: Input.Changed) -> None:
        self.refresh_panels()

    def on_select_changed(self, event: Select.Changed) -> None:
        self.refresh_panels()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self._send()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "note-send":
            self._send()
        elif event.button.id == "note-template":
            self.query_one("#note-title", Input).value = "Connected"
            self.query_one("#note-body", Input).value = "Watchinese link is up"
            self.refresh_panels()
        elif event.button.id == "note-clear":
            self.query_one("#note-title", Input).value = ""
            self.query_one("#note-body", Input).value = ""
            self.refresh_panels()

    def _send(self) -> None:
        frame, error = self._frame()
        if frame is None:
            self.app.notify(error, severity="error")
            return
        self.app.run_worker(self._send_worker(frame), exclusive=True)

    async def _send_worker(self, frame: bytes) -> None:
        ok, message = await send_packet(self.app, frame, "notification")
        self.app.notify(message, severity="information" if ok else "warning")
        self.refresh_panels()


class HealthScreen(ThemedScreen):
    BINDINGS = [Binding("escape", "app.pop_screen", "Back")]

    def compose(self) -> ComposeResult:
        yield StatusBar(id="status")
        with Vertical(id="body"):
            yield Static("HEALTH", classes="panel-title")
            with Horizontal():
                yield Button("Refresh live (105)", id="health-refresh")
                yield Button("Today (95/96/107)", id="health-today")
                yield Button("Start ECG (29)", id="health-ecg-start")
                yield Button("Stop ECG", id="health-ecg-stop")
            yield Static("", id="health-live-body")
            yield Static("", id="health-history")
            yield Static("", id="health-hint")
        yield KeyBar(id="keybar")

    def on_mount(self) -> None:
        self.apply_theme()
        self.refresh_panels()

    def refresh_panels(self) -> None:
        self.update_status()
        state = getattr(self.app, "state", {})
        health = state.get("health", {})
        bp = health.get("blood_pressure") or {}
        ecg = health.get("ecg") or {}
        self.query_one("#health-live-body", Static).update(
            f"Heart rate: {health.get('heart_rate', '--')} bpm\n"
            f"SpO2:       {health.get('spo2', '--')} %\n"
            f"BP:         {bp.get('systolic', '--')}/{bp.get('diastolic', '--')}\n"
            f"ECG:        {ecg.get('status', '--')} {ecg.get('value', '')}")
        history = getattr(self.app, "health_history", {})
        lines = []
        for cmd, label in ((95, "HR"), (96, "SpO2")):
            payload = history.get(cmd)
            if payload:
                values = [payload[i] if i < len(payload) else 0 for i in range(48)]
                lines.append(f"{label:<5} {bars(values)}  peak {max(values)}")
        payload = history.get(107)
        if payload:
            systolic = [payload[2 * i + 1] if 2 * i + 1 < len(payload) else 0
                        for i in range(48)]
            lines.append(f"BP    {bars(systolic)}  peak {max(systolic)}")
        if not lines:
            lines = ["Today: press 'Today' to read the 48-slot histories."]
        self.query_one("#health-history", Static).update("\n".join(lines))
        samples = getattr(self.app, "ecg_samples", [])
        if samples:
            self.query_one("#health-hint", Static).update(
                "ECG samples (latest right): " + bars(samples, 64))
        else:
            self.query_one("#health-hint", Static).update(
                "Refresh live sends cmd 105 for the watch's combined snapshot.\n"
                "MActive Pro cannot start HR/SpO2/BP measurement on NJY; the "
                "watch's own app must do that. Only ECG can be started here "
                "(cmd 29). Enable 'All-day HR 98' in Settings for periodic "
                "monitoring.")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = event.button.id
        if bid == "health-refresh":
            self.app.run_worker(self._refresh_live(), exclusive=True)
        elif bid == "health-today":
            self.app.run_worker(self._load_today(), exclusive=True)
        elif bid == "health-ecg-start":
            self.app.run_worker(self._ecg(True), exclusive=True)
        elif bid == "health-ecg-stop":
            self.app.run_worker(self._ecg(False), exclusive=True)

    async def _refresh_live(self) -> None:
        session = getattr(self.app, "session", None)
        if session is None or session.state is not SessionState.READY:
            self.app.notify("Connect first (d).", severity="warning")
            return
        try:
            await session.request(njy.CMD_SYNC_REQUEST, timeout=3.0)
            self.app.notify("Requested the combined live block (cmd 105).")
        except Exception as exc:
            self.app.notify(f"Live refresh failed: {exc}", severity="warning")
        self.refresh_panels()

    async def _load_today(self) -> None:
        session = getattr(self.app, "session", None)
        if session is None or session.state is not SessionState.READY:
            self.app.notify("Connect first (d).", severity="warning")
            return
        for cmd in (95, 96, 107):
            try:
                frame = await session.request(cmd, timeout=3.0)
                self.app.health_history[cmd] = frame.payload
            except Exception as exc:
                self.app.notify(f"{cmd}: {exc}", severity="warning")
        self.refresh_panels()

    async def _ecg(self, start: bool) -> None:
        session = getattr(self.app, "session", None)
        if session is None or session.state is not SessionState.READY:
            self.app.notify("Connect first (d).", severity="warning")
            return
        packet = njy.build(29, bytes([1 if start else 0, 1]), njy.CTRL_WRITE)
        safety.assert_safe_command(29)
        try:
            await session.write_frame(packet)
            self.app.notify(("ECG start" if start else "ECG stop")
                            + f" sent: {packet.hex()}")
        except Exception as exc:
            self.app.notify(f"ECG command failed: {exc}", severity="error")


class ActivityScreen(ThemedScreen):
    BINDINGS = [Binding("escape", "app.pop_screen", "Back")]

    def compose(self) -> ComposeResult:
        yield StatusBar(id="status")
        with Vertical(id="body"):
            yield Static("ACTIVITY", classes="panel-title")
            with Horizontal():
                yield Button("Steps (74)", id="act-steps")
                yield Button("Sleep (79)", id="act-sleep")
                yield Button("Sport (75)", id="act-sport")
                yield Button("Workouts (80)", id="act-workouts")
            yield Static("", id="act-body")
        yield KeyBar(id="keybar")

    def on_mount(self) -> None:
        self.apply_theme()
        self.refresh_panels()

    def refresh_panels(self) -> None:
        self.update_status()
        cache = getattr(self.app, "activity_cache", {})
        if not cache:
            self.query_one("#act-body", Static).update(
                "The watch must have recorded data. Press a button to read it.\n"
                "No link: the read will report that it was not sent.")
            return
        lines = []
        for kind, payload in cache.items():
            if kind == "steps":
                hours = decoders.hourly_steps(payload)
                steps = [h["steps"] for h in hours]
                lines.append(f"STEPS  {sum(steps)} total  {bars(steps, 48)}")
            elif kind == "sleep":
                night = decoders.sleep_night(payload)
                if night is None:
                    lines.append("SLEEP  no data")
                else:
                    lines.append(
                        f"SLEEP  {night['day']}  deep {night['deep_min']}m  "
                        f"light {night['light_min']}m  awake {night['awake_min']}m")
            elif kind == "sport":
                day = decoders.sport_history(payload)
                if day is None:
                    lines.append("SPORT  no data")
                elif day.get("truncated"):
                    lines.append(f"SPORT  truncated ({day['raw_len']} B)")
                else:
                    steps = [h["steps"] for h in day["hours"]]
                    lines.append(
                        f"SPORT  {day['steps']} steps  {day['distance']} dist  "
                        f"{day['kcal']} kcal  {bars(steps, 48)}")
            elif kind == "workouts":
                records = decoders.sport_records(payload)
                lines.append(f"WORKOUTS  {len(records)} record(s)")
                for rec in records[-8:]:
                    lines.append(
                        f"  type {rec['sport_type']}  start {rec['start_ts']}  "
                        f"{rec['kcal']} kcal  xl {rec['xl']} hs {rec['hs']}")
        self.query_one("#act-body", Static).update("\n".join(lines))

    def on_button_pressed(self, event: Button.Pressed) -> None:
        command = {"act-steps": 74, "act-sleep": 79,
                   "act-sport": 75, "act-workouts": 80}.get(event.button.id or "")
        if command is not None:
            self.app.run_worker(self._load(command), exclusive=True)

    async def _load(self, command: int) -> None:
        session = getattr(self.app, "session", None)
        if session is None or session.state is not SessionState.READY:
            self.app.notify("Connect first (d).", severity="warning")
            return
        kind = {74: "steps", 79: "sleep", 75: "sport", 80: "workouts"}[command]
        try:
            frame = await session.request(command, timeout=3.0)
            self.app.activity_cache[kind] = frame.payload
        except Exception as exc:
            self.app.notify(f"{kind}: {exc}", severity="warning")
        self.refresh_panels()


class SettingsScreen(ThemedScreen):
    BINDINGS = [Binding("escape", "app.pop_screen", "Back")]

    def compose(self) -> ComposeResult:
        yield StatusBar(id="status")
        with Vertical(id="body"):
            yield Static("SETTINGS (every write shows the exact frame)",
                         classes="panel-title")
            with Horizontal():
                yield Button("Set time 67", id="set-time")
                yield Button("Metric 66", id="set-metric")
                yield Button("Imperial 66", id="set-imperial")
                yield Button("24h 68", id="set-24h")
                yield Button("12h 68", id="set-12h")
            with Horizontal():
                yield Button("Celsius 69", id="set-celsius")
                yield Button("Fahrenheit 69", id="set-fahrenheit")
                yield Button("Wrist on 84", id="set-wrist-on")
                yield Button("Wrist off 84", id="set-wrist-off")
                yield Button("DND on 85", id="set-dnd-on")
                yield Button("DND off 85", id="set-dnd-off")
            yield Static("DND is fixed by the app to 12:00-13:30.",
                         classes="muted")
            with Horizontal():
                yield Input(value="8000", id="set-goal")
                yield Button("Step goal (73)", id="set-goal-send")
                yield Input(value="0", id="set-language")
                yield Button("Language (70)", id="set-language-send")
            with Horizontal():
                yield Input(value="60", id="set-sedentary-interval")
                yield Button("Sedentary on 86", id="set-sed-on")
                yield Button("Sedentary off 86", id="set-sed-off")
            with Horizontal():
                yield Input(value="120", id="set-drink-interval")
                yield Button("Drink on 87", id="set-drink-on")
                yield Button("Drink off 87", id="set-drink-off")
            with Horizontal():
                yield Button("All-day HR ON (98)", id="set-allday-on")
                yield Button("All-day HR OFF (98)", id="set-allday-off")
            yield Static("ALARMS (cmd 90, four slots: on/type/cycle/h/m)",
                         classes="panel-title")
            for index in range(4):
                with Horizontal():
                    yield Static(f"slot {index}", classes="muted")
                    yield Input(value="0", id=f"alarm-{index}-on", classes="tiny")
                    yield Input(value="1", id=f"alarm-{index}-type", classes="tiny")
                    yield Input(value="0", id=f"alarm-{index}-cycle", classes="tiny")
                    yield Input(value="7", id=f"alarm-{index}-hour", classes="tiny")
                    yield Input(value="30", id=f"alarm-{index}-minute", classes="tiny")
            yield Button("Write alarms", id="set-alarms", variant="primary")
            yield Static("", id="set-log")
        yield KeyBar(id="keybar")

    def on_mount(self) -> None:
        self.apply_theme()
        self.update_status()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = event.button.id or ""
        try:
            packet = self._packet_for(bid)
        except ValueError as exc:
            self.app.notify(str(exc), severity="error")
            return
        if packet is None:
            return
        self.app.run_worker(self._send(packet, bid), exclusive=True)

    def _packet_for(self, bid: str) -> bytes | None:
        if bid == "set-time":
            return njy.make_set_time()
        if bid == "set-metric":
            return njy.make_unit_system(True)
        if bid == "set-imperial":
            return njy.make_unit_system(False)
        if bid == "set-24h":
            return njy.make_time_mode(True)
        if bid == "set-12h":
            return njy.make_time_mode(False)
        if bid == "set-celsius":
            return njy.make_temp_unit(True)
        if bid == "set-fahrenheit":
            return njy.make_temp_unit(False)
        if bid == "set-wrist-on":
            return njy.make_raise_wrist(True)
        if bid == "set-wrist-off":
            return njy.make_raise_wrist(False)
        if bid == "set-dnd-on":
            return njy.make_disturb(True)
        if bid == "set-dnd-off":
            return njy.make_disturb(False)
        if bid == "set-goal-send":
            return njy.make_target_steps(_int(
                self.query_one("#set-goal", Input).value, "step goal"))
        if bid == "set-language-send":
            return njy.make_language(_int(
                self.query_one("#set-language", Input).value, "language"))
        if bid in ("set-sed-on", "set-sed-off"):
            interval = _int(self.query_one("#set-sedentary-interval", Input).value,
                            "sedentary interval")
            return njy.make_reminder(86, bid == "set-sed-on", interval,
                                    8, 0, 22, 0)
        if bid in ("set-drink-on", "set-drink-off"):
            interval = _int(self.query_one("#set-drink-interval", Input).value,
                            "drink interval")
            return njy.make_reminder(87, bid == "set-drink-on", interval,
                                    8, 0, 22, 0)
        if bid == "set-allday-on":
            return njy.make_all_day_flag(True)
        if bid == "set-allday-off":
            return njy.make_all_day_flag(False)
        if bid == "set-alarms":
            alarms = []
            for index in range(4):
                alarms.append({
                    "enabled": bool(_int(self.query_one(
                        f"#alarm-{index}-on", Input).value, "alarm on")),
                    "type": _int(self.query_one(
                        f"#alarm-{index}-type", Input).value, "alarm type"),
                    "cycle": _int(self.query_one(
                        f"#alarm-{index}-cycle", Input).value, "alarm cycle"),
                    "hour": _int(self.query_one(
                        f"#alarm-{index}-hour", Input).value, "alarm hour"),
                    "minute": _int(self.query_one(
                        f"#alarm-{index}-minute", Input).value, "alarm minute"),
                })
            return njy.make_alarms(alarms)
        return None

    async def _send(self, packet: bytes, bid: str) -> None:
        ok, message = await send_packet(self.app, packet, bid)
        line = f"{'SENT' if ok else 'NOT SENT'}  {bid}  {packet.hex()}\n{message}"
        previous = getattr(self, "_log_text", "")
        self._log_text = line + ("\n" + previous).rstrip()
        self.query_one("#set-log", Static).update(self._log_text)
        self.app.notify(message, severity="information" if ok else "warning")


class CardsScreen(ThemedScreen):
    BINDINGS = [Binding("escape", "app.pop_screen", "Back")]

    def compose(self) -> ComposeResult:
        yield StatusBar(id="status")
        with Vertical(id="body"):
            yield Static("CARDS", classes="panel-title")
            with Horizontal():
                yield Input(value="0", id="card-qr-type", classes="tiny")
                yield Input(placeholder="QR / ID content (230 bytes max)",
                            id="card-qr-content")
                yield Button("Send QR 108/109", id="card-qr-send")
            with Horizontal():
                yield Input(value="0", id="card-weather-type", classes="tiny")
                yield Input(value="20", id="card-weather-temp", classes="tiny")
                yield Button("Today weather 83", id="card-weather-send")
            with Horizontal():
                yield Input(value="1", id="card-wh-mode", classes="tiny")
                yield Input(value="28", id="card-wh-cycle", classes="tiny")
                yield Input(value="3", id="card-wh-advance", classes="tiny")
                yield Input(value="5", id="card-wh-duration", classes="tiny")
                yield Input(value="1", id="card-wh-enabled", classes="tiny")
                yield Button("Women's health 110", id="card-wh-send")
            yield Static("Weather is today only; no forecast is written.",
                         classes="muted")
            yield Static("", id="card-log")
        yield KeyBar(id="keybar")

    def on_mount(self) -> None:
        self.apply_theme()
        self.update_status()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = event.button.id or ""
        try:
            packet = self._packet_for(bid)
        except ValueError as exc:
            self.app.notify(str(exc), severity="error")
            return
        if packet is None:
            return
        self.app.run_worker(self._send(packet, bid), exclusive=True)

    def _packet_for(self, bid: str) -> bytes | None:
        if bid == "card-qr-send":
            qr_type = _int(self.query_one("#card-qr-type", Input).value, "QR type")
            content = self.query_one("#card-qr-content", Input).value
            return njy.make_qr_card(qr_type, content)
        if bid == "card-weather-send":
            weather_type = _int(self.query_one(
                "#card-weather-type", Input).value, "weather type")
            temp = _int(self.query_one(
                "#card-weather-temp", Input).value, "temperature")
            return njy.make_weather(weather_type, temp)
        if bid == "card-wh-send":
            mode = _int(self.query_one("#card-wh-mode", Input).value, "mode")
            cycle = _int(self.query_one("#card-wh-cycle", Input).value, "cycle")
            advance = _int(self.query_one(
                "#card-wh-advance", Input).value, "advance")
            duration = _int(self.query_one(
                "#card-wh-duration", Input).value, "duration")
            enabled = bool(_int(self.query_one(
                "#card-wh-enabled", Input).value, "enabled"))
            return njy.make_women_health(mode, advance, cycle, duration,
                                         int(time.time()), enabled, 0)
        return None

    async def _send(self, packet: bytes, bid: str) -> None:
        ok, message = await send_packet(self.app, packet, bid)
        line = f"{'SENT' if ok else 'NOT SENT'}  {bid}  {packet.hex()}\n{message}"
        previous = getattr(self, "_log_text", "")
        self._log_text = line + ("\n" + previous).rstrip()
        self.query_one("#card-log", Static).update(self._log_text)
        self.app.notify(message, severity="information" if ok else "warning")


class InspectorScreen(ThemedScreen):
    BINDINGS = [Binding("escape", "app.pop_screen", "Back")]

    def compose(self) -> ComposeResult:
        yield StatusBar(id="status")
        with Vertical(id="body"):
            yield Static("PROTOCOL INSPECTOR", classes="panel-title")
            with Horizontal():
                yield Input(placeholder="filter cmd / name / hex", id="insp-filter")
                yield Button("Clear", id="insp-clear")
                yield Button("Export JSON", id="insp-export")
                yield Button("Replay last safe RX", id="insp-replay")
            yield Static("", id="insp-list")
            yield Static("", id="insp-detail")
        yield KeyBar(id="keybar")

    def on_mount(self) -> None:
        self.apply_theme()
        self.refresh_panels()

    def on_input_changed(self, event: Input.Changed) -> None:
        self.refresh_panels()

    def refresh_panels(self) -> None:
        self.update_status()
        frames = getattr(self.app, "frame_log", [])
        needle = self.query_one("#insp-filter", Input).value.strip().lower()
        rows = []
        for entry in frames:
            hay = f"{entry['cmd']} {entry['name']} {entry['raw']}".lower()
            if needle and needle not in hay:
                continue
            flag = "" if entry["checksum_ok"] else " !BAD-CK"
            rows.append(f"{datetime.fromtimestamp(entry['ts']).strftime('%H:%M:%S')} "
                        f"{entry['direction'].upper()} {entry['name']:<14} "
                        f"cmd=0x{entry['cmd']:02x} {entry['raw']}{flag}")
        self.query_one("#insp-list", Static).update(
            "\n".join(rows[-120:]) or "No frames yet.")
        decoded = getattr(self.app, "decoded_log", [])
        self.query_one("#insp-detail", Static).update(
            json.dumps(decoded[-1], indent=2, sort_keys=True) if decoded
            else "No decoded frame yet.")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = event.button.id
        if bid == "insp-clear":
            self.app.frame_log.clear()
            self.app.decoded_log.clear()
            self.refresh_panels()
        elif bid == "insp-export":
            self._export()
        elif bid == "insp-replay":
            self.app.run_worker(self._replay_last(), exclusive=True)

    def _export(self) -> None:
        frames = getattr(self.app, "frame_log", [])
        store = getattr(self.app, "store", None)
        out_dir = Path("captures")
        out_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        if store is not None:
            path = store.write_json(out_dir / f"session_{stamp}.json")
        else:
            path = out_dir / f"session_{stamp}.jsonl"
            path.write_text("\n".join(json.dumps(f) for f in frames),
                            encoding="utf-8")
        self.app.notify(f"Exported {path} (notification text redacted)")

    async def _replay_last(self) -> None:
        frames = [f for f in getattr(self.app, "frame_log", [])
                  if f["direction"] == "rx" and f["checksum_ok"]]
        if not frames:
            self.app.notify("No safe RX frame to replay.", severity="warning")
            return
        packet = bytes.fromhex(frames[-1]["raw"])
        if safety.is_blocked(packet[1]):
            self.app.notify("Refusing to replay a blocked command.",
                            severity="error")
            return
        ok, message = await send_packet(self.app, packet, "replay")
        self.app.notify(message, severity="information" if ok else "warning")


class ReplayScreen(ThemedScreen):
    BINDINGS = [Binding("escape", "app.pop_screen", "Back")]

    def compose(self) -> ComposeResult:
        yield StatusBar(id="status")
        with Vertical(id="body"):
            yield Static("REPLAY (offline JSONL)", classes="panel-title")
            with Horizontal():
                yield Input(value="tests/data/connect.jsonl", id="replay-path")
                yield Button("Load", id="replay-load")
                yield Button("Publish to screens", id="replay-feed")
            yield Static("", id="replay-body")
        yield KeyBar(id="keybar")

    def on_mount(self) -> None:
        self.apply_theme()
        self.refresh_panels()

    def refresh_panels(self) -> None:
        self.update_status()
        entries = getattr(self.app, "replay_entries", [])
        if not entries:
            self.query_one("#replay-body", Static).update(
                "Load a capture to inspect it; publishing drives the real "
                "event bus without BLE.")
            return
        lines = [f"{len(entries)} line(s):"]
        for entry in entries[:40]:
            frame = njy.parse(entry.raw)
            name = frame.name if frame else "invalid"
            lines.append(f"  {entry.ts:>8.3f} {entry.direction.upper()} "
                         f"{name:<16} {entry.raw.hex()}")
        if len(entries) > 40:
            lines.append(f"  ... {len(entries) - 40} more")
        self.query_one("#replay-body", Static).update("\n".join(lines))

    def on_button_pressed(self, event: Button.Pressed) -> None:
        path = self.query_one("#replay-path", Input).value
        if event.button.id == "replay-load":
            try:
                self.app.replay_entries = simulator.load_capture(path)
            except (OSError, ValueError) as exc:
                self.app.notify(str(exc), severity="error")
                return
            self.refresh_panels()
        elif event.button.id == "replay-feed":
            entries = getattr(self.app, "replay_entries", [])
            if not entries:
                self.app.notify("Load a capture first.", severity="warning")
                return
            count = 0
            for applied in simulator.replay_events(entries, include_tx=True):
                self.app.bus.publish(applied)
                count += 1
            self.app.notify(f"Published {count} event(s) to the screens.")