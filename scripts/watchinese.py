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
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from arrowwatch import commands, config, njy, safety  # noqa: E402
from arrowwatch.models import Battery, DeviceInfo  # noqa: E402

VERSION = "0.6.0"


def _json_default(value):
    if isinstance(value, bytes):
        return value.hex()
    raise TypeError(f"{type(value).__name__} is not JSON serialisable")


def _print_json(data) -> None:
    print(json.dumps(data, indent=2, default=_json_default))


def _require_bleak() -> None:
    try:
        import bleak  # noqa: F401
    except ModuleNotFoundError as exc:
        raise SystemExit(
            "bleak is not installed. Run `python -m pip install -r requirements.txt` "
            "and retry.") from exc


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
            print("No watch found. Pass --address or turn the watch on.", file=sys.stderr)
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


# --- tui / dispatch --------------------------------------------------------

def cmd_tui(args: argparse.Namespace) -> int:
    try:
        from arrowwatch.tui.app import run as run_tui
    except ModuleNotFoundError:
        print("The TUI is not available in this build yet (Phase 3).", file=sys.stderr)
        print("Use `watchinese scan` or `watchinese info` for now.", file=sys.stderr)
        return 1
    return run_tui(simulate=args.simulate, theme=args.theme,
                   animation=not args.no_animation)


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

    tui = sub.add_parser("tui", help="Launch the interactive console.")
    tui.add_argument("--simulate", default=None, metavar="FILE",
                     help="Replay a JSONL capture instead of using BLE.")
    tui.add_argument("--theme", default=None)
    tui.add_argument("--no-animation", action="store_true")
    tui.set_defaults(func=cmd_tui)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        parser.print_help()
        return 0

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