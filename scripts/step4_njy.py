#!/usr/bin/env python3
"""Step 4 (NJY) - talk to the Arrow AR415PRO over the MActive Pro / NJY protocol.

Confirmed service: 000001ff-3c17-d293-8e48-14fe2e4da212
  write ff02, notify ff03, frames start 0xBC.

This script only uses normal read/write commands. It never writes firmware.

    python scripts/step4_njy.py --name AR415
    python scripts/step4_njy.py --address 24:06:11:50:01:A7
    python scripts/step4_njy.py --address ... --listen 30
    python scripts/step4_njy.py --address ... --notify "hello" --notify-title Test --msg-id 3
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from arrowwatch import njy, scanner


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="NJY/MActive Pro client for the Arrow AR415PRO.")
    p.add_argument("address", nargs="?", help="BLE address; omit to scan.")
    p.add_argument("--address", dest="address_opt", default=None, help="BLE address (alias).")
    p.add_argument("--name", default=None, help="Substring filter on advertised name.")
    p.add_argument("--scan-timeout", type=float, default=10.0)
    p.add_argument("--listen", type=float, default=8.0, help="Seconds to listen for pushed frames.")
    p.add_argument("--ecg-seconds", type=float, default=0.0,
                   help="Start the cmd-29 measurement, listen this long, then stop.")
    p.add_argument("--set-time", action=argparse.BooleanOptionalAction, default=True)
    p.add_argument("--notify", metavar="BODY", help="Send a test notification.")
    p.add_argument("--notify-title", default="Test")
    p.add_argument("--msg-id", type=int, default=3,
                   help="App message type (1 in-call, 2 missed call, 3 SMS, "
                        "7 QQ, 9 WeChat, 10 WhatsApp, ...). Translated to the "
                        "wire id the way the app does.")
    p.add_argument("--write-uuid", default=njy.WRITE_UUID)
    p.add_argument("--notify-uuid", default=njy.NOTIFY_UUID)
    p.add_argument("--log", default=None)
    p.add_argument("--json", action="store_true")
    return p


async def pick_address(args: argparse.Namespace) -> str:
    devices = scanner.filter_devices(await scanner.scan(args.scan_timeout), args.name)
    if not devices:
        raise SystemExit(f"No BLE devices matched {args.name!r}.")
    scanner.print_advertisements(devices)
    if len(devices) == 1:
        return devices[0].address
    if not sys.stdin.isatty():
        raise SystemExit("Pass an address when running non-interactively.")
    return devices[int(input(f"Select 1-{len(devices)}: ")) - 1].address


async def run(args: argparse.Namespace) -> int:
    address = args.address_opt or args.address or await pick_address(args)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_path = Path(args.log) if args.log else Path("captures") / f"njy_{stamp}.jsonl"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_file = log_path.open("w", encoding="utf-8")

    def on_frame(frame: njy.Frame, decoded: dict) -> None:
        log_file.write(json.dumps({"ts": datetime.now().isoformat(timespec="milliseconds"),
                                   "raw": frame.raw.hex(), **decoded}) + "\n")
        log_file.flush()

    client = njy.NjyClient(address, write_uuid=args.write_uuid,
                           notify_uuid=args.notify_uuid, on_frame=on_frame)
    try:
        await client.connect()
        if args.set_time:
            await client.send(njy.make_set_time())
            print(f"Time set: {njy.set_time_payload().hex()}")
        await client.set_phone_type()

        info = await client.device_info()
        print("Device info:", info)
        battery = await client.battery()
        print("Battery:", battery)

        for cmd, label in ((njy.CMD_HR_DAY, "HR"), (njy.CMD_SPO2_DAY, "SpO2"),
                           (njy.CMD_BP_DAY, "BP")):
            try:
                samples = await client.read_day(cmd)
                print(f"{label} history: {len(samples)} sample(s)")
                for s in samples[-4:]:
                    print("  ", s)
            except asyncio.TimeoutError:
                print(f"{label} history: no response")

        if args.notify:
            packet = njy.make_notification(args.msg_id, args.notify_title, args.notify)
            await client.send(packet)
            print(f"Notification sent: {args.notify_title}: {args.notify}")
            print(f"Frame: {packet.hex()}")

        if args.ecg_seconds > 0:
            print(f"Starting measurement for {args.ecg_seconds:.0f}s ...")
            await client.start_measurement(True)
            await asyncio.sleep(args.ecg_seconds)
            await client.start_measurement(False)
            ecg = [f for f in client.frames if f.get("ecg_status") == "sample"]
            values = [f["ecg_value"] for f in ecg]
            print(f"ECG samples: {len(values)}")
            if values:
                print(f"  first={values[:8]} last={values[-8:]} "
                      f"min={min(values)} max={max(values)} avg={sum(values) / len(values):.1f}")

        print(f"Listening {args.listen:.0f}s for pushed frames (start a measurement on the watch) ...")
        await client.listen(args.listen)

        if args.json:
            print(json.dumps(client.frames, indent=2))
        return 0
    finally:
        await client.disconnect()
        log_file.close()
        print(f"Frame log: {log_path}")


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return asyncio.run(run(args))
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        print("Close MActive Pro on the phone and forget/unpair the watch, then retry.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())