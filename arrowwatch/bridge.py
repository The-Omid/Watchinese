"""PC bridge and hook engine for confirmed AR415PRO events.

The watch does not expose a generic app runtime, touch coordinates, audio or a
display stream (see ``docs/11-interface-hooks-and-pc-bridge.md``). What it does
expose is a small set of confirmed events: the camera/find-phone buttons, call
control, health pushes and device reads. This module turns those into stable
``BridgeEvent`` objects, applies JSON hook rules, and optionally serves a
loopback JSON-lines socket so a PC tool can subscribe or send a notification.

Safety: every outgoing frame is built by :mod:`arrowwatch.njy` and checked with
:func:`arrowwatch.safety.assert_safe_command` before it reaches a transport.
``exec`` hooks are disabled unless the caller passes ``allow_exec=True``.
"""

from __future__ import annotations

import asyncio
import json
import shlex
import subprocess
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable, Iterable, Mapping

from . import events, njy, safety

HOOK_ACTIONS = ("log", "notify", "webhook", "exec")


def safe_frame(packet: bytes) -> bytes:
    """Return ``packet`` only when its command passes the central write gate."""
    frame = njy.parse(packet)
    if frame is None:
        raise ValueError("not a complete NJY frame")
    safety.assert_safe_command(frame.command)
    return packet


CONTROL_TYPES = ("hello", "ping", "status", "notify", "find", "read")
MAX_CONTROL_LINE = 65536

# Control-socket reads are limited to commands with CTRL_READ semantics and a
# verified decoder. No write, OTA or unverified id is reachable from the socket.
READ_ONLY_COMMANDS = frozenset({
    njy.CMD_PRODUCT_ID, njy.CMD_TP_VERSION, njy.CMD_FIRMWARE,
    njy.CMD_UI_VERSION, njy.CMD_BATTERY, njy.CMD_ALARM,
    njy.CMD_BAND_CONFIG, njy.CMD_DEVICE_FUN, njy.CMD_HR_DAY,
    njy.CMD_SPO2_DAY, njy.CMD_BP_DAY, njy.CMD_SYNC_REQUEST,
    njy.CMD_HOUR_STEP, njy.CMD_HISTORY_SPORT, njy.CMD_SLEEP_DATA,
    njy.CMD_SPORT_RECORD,
})

# Only commands whose incoming semantics are confirmed are exported. Sleep and
# workout frames are intentionally absent: their layouts are still best-effort.
_EVENT_KINDS = {
    njy.CMD_TAKE_PHOTO: "watch.camera",
    njy.CMD_FIND_PHONE: "watch.find_phone",
    njy.CMD_PHONE_CTRL: "watch.call_control",
    njy.CMD_HR: "health.heart_rate",
    njy.CMD_BP: "health.blood_pressure",
    njy.CMD_SPO2: "health.spo2",
    njy.CMD_HR_ECG: "health.ecg",
    njy.CMD_HR_DAY: "health.heart_rate_day",
    njy.CMD_SPO2_DAY: "health.spo2_day",
    njy.CMD_BP_DAY: "health.blood_pressure_day",
    njy.CMD_SYNC_REQUEST: "health.live",
    njy.CMD_SPORT_DATA: "health.sport",
    njy.CMD_BATTERY: "device.battery",
    njy.CMD_PRODUCT_ID: "device.product",
    njy.CMD_FIRMWARE: "device.firmware",
    njy.CMD_UI_VERSION: "device.ui_version",
    njy.CMD_DEVICE_FUN: "device.functions",
    njy.CMD_BAND_CONFIG: "device.config",
    njy.CMD_ALARM: "device.alarms",
    njy.CMD_QRCODE: "cards.ack",
    njy.CMD_RECEIPT_CODE: "cards.ack",
}


@dataclass(frozen=True)
class BridgeEvent:
    """One stable event for a PC consumer or a hook rule."""

    kind: str
    ts: float = field(default_factory=time.time)
    command: int | None = None
    name: str = ""
    data: Mapping[str, Any] = field(default_factory=dict)
    raw_hex: str = ""

    def to_dict(self) -> dict:
        return {
            "kind": self.kind,
            "ts": self.ts,
            "command": self.command,
            "name": self.name,
            "data": dict(self.data),
            "raw_hex": self.raw_hex,
        }


def _copy_data(value: Any) -> dict:
    return dict(value) if isinstance(value, Mapping) else {}


def normalize_decoded(decoded: Mapping[str, Any], *,
                      ts: float | None = None,
                      raw_hex: str = "") -> list[BridgeEvent]:
    """Map a decoder result to zero or more bridge events.

    ``decoded`` is the dict returned by :func:`arrowwatch.decoders.decode_frame`.
    Unknown commands are ignored rather than guessed.
    """
    command = decoded.get("command")
    if not isinstance(command, int) or command not in _EVENT_KINDS:
        return []
    kind = _EVENT_KINDS[command]
    out = BridgeEvent(
        kind=kind,
        ts=time.time() if ts is None else ts,
        command=command,
        name=str(decoded.get("type") or njy.COMMAND_NAMES.get(command, "")),
        raw_hex=raw_hex,
    )

    if command == njy.CMD_TAKE_PHOTO:
        data = {"state": decoded.get("photo_state"),
                "value": decoded.get("photo_state")}
    elif command == njy.CMD_FIND_PHONE:
        data = {"pressed": bool(decoded.get("find_phone"))}
    elif command == njy.CMD_PHONE_CTRL:
        data = {"action": "hang_up" if decoded.get("watch_hung_up")
                else "answer"}
    elif command == njy.CMD_HR:
        data = {"heart_rate": decoded.get("heart_rate")}
    elif command == njy.CMD_BP:
        data = {"systolic": decoded.get("systolic"),
                "diastolic": decoded.get("diastolic")}
    elif command == njy.CMD_SPO2:
        data = {"spo2": decoded.get("spo2")}
    elif command in (njy.CMD_HR_DAY, njy.CMD_SPO2_DAY, njy.CMD_BP_DAY):
        data = {"samples": list(decoded.get("samples") or [])}
    elif command == njy.CMD_HR_ECG:
        data = {"status": decoded.get("ecg_status"),
                "value": decoded.get("ecg_value")}
    elif command == njy.CMD_SYNC_REQUEST:
        data = _copy_data(decoded.get("live"))
    elif command == njy.CMD_SPORT_DATA:
        data = _copy_data(decoded.get("sport"))
    elif command == njy.CMD_BATTERY:
        data = {"percent": decoded.get("battery"),
                "voltage_mv": decoded.get("voltage_mv")}
    elif command == njy.CMD_PRODUCT_ID:
        data = {"product": decoded.get("product") or decoded.get("text")}
    elif command in (njy.CMD_FIRMWARE, njy.CMD_UI_VERSION):
        data = {"text": decoded.get("text")}
    elif command == njy.CMD_DEVICE_FUN:
        data = {"is_photo_video": decoded.get("is_photo_video"),
                "key_is_no_time": decoded.get("key_is_no_time"),
                "raw_len": decoded.get("raw_len")}
    elif command == njy.CMD_BAND_CONFIG:
        data = _copy_data(decoded.get("config"))
    elif command == njy.CMD_ALARM:
        data = {"alarms": decoded.get("alarms", [])}
    elif command in (njy.CMD_QRCODE, njy.CMD_RECEIPT_CODE):
        data = {"success": decoded.get("success")}
    else:  # pragma: no cover - every mapped command is handled above
        data = {}

    return [BridgeEvent(kind=kind, ts=out.ts, command=command,
                        name=out.name, data=data, raw_hex=raw_hex)]


def normalize_event(event: events.Event) -> list[BridgeEvent]:
    """Map a session event to bridge events (no duplicate raw-frame events)."""
    if isinstance(event, events.Decoded):
        return normalize_decoded(event.data, ts=event.ts)
    if isinstance(event, events.Connected):
        return [BridgeEvent("link.connected", ts=event.ts,
                            data={"address": event.address, "name": event.name})]
    if isinstance(event, events.Disconnected):
        return [BridgeEvent("link.disconnected", ts=event.ts,
                            data={"reason": event.reason})]
    if isinstance(event, events.StateChanged):
        return [BridgeEvent("link.state", ts=event.ts,
                            data={"old": event.old, "new": event.new})]
    if isinstance(event, events.ErrorEvent):
        return [BridgeEvent("link.error", ts=event.ts,
                            data={"message": event.message,
                                  "command": event.command})]
    return []


def _get_path(data: Mapping[str, Any], path: str) -> Any:
    current: Any = data
    for part in path.split("."):
        if not isinstance(current, Mapping) or part not in current:
            return None
        current = current[part]
    return current


class _SafeFormat(dict):
    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


def _format(value: Any, event: BridgeEvent) -> Any:
    if not isinstance(value, str):
        return value
    context: dict[str, Any] = {
        "kind": event.kind,
        "ts": event.ts,
        "command": event.command,
        "name": event.name,
    }
    for key, item in event.data.items():
        context[str(key)] = item
        context[f"data.{key}"] = item
    try:
        return value.format_map(_SafeFormat(context))
    except (ValueError, AttributeError):
        return value


@dataclass(frozen=True)
class HookRule:
    on: str
    action: str
    when: Mapping[str, Any] = field(default_factory=dict)
    params: Mapping[str, Any] = field(default_factory=dict)
    name: str = ""

    def matches(self, event: BridgeEvent) -> bool:
        if self.on not in ("*", event.kind):
            return False
        return all(_get_path(event.data, key) == expected
                   for key, expected in self.when.items())


def load_rules(path: str | Path) -> list[HookRule]:
    """Load ``{"hooks": [...]}`` or a bare list from a JSON file."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    items = raw.get("hooks") if isinstance(raw, dict) else raw
    if not isinstance(items, list):
        raise ValueError("rules file must be a list or {'hooks': [...]}")
    rules: list[HookRule] = []
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            raise ValueError(f"hook {index}: expected an object")
        on = item.get("on")
        action = item.get("action")
        if not isinstance(on, str) or not on:
            raise ValueError(f"hook {index}: missing 'on'")
        if action not in HOOK_ACTIONS:
            raise ValueError(f"hook {index}: action must be one of "
                             + ", ".join(HOOK_ACTIONS))
        when = item.get("when", {})
        params = item.get("params", {})
        if not isinstance(when, dict) or not isinstance(params, dict):
            raise ValueError(f"hook {index}: 'when' and 'params' must be objects")
        rules.append(HookRule(on=on, action=action, when=when, params=params,
                              name=str(item.get("name", f"hook-{index}"))))
    return rules


def _post_json(opener, url: str, body: bytes, headers: dict,
               timeout: float) -> dict:
    request = urllib.request.Request(url, data=body, headers=headers,
                                     method="POST")
    with opener(request, timeout=timeout) as response:
        text = response.read(4096).decode("utf-8", "replace")
        status = getattr(response, "status", None)
    return {"ok": True, "status": status, "body": text[:2000]}


class ActionRunner:
    """Execute one hook action with explicit safety gates."""

    def __init__(self, *, notify: Callable[[str, str, int], Awaitable[None]]
                 | None = None, allow_exec: bool = False,
                 webhook_opener=None, exec_runner=None,
                 clock: Callable[[], float] = time.time,
                 notify_min_interval: float = 1.0) -> None:
        self.notify = notify
        self.allow_exec = allow_exec
        self.webhook_opener = webhook_opener or urllib.request.urlopen
        self.exec_runner = exec_runner or subprocess.run
        self.clock = clock
        self.notify_min_interval = max(0.0, float(notify_min_interval))
        self._last_notify = float("-inf")

    async def run(self, rule: HookRule, event: BridgeEvent) -> dict:
        try:
            if rule.action == "log":
                return {"ok": True, "action": "log"}
            if rule.action == "notify":
                return await self._notify(rule, event)
            if rule.action == "webhook":
                return await self._webhook(rule, event)
            if rule.action == "exec":
                return await self._exec(rule, event)
        except Exception as exc:
            return {"ok": False, "action": rule.action, "error": str(exc)}
        return {"ok": False, "action": rule.action, "error": "unknown action"}

    async def _notify(self, rule: HookRule, event: BridgeEvent) -> dict:
        if event.kind == "pc.notification_sent":
            return {"ok": False, "action": "notify",
                    "error": "loop guard: refusing to re-notify our own "
                             "notification"}
        if self.notify is None:
            return {"ok": False, "action": "notify",
                    "error": "no watch link is available"}
        body = _format(rule.params.get("body", ""), event)
        if not isinstance(body, str) or not body.strip():
            return {"ok": False, "action": "notify",
                    "error": "notify body is empty"}
        title = str(_format(rule.params.get("title", ""), event))
        app_type = int(rule.params.get("app_type", 3))
        now = self.clock()
        if now - self._last_notify < self.notify_min_interval:
            return {"ok": False, "action": "notify",
                    "error": "rate limited"}
        await self.notify(title, body, app_type)
        self._last_notify = now
        return {"ok": True, "action": "notify", "title": title,
                "body": body, "app_type": app_type}

    async def _webhook(self, rule: HookRule, event: BridgeEvent) -> dict:
        url = rule.params.get("url")
        if not isinstance(url, str):
            return {"ok": False, "action": "webhook", "error": "missing url"}
        if urllib.parse.urlparse(url).scheme not in ("http", "https"):
            return {"ok": False, "action": "webhook",
                    "error": "webhook url must be http or https"}
        payload = json.dumps({"rule": rule.name, "event": event.to_dict()},
                             ensure_ascii=False).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        extra = rule.params.get("headers", {})
        if isinstance(extra, dict):
            headers.update({str(k): str(v) for k, v in extra.items()})
        timeout = float(rule.params.get("timeout", 10.0))
        result = await asyncio.to_thread(
            _post_json, self.webhook_opener, url, payload, headers, timeout)
        return {"ok": True, "action": "webhook", "status": result["status"],
                "body": result["body"]}

    async def _exec(self, rule: HookRule, event: BridgeEvent) -> dict:
        if not self.allow_exec:
            return {"ok": False, "action": "exec",
                    "error": "exec is disabled; start the bridge with "
                             "--allow-exec"}
        argv = rule.params.get("argv")
        if argv is None and isinstance(rule.params.get("command"), str):
            argv = shlex.split(rule.params["command"])
        if not isinstance(argv, list) or not argv:
            return {"ok": False, "action": "exec",
                    "error": "exec needs a non-empty argv list"}
        argv = [str(arg) for arg in argv]
        timeout = float(rule.params.get("timeout", 15.0))
        cwd = rule.params.get("cwd")
        env = rule.params.get("env")
        if env is not None and not isinstance(env, dict):
            return {"ok": False, "action": "exec", "error": "env must be an object"}

        def _run() -> subprocess.CompletedProcess:
            return self.exec_runner(
                argv, capture_output=True, text=True, timeout=timeout,
                cwd=cwd, env={str(k): str(v) for k, v in env.items()}
                if env else None, check=False)

        completed = await asyncio.to_thread(_run)
        return {"ok": completed.returncode == 0, "action": "exec",
                "returncode": completed.returncode,
                "stdout": (completed.stdout or "")[:2000],
                "stderr": (completed.stderr or "")[:2000]}


class Bridge:
    """Apply hook rules to bridge events."""

    def __init__(self, rules: Iterable[HookRule] = (), *,
                 runner: ActionRunner | None = None) -> None:
        self.rules = list(rules)
        self.runner = runner or ActionRunner()

    async def handle(self, event: BridgeEvent) -> list[dict]:
        results: list[dict] = []
        for rule in self.rules:
            if not rule.matches(event):
                continue
            result = await self.runner.run(rule, event)
            result["rule"] = rule.name or rule.on
            result["event"] = event.kind
            results.append(result)
        return results


class ControlError(ValueError):
    """A control line from a PC client is malformed or not permitted."""


def parse_listen(value: str) -> tuple[str, int]:
    """Parse ``host:port`` (host defaults to 127.0.0.1)."""
    text = value.strip()
    if not text:
        return "127.0.0.1", 8765
    if ":" not in text:
        return "127.0.0.1", _port(text)
    host, port = text.rsplit(":", 1)
    return (host.strip() or "127.0.0.1"), _port(port)


def _port(text: str) -> int:
    try:
        port = int(text)
    except ValueError as exc:
        raise ValueError(f"invalid port {text!r}") from exc
    if not 1 <= port <= 65535:
        raise ValueError(f"port must be 1..65535, got {port}")
    return port


def parse_control_command(line: str | bytes, *,
                          allow_find: bool = False) -> dict:
    """Validate one JSON-lines control message from a PC client."""
    if isinstance(line, bytes):
        line = line.decode("utf-8", "replace")
    text = line.strip()
    if not text:
        raise ControlError("empty control line")
    if len(text) > MAX_CONTROL_LINE:
        raise ControlError("control line is too long")
    try:
        obj = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ControlError(f"invalid JSON: {exc.msg}") from exc
    if not isinstance(obj, dict):
        raise ControlError("control line must be a JSON object")
    kind = obj.get("type")
    if kind not in CONTROL_TYPES:
        raise ControlError(f"unknown control type {kind!r}")
    if kind == "hello":
        token = obj.get("token", "")
        return {"type": "hello", "token": str(token)}
    if kind == "ping":
        return {"type": "ping"}
    if kind == "status":
        return {"type": "status"}
    if kind == "notify":
        body = obj.get("body")
        if not isinstance(body, str) or not body.strip():
            raise ControlError("notify needs a non-empty body")
        if len(body.encode("utf-8")) > 400:
            raise ControlError("notify body is too long")
        title = obj.get("title", "")
        if not isinstance(title, str) or len(title.encode("utf-8")) > 80:
            raise ControlError("notify title is too long")
        app_type = obj.get("app_type", 3)
        if not isinstance(app_type, int) or not 0 <= app_type <= 255:
            raise ControlError("app_type must be a byte")
        return {"type": "notify", "title": title, "body": body,
                "app_type": app_type}
    if kind == "read":
        command = obj.get("command")
        if not isinstance(command, int) or command not in READ_ONLY_COMMANDS:
            raise ControlError("read needs one of the read-only command ids: "
                               + ", ".join(str(c) for c in
                                           sorted(READ_ONLY_COMMANDS)))
        timeout = obj.get("timeout", 5.0)
        if not isinstance(timeout, (int, float)) or not 0.5 <= float(timeout) <= 30:
            raise ControlError("read timeout must be 0.5..30 seconds")
        return {"type": "read", "command": command,
                "timeout": float(timeout)}
    # find
    if not allow_find:
        raise ControlError("find-watch is disabled; start the bridge with "
                           "--allow-find")
    seconds = obj.get("seconds", 2.0)
    if not isinstance(seconds, (int, float)) or not 0 <= float(seconds) <= 10:
        raise ControlError("find seconds must be 0..10")
    return {"type": "find", "on": bool(obj.get("on", True)),
            "seconds": float(seconds)}


class BridgeServer:
    """Loopback JSON-lines event/control server for PC tools.

    Clients receive one JSON object per line. They may send ``notify``, ``find``
    (only with ``allow_find``), ``ping`` and ``status``. ``find`` is never the
    default because it plays an alert on the watch.
    """

    def __init__(self, *, notify=None, find=None, read=None,
                 token: str | None = None,
                 allow_find: bool = False,
                 clock: Callable[[], float] = time.time) -> None:
        self.notify = notify
        self.find = find
        self.read = read
        self.token = token or None
        self.allow_find = allow_find
        self.clock = clock
        self._server = None
        self._clients: set[asyncio.StreamWriter] = set()

    async def start(self, host: str = "127.0.0.1",
                    port: int = 8765) -> "BridgeServer":
        self._server = await asyncio.start_server(self._handle, host, port)
        return self

    @property
    def sockets(self):
        return self._server.sockets if self._server else ()

    async def stop(self) -> None:
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None
        for writer in list(self._clients):
            self._close(writer)
        self._clients.clear()

    def _close(self, writer: asyncio.StreamWriter) -> None:
        try:
            writer.close()
        except Exception:
            pass

    async def broadcast(self, event: BridgeEvent) -> None:
        if not self._clients:
            return
        line = json.dumps({"type": "event", **event.to_dict()},
                          ensure_ascii=False) + "\n"
        for writer in list(self._clients):
            try:
                writer.write(line.encode("utf-8"))
                await writer.drain()
            except Exception:
                self._clients.discard(writer)
                self._close(writer)

    async def _send(self, writer: asyncio.StreamWriter, obj: dict) -> None:
        try:
            writer.write((json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8"))
            await writer.drain()
        except Exception:
            self._clients.discard(writer)
            self._close(writer)

    async def _handle(self, reader: asyncio.StreamReader,
                      writer: asyncio.StreamWriter) -> None:
        try:
            if self.token is not None:
                line = await asyncio.wait_for(reader.readline(), timeout=10)
                try:
                    hello = parse_control_command(line)
                except ControlError:
                    await self._send(writer, {"type": "error",
                                              "error": "hello required"})
                    return
                if hello.get("token") != self.token:
                    await self._send(writer, {"type": "error",
                                              "error": "bad token"})
                    return
            await self._send(writer, {"type": "hello", "ok": True,
                                      "auth": self.token is not None})
            self._clients.add(writer)
            while True:
                line = await reader.readline()
                if not line:
                    break
                if len(line) > MAX_CONTROL_LINE:
                    await self._send(writer, {"type": "error",
                                              "error": "line too long"})
                    break
                try:
                    command = parse_control_command(
                        line, allow_find=self.allow_find)
                except ControlError as exc:
                    await self._send(writer, {"type": "error",
                                              "error": str(exc)})
                    continue
                if command["type"] == "ping":
                    await self._send(writer, {"type": "pong",
                                              "ts": self.clock()})
                elif command["type"] == "status":
                    await self._send(writer, {"type": "status",
                                              "clients": len(self._clients),
                                              "ts": self.clock()})
                elif command["type"] == "notify":
                    if self.notify is None:
                        await self._send(writer, {
                            "type": "result", "ok": False,
                            "error": "no watch link"})
                        continue
                    try:
                        await self.notify(command["title"], command["body"],
                                          command["app_type"])
                        await self._send(writer, {"type": "result",
                                                  "ok": True,
                                                  "action": "notify"})
                    except Exception as exc:
                        await self._send(writer, {"type": "result",
                                                  "ok": False,
                                                  "error": str(exc)})
                elif command["type"] == "read":
                    if self.read is None:
                        await self._send(writer, {
                            "type": "result", "ok": False,
                            "error": "no watch link"})
                        continue
                    try:
                        await self.read(command["command"],
                                       command["timeout"])
                        await self._send(writer, {
                            "type": "result", "ok": True, "action": "read",
                            "command": command["command"]})
                    except Exception as exc:
                        await self._send(writer, {
                            "type": "result", "ok": False,
                            "error": str(exc),
                            "command": command["command"]})
                elif command["type"] == "find":
                    if self.find is None:
                        await self._send(writer, {
                            "type": "result", "ok": False,
                            "error": "no watch link"})
                        continue
                    asyncio.create_task(self.find(command["seconds"]))
                    await self._send(writer, {"type": "result",
                                              "ok": True,
                                              "action": "find"})
        finally:
            self._clients.discard(writer)
            self._close(writer)