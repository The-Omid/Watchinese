#!/usr/bin/env python3
"""Auto-connect to the Arrow AR415PRO and log the whole connection pipeline.

Run from the project root:
    python scripts/connect_test.py
    npm run connect
    python scripts/connect_test.py --seconds 300 --interactive
    python scripts/connect_test.py --no-find --no-handshake

After the link is up it sends the MActive Pro handshake and one notification
(`--title` / `--message` / `--msg-id`). The find-watch alert is separate: pass
`--find` (or run `npm run find`) to play it. It is opt-in so notification and
connection tests do not unexpectedly make the watch ring.

While holding the link, press single keys (interactive TTY only):
    ?  help        i  device info     b  battery
    t  set time    n  notification    f  find-watch alert
    s  status      q  quit

Logs: captures/connect_*.log and captures/connect_*.summary.json
This script only uses normal app commands. It never writes firmware.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bleak import BleakClient, BleakScanner

from arrowwatch import njy

KEYS_HELP = "keys: ? help  i info  b battery  t time  n notification  f find  s status  q quit"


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


class KeyReader:
    """Non-blocking single-key reader for Windows and Unix terminals."""

    def __init__(self) -> None:
        self.enabled = sys.stdin.isatty()

    def read(self) -> str | None:
        if not self.enabled:
            return None
        if os.name == "nt":
            import msvcrt
            if msvcrt.kbhit():
                ch = msvcrt.getwch()
                return ch if ch.isprintable() else None
            return None
        import select
        if select.select([sys.stdin], [], [], 0)[0]:
            return sys.stdin.read(1)
        return None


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
    log_path = Path(args.log) if args.log else Path("captures") / f"connect_{stamp}.log"
    summary_path = Path(args.summary) if args.summary else Path("captures") / f"connect_{stamp}.summary.json"
    log = Log(log_path)
    log(f"=== Arrow connection test === {datetime.now().isoformat(timespec='seconds')}")
    log(f"log file: {log_path}")

    disconnected = asyncio.Event()
    client = None
    stats: dict = {"tx": 0, "rx": 0, "replies": [], "info": {}, "battery": None, "frames": 0}
    connected_at: float | None = None
    connected_wall: datetime | None = None
    hold_start: float | None = None
    result = "not_started"
    try:
        target = await scan_for(log, args.address, args.name, args.scan_timeout, args.scan_attempts)
        if not target:
            log("RESULT: watch not found. Is it on and is MActive Pro disconnected?")
            result = "not_found"
            return 2
        address, watch_name = target
        log(f"SELECTED name={watch_name!r} address={address}")

        client = await connect_with_retries(log, address, args.retries, disconnected)
        if not client:
            log("RESULT: could not connect")
            result = "connect_failed"
            return 1
        connected_at = time.monotonic()
        connected_wall = datetime.now()

        log(f"MTU: current={getattr(client, 'mtu_size', '?')}")
        if hasattr(client, "request_mtu"):
            try:
                await client.request_mtu(191)
                log(f"MTU: requested 191, now={getattr(client, 'mtu_size', '?')}")
            except Exception as exc:
                log(f"MTU: request failed: {exc}")

        services = list(client.services)
        log(f"GATT: {len(services)} service(s)")
        for svc in services:
            log(f"  SERVICE {svc.uuid}")
            for ch in svc.characteristics:
                log(f"    CHAR {str(ch.uuid).lower()} [{','.join(ch.properties)}]")

        assembler = njy.FrameAssembler()
        replies: dict[int, asyncio.Event] = {}

        def on_notify(_sender, data: bytearray) -> None:
            raw = bytes(data)
            stats["rx"] += 1
            stats["frames"] += 1
            log(f"RX[{stats['rx']}] raw {raw.hex()}")
            for frame in assembler.feed(raw):
                log(f"   frame {frame}  | payload={frame.payload!r}")
                decoded = njy.decode(frame)
                if decoded.get("text"):
                    stats["info"][decoded["type"]] = decoded["text"]
                if decoded.get("battery") is not None:
                    stats["battery"] = decoded["battery"]
                ev = replies.get(frame.command)
                if ev and not ev.is_set():
                    ev.set()

        await client.start_notify(njy.NOTIFY_UUID, on_notify)
        log(f"NOTIFY: subscribed {njy.NOTIFY_UUID}")

        async def tx(label: str, packet: bytes) -> None:
            stats["tx"] += 1
            log(f"TX[{stats['tx']}] {label}: {packet.hex()}")
            await client.write_gatt_char(njy.WRITE_UUID, packet, response=False)
            await asyncio.sleep(0.15)

        async def ask(label: str, command: int, timeout: float = 2.5) -> bool:
            ev = replies.setdefault(command, asyncio.Event())
            await tx(label, njy.read(command))
            try:
                await asyncio.wait_for(ev.wait(), timeout=timeout)
                stats["replies"].append(label)
                log(f"REPLY {label}: OK")
                return True
            except asyncio.TimeoutError:
                log(f"REPLY {label}: TIMEOUT (no frame 0x{command:02x})")
                return False

        async def find_alert() -> None:
            await tx("find_watch_on", njy.make_find_watch(True))
            log("SIGN: find-watch alert ON (watch should show/play Find My Watch)")
            await asyncio.sleep(args.find_seconds)
            await tx("find_watch_off", njy.make_find_watch(False))
            log("SIGN: find-watch alert OFF")

        async def send_connected_notification() -> None:
            note = njy.make_notification(args.msg_id, args.title, args.message)
            await tx("notification", note)
            log(f"SIGN: notification sent (app type={args.msg_id}, "
                f"title={args.title!r}, body={args.message!r}); "
                "whether the watch shows it depends on its message settings")

        if args.handshake:
            log("HANDSHAKE: time -> firmware -> product -> device_fun -> phone_type -> sleep")
            await tx("set_time", njy.make_set_time())
            await ask("firmware", njy.CMD_FIRMWARE)
            await ask("product", njy.CMD_PRODUCT_ID)
            await ask("device_fun", njy.CMD_DEVICE_FUN)
            await tx("phone_type", njy.build(njy.CMD_PHONE_SYSTEM, b"\x02\x02", njy.CTRL_WRITE))
            await ask("sleep", njy.CMD_SLEEP_DATA, timeout=1.5)

        if args.notify_connected:
            await send_connected_notification()
            await asyncio.sleep(0.5)
        if args.find:
            await find_alert()

        log(f"PACKETS: TX={stats['tx']} RX={stats['rx']} replies={stats['replies']}")
        if stats["rx"] == 0:
            log("WARNING: link is up but no RX packets arrived; the watch is not answering")
        if args.handshake:
            missing = {"firmware", "product", "device_fun", "sleep"} - set(stats["replies"])
            if missing:
                log(f"WARNING: missing replies: {sorted(missing)}")

        # --- hold / interactive session -------------------------------
        interactive = args.interactive if args.interactive is not None else sys.stdin.isatty()
        reader = KeyReader()
        log(f"HOLD: {args.seconds:.0f}s, interactive={interactive and reader.enabled}")
        if interactive and reader.enabled:
            print(f"  {KEYS_HELP}", flush=True)

        deadline = time.monotonic() + args.seconds
        hold_start = time.monotonic()
        last_report = 0
        while time.monotonic() < deadline:
            if disconnected.is_set():
                result = "disconnected"
                log(f"RESULT: watch disconnected (TX={stats['tx']} RX={stats['rx']})")
                return 1

            key = reader.read() if interactive else None
            if key:
                key = key.lower()
                if key == "q":
                    log("RESULT: quit by user")
                    result = "quit"
                    break
                if key == "?":
                    print(f"  {KEYS_HELP}", flush=True)
                elif key == "i":
                    await ask("firmware", njy.CMD_FIRMWARE)
                    await ask("product", njy.CMD_PRODUCT_ID)
                    await ask("device_fun", njy.CMD_DEVICE_FUN)
                elif key == "b":
                    await ask("battery", njy.CMD_BATTERY)
                elif key == "t":
                    await tx("set_time", njy.make_set_time())
                elif key == "n":
                    await send_connected_notification()
                elif key == "f":
                    await find_alert()
                elif key == "s":
                    log(f"STATUS: TX={stats['tx']} RX={stats['rx']} "
                        f"battery={stats['battery']} info={stats['info']}")

            elapsed = int(args.seconds - max(0.0, deadline - time.monotonic()))
            if elapsed >= 5 and elapsed // 5 > last_report:
                last_report = elapsed // 5
                print(f"  still connected: {elapsed}s / {args.seconds:.0f}s", flush=True)
            await asyncio.sleep(0.1 if interactive else 0.5)

        if result == "not_started":
            result = "held"
            log(f"RESULT: connection held (TX={stats['tx']} RX={stats['rx']} replies={stats['replies']})")
        return 0
    except KeyboardInterrupt:
        result = "interrupted"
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
        summary = {
            "watch": {"name": locals().get("watch_name"), "address": locals().get("address")},
            "connected_at": connected_wall.isoformat(timespec="seconds") if connected_wall else None,
            "held_seconds": round(time.monotonic() - hold_start, 2) if hold_start else 0,
            "link_seconds": round(time.monotonic() - connected_at, 2) if connected_at else 0,
            "result": result,
            "tx": stats["tx"],
            "rx": stats["rx"],
            "replies": stats["replies"],
            "device_info": stats["info"],
            "battery": stats["battery"],
        }
        try:
            summary_path.parent.mkdir(parents=True, exist_ok=True)
            summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
            log(f"SUMMARY: {summary_path}")
            if args.json:
                print(json.dumps(summary, indent=2))
        except Exception as exc:
            log(f"SUMMARY: failed to write: {exc}")
        log("DISCONNECTED: link closed")
        log.close()


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Auto-connect to the Arrow watch, run the handshake, and log every packet.",
        epilog=KEYS_HELP,
    )
    p.add_argument("--address", default=None, help="Watch BLE address. Omit to scan by name.")
    p.add_argument("--name", default="AR415", help="Name filter (default: AR415).")
    p.add_argument("--scan-timeout", type=float, default=8.0)
    p.add_argument("--scan-attempts", type=int, default=3)
    p.add_argument("--retries", type=int, default=3, help="Connect attempts.")
    p.add_argument("--seconds", type=float, default=60.0, help="How long to hold the link.")
    p.add_argument("--handshake", action=argparse.BooleanOptionalAction, default=True,
                   help="Send the MActive Pro time/phone-type/read sequence.")
    p.add_argument("--notify-connected", action=argparse.BooleanOptionalAction, default=True,
                   help="Send a 'Connected' notification.")
    p.add_argument("--title", default="Connected", help="Notification title.")
    p.add_argument("--message", default="Watchinese link is up",
                   help="Notification body (UTF-8, up to 120 bytes).")
    p.add_argument("--msg-id", type=int, default=3,
                   help="App message type: 1 in-call, 2 missed call, 3 SMS "
                        "(default), 7 QQ, 9 WeChat, 10 WhatsApp, 11 Gmail, "
                        "15 Twitter, 16 Facebook, 17 Messenger, 20 KakaoTalk. "
                        "The wire id is translated from this value.")
    p.add_argument("--find", action=argparse.BooleanOptionalAction, default=False,
                   help="Run the find-watch alert (off by default; separate from "
                        "notification tests). Equivalent to `npm run find`.")
    p.add_argument("--find-seconds", type=float, default=2.0)
    p.add_argument("--interactive", action=argparse.BooleanOptionalAction, default=None,
                   help="Enable single-key commands while holding (default: auto).")
    p.add_argument("--log", default=None)
    p.add_argument("--summary", default=None)
    p.add_argument("--json", action="store_true", help="Print the final summary JSON.")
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