"""BLE discovery, GATT enumeration and chipset fingerprinting (Step 1)."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from bleak import BleakClient, BleakScanner

from . import chipdetect, fitpro


@dataclass
class Advertisement:
    address: str
    name: str
    rssi: int
    service_uuids: list[str] = field(default_factory=list)
    manufacturer_data: dict[str, str] = field(default_factory=dict)
    service_data: dict[str, str] = field(default_factory=dict)
    tx_power: int | None = None

    def as_dict(self) -> dict:
        return {
            "address": self.address,
            "name": self.name,
            "rssi": self.rssi,
            "service_uuids": self.service_uuids,
            "manufacturer_data": self.manufacturer_data,
            "service_data": self.service_data,
            "tx_power": self.tx_power,
        }


async def scan(timeout: float = 10.0) -> list[Advertisement]:
    discovered = await BleakScanner.discover(timeout=timeout, return_adv=True)
    out: list[Advertisement] = []
    for address, (device, adv) in discovered.items():
        out.append(
            Advertisement(
                address=address,
                name=(device.name or adv.local_name or "").strip(),
                rssi=adv.rssi if adv.rssi is not None else -999,
                service_uuids=[str(u).lower() for u in (adv.service_uuids or [])],
                manufacturer_data={str(k): v.hex() for k, v in (adv.manufacturer_data or {}).items()},
                service_data={str(k).lower(): v.hex() for k, v in (adv.service_data or {}).items()},
                tx_power=adv.tx_power,
            )
        )
    out.sort(key=lambda a: -a.rssi)
    return out


def filter_devices(devices: list[Advertisement], name: str | None) -> list[Advertisement]:
    if not name:
        return devices
    needle = name.lower()
    return [d for d in devices if needle in d.name.lower() or needle in d.address.lower()]


def _service_collection(client: BleakClient) -> list[dict]:
    services = []
    for svc in client.services:
        chars = []
        for ch in svc.characteristics:
            chars.append({
                "uuid": str(ch.uuid).lower(),
                "properties": sorted(ch.properties),
                "handle": getattr(ch, "handle", None),
            })
        services.append({
            "uuid": str(svc.uuid).lower(),
            "description": getattr(svc, "description", "") or "",
            "characteristics": chars,
        })
    return services


def _all_char_uuids(services: list[dict]) -> set[str]:
    return {c["uuid"] for s in services for c in s["characteristics"]}


async def dump_gatt(address: str, timeout: float = 25.0) -> dict:
    client = BleakClient(address, timeout=timeout)
    await client.connect()
    try:
        mtu = getattr(client, "mtu_size", None)
        if mtu is None:
            mtu = getattr(getattr(client, "_backend", None), "_mtu_size", None)
        services = _service_collection(client)
        service_uuids = [s["uuid"] for s in services]
        verdict = chipdetect.verdict(service_uuids, _all_char_uuids(services))
        return {
            "address": address,
            "connected": client.is_connected,
            "mtu": mtu,
            "services": services,
            "verdict": verdict,
            "captured_at": datetime.now().isoformat(timespec="seconds"),
        }
    finally:
        try:
            await client.disconnect()
        except Exception:
            pass


def print_advertisements(devices: list[Advertisement]) -> None:
    print(f"\n{'#':<3} {'Name':<30} {'Address':<18} {'RSSI':>6}  Advertised services")
    print("-" * 110)
    for i, d in enumerate(devices, 1):
        svcs = ",".join(d.service_uuids) if d.service_uuids else "-"
        print(f"{i:<3} {(d.name or '(unnamed)'):<30} {d.address:<18} {d.rssi:>5}  {svcs}")
    print()


def print_gatt(dump: dict) -> None:
    print(f"\nConnected to {dump['address']}  (MTU {dump.get('mtu')})")
    for svc in dump["services"]:
        print(f"\n  Service {svc['uuid']}  {svc['description']}")
        for ch in svc["characteristics"]:
            props = ",".join(ch["properties"])
            print(f"    Char    {ch['uuid']}  [{props}]")
    v = dump["verdict"]
    print("\n  --- identification ---")
    print(f"  FitPro app protocol (6e400001...9d/9e): {v['fitpro_app_protocol']}")
    print(f"  OpenWearOTA chip family: {v['family_name']}")
    if v.get("candidates"):
        print(f"  Candidates: {', '.join(v['candidates'])}"
              + ("  (ambiguous)" if v.get("ambiguous") else ""))
    print(f"  Note: {v['note']}")
    if v.get("shb_slb_mode"):
        print(f"  SHB/SLB sub-mode: {v['shb_slb_mode']}")
    for hint in chipdetect.name_hints(dump.get("name")):
        print(f"  Name hint: {hint}")
    print()


def save_dump(dump: dict, outdir: Path, name: str | None = None) -> tuple[Path, Path]:
    outdir.mkdir(parents=True, exist_ok=True)
    safe = (name or dump["address"]).replace(":", "").replace(" ", "_")
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    json_path = outdir / f"gatt_{safe}_{stamp}.json"
    md_path = outdir / f"gatt_{safe}_{stamp}.md"
    payload = dict(dump)
    if name:
        payload["name"] = name
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    md_path.write_text(render_markdown(payload), encoding="utf-8")
    return json_path, md_path


def render_markdown(dump: dict) -> str:
    v = dump["verdict"]
    lines = [
        f"# GATT capture - {dump.get('name') or dump['address']}",
        "",
        f"- Address: `{dump['address']}`",
        f"- Captured: {dump['captured_at']}",
        f"- MTU: {dump.get('mtu')}",
        f"- FitPro app protocol: **{v['fitpro_app_protocol']}**",
        f"- OpenWearOTA family: **{v['family_name']}**",
        f"- Note: {v['note']}",
    ]
    if v.get("shb_slb_mode"):
        lines.append(f"- SHB/SLB sub-mode: **{v['shb_slb_mode']}**")
    lines += ["", "## Services", "", "| Service | Characteristic | Properties |", "|---|---|---|"]
    for svc in dump["services"]:
        for ch in svc["characteristics"]:
            lines.append(f"| `{svc['uuid']}` | `{ch['uuid']}` | {', '.join(ch['properties'])} |")
    lines.append("")
    return "\n".join(lines)


async def run(args: argparse.Namespace) -> int:
    devices = await scan(args.timeout)
    devices = filter_devices(devices, args.name)
    if not devices and not args.address:
        print(f"No BLE devices matched {args.name!r}.", file=sys.stderr)
        return 2
    if devices:
        print_advertisements(devices)
    else:
        print(f"No scan match; connecting to requested address {args.address} anyway.")

    address = args.address
    if not address:
        if len(devices) == 1:
            address = devices[0].address
            print(f"Auto-selecting the only match: {address}")
        elif sys.stdin.isatty():
            choice = input(f"Select device number (1-{len(devices)}): ").strip()
            address = devices[int(choice) - 1].address
        else:
            print("Pass --address to select a device non-interactively.", file=sys.stderr)
            return 2

    selected = next((d for d in devices if d.address.lower() == address.lower()), None)
    print(f"Connecting to {address} ...")
    dump = await dump_gatt(address, args.connect_timeout)
    if selected:
        dump["name"] = selected.name
        dump["advertisement"] = selected.as_dict()
        dump["verdict"] = chipdetect.verdict(
            [s["uuid"] for s in dump["services"]],
            [c["uuid"] for s in dump["services"] for c in s["characteristics"]],
            selected.manufacturer_data,
        )
        dump["verdict"]["name_hints"] = chipdetect.name_hints(selected.name)
    print_gatt(dump)

    if args.json:
        print(json.dumps(dump, indent=2))
    json_path, md_path = save_dump(dump, Path(args.captures), selected.name if selected else None)
    print(f"Saved: {json_path}")
    print(f"Saved: {md_path}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Scan BLE, dump GATT, fingerprint the chipset.")
    p.add_argument("--address", help="Skip selection and connect to this BLE address.")
    p.add_argument("--name", help="Substring filter on the advertised name (e.g. arrow).")
    p.add_argument("--timeout", type=float, default=10.0, help="Scan duration in seconds.")
    p.add_argument("--connect-timeout", type=float, default=25.0)
    p.add_argument("--captures", default="captures", help="Directory for JSON/Markdown reports.")
    p.add_argument("--json", action="store_true", help="Print the full dump as JSON.")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return asyncio.run(run(args))
    except KeyboardInterrupt:
        return 130
    except Exception as exc:  # bleak raises backend-specific errors
        print(f"ERROR: {exc}", file=sys.stderr)
        print("Close the FitPro app / unpair the watch in Bluetooth settings, then retry.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())