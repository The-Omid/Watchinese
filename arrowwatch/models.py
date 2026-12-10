"""Typed data models shared by the CLI, store, simulator and TUI.

Plain dataclasses only: this module is part of the core and must import with
the standard library alone. Field layouts follow the payload notes in
``docs/06-njy-protocol.md`` and ``docs/09-capabilities.md``; anything that is
still unverified is left as raw bytes or documented on the field.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone


def _iso(ts: float | None) -> str | None:
    if ts is None:
        return None
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat(timespec="seconds")


@dataclass
class DeviceInfo:
    """Identity block read during the handshake (cmd 60/61/62/63)."""

    name: str = ""
    address: str = ""
    product: str = ""          # cmd 60, e.g. F3W
    firmware: str = ""         # cmd 62, e.g. NJ-F3W-2.0.2
    tp_version: str = ""       # cmd 61, touch panel
    ui_version: str = ""       # cmd 63

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass
class Battery:
    """Cmd 72: payload ``[percent, voltage LE16, status LE16]``.

    ``voltage_mv`` and ``status`` are derived from the wire; ``charging`` is a
    guess and therefore optional (the app only reads ``percent``).
    """

    percent: int | None = None
    voltage_mv: int | None = None
    status: int | None = None
    charging: bool | None = None

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass
class HeartSample:
    ts: float
    bpm: int

    def as_dict(self) -> dict:
        data = asdict(self)
        data["ts_iso"] = _iso(self.ts)
        return data


@dataclass
class BpSample:
    ts: float
    systolic: int
    diastolic: int

    def as_dict(self) -> dict:
        data = asdict(self)
        data["ts_iso"] = _iso(self.ts)
        return data


@dataclass
class Spo2Sample:
    ts: float
    percent: int

    def as_dict(self) -> dict:
        data = asdict(self)
        data["ts_iso"] = _iso(self.ts)
        return data


@dataclass
class EcgSample:
    """Cmd 120. ``status`` 0 sample, 1 not worn, 2 result, 3 ended."""

    ts: float
    status: int
    value: int

    def as_dict(self) -> dict:
        data = asdict(self)
        data["ts_iso"] = _iso(self.ts)
        return data


@dataclass
class StepBucket:
    """One hourly bucket (cmd 74) or an aggregate day for a slot chart."""

    index: int
    steps: int = 0
    calories: int = 0
    distance: int = 0

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass
class SleepNight:
    """Cmd 79. Stage lengths are minutes; the watch supplies the window."""

    day: str = ""              # YYYY-MM-DD, local
    start_ts: int | None = None
    end_ts: int | None = None
    deep_min: int = 0
    light_min: int = 0
    awake_min: int = 0

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass
class SportSession:
    """Cmd 80 workout record. ``xl``/``hs`` keep the app's raw names."""

    start_ts: int | None = None
    sport_type: int = 0
    duration_s: int = 0
    kcal: int = 0
    distance: int = 0
    steps: int = 0
    xl: int | None = None
    hs: int | None = None

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass
class Alarm:
    """Cmd 90 slot. ``type`` 1 = one-off, 3 = weekly; ``cycle`` bitmask."""

    index: int
    enabled: bool = False
    alarm_type: int = 1
    cycle: int = 0
    hour: int = 0
    minute: int = 0

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass
class Reminder:
    """Cmd 86/87: ``[enabled, interval, startHour, startMin, endHour, endMin]``."""

    kind: str                  # "sedentary" or "drink_water"
    enabled: bool = False
    interval_min: int = 0
    start_hour: int = 0
    start_minute: int = 0
    end_hour: int = 0
    end_minute: int = 0

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass
class QrCard:
    """Cmd 108/109. The app caps content at 230 bytes."""

    qr_type: int = 0
    content: str = ""

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass
class Weather:
    """Cmd 83: today only, ``[type, temp]``; no forecast is written."""

    weather_type: int = 0
    temp_c: int = 0

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass
class DeviceConfig:
    """Cmd 102 reply fields the app reads (raw bytes 18-25 and 116).

    Only the values ``ReceiveDataImpl`` case 102 exposes are modelled; the
    byte offsets stay in the decoder so this object is layout-free.
    """

    language: int | None = None
    dial_id: int | None = None
    dial_count: int | None = None
    time_24h: int | None = None
    unit_system: int | None = None
    temp_unit: int | None = None
    display_time: int | None = None
    hand_on: int | None = None
    raw: bytes = field(default=b"", repr=False)

    def as_dict(self) -> dict:
        data = asdict(self)
        data.pop("raw", None)
        data["raw_hex"] = self.raw.hex()
        return data