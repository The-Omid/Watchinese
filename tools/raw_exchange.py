#!/usr/bin/env python3
"""Send one hex frame to a characteristic and log notifications.

This is a manual replay tool for protocol work. It does not understand the
payload; it just writes the bytes you give it and prints what comes back.

    python tools/raw_exchange.py 24:06:11:50:01:A7 \
        --write-uuid c551c36a-0377-4a29-9657-74ffb655a188 \
        --hex "CD 00 06 12 01 18 00 01 01" --seconds 8

Use --notify-uuid when the reply arrives on a different characteristic.
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from bleak import BleakClient


def printable(data: bytes) -> str:
    text = "".join(chr(b) if 32 <= b < 127 else "." for b in data)
    return f"{data.hex()}  |{text}|"


async def run(address: str, write_uuid: str | None, hex_data: str,
              notify_uuid: str | None, seconds: float, timeout: float) -> int:
    payload = bytes.fromhex(hex_data.replace(" ", "").replace("0x", "").replace(",", ""))
    client = BleakClient(address, timeout=timeout)
    await client.connect()

    target = None
    if write_uuid:
        target = write_uuid.lower()
    else:
        for svc in client.services:
            for ch in svc.characteristics:
                if {"write", "write-without-response"} & set(ch.properties):
                    target = str(ch.uuid).lower()
                    break
            if target:
                break
    if not target:
        print("No writable characteristic found.", file=sys.stderr)
        return 2

    rx = (notify_uuid or target).lower()
    props = set()
    for svc in client.services:
        for ch in svc.characteristics:
            if str(ch.uuid).lower() == target:
                props = set(ch.properties)
    response = "write" in props

    print(f"Connected {address}  MTU={getattr(client, 'mtu_size', '?')}")
    print(f"TX {target}  response={response}  bytes={payload.hex()}")
    print(f"RX {rx}  listening {seconds:.0f}s")

    count = 0

    def handler(_sender, data: bytearray) -> None:
        nonlocal count
        count += 1
        print(f"  NOTIFY {printable(bytes(data))}")

    subscribed = False
    try:
        await client.start_notify(rx, handler)
        subscribed = True
    except Exception as exc:
        print(f"  subscribe on {rx} failed: {exc}")

    try:
        await client.write_gatt_char(target, payload, response=response)
    except Exception as exc:
        print(f"  write failed: {exc}")
        if subscribed:
            await client.stop_notify(rx)
        await client.disconnect()
        return 1

    await asyncio.sleep(seconds)

    if subscribed:
        try:
            await client.stop_notify(rx)
        except Exception:
            pass
    await client.disconnect()
    print(f"Notifications: {count}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="One-shot hex write + notify capture.")
    p.add_argument("address")
    p.add_argument("--write-uuid", default=None)
    p.add_argument("--notify-uuid", default=None)
    p.add_argument("--hex", required=True, dest="hex_data")
    p.add_argument("--seconds", type=float, default=8.0)
    p.add_argument("--timeout", type=float, default=30.0)
    args = p.parse_args(argv)
    try:
        return asyncio.run(run(args.address, args.write_uuid, args.hex_data,
                               args.notify_uuid, args.seconds, args.timeout))
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())