#!/usr/bin/env python3
"""Auto-connect to the Arrow watch and log the full connection pipeline.

Run it; it scans, connects, negotiates MTU, discovers GATT, subscribes to the
notify characteristic, runs the MActive Pro handshake, and holds the link so
you can see the connected state on the watch.

    python connect_test.py
    python connect_test.py --seconds 120
    python connect_test.py --address 24:06:11:50:01:A7 --no-handshake

Log: captures/connect_YYYYmmdd_HHMMSS.log
This script does not read sensors or write firmware.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import time
from datetime import datetime
from pathlib import Path

from bleak import BleakClient, BleakScanner

from arrowwatch import njy


class Log:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.fh = path.open("w", encoding="utf-8")
        self.t0 = time.monotonic()

    def __call__(self, message: str) -> None:
        line = f"[{time.monotonic() - self.t0:8.3f}s] {message}"
        print(line, flush=True)
        self.fh.write(line + "\n")
        self.fh.flush()

    def close(self) -> None:
        self.fh.close()


async def scan_for(log: Log, address: str | None, name: str,
                   timeout: float, attempts: int) -> tuple[str, str] | None:
    for attempt in range(1, attempts + 1):
        log(f"SCAN {attempt}/{attempts}: looking for {name!r} for {timeout:.0f}s")
        found = await BleakScanner.discover(timeout=timeout, return_adv=True)
        matches = []
        for addr, (device, adv) in found.items():
            dev_name = (device.name or adv.local_name or "").strip()
            if address and addr.lower() == address.lower():
                matches.append((addr, dev_name, adv.rssi, adv))
            elif not address and name.lower() in dev_name.lower():
                matches.append((addr, dev_name, adv.rssi, adv))
        log(f"SCAN {attempt}: {len(found)} BLE device(s), {len(matches)} match(es)")
        for addr, dev_name, rssi, adv in matches:
            log(f"  MATCH name={dev_name!r} address={addr} rssi={rssi}")
            log(f"        service_uuids={[str(u) for u in (adv.service_uuids or [])]}")
            log(f"        manufacturer_data={ {str(k): v.hex() for k, v in (adv.manufacturer_data or {}).items()} }")
            log(f"        service_data={ {str(k): v.hex() for k, v in (adv.service_data or {}).items()} }")
        if matches:
            matches.sort(key=lambda x: -(x[2] or -999))
            return matches[0][0], matches[0][1]
        if attempt < attempts:
            log("SCAN: no match, retrying")
    return None


async def connect_with_retries(log: Log, address: str, retries: int,
                               disconnected: asyncio.Event) -> BleakClient | None:
    def on_disconnect(_client) -> None:
        disconnected.set()

    for attempt in range(1, retries + 1):
        log(f"CONNECT {attempt}/{retries}: {address}")
        client = BleakClient(address, timeout=30.0, disconnected_callback=on_disconnect)
        try:
            await client.connect()
        except Exception as exc:
            log(f"CONNECT {attempt}: failed: {exc}")
            await asyncio.sleep(1.0)
            continue
        if client.is_connected:
            log(f"CONNECT {attempt}: link established")
            return client
        log(f"CONNECT {attempt}: not connected")
        await asyncio.sleep(1.0)
    return None


async def run(args: argparse.Namespace) -> int:
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log = Log(Path(args.log) if args.log else Path("captures") / f"connect_{stamp}.log")
    log(f"=== Arrow connection test === {datetime.now().isoformat(timespec='seconds')}")
    log(f"log file: {log.path}")

    disconnected = asyncio.Event()
    client = None
    try:
        # 1. scan / auto-select
        target = await scan_for(log, args.address, args.name, args.scan_timeout, args.scan_attempts)
        if not target:
            log("RESULT: watch not found. Is it on and is MActive Pro disconnected?")
            return 2
        address, watch_name = target
        log(f"SELECTED name={watch_name!r} address={address}")

        # 2. link
        client = await connect_with_retries(log, address, args.retries, disconnected)
        if not client:
            log("RESULT: could not connect")
            return 1

        # 3. MTU
        log(f"MTU: current={getattr(client, 'mtu_size', '?')}")
        if hasattr(client, "request_mtu"):
            try:
                await client.request_mtu(191)
                log(f"MTU: requested 191, now={getattr(client, 'mtu_size', '?')}")
            except Exception as exc:
                log(f"MTU: request failed: {exc}")

        # 4. GATT
        services = list(client.services)
        log(f"GATT: {len(services)} service(s)")
        for svc in services:
            log(f"  SERVICE {svc.uuid}")
            for ch in svc.characteristics:
                log(f"    CHAR {str(ch.uuid).lower()} [{','.join(ch.properties)}]")

        # 5. notifications
        assembler = njy.FrameAssembler()
        firmware_event = asyncio.Event()

        def on_notify(_sender, data: bytearray) -> None:
            raw = bytes(data)
            log(f"RX raw {raw.hex()}")
            for frame in assembler.feed(raw):
                log(f"   frame {frame}")
                if frame.command == njy.CMD_FIRMWARE:
                    firmware_event.set()

        await client.start_notify(njy.NOTIFY_UUID, on_notify)
        log(f"NOTIFY: subscribed {njy.NOTIFY_UUID}")

        # 6. app handshake
        if args.handshake:
            log("HANDSHAKE: set time")
            await client.write_gatt_char(njy.WRITE_UUID, njy.make_set_time(), response=False)
            log(f"  TX {njy.make_set_time().hex()}")
            await asyncio.sleep(0.2)
            phone = njy.build(njy.CMD_PHONE_SYSTEM, b"\x02\x02", njy.CTRL_WRITE)
            log("HANDSHAKE: phone type = Android")
            await client.write_gatt_char(njy.WRITE_UUID, phone, response=False)
            log(f"  TX {phone.hex()}")
            await asyncio.sleep(0.2)
            request = njy.read(njy.CMD_FIRMWARE)
            log("HANDSHAKE: firmware read")
            await client.write_gatt_char(njy.WRITE_UUID, request, response=False)
            log(f"  TX {request.hex()}")
            try:
                await asyncio.wait_for(firmware_event.wait(), timeout=3.0)
                log("HANDSHAKE: firmware reply received")
            except asyncio.TimeoutError:
                log("HANDSHAKE: no firmware reply (link may still be up)")

        # 7. hold
        log(f"HOLD: keeping the link for {args.seconds:.0f}s; watch for the connected state")
        deadline = time.monotonic() + args.seconds
        last_report = 0
        while time.monotonic() < deadline:
            if disconnected.is_set():
                log("RESULT: watch disconnected the link")
                return 1
            elapsed = int(args.seconds - max(0.0, deadline - time.monotonic()))
            if elapsed >= 5 and elapsed // 5 > last_report:
                last_report = elapsed // 5
                print(f"  still connected: {elapsed}s / {args.seconds:.0f}s", flush=True)
            await asyncio.sleep(0.5)
        log("RESULT: connection held for the full duration")
        return 0
    except KeyboardInterrupt:
        log("RESULT: stopped by user")
        return 0
    finally:
        if client:
            try:
                await client.stop_notify(njy.NOTIFY_UUID)
            except Exception:
                pass
            try:
                await client.disconnect()
            except Exception:
                pass
        log("DISCONNECTED: link closed")
        log.close()


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Auto-connect to the Arrow watch and log the pipeline.")
    p.add_argument("--address", default=None, help="Watch BLE address. Omit to scan by name.")
    p.add_argument("--name", default="AR415", help="Name filter (default: AR415).")
    p.add_argument("--scan-timeout", type=float, default=8.0)
    p.add_argument("--scan-attempts", type=int, default=3)
    p.add_argument("--retries", type=int, default=3, help="Connect attempts.")
    p.add_argument("--seconds", type=float, default=60.0, help="How long to hold the link.")
    p.add_argument("--handshake", action=argparse.BooleanOptionalAction, default=True,
                   help="Send the MActive Pro time/phone-type/firmware-read sequence.")
    p.add_argument("--log", default=None)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return asyncio.run(run(args))
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())