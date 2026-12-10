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
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.css.query import NoMatches
from textual.widgets import Static

from .. import config as config_mod
from .. import events, njy, simulator
from ..group import WatchGroup
from ..session import BleTransport, Session, SessionState
from ..store import Store
from .common import (ThemedScreen, first_frame, reply_counts,
                     request_all)
from .screens import (ActivityScreen, CardsScreen, HealthScreen,
                      InspectorScreen, NotificationsScreen, ReplayScreen,
                      SettingsScreen)
from .theme import build_css, normalize_theme
from .widgets.keybar import KeyBar
from .widgets.status_bar import StatusBar

HELP_TEXT = """\
WATCHINESE - keyboard-first console for the Arrow AR415PRO (NJY / 0xBC)

GLOBAL KEYS
  q  quit (Help/Blocked: back) ?  this help / reference
  d  connect / disconnect      g  dashboard
  y  sync live 105 + 95/96/107 i  read device info (battery 72, 62, 60, 102)
  f  find watch (explicit)     Esc  back / close the current screen
  n  notifications             Ctrl+P  command palette (Textual)
  h  health                    a  activity
  s  settings                  c  cards
  p  protocol inspector        r  replay
  x  blocked actions           m  toggle multi-watch mode
  w  next watch (multi mode)

EVERY SCREEN
  Tab / Shift+Tab  move focus       Enter  activate a button or send an input
  Type to edit an input             Esc    go back
  Every write previews or logs the exact frame. With no link it says
  "not sent (no link)" instead of pretending the watch acted.

DASHBOARD (g)
  d connect/scan, y sync, f find, i device info, ? help.
  Panels: identity, link/handshake, last health, quick actions.

MULTI-WATCH (m)
  m toggles multi mode. d starts a scan that keeps running while the app is
  open; every matching AR415/NJY watch is connected and added to the list.
  d again stops scanning and disconnects all watches. w selects the next watch
  shown in the identity/health panels. Commands (notifications, settings,
  cards, find, ECG, replay) broadcast to every ready watch; reads fan out and
  report replied/total. The status bar shows MULTI when the mode is active.
  Scanning is filtered by watch.name (default AR415) and the 0xBCBC/000001ff
  NJY fingerprint; unrelated BLE devices are ignored.

NOTIFICATIONS (n)
  Title (optional), body (required), app type (SMS, WeChat, WhatsApp, ...).
  Enter in an input sends. Buttons: Send, Connected template, Clear.
  Body is capped at 120 UTF-8 bytes; the preview shows the exact cmd-11 frame.
  SESSION HISTORY lists app type -> wire id. No notification-history sync
  exists: each cmd 11 push is one-shot.

HEALTH (h)
  Refresh live (105)     combined snapshot; not a measurement start
  Today (95/96/107)      48-slot HR / SpO2 / BP histories
  Start ECG (29)         the only measurement the phone can start
  Stop ECG
  HR/SpO2/BP cannot be started from the phone on NJY; open the watch's own
  measurement screen. Enable All-day HR (98) in Settings for periodic pushes.

ACTIVITY (a)
  Steps (74), Sleep (79), Sport (75), Workouts (80).
  The watch must have recorded data. Sleep/workout layouts are best-effort.

SETTINGS (s)
  Time 67; metric/imperial 66; 24h/12h 68; C/F 69.
  Wrist on/off 84; DND on/off 85 (window fixed 12:00-13:30).
  Step goal 73; language 70; sedentary 86; drink 87; all-day HR 98.
  Alarms 90: four slots [on, type, cycle, hour, minute].
  Every write shows SENT / NOT SENT and the exact frame hex.

CARDS (c)
  QR / ID 108 or 109 (type >= 10 uses 109; content <= 230 bytes).
  Today's weather 83 (type + temp; no forecast is written).
  Women's health 110 (mode / cycle / advance / duration / enabled).

INSPECTOR (p)
  Filter by command / name / hex; Clear; Export JSON to captures/ (text is
  redacted); Replay last safe RX. A blocked command or a non-READY link is
  refused, never replayed silently.

REPLAY (r)
  Load a JSONL capture and "Publish to screens" drives the real event bus with
  no BLE. Pairs with --simulate / --script and --fixed-clock for deterministic
  offline snapshots.

STARTUP FLAGS
  watchinese tui --simulate FILE   replay a capture as scripted replies
  watchinese tui --script FILE     alias for --simulate
  watchinese tui --fixed-clock     deterministic snapshots
  watchinese tui --theme NAME      watchinese-neon / dark / light / mono
  watchinese tui --no-animation    skip the splash and timers
  watchinese tui --plain           ASCII glyphs, no animation
  watchinese tui --many            start in multi-watch mode
  NO_COLOR or TERM=dumb            forces plain mode

OUTSIDE THE TUI (same toolkit)
  scan, info, notify, health, activity, settings, cards, find, inspect,
  store prune, capabilities [--fetch --yes]
  bridge [--listen HOST:PORT] [--rules FILE] [--replay FILE]
  update-check [--address ...] [--yes]
  python tools/probe_unknown_service.py
  bridge / update-check / the probe are documented in docs/11.

SAFETY
  cmd 200/201/202 (watchface / contact transfer) are refused by the core guard
  before any write. Firmware update is a separate Realtek DFU path and is also
  blocked. Find-watch is never automatic. No network call is made during
  connect or startup; update-check and capabilities --fetch are explicit CLI
  commands only.

WHAT THE WATCH DOES NOT EXPOSE
  No touch-coordinate stream, no BLE microphone, no display stream, and no
  generic watch-app store. The vendor "store" is a dial market. The unknown
  cc353442 service is the only unexamined surface; probe it read-only.

EVIDENCE
  docs/06-njy-protocol.md              wire format, builders, offsets
  docs/09-capabilities.md              wired / partial / no / blocked matrix
  docs/11-interface-hooks-and-pc-bridge.md  bridge, hooks, feasibility
  docs/05-roadmap-and-risks.md         the firmware / brick-risk gate
"""

BLOCKED_TEXT = """\
Blocked by policy

  cmd 200  OTA_START   begins a firmware/dial/contact transfer
  cmd 201  OTA_DATA    writes 220-byte transfer chunks
  cmd 202  OTA_END     commits the transfer

Why: the image/type format and failure modes are not reversed, and a failed
commit can leave the watch unbootable. MActive Pro uses this range for
watchfaces (type 1) and contacts (type 2). Firmware update is a separate
Realtek DFU path (RuiYuSdkManage -> RtkDfu) and is also blocked here.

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
        "targets": [],
        "multi": False,
        "selected": None,
        "scanning": False,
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
    KEYBAR_CONTEXT = "dashboard"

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
        multi = bool(getattr(self.app, "multi", False))
        targets = state.get("targets") or []
        ready = [t for t in targets if t.get("ready")]
        watch_label = state["watch"]
        if multi:
            watch_label = f"{watch_label} [{len(ready)}/{len(targets)}]"
        self.query_one("#status", StatusBar).update_status(
            link=state["link"], watch=watch_label, address=state["address"],
            battery=battery, firmware=state["firmware"], clock=state["clock"],
            tx=state["tx"], rx=state["rx"],
            simulated=getattr(self.app, "simulated", False),
            multi=multi,
            plain=getattr(self.app, "plain", False))
        self.query_one("#keybar", KeyBar).update_keys(
            plain=getattr(self.app, "plain", False),
            context="multi" if multi else "dashboard")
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
        target_lines = []
        if multi:
            for target in targets[:5]:
                mark = "*" if target.get("ready") else "-"
                label = target.get("name") or target.get("address", "?")
                target_lines.append(
                    f"  {mark} {label[:14]:<14} {target.get('address', '')[:17]} "
                    f"{target.get('state', '?')}")
            if len(targets) > 5:
                target_lines.append(f"  ... {len(targets) - 5} more")
        targets_text = ("\n" + "\n".join(target_lines)) if target_lines else ""
        self.query_one("#link-body", Static).update(
            f"State:    {state['link']}\n"
            f"TX:       {state['tx']}\n"
            f"RX:       {state['rx']}\n"
            f"Handshake:{hs_text}\n"
            f"Targets:  {len(ready)}/{len(targets)} ready{targets_text}\n"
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
                "i  refresh device info\n"
                "f  find watch (explicit)\n"
                "m  multi-watch  w  next watch\n"
                "n notes  h health  a activity\n"
                "s settings  c cards  p inspect\n"
                "r replay  x blocked  ? help")
        else:
            self.query_one("#actions-body", Static).update(
                "d  connect / scan\n"
                "y  sync (needs a link)\n"
                "i  device info (needs a link)\n"
                "f  find watch (explicit)\n"
                "m  multi-watch  w  next watch\n"
                "n notes  h health  a activity\n"
                "s settings  c cards  p inspect\n"
                "r replay  x blocked  ? help\n\n"
                "No watch connected - press d to scan/connect.")


class HelpScreen(ThemedScreen):
    BINDINGS = [Binding("escape", "app.pop_screen", "Back"),
                Binding("q", "app.pop_screen", "Back")]
    KEYBAR_CONTEXT = "help"

    def compose(self) -> ComposeResult:
        yield StatusBar(id="status")
        with VerticalScroll(id="help-scroll"):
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
            multi=getattr(self.app, "multi", False),
            plain=getattr(self.app, "plain", False))
        self.query_one("#keybar", KeyBar).update_keys(
            plain=getattr(self.app, "plain", False), context="help")
        try:
            self.query_one("#help-scroll", VerticalScroll).focus()
        except Exception:
            pass


class BlockedScreen(ThemedScreen):
    BINDINGS = [Binding("escape", "app.pop_screen", "Back"),
                Binding("q", "app.pop_screen", "Back")]
    KEYBAR_CONTEXT = "blocked"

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
            multi=getattr(self.app, "multi", False),
            plain=getattr(self.app, "plain", False))
        self.query_one("#keybar", KeyBar).update_keys(
            plain=getattr(self.app, "plain", False), context="blocked")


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
        Binding("i", "device_info", "Device info"),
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
        Binding("m", "toggle_multi", "Multi-watch"),
        Binding("w", "cycle_watch", "Next watch"),
        Binding("question_mark", "help_screen", "Help"),
        Binding("ctrl+p", "command_palette", "Palette"),
    ]

    def __init__(self, session: Session | None = None, *,
                 bus: events.EventBus | None = None,
                 simulated: bool = False, no_animation: bool = False,
                 plain: bool = False, theme: str = "watchinese-neon",
                 store: Store | None = None,
                 group: WatchGroup | None = None, multi: bool = False,
                 name_filter: str = "AR415",
                 seed_address: str | None = None) -> None:
        super().__init__()
        self.session = session
        self.bus = bus or (session.bus if session else events.EventBus())
        self.simulated = simulated
        self.no_animation = no_animation
        self.plain = plain
        self.theme_name = normalize_theme(theme)
        self.store = store
        self.group = group
        self.multi = bool(multi or group is not None)
        self.name_filter = name_filter
        self.seed_address = seed_address
        self.selected_address: str | None = None
        self.target_states: dict[str, dict] = {}
        self._scan_task: asyncio.Task | None = None
        self._bus_subscribed = True
        if self.group is not None:
            self.group.on_event = self._on_target_event
            self.group.on_change = self._on_group_change
            for target in self.group.targets.values():
                self.target_states[target.address.lower()] = _initial_state()
            primary = self.group.primary
            if primary is not None:
                self.selected_address = primary.address
                self.session = primary.session
        self.state = _initial_state()
        self.state["multi"] = self.multi
        self._pulse = False
        self.frame_log: list[dict] = []
        self.decoded_log: list[dict] = []
        self.notification_history: list[dict] = []
        self.health_history: dict[int, bytes] = {}
        self.activity_cache: dict[str, bytes] = {}
        self.ecg_samples: list[int] = []
        self.replay_entries: list = []

    def on_mount(self) -> None:
        if self.group is None:
            self.bus.subscribe(self._on_event)
            self._bus_subscribed = True
        else:
            # Group targets have their own buses; _on_target_event handles them.
            self._bus_subscribed = False
            self._sync_group_state()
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
        if self._scan_task is not None and not self._scan_task.done():
            self._scan_task.cancel()
        if self.store is not None:
            try:
                self.store.close()
            except Exception:
                pass

    # --- events --------------------------------------------------------
    def _apply_event(self, state: dict, event: events.Event, *,
                     notify: bool = True) -> None:
        """Pure reducer for one watch's state (no log/store side effects)."""
        if isinstance(event, events.StateChanged):
            state["link"] = event.new
        elif isinstance(event, events.Connected):
            state["watch"] = event.name or state.get("watch") or "AR415PRO"
            state["address"] = event.address or state.get("address") or "-"
        elif isinstance(event, events.FrameEvent):
            key = "tx" if event.direction == "tx" else "rx"
            state[key] = int(state.get(key, 0)) + 1
        elif isinstance(event, events.Decoded):
            data = event.data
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
        elif isinstance(event, events.ErrorEvent) and notify:
            self.notify(event.message, severity="error", timeout=6)

    def _log_event(self, event: events.Event, *, address: str | None = None,
                   notify: bool = True) -> None:
        selected = (self.selected_address or "").lower()
        mine = address is None or (selected and address.lower() == selected)
        if isinstance(event, events.FrameEvent):
            entry = {"ts": event.ts, "direction": event.direction,
                     "cmd": event.command, "name": event.name,
                     "raw": event.raw_hex, "checksum_ok": event.checksum_ok}
            if address is not None:
                entry["address"] = address
            self.frame_log.append(entry)
            del self.frame_log[:-2000]
            if self.store is not None and mine:
                try:
                    self.store.insert_frame(event.ts, event.direction,
                                            event.raw_hex, event.command,
                                            event.control, event.checksum_ok)
                except Exception:
                    pass
        elif isinstance(event, events.Decoded):
            data = dict(event.data)
            if address is not None:
                data["address"] = address
            self.decoded_log.append(data)
            del self.decoded_log[:-2000]
        elif isinstance(event, events.NotificationSent):
            item = {"ts": event.ts, "title": event.title, "body": event.body,
                    "app_type": event.app_type, "wire_id": event.wire_id}
            if address is not None:
                item["address"] = address
            self.notification_history.append(item)
            del self.notification_history[:-100]
            if self.store is not None and mine:
                try:
                    self.store.insert_notification(event.title, event.body,
                                                   event.app_type, event.wire_id,
                                                   True, ts=event.ts)
                except Exception:
                    pass
            if notify:
                self.notify("Notification sent - no acknowledgement is defined.",
                            title="TX cmd 11")

    def _on_event(self, event: events.Event) -> None:
        self._apply_event(self.state, event, notify=True)
        self._log_event(event, notify=True)
        self._refresh_screen()

    def _on_target_event(self, address: str, event: events.Event) -> None:
        key = address.lower()
        target = self.group.get(address) if self.group is not None else None
        state = self.target_states.setdefault(key, _initial_state())
        selected = (self.selected_address or "").lower() == key
        self._apply_event(state, event, notify=selected)
        self._log_event(event, address=address, notify=selected)
        if target is not None:
            state["watch"] = target.name or state.get("watch") or "AR415PRO"
            state["address"] = target.address
            state["link"] = target.state
            if target.battery is not None:
                state["battery"] = target.battery
            if target.firmware:
                state["firmware"] = target.firmware
            if target.product:
                state["product"] = target.product
            state["handshake"] = target.handshake or state.get("handshake", [])
        if self.selected_address is None and target is not None and target.ready:
            self.selected_address = address
            self.session = target.session
        if (self.selected_address or "").lower() == key:
            self.state = state
        self._sync_group_state()
        self._refresh_screen()

    def _sync_group_state(self) -> None:
        if self.group is None:
            return
        if self.selected_address is None:
            primary = self.group.primary
            if primary is not None:
                self.selected_address = primary.address
                self.session = primary.session
        selected = (self.selected_address or "").lower()
        state = self.target_states.get(selected)
        if state is None:
            state = self.state if isinstance(self.state, dict) else _initial_state()
        state["targets"] = self.group.as_dict()
        state["multi"] = self.multi
        state["selected"] = self.selected_address
        state["scanning"] = self.group.scanning
        target = self.group.get(self.selected_address) if self.selected_address else None
        if target is not None:
            state["watch"] = target.name or state.get("watch") or "AR415PRO"
            state["address"] = target.address
            state["link"] = target.state
            if target.battery is not None:
                state["battery"] = target.battery
            if target.firmware:
                state["firmware"] = target.firmware
            if target.product:
                state["product"] = target.product
            state["handshake"] = target.handshake or state.get("handshake", [])
        self.state = state

    def _on_group_change(self) -> None:
        self._sync_group_state()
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
    @property
    def has_link(self) -> bool:
        if self.multi and self.group is not None:
            return bool(self.group.ready_targets)
        return (self.session is not None
                and self.session.state is SessionState.READY)

    async def _read_identity(self) -> None:
        """Read battery and the combined live block after the handshake."""
        if self.multi and self.group is not None:
            await self.group.request_all(njy.CMD_BATTERY, timeout=2.0)
            await self.group.request_all(njy.CMD_SYNC_REQUEST, timeout=2.0)
            return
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
        if self.multi:
            self.run_worker(self._toggle_multi_connect(), exclusive=True)
        else:
            self.run_worker(self._toggle_connect_worker(), exclusive=True)

    async def _toggle_multi_connect(self) -> None:
        """Start or stop the open-ended multi-watch scan."""
        if self._scan_task is not None and not self._scan_task.done():
            self._scan_task.cancel()
            try:
                await self._scan_task
            except (asyncio.CancelledError, Exception):
                pass
            self._scan_task = None
            if self.group is not None:
                await self.group.disconnect_all()
            self.session = None
            self.selected_address = None
            self.target_states.clear()
            self.state = _initial_state()
            self.state["multi"] = True
            self.notify("Multi-watch scan stopped; all watches disconnected.")
            self._refresh_screen()
            return
        if self.group is None:
            self.group = WatchGroup(
                name_filter=self.name_filter,
                on_event=self._on_target_event,
                on_change=self._on_group_change)
        try:
            import bleak  # noqa: F401
        except ModuleNotFoundError:
            self.notify("bleak is not installed; install requirements.txt.",
                        severity="error")
            return
        if self.seed_address:
            address, self.seed_address = self.seed_address, None
            await self.group.add(address, connect=True)
        self.state["link"] = "SCANNING"
        self.state["scanning"] = True
        self.notify("Scanning for watches; press d again to stop.", timeout=4)
        self._scan_task = asyncio.create_task(
            self.group.scan_loop(timeout=8.0))
        self._sync_group_state()
        self._refresh_screen()

    async def _enable_multi(self) -> None:
        if self.group is None:
            self.group = WatchGroup(
                name_filter=self.name_filter,
                on_event=self._on_target_event,
                on_change=self._on_group_change)
        if (self.session is not None
                and self.session.state is SessionState.READY):
            address = self.state.get("address")
            if address and address != "-":
                target = await self.group.add(
                    address, self.state.get("watch", ""), connect=False,
                    session=self.session)
                state = dict(self.state)
                state["multi"] = True
                self.target_states[address.lower()] = state
                self.selected_address = target.address
                if self._bus_subscribed:
                    self.bus.unsubscribe(self._on_event)
                    self._bus_subscribed = False
        self.multi = True
        self._sync_group_state()
        self._refresh_screen()
        self.notify("Multi-watch mode ON; press d to scan.", timeout=4)

    async def _disable_multi(self) -> None:
        if self._scan_task is not None and not self._scan_task.done():
            self._scan_task.cancel()
            try:
                await self._scan_task
            except (asyncio.CancelledError, Exception):
                pass
        self._scan_task = None
        if self.group is not None:
            await self.group.disconnect_all()
        self.group = None
        self.multi = False
        self.session = None
        self.selected_address = None
        self.target_states.clear()
        self.state = _initial_state()
        if not self._bus_subscribed:
            self.bus.subscribe(self._on_event)
            self._bus_subscribed = True
        self.notify("Multi-watch mode OFF.")
        self._refresh_screen()

    def action_toggle_multi(self) -> None:
        if self.multi:
            self.run_worker(self._disable_multi(), exclusive=True)
        else:
            self.run_worker(self._enable_multi(), exclusive=True)

    def action_cycle_watch(self) -> None:
        if not self.multi or self.group is None:
            self.notify("Multi-watch mode is off (m).", severity="warning")
            return
        ready = self.group.ready_targets
        if len(ready) < 2:
            self.notify("No second ready watch to select.",
                        severity="warning")
            return
        current = (self.selected_address or "").lower()
        index = next((i for i, t in enumerate(ready)
                      if t.address.lower() == current), -1)
        target = ready[(index + 1) % len(ready)]
        self.selected_address = target.address
        self.session = target.session
        self.state = self.target_states.get(target.address.lower(),
                                            _initial_state())
        self._sync_group_state()
        self._refresh_screen()
        self.notify(f"Selected {target.name or target.address}.")

    async def _sync_worker(self) -> None:
        if not self.has_link:
            self.notify("Connect first (d).", severity="warning")
            return
        for cmd, label in ((njy.CMD_SYNC_REQUEST, "live 105"),
                           (95, "HR"), (96, "SpO2"), (107, "BP")):
            if self.multi and self.group is not None:
                results = await self.group.request_all(cmd, timeout=3.0)
                replied, total = reply_counts(results)
                self.notify(f"{label}: {replied}/{total} watch(es) replied")
                frame = first_frame(results)
                if frame is not None and cmd in (95, 96, 107):
                    self.health_history[cmd] = frame.payload
                continue
            try:
                frame = await self.session.request(cmd, timeout=3.0)
                if cmd in (95, 96, 107):
                    self.health_history[cmd] = frame.payload
                self.notify(f"{label}: {len(frame.payload)} byte(s)")
            except Exception as exc:
                self.notify(f"{label} failed: {exc}", severity="error")

    def action_sync(self) -> None:
        self.run_worker(self._sync_worker(), exclusive=True)

    async def _device_info_worker(self) -> None:
        if not self.has_link:
            self.notify("Connect first (d).", severity="warning")
            return
        read = 0
        for cmd, label in ((njy.CMD_BATTERY, "battery"),
                           (njy.CMD_FIRMWARE, "firmware"),
                           (njy.CMD_PRODUCT_ID, "product"),
                           (njy.CMD_BAND_CONFIG, "config")):
            if self.multi and self.group is not None:
                results = await self.group.request_all(cmd, timeout=3.0)
                replied, total = reply_counts(results)
                read += 1 if replied else 0
                self.notify(f"{label}: {replied}/{total} watch(es) replied")
                continue
            try:
                await self.session.request(cmd, timeout=3.0)
                read += 1
            except Exception as exc:
                self.notify(f"{label}: {exc}", severity="warning")
        self.notify(f"Device info refreshed ({read}/4 read-only queries).")

    def action_device_info(self) -> None:
        self.run_worker(self._device_info_worker(), exclusive=True)

    async def _find_worker(self) -> None:
        if not self.has_link:
            self.notify("Connect first (d).", severity="warning")
            return
        if self.multi and self.group is not None:
            on = await self.group.broadcast(njy.make_find_watch(True))
            ok = sum(1 for result in on if result.ok)
            self.notify(f"Find-watch ON sent to {ok}/{len(on)} watch(es); "
                        "stops in 2 s.", timeout=3)
            await asyncio.sleep(2.0)
            off = await self.group.broadcast(njy.make_find_watch(False))
            ok = sum(1 for result in off if result.ok)
            self.notify(f"Find-watch OFF sent to {ok}/{len(off)} watch(es).",
                        timeout=2)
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
        fixed_clock: bool = False, script: str | None = None,
        many: bool | None = None, scan_interval: float | None = None,
        max_watches: int | None = None) -> int:
    cfg = cfg or config_mod.load_config()
    plain_env = bool(os.environ.get("NO_COLOR")) or os.environ.get("TERM") == "dumb"
    if plain_env:
        cfg.ui.plain = True
    if scan_interval is not None:
        cfg.watch.scan_interval = max(0.5, scan_interval)
    if max_watches is not None:
        cfg.watch.max_watches = max(0, max_watches)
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
                            theme=theme or cfg.ui.theme, store=store,
                            multi=False)
    else:
        multi = cfg.watch.multi if many is None else bool(many)
        group = None
        if multi:
            group = WatchGroup(name_filter=cfg.watch.name,
                               scan_interval=cfg.watch.scan_interval,
                               max_watches=cfg.watch.max_watches)
        sess = (None if multi else
                (Session(BleTransport(cfg.watch.address), bus=bus,
                         clock=simulator.FixedClock() if fixed_clock else time.time)
                 if cfg.watch.address else None))
        app = WatchineseApp(session=sess, bus=bus, no_animation=no_animation,
                            plain=cfg.ui.plain, theme=theme or cfg.ui.theme,
                            store=store, group=group, multi=multi,
                            name_filter=cfg.watch.name,
                            seed_address=cfg.watch.address if multi else None)
    try:
        app.run()
    finally:
        if store is not None:
            try:
                store.close()
            except Exception:
                pass
    return 0