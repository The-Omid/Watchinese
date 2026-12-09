"""Chipset / protocol fingerprinting for FitPro-family watches.

The UUID table is copied from OpenWearOTA 0.0.1a2 (`openwearota/detect.py`,
GPL-3.0-or-later, PyPI). It is duplicated here so the scanner still works if
OpenWearOTA is not installed. Keep it in sync with upstream.
"""

from __future__ import annotations

from typing import Iterable

FAMILY_NAMES = {
    "shb_slb": "SHB/SLB (3rd-gen generic Chinese OTA - YiChip/Ali-BLE)",
    "telink": "Telink (TLSR8232/TLSR8253/TLSR82xx)",
    "jieli": "JieLi (AC695N/AC696x - RCSP)",
    "beken": "Beken (BK3431/BK3432/BK3266)",
    "onmicro": "OnMicro (OM6620 family)",
    "realsil": "RealSil (RTL876x)",
    "njy": "NJY / RuiYu (MActive Pro SDK, BC-frame protocol)",
}

FAMILY_NOTES = {
    "shb_slb": "Most common in cheap watches. OTA is a partition/burst protocol.",
    "telink": "Well documented. OTA service 00010203-...-0a0b0c0d1912 appears in OTA mode.",
    "jieli": "RCSP / JL_OTA. Common in calling watches.",
    "beken": "Firmware has a 32-byte self-describing header.",
    "onmicro": "OpenWearOTA only does detection + best-effort transfer.",
    "realsil": "Detected, but OpenWearOTA does not implement the DFU transfer.",
    "sifli": "SiFli SF32LB family (e.g. SF32LB52x). NOT supported by OpenWearOTA 0.0.1a2.",
    "njy": ("Confirmed on AR415PRO (NJ-F3W-2.0.2). Service 000001ff, ff02/ff03, "
            "frames start 0xBC. Not an OpenWearOTA family."),
    "unknown": "No known FitPro OTA fingerprint. Inspect the GATT dump manually.",
}

# OpenWearOTA detect.py, verbatim UUIDs, plus the NJY service found on hardware.
FAMILY_SERVICE_UUIDS = {
    "jieli": "0000ae00-0000-1000-8000-00805f9b34fb",
    "beken": "f000ffc0-0451-4000-b000-000000000000",
    "onmicro_ota": "00001234-0000-1000-8000-00805f9b34fb",
    "onmicro_isp": "6e40ff01-b5a3-f393-e0a9-e50e24dcca9e",
    "telink_ota": "00010203-0405-0607-0809-0a0b0c0d1912",
    "realsil_dfu": "00006287-3c17-d293-8e48-14fe2e4da212",
    "shb": "5833ff01-9b8b-5191-6142-22a4536ef123",
    "slb": "0000feb3-0000-1000-8000-00805f9b34fb",
    "njy": "000001ff-3c17-d293-8e48-14fe2e4da212",
}

# Priority when several fingerprints are present.
FAMILY_ORDER = ["realsil", "telink", "njy", "jieli", "beken", "onmicro", "shb_slb"]

SLB_CHARS = {
    "fed7": "0000fed7-0000-1000-8000-00805f9b34fb",
    "fed8": "0000fed8-0000-1000-8000-00805f9b34fb",
    "fed5": "0000fed5-0000-1000-8000-00805f9b34fb",
}
SHB_CHARS = {
    "ff03": "5833ff03-9b8b-5191-6142-22a4536ef123",
    "ff02": "5833ff02-9b8b-5191-6142-22a4536ef123",
    "ff04": "5833ff04-9b8b-5191-6142-22a4536ef123",
}

# Vendor / SDK hints seen in the wild. These are *hints*, not proof.
NAME_HINTS = {
    "arrow": "Watch name matches the target 'Arrow' (FitPro family).",
    "fitpro": "Device name matches the FitPro family.",
    "wearfit": "Device name matches WearFit Pro family.",
    "mactive": "Device name matches MActive family.",
    "sifli": "Name suggests a SiFli-based device.",
}

# Service suffixes used by the FitPro app protocol (Gadgetbridge: ...9d).
FITPRO_UART_SERVICES = {
    "6e400001-b5a3-f393-e0a9-e50e24dcca9d",  # Gadgetbridge FitPro
    "6e400001-b5a3-f393-e0a9-e50e24dcca9e",  # Nordic-UART style variant
}


def _norm(uuids: Iterable[str]) -> set[str]:
    return {str(u).lower() for u in uuids}


def detect_families(service_uuids: Iterable[str]) -> list[str]:
    u = _norm(service_uuids)
    t = FAMILY_SERVICE_UUIDS
    found: set[str] = set()
    if t["realsil_dfu"] in u:
        found.add("realsil")
    if t["telink_ota"] in u:
        found.add("telink")
    if t["njy"] in u:
        found.add("njy")
    if t["jieli"] in u:
        found.add("jieli")
    if t["beken"] in u:
        found.add("beken")
    if t["onmicro_ota"] in u or t["onmicro_isp"] in u:
        found.add("onmicro")
    if t["shb"] in u or t["slb"] in u:
        found.add("shb_slb")
    return [f for f in FAMILY_ORDER if f in found]


def detect_chip_family(service_uuids: Iterable[str]) -> str | None:
    families = detect_families(service_uuids)
    return families[0] if families else None


def bcbc_advertised(manufacturer_data: dict | None) -> bool:
    if not manufacturer_data:
        return False
    for key in manufacturer_data:
        text = str(key).lower()
        if text in ("48316", "0xbcbc", "bcbc"):
            return True
    return False


def detect_shb_slb_mode(char_uuids: Iterable[str]) -> str:
    u = _norm(char_uuids)
    flags_write = 0
    flags_shb = 0
    for bit, uuid in ((1, SLB_CHARS["fed7"]), (2, SLB_CHARS["fed8"]), (4, SLB_CHARS["fed5"])):
        if uuid in u:
            flags_write |= bit
    for bit, uuid in ((1, SHB_CHARS["ff03"]), (2, SHB_CHARS["ff02"]), (4, SHB_CHARS["ff04"])):
        if uuid in u:
            flags_shb |= bit
    if flags_write == 7 and flags_shb == 0:
        return "SLB_UPGRADE"
    if flags_write == 0 and flags_shb == 3:
        return "SHB_APP"
    if flags_write == 0 and flags_shb == 7:
        return "SHB_OTA"
    return "UNKNOWN"


def fitpro_uart_present(service_uuids: Iterable[str]) -> bool:
    return bool(_norm(service_uuids) & FITPRO_UART_SERVICES)


def name_hints(name: str | None) -> list[str]:
    if not name:
        return []
    low = name.lower()
    return [note for key, note in NAME_HINTS.items() if key in low]


def verdict(service_uuids: Iterable[str], char_uuids: Iterable[str] = (),
            manufacturer_data: dict | None = None) -> dict:
    services = _norm(service_uuids)
    candidates = detect_families(services)
    if bcbc_advertised(manufacturer_data) and "njy" not in candidates:
        candidates = ["njy"] + candidates
    family = candidates[0] if candidates else None
    return {
        "family": family,
        "family_name": FAMILY_NAMES.get(family, "Unknown") if family else "Unknown",
        "note": FAMILY_NOTES.get(family or "unknown", FAMILY_NOTES["unknown"]),
        "candidates": candidates,
        "ambiguous": len(candidates) > 1,
        "fitpro_app_protocol": fitpro_uart_present(services),
        "shb_slb_mode": detect_shb_slb_mode(char_uuids) if family == "shb_slb" else None,
    }
