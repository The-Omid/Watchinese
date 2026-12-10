"""Textual application: shell, dashboard, help, blocked and data screens.

The shell (status bar, keybar, palette, themes, reduced motion) plus the
notifications, health, activity, settings, cards, inspector and replay screens
live under ``arrowwatch/tui/``. The core never imports Textual.
"""

from __future__ import annotations

import asyncio
import os
import time
from datetime import datetime

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.css.query import NoMatches
from textual.widgets import Static

from .. import config as config_mod
from .. import events, njy, simulator
from ..session import BleTransport, Session, SessionState
from ..store import Store
from .common import ThemedScreen
from .screens import (ActivityScreen, CardsScreen, HealthScreen,
                      InspectorScreen, NotificationsScreen, ReplayScreen,
                      SettingsScreen)
from .theme import build_css, normalize_theme
from .widgets.keybar import KeyBar
from .widgets.status_bar import StatusBar

HELP_TEXT = """\
Watchinese - keyboard-first console for the Arrow AR415PRO (NJY / 0xBC)

Global keys
  q   quit                    d   connect / disconnect
  y   sync day histories       f   find watch (explicit, plays an alert)
  g   dashboard                ?   this help
  n   notifications            h   health
  a   activity                 s   settings
  c   cards                    p   protocol inspector
  r   replay                   x   blocked actions
  Esc back                    Ctrl+P command palette

Safety
  cmd 200/201/202 (OTA / watchface / contacts) are refused by the core guard
  before any write. Find-watch is never automatic. No network call is made
  during connect or startup.

Evidence
  docs/06-njy-protocol.md   wire format, builders, decoder offsets
  docs/09-capabilities.md   wired / partial / no / blocked matrix
  docs/05-roadmap-and-risks.md   the firmware gate
"""

BLOCKED_TEXT = """\
Blocked by policy

  cmd 200  OTA_START   begins a firmware/dial/contact transfer
  cmd 201  OTA_DATA    writes 220-byte transfer chunks
  cmd 202  OTA_END     commits the transfer

Why: the image/type format and failure modes are not reversed, and a failed
commit can leave the watch unbootable. MActive Pro uses this range for
watchfaces (type 1), contacts (type 2) and firmware (JieLi RC41/OTA).

What would be required to revisit: a captured transfer, the exact type field,
a verified recovery path and a recovery image. Until then the registry marks
these ids `blocked`, and safety.assert_safe_command raises BlockedCommand.

Read-only alternatives: device info (60-63), battery (72), health history
(74/75/79/80/95/96/107), settings reads (102), alarms (90).
"""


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
        "pulse": False,
        "device_config": None,
    }


class BootScreen(ThemedScreen):
    """Short splash; skipped entirely with --no-animation."""

    def compose(self) -> ComposeResult:
        yield Static(
            "WATCHINESE\n"
            "AR415PRO  NJY / 0xBC\n"
            "--------------------------------\n"
            "loading command registry...\n"
            "SAFE: OTA commands are blocked",
            id="boot")

    def on_mount(self) -> None:
        self.apply_theme()


class DashboardScreen(ThemedScreen):
    BINDINGS = [Binding("escape", "app.pop_screen", "Back")]

    def compose(self) -> ComposeResult:
        yield StatusBar(id="status")
        with Vertical(id="body"):
            with Horizontal():
                with Vertical(classes="panel", id="identity"):
                    yield Static("IDENTITY", classes="panel-title")
                    yield Static("", id="identity-body")
                with Vertical(classes="panel", id="link"):
                    yield Static("LINK", classes="panel-title")
                    yield Static("", id="link-body")
            with Horizontal():
                with Vertical(classes="panel", id="health"):
                    yield Static("LAST HEALTH VALUES", classes="panel-title")
                    yield Static("", id="health-body")
                with Vertical(classes="panel", id="actions"):
                    yield Static("QUICK ACTIONS", classes="panel-title")
                    yield Static(
                        "d  connect / disconnect\n"
                        "y  sync today's histories\n"
                        "f  find watch (explicit)\n"
                        "?  help\n\n"
                        "No watch connected - press d to scan/connect.",
                        id="actions-body")
        yield KeyBar(id="keybar")

    def on_mount(self) -> None:
        self.apply_theme()
        self.refresh_panels()

    def refresh_panels(self) -> None:
        # A timer can fire between push_screen and this screen's compose.
        try:
            self.query_one("#status", StatusBar)
        except Exception:
            return
        state = getattr(self.app, "state", _initial_state())
        battery = state.get("battery")
        battery_text = "--" if battery is None else f"{battery}%"
        self.query_one("#status", StatusBar).update_status(
            link=state["link"], watch=state["watch"], address=state["address"],
            battery=battery, firmware=state["firmware"], clock=state["clock"],
            tx=state["tx"], rx=state["rx"],
            simulated=getattr(self.app, "simulated", False),
            plain=getattr(self.app, "plain", False))
        self.query_one("#keybar", KeyBar).update_keys(
            plain=getattr(self.app, "plain", False))
        self.query_one("#identity-body", Static).update(
            f"Name:     {state['watch']}\n"
            f"Address:  {state['address']}\n"
            f"Product:  {state['product']}\n"
            f"Firmware: {state['firmware']}\n"
            f"Battery:  {battery_text}")
        handshake = state.get("handshake") or []
        if handshake:
            ok = sum(1 for step in handshake if step.get("ok"))
            failed = [step["step"] for step in handshake if not step.get("ok")]
            hs_text = f"{ok}/{len(handshake)} ok"
            if failed:
                hs_text += " (no reply: " + ", ".join(failed) + ")"
        else:
            hs_text = "-"
        self.query_one("#link-body", Static).update(
            f"State:    {state['link']}\n"
            f"TX:       {state['tx']}\n"
            f"RX:       {state['rx']}\n"
            f"Handshake:{hs_text}\n"
            f"Guard:    SAFE (OTA blocked)")
        health = state.get("health") or {}
        pulse = "*" if state.get("pulse") else " "
        hr = health.get("heart_rate")
        spo2 = health.get("spo2")
        bp = health.get("blood_pressure") or {}
        ecg = health.get("ecg") or {}
        self.query_one("#health-body", Static).update(
            f"Heart rate: {hr if hr is not None else '--'} bpm {pulse}\n"
            f"SpO2:       {spo2 if spo2 is not None else '--'}%\n"
            f"Blood pres: "
            f"{bp.get('systolic', '--')}/{bp.get('diastolic', '--')}\n"
            f"ECG:        {ecg.get('status', '--')} {ecg.get('value', '')}")
        if state["link"] == "READY":
            self.query_one("#actions-body", Static).update(
                "d  disconnect\n"
                "y  sync today's histories\n"
                "f  find watch (explicit)\n"
                "?  help")
        else:
            self.query_one("#actions-body", Static).update(
                "d  connect / scan\n"
                "y  sync (needs a link)\n"
                "f  find watch (explicit)\n"
                "?  help\n\n"
                "No watch connected - press d to scan/connect.")


class HelpScreen(ThemedScreen):
    BINDINGS = [Binding("escape", "app.pop_screen", "Back"),
                Binding("q", "app.pop_screen", "Back")]

    def compose(self) -> ComposeResult:
        yield StatusBar(id="status")
        yield Static(HELP_TEXT, id="help-body")
        yield KeyBar(id="keybar")

    def on_mount(self) -> None:
        self.apply_theme()
        state = getattr(self.app, "state", _initial_state())
        self.query_one("#status", StatusBar).update_status(
            link=state["link"], watch=state["watch"], address=state["address"],
            battery=state["battery"], firmware=state["firmware"],
            clock=state["clock"], tx=state["tx"], rx=state["rx"],
            simulated=getattr(self.app, "simulated", False),
            plain=getattr(self.app, "plain", False))
        self.query_one("#keybar", KeyBar).update_keys(
            plain=getattr(self.app, "plain", False))


class BlockedScreen(ThemedScreen):
    BINDINGS = [Binding("escape", "app.pop_screen", "Back"),
                Binding("q", "app.pop_screen", "Back")]

    def compose(self) -> ComposeResult:
        yield StatusBar(id="status")
        yield Static(BLOCKED_TEXT, id="help-body")
        yield KeyBar(id="keybar")

    def on_mount(self) -> None:
        self.apply_theme()
        state = getattr(self.app, "state", _initial_state())
        self.query_one("#status", StatusBar).update_status(
            link=state["link"], watch=state["watch"], address=state["address"],
            battery=state["battery"], firmware=state["firmware"],
            clock=state["clock"], tx=state["tx"], rx=state["rx"],
            simulated=getattr(self.app, "simulated", False),
            plain=getattr(self.app, "plain", False))
        self.query_one("#keybar", KeyBar).update_keys(
            plain=getattr(self.app, "plain", False))


class WatchineseApp(App):
    CSS = build_css()
    TITLE = "Watchinese"
    SUB_TITLE = "AR415PRO console"
    SCREENS = {"boot": BootScreen, "dashboard": DashboardScreen,
               "help": HelpScreen,
               "blocked": BlockedScreen, "notifications": NotificationsScreen,
               "health": HealthScreen, "activity": ActivityScreen,
               "settings": SettingsScreen, "cards": CardsScreen,
               "inspector": InspectorScreen, "replay": ReplayScreen}
    BINDINGS = [
        Binding("q", "quit", "Quit"),
        Binding("d", "toggle_connect", "Connect"),
        Binding("y", "sync", "Sync"),
        Binding("f", "find_watch", "Find watch"),
        Binding("g", "show_dashboard", "Dashboard"),
        Binding("n", "notification_screen", "Notifications"),
        Binding("h", "health_screen", "Health"),
        Binding("a", "activity_screen", "Activity"),
        Binding("s", "settings_screen", "Settings"),
        Binding("c", "cards_screen", "Cards"),
        Binding("p", "inspector_screen", "Inspector"),
        Binding("r", "replay_screen", "Replay"),
        Binding("x", "blocked_screen", "Blocked"),
        Binding("question_mark", "help_screen", "Help"),
        Binding("ctrl+p", "command_palette", "Palette"),
    ]

    def __init__(self, session: Session | None = None, *,
                 bus: events.EventBus | None = None,
                 simulated: bool = False, no_animation: bool = False,
                 plain: bool = False, theme: str = "watchinese-neon",
                 store: Store | None = None) -> None:
        super().__init__()
        self.session = session
        self.bus = bus or (session.bus if session else events.EventBus())
        self.simulated = simulated
        self.no_animation = no_animation
        self.plain = plain
        self.theme_name = normalize_theme(theme)
        self.store = store
        self.state = _initial_state()
        self._pulse = False
        self.frame_log: list[dict] = []
        self.decoded_log: list[dict] = []
        self.notification_history: list[dict] = []
        self.health_history: dict[int, bytes] = {}
        self.activity_cache: dict[str, bytes] = {}
        self.ecg_samples: list[int] = []
        self.replay_entries: list = []

    def on_mount(self) -> None:
        self.bus.subscribe(self._on_event)
        if self.no_animation:
            self.push_screen("dashboard")
        else:
            self.push_screen("boot")
            self.set_timer(0.8, self._finish_boot)
        self.set_interval(1.0, self._tick)
        if self.simulated and self.session is not None:
            self.run_worker(self._auto_connect(), exclusive=False)

    def _finish_boot(self) -> None:
        if isinstance(self.screen, BootScreen):
            self.pop_screen()
            self.push_screen("dashboard")

    def on_unmount(self) -> None:
        self.bus.unsubscribe(self._on_event)
        if self.store is not None:
            try:
                self.store.close()
            except Exception:
                pass

    # --- events --------------------------------------------------------
    def _on_event(self, event: events.Event) -> None:
        state = self.state
        if isinstance(event, events.StateChanged):
            state["link"] = event.new
        elif isinstance(event, events.Connected):
            state["watch"] = event.name or "AR415PRO"
            state["address"] = event.address or "-"
        elif isinstance(event, events.FrameEvent):
            if event.direction == "tx":
                state["tx"] += 1
            else:
                state["rx"] += 1
            entry = {"ts": event.ts, "direction": event.direction,
                     "cmd": event.command, "name": event.name,
                     "raw": event.raw_hex, "checksum_ok": event.checksum_ok}
            self.frame_log.append(entry)
            del self.frame_log[:-2000]
            if self.store is not None:
                try:
                    self.store.insert_frame(event.ts, event.direction,
                                            event.raw_hex, event.command,
                                            event.control, event.checksum_ok)
                except Exception:
                    pass
        elif isinstance(event, events.Decoded):
            data = event.data
            self.decoded_log.append(data)
            del self.decoded_log[:-2000]
            if event.command == 62 and data.get("text"):
                state["firmware"] = data["text"]
            elif event.command == 60 and data.get("text"):
                state["product"] = data["text"]
            elif event.command == 72 and data.get("battery") is not None:
                state["battery"] = data["battery"]
            elif event.command == 102:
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
            item = {"ts": event.ts, "title": event.title, "body": event.body,
                    "app_type": event.app_type, "wire_id": event.wire_id}
            self.notification_history.append(item)
            del self.notification_history[:-100]
            if self.store is not None:
                try:
                    self.store.insert_notification(event.title, event.body,
                                                   event.app_type, event.wire_id,
                                                   True, ts=event.ts)
                except Exception:
                    pass
            self.notify("Notification sent - no acknowledgement is defined.",
                        title="TX cmd 11")
        elif isinstance(event, events.ErrorEvent):
            self.notify(event.message, severity="error", timeout=6)
        self._refresh_screen()

    def _tick(self) -> None:
        self.state["clock"] = datetime.now().strftime("%H:%M:%S")
        if not self.no_animation:
            self._pulse = not self._pulse
            self.state["pulse"] = self._pulse
        self._refresh_screen()

    def _refresh_screen(self) -> None:
        try:
            screen = self.screen
        except Exception:
            # The timer can fire while the app is shutting down.
            return
        refresh = getattr(screen, "refresh_panels", None)
        if callable(refresh):
            try:
                refresh()
            except NoMatches:
                # Screen is still composing; the next tick will refresh it.
                pass

    # --- connect / sync / actions -------------------------------------
    async def _read_identity(self) -> None:
        """Read battery and the combined live block after the handshake."""
        if self.session is None or self.session.state is not SessionState.READY:
            return
        for cmd in (njy.CMD_BATTERY, njy.CMD_SYNC_REQUEST):
            try:
                await self.session.request(cmd, timeout=2.0)
            except Exception:
                pass

    async def _auto_connect(self) -> None:
        try:
            steps = await self.session.connect()
            self.state["handshake"] = [s.as_dict() for s in steps]
            await self._read_identity()
        except Exception as exc:
            self.notify(f"Simulated connect failed: {exc}", severity="error")

    async def _scan_and_attach(self) -> None:
        try:
            from bleak import BleakScanner
        except ModuleNotFoundError:
            self.notify("bleak is not installed; install requirements.txt.",
                        severity="error")
            return
        self.notify("Scanning for AR415 (8 s)...", timeout=9)
        try:
            found = await BleakScanner.discover(timeout=8.0, return_adv=True)
        except Exception as exc:
            self.notify(f"Scan failed: {exc}", severity="error")
            return
        candidates = []
        for address, (device, adv) in found.items():
            name = (device.name or adv.local_name or "").strip()
            manufacturer = adv.manufacturer_data or {}
            if "ar415" in name.lower() or njy.MANUFACTURER_ID in manufacturer:
                candidates.append((address, name))
        if not candidates:
            self.notify("No AR415 found. Close MActive Pro and wake the watch.",
                        severity="warning", timeout=6)
            return
        address, name = candidates[0]
        self.state["watch"] = name or "AR415PRO"
        self.state["address"] = address
        self.session = Session(BleTransport(address), bus=self.bus)
        self.notify(f"Using {name or 'AR415PRO'} at {address}", timeout=5)

    async def _toggle_connect_worker(self) -> None:
        if self.session is None:
            await self._scan_and_attach()
            if self.session is None:
                return
        if self.session.state in (SessionState.READY, SessionState.DEGRADED):
            await self.session.disconnect()
            return
        try:
            steps = await self.session.connect()
            failed = [s.step for s in steps if not s.ok]
            self.state["handshake"] = [s.as_dict() for s in steps]
            await self._read_identity()
            if failed:
                self.notify("Handshake steps without reply: " + ", ".join(failed),
                            severity="warning", timeout=6)
        except Exception as exc:
            self.notify(f"Connect failed: {exc}", severity="error", timeout=6)

    def action_toggle_connect(self) -> None:
        self.run_worker(self._toggle_connect_worker(), exclusive=True)

    async def _sync_worker(self) -> None:
        if self.session is None or self.session.state is not SessionState.READY:
            self.notify("Connect first (d).", severity="warning")
            return
        for cmd, label in ((njy.CMD_SYNC_REQUEST, "live 105"),
                       (95, "HR"), (96, "SpO2"), (107, "BP")):
            try:
                frame = await self.session.request(cmd, timeout=3.0)
                self.notify(f"{label}: {len(frame.payload)} byte(s)")
            except Exception as exc:
                self.notify(f"{label} failed: {exc}", severity="error")

    def action_sync(self) -> None:
        self.run_worker(self._sync_worker(), exclusive=True)

    async def _find_worker(self) -> None:
        if self.session is None or self.session.state is not SessionState.READY:
            self.notify("Connect first (d).", severity="warning")
            return
        packet_on = await self.session.find_watch(True)
        self.notify(f"Find-watch ON {packet_on.hex()}; stops in 2 s.", timeout=3)
        await asyncio.sleep(2.0)
        packet_off = await self.session.find_watch(False)
        self.notify(f"Find-watch OFF {packet_off.hex()}", timeout=2)

    def action_find_watch(self) -> None:
        self.run_worker(self._find_worker(), exclusive=True)

    # --- navigation ----------------------------------------------------
    def action_show_dashboard(self) -> None:
        if not isinstance(self.screen, DashboardScreen):
            self.push_screen("dashboard")

    def action_help_screen(self) -> None:
        self.push_screen("help")

    def action_blocked_screen(self) -> None:
        self.push_screen("blocked")

    def _open(self, name: str) -> None:
        if self.screen.__class__.__name__.lower().startswith(name):
            return
        self.push_screen(name)

    def action_notification_screen(self) -> None:
        self._open("notifications")

    def action_health_screen(self) -> None:
        self._open("health")

    def action_activity_screen(self) -> None:
        self._open("activity")

    def action_settings_screen(self) -> None:
        self._open("settings")

    def action_cards_screen(self) -> None:
        self._open("cards")

    def action_inspector_screen(self) -> None:
        self._open("inspector")

    def action_replay_screen(self) -> None:
        self._open("replay")


def run(simulate: str | None = None, theme: str | None = None,
        animation: bool = True, cfg: config_mod.Config | None = None,
        fixed_clock: bool = False, script: str | None = None) -> int:
    cfg = cfg or config_mod.load_config()
    plain_env = bool(os.environ.get("NO_COLOR")) or os.environ.get("TERM") == "dumb"
    if plain_env:
        cfg.ui.plain = True
    no_animation = ((not animation) or (not cfg.ui.animation)
                    or cfg.ui.reduced_motion or plain_env)
    bus = events.EventBus()
    try:
        store = Store(cfg.store.path).connect()
    except Exception:
        store = None
    simulate = simulate or script
    if simulate:
        entries = simulator.load_capture(simulate)
        transport = simulator.ReplayTransport(entries)
        sess = Session(transport, bus=bus,
                       clock=simulator.FixedClock() if fixed_clock else time.time)
        app = WatchineseApp(session=sess, bus=bus, simulated=True,
                            no_animation=no_animation, plain=cfg.ui.plain,
                            theme=theme or cfg.ui.theme, store=store)
    else:
        sess = (Session(BleTransport(cfg.watch.address), bus=bus,
                        clock=simulator.FixedClock() if fixed_clock else time.time)
                if cfg.watch.address else None)
        app = WatchineseApp(session=sess, bus=bus, no_animation=no_animation,
                            plain=cfg.ui.plain, theme=theme or cfg.ui.theme,
                            store=store)
    try:
        app.run()
    finally:
        if store is not None:
            try:
                store.close()
            except Exception:
                pass
    return 0