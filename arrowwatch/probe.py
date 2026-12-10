"""Read-only GATT discovery helpers for unknown watch services.

The AR415PRO exposes ``cc353442-be58-4ea2-876e-11d8d6976366`` /
``c551c36a-...``, which no Arrow APK references. It is the only plausible
remaining surface for a touch, audio or display stream, so the probe tool
subscribes to it (and any other unknown service) without writing a byte.
"""

from __future__ import annotations

# Services already identified in docs/06 §2 and standard GATT/GAP services.
KNOWN_SERVICE_PREFIXES = (
    "000001ff",  # NJY app/notify
    "0000ae00",  # JieLi RCSP
    "00001800",  # generic access
    "00001801",  # generic attribute
    "0000180a",  # device information
    "0000180f",  # battery
    "0000180d",  # heart rate
    "00001809",  # health thermometer
    "00001810",  # blood pressure
    "00001822",  # pulse oximeter
)


def is_unknown_service(uuid: str) -> bool:
    text = str(uuid).lower()
    return not any(text.startswith(prefix)
                   for prefix in KNOWN_SERVICE_PREFIXES)


def interesting_services(services, *, include_known: bool = False,
                         contains: str = ""):
    """Filter a bleak service collection without touching the device."""
    needle = contains.strip().lower()
    out = []
    for service in services:
        uuid = str(getattr(service, "uuid", "")).lower()
        if needle and needle not in uuid:
            continue
        if include_known or is_unknown_service(uuid):
            out.append(service)
    return out