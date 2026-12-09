#!/usr/bin/env python3
"""Read-only GATT probe: read readable characteristics and listen to notifiers.

Never writes. Useful when the watch is not the 6e400001 FitPro layout.

    python tools/probe_gatt.py 24:06:11:50:01:A7 --seconds 8
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from bleak import BleakClient


def printable(data: bytes) -> str:
    text = "".join(chr(b) if 32 <= b < 127 else "." for b in data)
    return f"{data.hex()}  |{text}|"


async def run(address: str, seconds: float, timeout: float) -> int:
    client = BleakClient(address, timeout=timeout)
    await client.connect()
    print(f"Connected {address}  MTU={getattr(client, 'mtu_size', '?')}")

    reads: list[tuple[str, str]] = []
    notifies: list[str] = []
    for svc in client.services:
        for ch in svc.characteristics:
            props = set(ch.properties)
            uuid = str(ch.uuid).lower()
            if "read" in props:
                try:
                    data = await client.read_gatt_char(ch)
                    reads.append((uuid, printable(bytes(data))))
                except Exception as exc:
                    reads.append((uuid, f"<read failed: {exc}>"))
            if {"notify", "indicate"} & props:
                notifies.append(uuid)

    print("\n--- readable characteristics ---")
    for uuid, value in reads:
        print(f"  {uuid}\n    {value}")

    seen: dict[str, int] = {}

    def make_handler(uuid: str):
        def handler(_sender, data: bytearray) -> None:
            seen[uuid] = seen.get(uuid, 0) + 1
            print(f"  NOTIFY {uuid}  {printable(bytes(data))}")
        return handler

    print(f"\n--- listening {seconds:.0f}s on {len(notifies)} notifier(s) ---")
    for uuid in notifies:
        try:
            await client.start_notify(uuid, make_handler(uuid))
        except Exception as exc:
            print(f"  subscribe failed {uuid}: {exc}")

    await asyncio.sleep(seconds)

    for uuid in notifies:
        try:
            await client.stop_notify(uuid)
        except Exception:
            pass
    await client.disconnect()

    print("\n--- summary ---")
    if not seen:
        print("  No notifications. The app may need to send a handshake first.")
    for uuid, count in sorted(seen.items()):
        print(f"  {uuid}: {count} notification(s)")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Read-only GATT inspection.")
    p.add_argument("address")
    p.add_argument("--seconds", type=float, default=8.0)
    p.add_argument("--timeout", type=float, default=30.0)
    args = p.parse_args(argv)
    try:
        return asyncio.run(run(args.address, args.seconds, args.timeout))
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())