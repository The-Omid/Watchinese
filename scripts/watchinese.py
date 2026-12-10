#!/usr/bin/env python3
"""watchinese - console client for the Arrow AR415PRO (NJY protocol).

Phase 0 surface: ``scan`` and ``info``. Both have a ``--json`` variant and
work without Textual installed; ``scan`` never connects and ``info`` only
reads. The TUI, notifications, health, settings and the simulator arrive in
later milestones.

    python scripts/watchinese.py --help
    python scripts/watchinese.py scan --json
    python scripts/watchinese.py info --address 24:06:11:50:01:A7
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import os
import sys
import time
from pathlib import Path

# Source layout: scripts/watchinese.py -> repo root. In the single-file
# zipapp build this file is the archive's __main__.py, so the parent is the
# archive name and the bundled `arrowwatch` package is already on sys.path.
_HERE = Path(__file__).resolve()
if _HERE.parent.name == "scripts":
    ROOT = _HERE.parents[1]
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))

from arrowwatch import (bridge, cloud, commands, config, decoders,  # noqa: E402
                        group as group_mod, njy, safety, simulator)
from arrowwatch.models import Battery, DeviceInfo  # noqa: E402
from arrowwatch.store import Store  # noqa: E402

VERSION = "0.12.0"


def _json_default(value):
    if isinstance(value, bytes):
        return value.hex()
    raise TypeError(f"{type(value).__name__} is not JSON serialisable")


def _print_json(data) -> None:
    print(json.dumps(data, indent=2, default=_json_default))


def _is_termux() -> bool:
    """True on Android/Termux, where the BLE adapter is not exposed."""
    return bool(os.environ.get("TERMUX_VERSION")
                or "com.termux" in os.environ.get("PREFIX", "")
                or Path("/system/build.prop").exists())


def _ble_hint(message: str) -> str:
    if _is_termux():
        return (message + " Android/Termux has no BLE API, so no BLE command "
                "can work here. Keep the watch on a PC and run "
                "`watchinese bridge --listen 0.0.0.0:8765 --token SECRET "
                "--allow-find --poll 30`; then on the phone run "
                "`watchinese tui --lite --bridge <PC-IP>:8765 "
                "--bridge-token SECRET` (docs/12-android-tmux.md).")
    return message


def _require_bleak() -> None:
    try:
        import bleak  # noqa: F401
    except ModuleNotFoundError as exc:
        raise SystemExit(_ble_hint(
            "bleak is not installed. Run `python -m pip install -r requirements.txt` "
            "and retry.")) from exc


def _is_njy_advert(adv) -> bool:
    """True when the advertisement carries an NJY fingerprint (D06 §1)."""
    if njy.MANUFACTURER_ID in {int(k) for k in adv.manufacturer_data if str(k).isdigit()}:
        return True
    return any(u.startswith("000001ff") for u in adv.service_uuids)


# --- scan ------------------------------------------------------------------

def cmd_scan(args: argparse.Namespace) -> int:
    _require_bleak()
    from arrowwatch import scanner

    devices = asyncio.run(scanner.scan(args.timeout))
    if args.name:
        devices = [d for d in devices if args.name.lower() in d.name.lower()]
    if args.address:
        devices = [d for d in devices if d.address.lower() == args.address.lower()]

    rows = []
    for adv in devices:
        row = adv.as_dict()
        row["njy"] = _is_njy_advert(adv)
        rows.append(row)

    if args.json:
        _print_json({"count": len(rows), "devices": rows})
        return 0

    if not rows:
        print(f"No BLE devices matched (name={args.name!r}, address={args.address!r}).")
        print("Check the adapter, keep the watch awake, and close MActive Pro.")
        return 2

    print(f"\n{'#':<3} {'Name':<24} {'Address':<18} {'RSSI':>6}  NJY")
    print("-" * 62)
    for i, row in enumerate(rows, 1):
        name = row["name"] or "(unnamed)"
        print(f"{i:<3} {name:<24} {row['address']:<18} {row['rssi']:>6}  "
              f"{'yes' if row['njy'] else '-'}")
    print()
    return 0


# --- info ------------------------------------------------------------------

async def _read_info(address: str, timeout: float) -> dict:
    info = DeviceInfo(address=address)
    battery = Battery()
    notes: list[str] = []

    client = njy.NjyClient(address, log=lambda _msg: None)
    await client.connect()
    try:
        text_cmds = {
            njy.CMD_FIRMWARE: "firmware",
            njy.CMD_PRODUCT_ID: "product",
            njy.CMD_TP_VERSION: "tp_version",
            njy.CMD_UI_VERSION: "ui_version",
        }
        for cmd, attr in text_cmds.items():
            try:
                frame = await client.request(cmd, timeout=timeout)
            except asyncio.TimeoutError:
                notes.append(f"{commands.COMMANDS[cmd].name}: no reply")
                continue
            setattr(info, attr, frame.payload.decode("ascii", "replace").strip("\x00"))

        try:
            frame = await client.request(njy.CMD_BATTERY, timeout=timeout)
            decoded = njy.decode(frame)
            battery.percent = decoded.get("battery")
        except asyncio.TimeoutError:
            notes.append("battery: no reply")

        try:
            frame = await client.request(njy.CMD_BAND_CONFIG, timeout=timeout)
            notes.append(f"device config raw: {frame.payload.hex()}")
        except asyncio.TimeoutError:
            notes.append("device config: no reply")

        try:
            frame = await client.request(njy.CMD_DEVICE_FUN, timeout=timeout)
            notes.append(f"device function raw: {frame.payload.hex()}")
        except asyncio.TimeoutError:
            notes.append("device function: no reply")
    finally:
        await client.disconnect()
    return {"device": info.as_dict(), "battery": battery.as_dict(), "notes": notes}


def cmd_info(args: argparse.Namespace) -> int:
    _require_bleak()
    from arrowwatch import scanner

    address = args.address
    if not address:
        devices = asyncio.run(scanner.scan(args.timeout))
        matches = scanner.filter_devices(devices, args.name or "AR415")
        if not matches:
            print(_ble_hint("No watch found. Pass --address or turn the "
                            "watch on."), file=sys.stderr)
            return 2
        address = matches[0].address
        print(f"Using {matches[0].name or '(unnamed)'} at {address}")

    data = asyncio.run(_read_info(address, args.timeout + 3.0))
    data["address"] = address

    if args.json:
        _print_json(data)
        return 0

    dev = data["device"]
    bat = data["battery"]
    print(f"\nWatch:    {dev['name'] or '(unknown)'}  {address}")
    print(f"Product:  {dev['product'] or '-'}")
    print(f"Firmware: {dev['firmware'] or '-'}")
    print(f"UI:       {dev['ui_version'] or '-'}   TP: {dev['tp_version'] or '-'}")
    print(f"Battery:  {bat['percent'] if bat['percent'] is not None else '-'}%")
    for note in data["notes"]:
        print(f"Note:     {note}")
    return 0


# --- replay ----------------------------------------------------------------

def cmd_replay(args: argparse.Namespace) -> int:
    try:
        entries = simulator.load_capture(args.file)
    except (OSError, ValueError) as exc:
        print(f"Replay error: {exc}", file=sys.stderr)
        return 1
    events = simulator.replay_events(entries, include_tx=args.include_tx)
    if args.json:
        _print_json([event.to_dict() for event in events])
        return 0

    for event in events:
        if event.kind == "frame":
            flag = "" if event.checksum_ok else " BAD-CHECKSUM"
            print(f"{event.ts:>10.3f} {event.direction.upper()} "
                  f"{event.name:<14} cmd=0x{event.command:02x} "
                  f"raw={event.raw_hex}{flag}")
        elif event.kind == "decoded":
            print(f"{'':>10}   -> {json.dumps(event.data, sort_keys=True)}")
    print(f"\n{len(entries)} capture line(s), {len(events)} event(s). No BLE used.")
    return 0


# --- headless BLE commands -------------------------------------------------

APP_TYPE_NAMES = {
    "call": 1, "in_call": 1, "missed_call": 2, "sms": 3, "qq": 7,
    "wechat": 9, "whatsapp": 10, "gmail": 11, "twitter": 15,
    "facebook": 16, "messenger": 17, "kakao": 20,
}


def _app_type(value: str) -> int:
    text = str(value).strip().lower().replace("-", "_")
    if text.isdigit():
        return int(text)
    if text not in APP_TYPE_NAMES:
        raise argparse.ArgumentTypeError(
            "unknown app type; use a number or one of "
            + ", ".join(sorted(APP_TYPE_NAMES)))
    return APP_TYPE_NAMES[text]


async def _connect(args):
    from arrowwatch import scanner

    address = getattr(args, "address", None)
    if not address:
        devices = await scanner.scan(getattr(args, "scan_timeout", 8.0))
        matches = scanner.filter_devices(devices, getattr(args, "name", "AR415"))
        if not matches:
            raise RuntimeError(_ble_hint(
                "no watch found; pass --address or wake the watch"))
        address = matches[0].address
    client = njy.NjyClient(address, log=lambda _msg: None)
    await client.connect()
    return client


async def _prepare(client) -> None:
    await client.send(njy.make_set_time())
    await client.set_phone_type()


async def _run_notify(args) -> dict:
    client = await _connect(args)
    try:
        await _prepare(client)
        packet = njy.make_notification(args.type, args.title, args.body)
        frame = njy.parse(packet)
        await client.send(packet)
        return {"frame": packet.hex(), "title": args.title, "body": args.body,
                "app_type": args.type, "wire_id": frame.payload[0] if frame else None,
                "acknowledgement": "none defined"}
    finally:
        await client.disconnect()


def cmd_notify(args: argparse.Namespace) -> int:
    _require_bleak()
    result = asyncio.run(_run_notify(args))
    if args.json:
        _print_json(result)
    else:
        print(f"Sent: {result['title']}: {result['body']}")
        print(f"Frame: {result['frame']}  (app type {result['app_type']} -> "
              f"wire {result['wire_id']}; no acknowledgement expected)")
    return 0


async def _run_health(args) -> dict:
    client = await _connect(args)
    result: dict = {"histories": {}, "ecg": []}
    try:
        if args.ecg:
            await client.start_measurement(True)
            await asyncio.sleep(args.ecg)
            await client.start_measurement(False)
            result["ecg"] = [f for f in client.frames
                             if f.get("command") == njy.CMD_HR_ECG]
        wanted = []
        if args.hr:
            wanted.append((95, "heart_rate"))
        if args.spo2:
            wanted.append((96, "spo2"))
        if args.bp:
            wanted.append((107, "blood_pressure"))
        if not wanted:
            wanted = [(95, "heart_rate"), (96, "spo2"),
                      (107, "blood_pressure")]
        if not args.ecg:
            try:
                frame = await client.request(njy.CMD_SYNC_REQUEST, timeout=3.0)
                result["live"] = decoders.decode_frame(frame).get("live")
            except asyncio.TimeoutError:
                result["live"] = None
        for cmd, label in wanted:
            if args.ecg:
                break
            try:
                frame = await client.request(cmd, timeout=3.0)
                result["histories"][label] = decoders.day_samples(
                    cmd, frame.payload)
            except asyncio.TimeoutError:
                result["histories"][label] = None
        if args.listen:
            await client.listen(args.listen)
        result["pushed"] = client.frames
        return result
    finally:
        await client.disconnect()


def cmd_health(args: argparse.Namespace) -> int:
    _require_bleak()
    if args.ecg and not 1 <= args.ecg <= 300:
        print("--ecg must be 1..300 seconds", file=sys.stderr)
        return 1
    result = asyncio.run(_run_health(args))
    if args.json:
        _print_json(result)
        return 0
    if args.ecg:
        samples = [f.get("ecg_value") for f in result["ecg"]
                   if f.get("ecg_status") == "sample"]
        print(f"ECG samples: {len(samples)}")
        if samples:
            print(f"  min={min(samples)} max={max(samples)} "
                  f"avg={sum(samples) / len(samples):.1f}")
    live = result.get("live")
    if live:
        print(f"Live block (105): HR {live.get('heart_rate')} bpm  "
              f"SpO2 {live.get('spo2')}%  "
              f"BP {live.get('systolic')}/{live.get('diastolic')}  "
              f"steps {live.get('steps')}")
    elif live is None and not args.ecg:
        print("Live block (105): no response")
    for label, samples in result["histories"].items():
        if samples is None:
            print(f"{label}: no response")
            continue
        print(f"{label}: {len(samples)} sample(s)")
        for sample in samples[-4:]:
            print("  ", sample)
    return 0


ACTIVITY_COMMANDS = {"steps": njy.CMD_HOUR_STEP, "sleep": njy.CMD_SLEEP_DATA,
                     "sport": njy.CMD_HISTORY_SPORT,
                     "workouts": njy.CMD_SPORT_RECORD}


def _activity_rows(modes: list[str], decoded: dict) -> list[dict]:
    rows: list[dict] = []
    for mode in modes:
        data = decoded.get(mode)
        if mode == "steps":
            for hour in (data or {}).get("hours", []):
                rows.append({"mode": mode, **hour})
        elif mode == "sleep" and data:
            rows.append({"mode": mode, **data})
        elif mode == "sport" and data:
            for hour in data.get("hours", []):
                rows.append({"mode": mode, "hour": hour["hour"],
                             "steps": hour["steps"],
                             "calories": hour["calories"]})
        elif mode == "workouts":
            for record in data or []:
                rows.append({"mode": mode, **record})
    return rows


async def _run_activity(args) -> dict:
    modes = [m for m in ACTIVITY_COMMANDS if getattr(args, m, False)] \
        or list(ACTIVITY_COMMANDS)
    client = await _connect(args)
    decoded: dict = {}
    try:
        for mode in modes:
            try:
                frame = await client.request(ACTIVITY_COMMANDS[mode], timeout=3.0)
                result = decoders.decode_frame(frame)
                if mode == "steps":
                    decoded[mode] = {"hours": result.get("hours", [])}
                elif mode == "sleep":
                    decoded[mode] = result.get("sleep")
                elif mode == "sport":
                    decoded[mode] = result.get("day")
                elif mode == "workouts":
                    decoded[mode] = result.get("workouts", [])
            except asyncio.TimeoutError:
                decoded[mode] = None
    finally:
        await client.disconnect()
    return {"modes": modes, "data": decoded}


def cmd_activity(args: argparse.Namespace) -> int:
    _require_bleak()
    result = asyncio.run(_run_activity(args))
    if args.csv:
        rows = _activity_rows(result["modes"], result["data"])
        fields = ["mode", "hour", "steps", "calories", "distance", "day",
                  "start_ts", "end_ts", "deep_min", "light_min", "awake_min",
                  "sport_type", "kcal", "xl", "hs", "bs", "lc"]
        writer = csv.DictWriter(sys.stdout, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    elif args.json:
        _print_json(result)
    else:
        for mode in result["modes"]:
            print(f"{mode}: {json.dumps(result['data'][mode], default=str)}")
    return 0


SETTINGS_KEYS = ("time", "units", "time_format", "temp", "language",
                 "step_goal", "raise_wrist", "dnd", "sedentary", "drink",
                 "all_day_hr", "unbind", "alarm")


def _on_off(value: str) -> bool:
    text = value.strip().lower()
    if text in ("1", "on", "true", "yes"):
        return True
    if text in ("0", "off", "false", "no"):
        return False
    raise ValueError(f"expected on/off, got {value!r}")


def _settings_packets(pairs: list[str]) -> list[tuple[str, bytes]]:
    out: list[tuple[str, bytes]] = []
    for pair in pairs:
        if "=" not in pair:
            raise ValueError(f"expected key=value, got {pair!r}")
        key, value = pair.split("=", 1)
        key = key.strip().lower()
        if key not in SETTINGS_KEYS:
            raise ValueError(f"unknown setting {key!r}; choose "
                             + ", ".join(SETTINGS_KEYS))
        if key == "time":
            out.append((key, njy.make_set_time()))
        elif key == "units":
            out.append((key, njy.make_unit_system(value.strip().lower()
                                                  in ("metric", "m", "1"))))
        elif key == "time_format":
            out.append((key, njy.make_time_mode(value.strip() in ("24", "24h"))))
        elif key == "temp":
            out.append((key, njy.make_temp_unit(value.strip().lower()
                                                in ("c", "celsius"))))
        elif key == "language":
            out.append((key, njy.make_language(int(value))))
        elif key == "step_goal":
            out.append((key, njy.make_target_steps(int(value))))
        elif key == "raise_wrist":
            out.append((key, njy.make_raise_wrist(_on_off(value))))
        elif key == "dnd":
            out.append((key, njy.make_disturb(_on_off(value))))
        elif key in ("sedentary", "drink"):
            command = 86 if key == "sedentary" else 87
            parts = value.split(":")
            enabled = _on_off(parts[0])
            interval = int(parts[1]) if len(parts) > 1 else (60 if command == 86 else 120)
            out.append((key, njy.make_reminder(command, enabled, interval,
                                               8, 0, 22, 0)))
        elif key == "all_day_hr":
            out.append((key, njy.make_all_day_flag(_on_off(value))))
        elif key == "unbind":
            out.append((key, njy.make_unbind()))
        elif key == "alarm":
            raise ValueError("alarm= needs the live read/modify path")
    return out


def _alarm_pair(pair: str) -> tuple[int, dict]:
    key, value = pair.split("=", 1)
    parts = value.split(",")
    if len(parts) != 6:
        raise ValueError("alarm=index,on,type,cycle,hour,minute")
    index, on, typ, cycle, hour, minute = parts
    index = int(index)
    if not 0 <= index <= 3:
        raise ValueError("alarm index must be 0..3")
    return index, {"enabled": _on_off(on), "type": int(typ),
                   "cycle": int(cycle), "hour": int(hour),
                   "minute": int(minute)}


async def _run_settings(args) -> dict:
    client = await _connect(args)
    result: dict = {"show": None, "writes": []}
    try:
        if args.show or not args.set:
            try:
                frame = await client.request(njy.CMD_BAND_CONFIG, timeout=3.0)
                result["show"] = decoders.decode_frame(frame)
            except asyncio.TimeoutError:
                result["show"] = None
        pairs = list(args.set or [])
        alarm_pairs = [p for p in pairs
                       if p.split("=", 1)[0].strip().lower() == "alarm"]
        other = [p for p in pairs if p not in alarm_pairs]
        for key, packet in _settings_packets(other):
            frame = njy.parse(packet)
            await client.send(packet)
            result["writes"].append({"key": key, "frame": packet.hex(),
                                     "command": frame.command if frame else None})
        for pair in alarm_pairs:
            try:
                current = await client.request(njy.CMD_ALARM, timeout=3.0)
                alarms = decoders.decode_frame(current).get("alarms", [])
            except asyncio.TimeoutError as exc:
                raise ValueError("cannot read current alarms; refusing to "
                                 "overwrite the other slots") from exc
            if len(alarms) != 4:
                raise ValueError("watch did not return four alarm slots")
            index, replacement = _alarm_pair(pair)
            alarms[index] = {**alarms[index], **replacement}
            packet = njy.make_alarms(alarms)
            await client.send(packet)
            result["writes"].append({"key": f"alarm[{index}]",
                                     "frame": packet.hex(),
                                     "command": njy.CMD_ALARM})
        return result
    finally:
        await client.disconnect()


def cmd_settings(args: argparse.Namespace) -> int:
    _require_bleak()
    result = asyncio.run(_run_settings(args))
    if args.json:
        _print_json(result)
        return 0
    if result["show"]:
        print(json.dumps(result["show"].get("config"), indent=2))
    elif result["show"] is None:
        print("Device config: no response")
    for write in result["writes"]:
        print(f"{write['key']}: {write['frame']}  (cmd {write['command']})")
    return 0


async def _run_cards(args) -> dict:
    if args.kind == "qr":
        if args.content is None:
            raise ValueError("cards qr needs --content")
        packet = njy.make_qr_card(args.type, args.content)
    elif args.kind == "weather":
        packet = njy.make_weather(args.weather_type, args.temp)
    else:
        packet = njy.make_women_health(args.mode, args.advance, args.cycle,
                                       args.duration, int(time.time()),
                                       args.enabled, args.remind)
    client = await _connect(args)
    try:
        await client.send(packet)
    finally:
        await client.disconnect()
    return {"frame": packet.hex(), "kind": args.kind,
            "command": njy.parse(packet).command}


def cmd_cards(args: argparse.Namespace) -> int:
    _require_bleak()
    result = asyncio.run(_run_cards(args))
    if args.json:
        _print_json(result)
    else:
        print(f"Sent {result['kind']}: {result['frame']}")
    return 0


async def _run_find(args) -> str:
    client = await _connect(args)
    try:
        await client.send(njy.make_find_watch(True))
        await asyncio.sleep(args.seconds)
        await client.send(njy.make_find_watch(False))
        return "find-watch alert played for %.1fs" % args.seconds
    finally:
        await client.disconnect()


def cmd_find(args: argparse.Namespace) -> int:
    _require_bleak()
    message = asyncio.run(_run_find(args))
    if args.json:
        _print_json({"result": message, "seconds": args.seconds})
    else:
        print(message)
    return 0


async def _run_inspect(args) -> dict:
    client = await _connect(args)
    try:
        await client.listen(args.seconds)
        frames = client.frames
    finally:
        await client.disconnect()
    needle = (args.filter or "").lower()
    if needle:
        frames = [f for f in frames
                  if needle in json.dumps(f, default=str).lower()]
    return {"seconds": args.seconds, "count": len(frames), "frames": frames}


def cmd_inspect(args: argparse.Namespace) -> int:
    _require_bleak()
    result = asyncio.run(_run_inspect(args))
    if args.json:
        _print_json(result)
    else:
        for frame in result["frames"]:
            print(json.dumps(frame, default=str))
        print(f"{result['count']} frame(s) in {result['seconds']}s")
    return 0


def cmd_store(args: argparse.Namespace) -> int:
    if args.action != "prune":
        print(f"unknown store action {args.action!r}", file=sys.stderr)
        return 1
    with Store(args.db) as db:
        deleted = db.prune(args.days, all_notifications=args.all_notifications)
    if args.json:
        _print_json(deleted)
    else:
        for table, count in deleted.items():
            print(f"{table}: {count} row(s) deleted")
    return 0


def cmd_capabilities(args: argparse.Namespace) -> int:
    if not args.fetch:
        rows = []
        for category in commands.CATEGORIES:
            for spec in commands.specs(category=category):
                rows.append({"cmd": spec.cmd, "name": spec.name,
                             "category": spec.category,
                             "capability": spec.capability,
                             "evidence": spec.evidence})
        if args.json:
            _print_json(rows)
        else:
            for row in rows:
                print(f"{row['cmd']:>3} {row['name']:<20} "
                      f"{row['capability']:<8} {row['category']:<11} "
                      f"{row['evidence']}")
        return 0

    # Opt-in vendor lookup. Never automatic, never includes the watch address.
    if not args.yes:
        if not sys.stdin.isatty():
            print("Refusing --fetch without --yes in a non-interactive shell.",
                  file=sys.stderr)
            return 1
        answer = input("POST firmware + hardware info to http://api.microwear.com/ ? "
                       "[y/N] ")
        if answer.strip().lower() not in ("y", "yes"):
            print("Cancelled; no request made.")
            return 1
    import urllib.error
    import urllib.request

    body = json.dumps({"cmdID": 2111, "device": args.firmware,
                       "hardwareInfo": args.hardware}).encode("utf-8")
    request = urllib.request.Request(
        "http://api.microwear.com/", data=body,
        headers={"Content-Type": "application/json"},
        method="POST")
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            payload = response.read().decode("utf-8", "replace")
    except (urllib.error.URLError, OSError) as exc:
        print(f"Vendor lookup failed: {exc}", file=sys.stderr)
        return 1
    out_dir = Path("captures")
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"capabilities_{int(time.time())}.json"
    path.write_text(payload, encoding="utf-8")
    if args.json:
        print(payload)
    else:
        print(payload)
        print(f"\nCached to {path}. This is unverified server data, not protocol truth.")
    return 0


# --- PC bridge -------------------------------------------------------------

def _emit_bridge_event(event, args, events_fh) -> None:
    line = json.dumps(event.to_dict(), ensure_ascii=False,
                      default=_json_default)
    if events_fh is not None:
        events_fh.write(line + "\n")
        events_fh.flush()
    if args.json:
        print(line)
    else:
        data = json.dumps(event.data, ensure_ascii=False, default=_json_default)
        print(f"{event.ts:>12.3f} {event.kind:<22} {data}")


def _emit_hook_results(results, args) -> None:
    for result in results:
        if args.json:
            print(json.dumps({"type": "hook_result", **result},
                             ensure_ascii=False, default=_json_default))
        else:
            status = "ok" if result.get("ok") else "skipped/error"
            detail = f" ({result['error']})" if result.get("error") else ""
            print(f"  hook {result.get('rule')}: {result.get('action')} "
                  f"{status}{detail}")


async def _run_bridge_replay(args, rules, events_fh) -> int:
    entries = simulator.load_capture(args.replay)
    runner = bridge.ActionRunner(allow_exec=args.allow_exec,
                                 notify_min_interval=args.notify_min_interval)
    engine = bridge.Bridge(rules, runner=runner)
    count = 0
    for event in simulator.replay_events(entries, include_tx=args.include_tx):
        for item in bridge.normalize_event(event):
            count += 1
            _emit_bridge_event(item, args, events_fh)
            _emit_hook_results(await engine.handle(item), args)
    if not args.json:
        print(f"{count} bridge event(s) from {args.replay}; no BLE used.")
    return 0


async def _poll_live(client, interval: float) -> None:
    """Request the combined 105 snapshot on a timer (read-only)."""
    while True:
        try:
            await client.request(njy.CMD_SYNC_REQUEST, timeout=3.0)
        except asyncio.TimeoutError:
            pass
        await asyncio.sleep(interval)


async def _run_bridge_live(args, rules, events_fh) -> int:
    from arrowwatch import scanner

    address = args.address
    if not address:
        devices = await scanner.scan(args.scan_timeout)
        matches = scanner.filter_devices(devices, args.name or "AR415")
        if not matches:
            raise RuntimeError(_ble_hint(
                "no watch found; pass --address or wake the watch"))
        address = matches[0].address
        if not args.json:
            print(f"Using {matches[0].name or '(unnamed)'} at {address}")

    loop = asyncio.get_running_loop()
    queue: asyncio.Queue = asyncio.Queue()
    client = njy.NjyClient(address, log=lambda _msg: None)

    async def notify(title: str, body: str, app_type: int) -> None:
        packet = bridge.safe_frame(njy.make_notification(app_type, title, body))
        await client.send(packet)
        queue.put_nowait(bridge.BridgeEvent(
            "pc.notification_sent",
            data={"title": title, "body": body, "app_type": app_type}))

    async def find(seconds: float) -> None:
        on = bridge.safe_frame(njy.make_find_watch(True))
        off = bridge.safe_frame(njy.make_find_watch(False))
        await client.send(on)
        try:
            await asyncio.sleep(seconds)
        finally:
            await client.send(off)

    async def read(command: int, timeout: float = 5.0) -> None:
        # The reply is broadcast as a normal bridge event to every client.
        await client.request(command, timeout=timeout)

    runner = bridge.ActionRunner(notify=notify, allow_exec=args.allow_exec,
                                 notify_min_interval=args.notify_min_interval)
    engine = bridge.Bridge(rules, runner=runner)

    server = None
    if args.listen:
        host, port = bridge.parse_listen(args.listen)
        if host not in ("127.0.0.1", "localhost", "::1") and not args.token:
            raise RuntimeError("non-loopback --listen needs --token")
        server = bridge.BridgeServer(notify=notify, find=find, read=read,
                                     token=args.token,
                                     allow_find=args.allow_find)
        await server.start(host, port)
        if not args.json:
            print(f"Bridge listening on {host}:{port}", file=sys.stderr)

    def on_frame(frame, decoded) -> None:
        for item in bridge.normalize_decoded(decoded, raw_hex=frame.raw.hex()):
            loop.call_soon_threadsafe(queue.put_nowait, item)

    client.on_frame = on_frame

    async def consume() -> None:
        while True:
            item = await queue.get()
            _emit_bridge_event(item, args, events_fh)
            if server is not None:
                await server.broadcast(item)
            _emit_hook_results(await engine.handle(item), args)

    task = asyncio.create_task(consume())
    poll_task = None
    try:
        await client.connect()
        queue.put_nowait(bridge.BridgeEvent(
            "link.connected", data={"address": address}))
        if args.poll > 0:
            poll_task = asyncio.create_task(_poll_live(client, args.poll))
        if args.seconds > 0:
            try:
                await asyncio.wait_for(task, timeout=args.seconds)
            except asyncio.TimeoutError:
                pass
        else:
            await task
    finally:
        if poll_task is not None:
            poll_task.cancel()
        if not task.done():
            task.cancel()
        await asyncio.gather(task, *([poll_task] if poll_task else []),
                             return_exceptions=True)
        await client.disconnect()
        if server is not None:
            await server.stop()
    return 0


def cmd_bridge(args: argparse.Namespace) -> int:
    try:
        rules = bridge.load_rules(args.rules) if args.rules else []
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"Rules error: {exc}", file=sys.stderr)
        return 1
    if args.allow_exec:
        print("WARNING: --allow-exec lets hook rules run local programs.",
              file=sys.stderr)
    events_fh = None
    if args.events:
        events_fh = open(args.events, "a", encoding="utf-8")
    try:
        if args.replay:
            return asyncio.run(_run_bridge_replay(args, rules, events_fh))
        _require_bleak()
        return asyncio.run(_run_bridge_live(args, rules, events_fh))
    finally:
        if events_fh is not None:
            events_fh.close()


# --- read-only vendor firmware check --------------------------------------

async def _read_identity(address: str, timeout: float) -> tuple[str, bytes]:
    client = njy.NjyClient(address, log=lambda _msg: None)
    await client.connect()
    try:
        firmware = await client.request(njy.CMD_FIRMWARE, timeout=timeout)
        product = await client.request(njy.CMD_PRODUCT_ID, timeout=timeout)
        text = firmware.payload.decode("ascii", "replace").strip("\x00 ")
        return text, product.payload
    finally:
        await client.disconnect()


def _confirm_vendor_lookup(args: argparse.Namespace) -> bool:
    if args.yes:
        return True
    if not sys.stdin.isatty():
        print("Refusing the vendor request without --yes in a non-interactive "
              "shell.", file=sys.stderr)
        return False
    answer = input("POST firmware metadata to http://api.microwear.com/api/ ? "
                   "[y/N] ")
    if answer.strip().lower() not in ("y", "yes"):
        print("Cancelled; no request made.")
        return False
    return True


def cmd_update_check(args: argparse.Namespace) -> int:
    dfu_version = args.dfu_version
    product_hex = args.product_hex
    if args.address:
        _require_bleak()
        try:
            firmware, product = asyncio.run(
                _read_identity(args.address, args.timeout))
        except Exception as exc:
            print(f"Could not read the watch: {exc}", file=sys.stderr)
            return 1
        dfu_version = dfu_version or firmware
        if product:
            product_hex = product.hex().upper()
        if not args.json:
            print(f"Read firmware {firmware}  product {product_hex}")
    if not dfu_version:
        print("update-check needs --dfu-version or --address.", file=sys.stderr)
        return 1
    if not _confirm_vendor_lookup(args):
        return 1

    query = cloud.DfuQuery(
        dfu_version=dfu_version, product_hex=product_hex, lcd=args.lcd,
        tool_version=args.tool_version,
        include_hardware_info=not args.no_hardware_info, lang=args.lang)
    try:
        result = cloud.fetch_dfu_check(query, allow_network=True)
    except cloud.VendorLookupError as exc:
        print(f"Vendor lookup failed: {exc}", file=sys.stderr)
        return 1

    out_dir = Path("captures")
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"update_check_{int(time.time())}.json"
    path.write_text(json.dumps(result.raw, ensure_ascii=False, indent=2),
                    encoding="utf-8")

    if args.json:
        _print_json(result.as_dict())
        return 0
    if result.update_available:
        print(f"Update advertised: {result.app_version or '(no version)'}  "
              f"updateFlag={result.update_flag}")
        if result.url:
            print(f"Image URL: {result.url}")
        print("No image was downloaded and nothing was sent to the watch; "
              "flashing is blocked.")
    else:
        print(f"No update advertised (updateFlag={result.update_flag}).")
    if not result.success:
        print(f"Vendor reply was not successful: {result.message or result.code}")
    print(f"Raw reply cached to {path} (unverified server data).")
    return 0


# --- multi-watch group -----------------------------------------------------

async def _run_group(args) -> dict:
    grp = group_mod.WatchGroup(name_filter=args.name,
                               max_watches=args.max,
                               scan_interval=args.interval)
    if args.address:
        await grp.add(args.address, connect=True)
    deadline = time.time() + args.seconds if args.seconds > 0 else None
    notified = False
    found = False
    last_poll = 0.0
    broadcasts: list[dict] = []
    try:
        while True:
            await grp.scan_once(timeout=args.scan_timeout)
            ready = grp.ready_targets
            if ready and args.notify and not notified:
                packet = njy.make_notification(args.type, args.title, args.notify)
                results = await grp.broadcast(packet)
                broadcasts.append({"action": "notify",
                                   "results": [r.as_dict() for r in results]})
                notified = True
            if ready and args.find and not found:
                on = await grp.broadcast(njy.make_find_watch(True))
                await asyncio.sleep(2.0)
                off = await grp.broadcast(njy.make_find_watch(False))
                broadcasts.append({"action": "find",
                                   "on": [r.as_dict() for r in on],
                                   "off": [r.as_dict() for r in off]})
                found = True
            if ready and args.poll > 0 and time.time() - last_poll >= args.poll:
                await grp.request_all(njy.CMD_SYNC_REQUEST, timeout=3.0)
                last_poll = time.time()
            if not args.json:
                print(f"{len(grp.targets)} watch(es), {len(ready)} ready")
            if args.once:
                break
            if deadline is not None and time.time() >= deadline:
                break
            await asyncio.sleep(args.interval)
    finally:
        await grp.disconnect_all()
    return {"targets": grp.as_dict(), "broadcasts": broadcasts,
            "notified": notified, "find": found,
            "scan_error": grp.last_scan_error}


def cmd_group(args: argparse.Namespace) -> int:
    _require_bleak()
    result = asyncio.run(_run_group(args))
    if args.json:
        _print_json(result)
        return 0
    rows = result["targets"]
    if not rows:
        print("No watches found. Keep the watch awake and close MActive Pro.")
        return 2
    print(f"\n{'Name':<18} {'Address':<18} {'State':<12} RSSI")
    print("-" * 60)
    for row in rows:
        print(f"{(row['name'] or '(unnamed)'):<18} {row['address']:<18} "
              f"{row['state']:<12} {row['rssi'] if row['rssi'] is not None else '-'}")
    for item in result["broadcasts"]:
        print(json.dumps(item, default=_json_default))
    return 0


# --- tui / dispatch --------------------------------------------------------

def cmd_tui(args: argparse.Namespace) -> int:
    cfg = config.load_config(getattr(args, "config", None))
    if getattr(args, "plain", False):
        cfg.ui.plain = True
    if getattr(args, "lite", False):
        from arrowwatch.tui.lite import run_lite
        return run_lite(simulate=args.simulate, theme=args.theme,
                        animation=not args.no_animation, cfg=cfg,
                        fixed_clock=getattr(args, "fixed_clock", False),
                        script=getattr(args, "script", None),
                        bridge=getattr(args, "bridge", None),
                        bridge_token=getattr(args, "bridge_token", None))
    try:
        from arrowwatch.tui.app import run as run_tui
    except ModuleNotFoundError:
        interactive = sys.stdin.isatty() and sys.stdout.isatty()
        if interactive:
            print("Textual is not installed; starting the lite console "
                  "(--lite).", file=sys.stderr)
            from arrowwatch.tui.lite import run_lite
            return run_lite(simulate=args.simulate, theme=args.theme,
                            animation=not args.no_animation, cfg=cfg,
                            fixed_clock=getattr(args, "fixed_clock", False),
                            script=getattr(args, "script", None),
                            bridge=getattr(args, "bridge", None),
                            bridge_token=getattr(args, "bridge_token", None))
        print("The TUI needs Textual. Install it with:", file=sys.stderr)
        print("  python -m pip install -r requirements-tui.txt", file=sys.stderr)
        print("Or use the zero-dependency console: watchinese tui --lite",
              file=sys.stderr)
        return 1
    return run_tui(simulate=args.simulate, theme=args.theme,
                   animation=not args.no_animation, cfg=cfg,
                   fixed_clock=getattr(args, "fixed_clock", False),
                   script=getattr(args, "script", None),
                   many=getattr(args, "many", None),
                   scan_interval=getattr(args, "scan_interval", None),
                   max_watches=getattr(args, "max_watches", None))


def _add_ble(parser: argparse.ArgumentParser, name_default: str = "AR415") -> None:
    parser.add_argument("--address", default=None, help="BLE address; omit to scan.")
    parser.add_argument("--name", default=name_default,
                        help="Name filter when scanning.")
    parser.add_argument("--scan-timeout", type=float, default=8.0)


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help="Machine-readable output.")
    common.add_argument("--config", default=None,
                        help="Path to watchinese.toml (default: ./watchinese.toml).")

    p = argparse.ArgumentParser(
        prog="watchinese",
        description="Keyboard-first console for the Arrow AR415PRO (NJY protocol).",
        epilog="Safety: cmd 200/201/202 (OTA) are refused by the core guard.")
    p.add_argument("--version", action="version", version=f"watchinese {VERSION}")
    sub = p.add_subparsers(dest="command", metavar="COMMAND")

    scan = sub.add_parser("scan", parents=[common],
                          help="List BLE devices without connecting.")
    scan.add_argument("--name", default=None, help="Substring filter on the name.")
    scan.add_argument("--address", default=None, help="Exact BLE address filter.")
    scan.add_argument("--timeout", type=float, default=8.0)
    scan.set_defaults(func=cmd_scan)

    info = sub.add_parser("info", parents=[common],
                          help="Read device, firmware, battery and config.")
    info.add_argument("--address", default=None, help="BLE address; omit to scan.")
    info.add_argument("--name", default="AR415", help="Name filter when scanning.")
    info.add_argument("--timeout", type=float, default=5.0)
    info.set_defaults(func=cmd_info)

    replay = sub.add_parser("replay", parents=[common],
                        help="Replay a JSONL capture offline.")
    replay.add_argument("file", help="JSONL capture with {ts,direction,raw} lines.")
    replay.add_argument("--include-tx", action="store_true",
                        help="Also emit TX entries from the capture.")
    replay.set_defaults(func=cmd_replay)

    notify = sub.add_parser("notify", parents=[common],
                            help="Send one cmd-11 notification.")
    _add_ble(notify)
    notify.add_argument("--title", default="", help="Title (optional).")
    notify.add_argument("--body", required=True, help="Body (120 UTF-8 bytes max).")
    notify.add_argument("--type", type=_app_type, default=3,
                        help="App type: 3 SMS (default), 9 WeChat, 10 WhatsApp, "
                             "or a name such as sms/wechat/whatsapp.")
    notify.set_defaults(func=cmd_notify)

    health = sub.add_parser("health", parents=[common],
                            help="Read day histories or stream ECG.")
    _add_ble(health)
    health.add_argument("--hr", action="store_true", help="Include HR history.")
    health.add_argument("--spo2", action="store_true", help="Include SpO2 history.")
    health.add_argument("--bp", action="store_true", help="Include BP history.")
    health.add_argument("--ecg", type=int, default=0, metavar="SECONDS",
                        help="Start cmd 29, stream for N seconds, then stop.")
    health.add_argument("--listen", type=float, default=0.0,
                        help="Extra seconds to collect pushed frames.")
    health.set_defaults(func=cmd_health)

    activity = sub.add_parser("activity", parents=[common],
                              help="Read steps/sleep/sport/workouts.")
    _add_ble(activity)
    for mode in ACTIVITY_COMMANDS:
        activity.add_argument(f"--{mode}", action="store_true",
                              help=f"Read {mode}.")
    activity.add_argument("--csv", action="store_true", help="CSV instead of JSON.")
    activity.set_defaults(func=cmd_activity)

    settings = sub.add_parser("settings", parents=[common],
                              help="Show device config or write settings.")
    _add_ble(settings)
    settings.add_argument("--show", action="store_true",
                          help="Read cmd 102 (also the default when --set is absent).")
    settings.add_argument("--set", action="append", default=[],
                          metavar="KEY=VALUE",
                          help="Write a setting; repeatable. Keys: "
                               + ", ".join(SETTINGS_KEYS))
    settings.set_defaults(func=cmd_settings)

    cards = sub.add_parser("cards", parents=[common],
                           help="QR / weather / women's-health cards.")
    _add_ble(cards)
    cards.add_argument("kind", choices=["qr", "weather", "women"])
    cards.add_argument("--content", default=None, help="QR content (230 B max).")
    cards.add_argument("--type", type=int, default=0, help="QR type.")
    cards.add_argument("--weather-type", type=int, default=0)
    cards.add_argument("--temp", type=int, default=20)
    cards.add_argument("--mode", type=int, default=1)
    cards.add_argument("--cycle", type=int, default=28)
    cards.add_argument("--advance", type=int, default=3)
    cards.add_argument("--duration", type=int, default=5)
    cards.add_argument("--enabled", type=int, default=1)
    cards.add_argument("--remind", type=int, default=0)
    cards.set_defaults(func=cmd_cards)

    find = sub.add_parser("find", parents=[common],
                          help="Play the find-watch alert (explicit action).")
    _add_ble(find)
    find.add_argument("--seconds", type=float, default=2.0)
    find.set_defaults(func=cmd_find)

    inspect = sub.add_parser("inspect", parents=[common],
                             help="Listen and dump raw frames.")
    _add_ble(inspect)
    inspect.add_argument("--seconds", type=float, default=10.0)
    inspect.add_argument("--filter", default="", help="Substring filter.")
    inspect.set_defaults(func=cmd_inspect)

    store = sub.add_parser("store", parents=[common],
                           help="Store maintenance (prune).")
    store.add_argument("action", choices=["prune"])
    store.add_argument("--db", default="watchinese.db")
    store.add_argument("--days", type=int, default=30)
    store.add_argument("--all-notifications", action="store_true")
    store.set_defaults(func=cmd_store)

    capabilities = sub.add_parser("capabilities", parents=[common],
                                  help="Show the command registry; --fetch is opt-in.")
    capabilities.add_argument("--fetch", action="store_true",
                              help="POST firmware/hardware to the vendor host.")
    capabilities.add_argument("--yes", action="store_true",
                              help="Skip the interactive confirmation.")
    capabilities.add_argument("--firmware", default="NJ-F3W-2.0.2")
    capabilities.add_argument("--hardware", default="463357")
    capabilities.set_defaults(func=cmd_capabilities)

    bridge_parser = sub.add_parser(
        "bridge", parents=[common],
        help="Relay watch events to PC tools and accept notify/find controls.")
    _add_ble(bridge_parser)
    bridge_parser.add_argument(
        "--rules", default=None, metavar="FILE",
        help="JSON hook rules (log/notify/webhook/exec).")
    bridge_parser.add_argument(
        "--replay", default=None, metavar="FILE",
        help="Replay a JSONL capture instead of using BLE.")
    bridge_parser.add_argument(
        "--include-tx", action="store_true",
        help="Include TX entries when used with --replay.")
    bridge_parser.add_argument(
        "--listen", default=None, metavar="HOST:PORT",
        help="Serve loopback JSON-lines events/controls (default port 8765).")
    bridge_parser.add_argument("--token", default=None,
                               help="Require this token on the control socket.")
    bridge_parser.add_argument(
        "--allow-find", action="store_true",
        help="Allow the control socket to play the find-watch alert.")
    bridge_parser.add_argument(
        "--allow-exec", action="store_true",
        help="Allow exec hook actions (arbitrary local programs).")
    bridge_parser.add_argument(
        "--events", default=None, metavar="FILE",
        help="Append every bridge event as JSONL to this file.")
    bridge_parser.add_argument(
        "--poll", type=float, default=0.0, metavar="SECONDS",
        help="Request the read-only 105 snapshot every N seconds (0 = off).")
    bridge_parser.add_argument(
        "--seconds", type=float, default=0.0,
        help="Stop after N seconds (0 = run until Ctrl+C).")
    bridge_parser.add_argument(
        "--notify-min-interval", type=float, default=1.0,
        help="Minimum seconds between hook notifications (default 1).")
    bridge_parser.set_defaults(func=cmd_bridge)

    update = sub.add_parser(
        "update-check", parents=[common],
        help="Read-only vendor firmware metadata check (opt-in network).")
    _add_ble(update)
    update.add_argument("--dfu-version", default=None,
                        help="Firmware string; omit to read it from --address.")
    update.add_argument("--product-hex", default=cloud.DEFAULT_PRODUCT_HEX,
                        help="Product id as hex (cmd 60 bytes).")
    update.add_argument("--lcd", type=int, default=0)
    update.add_argument("--tool-version", default="")
    update.add_argument("--lang", default="en")
    update.add_argument("--no-hardware-info", action="store_true",
                        help="Omit the hardwareInfo field.")
    update.add_argument("--timeout", type=float, default=5.0,
                        help="BLE read timeout when --address is used.")
    update.add_argument("--yes", action="store_true",
                        help="Skip the interactive network confirmation.")
    update.set_defaults(func=cmd_update_check)

    group_parser = sub.add_parser(
        "group", parents=[common],
        help="Scan/connect multiple watches and broadcast one command.")
    _add_ble(group_parser)
    group_parser.add_argument("--interval", type=float, default=5.0,
                              help="Seconds between auto-add scans.")
    group_parser.add_argument("--seconds", type=float, default=0.0,
                              help="Stop after N seconds (0 = until Ctrl+C).")
    group_parser.add_argument("--max", type=int, default=0,
                              help="Maximum watches to keep (0 = no cap).")
    group_parser.add_argument("--once", action="store_true",
                              help="Scan once, connect, then exit.")
    group_parser.add_argument("--notify", default=None,
                              help="Broadcast this notification once.")
    group_parser.add_argument("--title", default="Watchinese")
    group_parser.add_argument("--type", type=_app_type, default=3)
    group_parser.add_argument("--find", action="store_true",
                              help="Broadcast the find-watch alert once.")
    group_parser.add_argument("--poll", type=float, default=0.0,
                              help="Request the 105 snapshot every N seconds.")
    group_parser.set_defaults(func=cmd_group)

    tui = sub.add_parser("tui", help="Launch the interactive console.")
    tui.add_argument("--simulate", default=None, metavar="FILE",
                     help="Replay a JSONL capture instead of using BLE.")
    tui.add_argument("--script", default=None, metavar="FILE",
                     help="Alias for --simulate: use a capture as scripted replies.")
    tui.add_argument("--fixed-clock", action="store_true",
                     help="Deterministic clock for snapshots.")
    tui.add_argument("--theme", default=None)
    tui.add_argument("--no-animation", action="store_true")
    tui.add_argument("--plain", action="store_true",
                     help="ASCII glyphs, no animation.")
    tui.add_argument("--lite", action="store_true",
                     help="Zero-dependency ASCII console (stdlib only; "
                          "Termux/Android friendly).")
    tui.add_argument("--bridge", default=None, metavar="HOST:PORT",
                     help="Connect the lite console to a PC bridge over TCP "
                          "(the phone has no BLE).")
    tui.add_argument("--bridge-token", default=None,
                     help="Token for a non-loopback bridge listener.")
    tui.add_argument("--many", action=argparse.BooleanOptionalAction,
                     default=None,
                     help="Start in multi-watch mode (--many/--no-many).")
    tui.add_argument("--scan-interval", type=float, default=None,
                     help="Seconds between multi-watch auto-add scans.")
    tui.add_argument("--max-watches", type=int, default=None,
                     help="Maximum watches to keep (0 = no cap).")
    tui.set_defaults(func=cmd_tui)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        # `watchinese` with no subcommand launches the TUI (prompt.md §4.1).
        args = argparse.Namespace(simulate=None, theme=None,
                                  no_animation=False, plain=False,
                                  config=None, lite=False, bridge=None,
                                  bridge_token=None, fixed_clock=False,
                                  script=None)
        return cmd_tui(args)

    try:
        config.load_config(getattr(args, "config", None))
    except config.ConfigError as exc:
        print(f"Config error: {exc}", file=sys.stderr)
        return 1

    try:
        return args.func(args)
    except safety.BlockedCommand as exc:
        print(f"Blocked: {exc}", file=sys.stderr)
        return 3
    except KeyboardInterrupt:
        return 130
    except Exception as exc:  # keep CLI errors actionable
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())