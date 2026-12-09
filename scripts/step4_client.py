#!/usr/bin/env python3
"""Step 4 - connect to the watch, run the FitPro init sequence, request heart
rate, decode notifications, and optionally push a notification.

This script never writes firmware.

Usage:
    python scripts/step4_client.py                        # scan + pick
    python scripts/step4_client.py --name arrow
    python scripts/step4_client.py --address AA:BB:CC:DD:EE:FF --hr-seconds 45
    python scripts/step4_client.py --address ... --no-init --no-ack
    python scripts/step4_client.py --address ... --notify "Hello from Python" --notify-title Test
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from arrowwatch import chipdetect, fitpro, scanner
from arrowwatch.client import WARN, FitProClient


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="FitPro heart-rate / notification client (no firmware writes).")
    p.add_argument("address", nargs="?", help="BLE address. If omitted, scan and pick.")
    p.add_argument("--name", help="Substring filter on advertised name.")
    p.add_argument("--scan-timeout", type=float, default=10.0)
    p.add_argument("--init", action=argparse.BooleanOptionalAction, default=True,
                   help="Run the Gadgetbridge init sequence (default: on).")
    p.add_argument("--hr-seconds", type=float, default=30.0,
                   help="How long to listen for heart-rate notifications.")
    p.add_argument("--notify", metavar="BODY", help="Send a test notification with this body.")
    p.add_argument("--notify-title", default="", help="Notification subject/title.")
    p.add_argument("--notify-sender", default="", help="Notification sender/app name.")
    p.add_argument("--icon", default="sms", choices=sorted(fitpro.NOTIFICATION_ICONS))
    p.add_argument("--no-response", action="store_true",
                   help="Use write-without-response for all writes.")
    p.add_argument("--no-ack", action="store_true", help="Do not ACK watch notifications.")
    p.add_argument("--service-uuid", default=None)
    p.add_argument("--tx-uuid", default=None)
    p.add_argument("--rx-uuid", default=None)
    p.add_argument("--log", default=None, help="JSONL frame log path.")
    p.add_argument("--json", action="store_true", help="Print collected frames as JSON at the end.")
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
    choice = input(f"Select device number (1-{len(devices)}): ").strip()
    return devices[int(choice) - 1].address


def summarize(readings: list[dict]) -> None:
    valid = [r for r in readings if r.get("heart_rate")]
    if not valid:
        print("\nNo heart-rate samples decoded.")
        print("Try --init, keep the watch on your wrist, and confirm the app is not connected.")
        return
    hr = [r["heart_rate"] for r in valid]
    print("\n--- heart rate ---")
    print(f"samples={len(hr)}  min={min(hr)}  max={max(hr)}  avg={sum(hr) / len(hr):.1f} bpm")
    for r in valid[-5:]:
        spo2 = f"  spo2={r['spo2']}%" if r.get("spo2") else ""
        print(f"  {r['time']}  {r['heart_rate']} bpm  "
              f"pressure={r['pressure_high']}/{r['pressure_low']}{spo2}")


async def run(args: argparse.Namespace) -> int:
    print(WARN)
    address = args.address or await pick_address(args)

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_path = Path(args.log) if args.log else Path("captures") / f"session_{stamp}.jsonl"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_file = log_path.open("w", encoding="utf-8")

    def on_frame(frame: fitpro.Frame, decoded: dict) -> None:
        record = {"ts": datetime.now().isoformat(timespec="milliseconds"),
                  "raw": frame.raw.hex(), **decoded}
        log_file.write(json.dumps(record) + "\n")
        log_file.flush()

    client = FitProClient(
        address,
        service_uuid=args.service_uuid,
        tx_uuid=args.tx_uuid,
        rx_uuid=args.rx_uuid,
        request_response=not args.no_response,
        auto_ack=not args.no_ack,
        on_frame=on_frame,
    )
    try:
        await client.connect()
        services = client.services()
        verdict = chipdetect.verdict([s["uuid"] for s in services],
                                     [c["uuid"] for s in services for c in s["characteristics"]])
        print(f"GATT services: {len(services)}  family={verdict['family_name']}  "
              f"fitpro={verdict['fitpro_app_protocol']}")
        battery = await client.read_battery()
        if battery is not None:
            print(f"Battery: {battery}%")

        if args.init:
            print("Running init sequence ...")
            await client.initialize()

        print(f"Listening for heart rate for {args.hr_seconds:.0f}s ...")
        readings = await client.request_heart_rate(args.hr_seconds)
        summarize(readings)

        if args.notify:
            await client.send_notification(sender=args.notify_sender,
                                           subject=args.notify_title,
                                           body=args.notify,
                                           icon=args.icon)
            print(f"Notification sent: {args.notify!r}")
            await asyncio.sleep(1.0)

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
        print("If the watch is connected to the phone, close FitPro and forget/unpair the "
              "watch, then retry. Only one central can connect at a time.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())