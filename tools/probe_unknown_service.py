#!/usr/bin/env python3
"""Read-only probe for GATT services that are not yet identified.

It connects, lists every characteristic, reads the readable ones and subscribes
to notify/indicate. It never writes a characteristic. Use it while touching the
screen, playing audio, or opening a watch UI to see whether the unknown service
(``cc353442-...`` / ``c551c36a-...``) carries any traffic.

    python tools/probe_unknown_service.py --address 24:06:11:50:01:A7 --seconds 30
    python tools/probe_unknown_service.py --include-known --service cc353442

Evidence rule: a silent capture does not prove the service is inert; it only
means nothing was observed in that run. Record the result as unverified.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from arrowwatch.probe import interesting_services  # noqa: E402


def _props(characteristic) -> list[str]:
    raw = getattr(characteristic, "properties", ()) or ()
    return [str(item) for item in raw]


async def _probe(args: argparse.Namespace) -> int:
    try:
        from bleak import BleakClient
    except ModuleNotFoundError:
        print("bleak is not installed. Run "
              "`python -m pip install -r requirements.txt`.", file=sys.stderr)
        return 1
    from arrowwatch import scanner

    address = args.address
    if not address:
        devices = await scanner.scan(args.scan_timeout)
        matches = scanner.filter_devices(devices, args.name)
        if not matches:
            print("No watch found. Pass --address or wake the watch.",
                  file=sys.stderr)
            return 2
        address = matches[0].address
        print(f"Using {matches[0].name or '(unnamed)'} at {address}")

    captured: list[dict] = []

    def on_data(uuid: str):
        def _callback(_sender, data: bytearray) -> None:
            captured.append({"ts": time.time(), "uuid": uuid,
                             "hex": bytes(data).hex()})
            print(f"NOTIFY {uuid} {bytes(data).hex()}")
        return _callback

    client = BleakClient(address, timeout=30.0)
    await client.connect()
    try:
        services = interesting_services(
            client.services, include_known=args.include_known,
            contains=args.service)
        if not services:
            print("No matching services.")
            return 0
        subscribed = []
        for service in services:
            print(f"\nSERVICE {service.uuid}")
            for characteristic in service.characteristics:
                props = _props(characteristic)
                print(f"  CHAR {characteristic.uuid}  {'/'.join(props)}")
                if "read" in props:
                    try:
                        value = await client.read_gatt_char(characteristic)
                        print(f"    READ {bytes(value).hex()}")
                        captured.append({"ts": time.time(),
                                         "uuid": str(characteristic.uuid),
                                         "read": bytes(value).hex()})
                    except Exception as exc:
                        print(f"    READ failed: {exc}")
                if "notify" in props or "indicate" in props:
                    try:
                        await client.start_notify(
                            characteristic, on_data(str(characteristic.uuid)))
                        subscribed.append(characteristic)
                        print("    SUBSCRIBED")
                    except Exception as exc:
                        print(f"    SUBSCRIBE failed: {exc}")
        if subscribed:
            print(f"\nListening for {args.seconds:.0f}s; touch the screen or "
                  "start the watch feature now.")
            await asyncio.sleep(args.seconds)
        if args.jsonl:
            path = Path(args.jsonl)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("\n".join(json.dumps(row) for row in captured)
                            + ("\n" if captured else ""), encoding="utf-8")
            print(f"Wrote {len(captured)} record(s) to {path}")
        else:
            print(f"\n{len(captured)} record(s). No writes were sent.")
    finally:
        await client.disconnect()
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Read-only probe for unidentified GATT services.")
    parser.add_argument("--address", default=None)
    parser.add_argument("--name", default="AR415")
    parser.add_argument("--scan-timeout", type=float, default=8.0)
    parser.add_argument("--seconds", type=float, default=20.0)
    parser.add_argument("--service", default="",
                        help="Only services whose UUID contains this text.")
    parser.add_argument("--include-known", action="store_true",
                        help="Include services already documented in docs/06.")
    parser.add_argument("--jsonl", default=None,
                        help="Write captured reads/notifies to this JSONL file.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return asyncio.run(_probe(args))


if __name__ == "__main__":
    raise SystemExit(main())