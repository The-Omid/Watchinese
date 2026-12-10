"""Offline replay and scripted responses.

A capture is JSONL with ``{ts, direction, raw}`` per frame. ``ReplayTransport``
implements the same interface as :class:`arrowwatch.session.BleTransport`, so
the session and every screen can run with no adapter. ``replay_events`` feeds
a capture through the real assembler and decoders and returns the exact events
the UI would have seen. ``FixedClock`` makes snapshots deterministic.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

from . import decoders, events, njy


@dataclass(frozen=True)
class CaptureEntry:
    ts: float
    direction: str
    raw: bytes

    @property
    def command(self) -> int | None:
        frame = njy.parse(self.raw)
        return frame.command if frame else None


class FixedClock:
    """Callable clock: returns ``value`` and optionally advances each call."""

    def __init__(self, start: float = 0.0, step: float = 0.0) -> None:
        self.value = start
        self.step = step

    def __call__(self) -> float:
        current = self.value
        self.value += self.step
        return current

    def advance(self, seconds: float) -> float:
        self.value += seconds
        return self.value


def load_capture(path: str | Path) -> list[CaptureEntry]:
    entries: list[CaptureEntry] = []
    for lineno, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        try:
            obj = json.loads(line)
            raw = bytes.fromhex(str(obj["raw"]).replace(" ", ""))
            direction = str(obj.get("direction", "rx")).lower()
            ts = float(obj.get("ts", 0.0))
        except (KeyError, ValueError, TypeError, json.JSONDecodeError) as exc:
            raise ValueError(f"{path}:{lineno}: bad capture line: {exc}") from exc
        if direction not in ("tx", "rx"):
            raise ValueError(f"{path}:{lineno}: direction must be tx or rx")
        entries.append(CaptureEntry(ts=ts, direction=direction, raw=raw))
    return entries


def write_capture(entries: Iterable[CaptureEntry], path: str | Path) -> Path:
    path = Path(path)
    with path.open("w", encoding="utf-8") as fh:
        for entry in entries:
            fh.write(json.dumps({"ts": entry.ts, "direction": entry.direction,
                                 "raw": entry.raw.hex()}) + "\n")
    return path


class ReplayTransport:
    """In-memory transport: records writes and answers from the capture.

    With ``auto_respond`` a write whose command appears in an unused RX entry
    gets that entry delivered, which makes the handshake and screen tests work
    without a watch. Unmatched writes are still recorded so tests can assert
    the exact frame.
    """

    address = "SIMULATED"
    name = "SIMULATED AR415PRO"

    def __init__(self, entries: Iterable[CaptureEntry] = (), *,
                 auto_respond: bool = True,
                 on_disconnect: Callable[[str], None] | None = None) -> None:
        self.entries = list(entries)
        self.auto_respond = auto_respond
        self.on_disconnect = on_disconnect
        self.written: list[bytes] = []
        self.connected = False
        self._callback: Callable[[bytes], None] | None = None
        self._used: set[int] = set()

    async def connect(self) -> None:
        self.connected = True

    async def start_notify(self, callback: Callable[[bytes], None]) -> None:
        self._callback = callback

    async def stop_notify(self) -> None:
        self._callback = None

    async def write(self, packet: bytes) -> None:
        self.written.append(packet)
        if not self.auto_respond or self._callback is None or len(packet) < 2:
            return
        for index, entry in enumerate(self.entries):
            if index in self._used or entry.direction != "rx" or len(entry.raw) < 2:
                continue
            if entry.raw[1] == packet[1]:
                self._used.add(index)
                self._callback(entry.raw)
                return

    async def disconnect(self) -> None:
        self.connected = False

    def drop(self, reason: str = "simulated drop") -> None:
        self.connected = False
        if self.on_disconnect:
            self.on_disconnect(reason)

    def feed_remaining(self) -> int:
        """Deliver every unused RX entry; returns how many were fed."""
        fed = 0
        for index, entry in enumerate(self.entries):
            if index in self._used or entry.direction != "rx":
                continue
            self._used.add(index)
            fed += 1
            if self._callback:
                self._callback(entry.raw)
        return fed


def _events_for(entry: CaptureEntry, assembler: njy.FrameAssembler,
                clock: FixedClock) -> list[events.Event]:
    out: list[events.Event] = []
    for frame in assembler.feed(entry.raw):
        ts = entry.ts if entry.ts else clock()
        decoded = decoders.decode_frame(frame)
        out.append(events.FrameEvent(
            ts=ts, direction=entry.direction, raw_hex=frame.raw.hex(),
            command=frame.command, control=frame.control,
            payload_hex=frame.payload.hex(), name=frame.name,
            checksum_ok=frame.checksum_ok))
        out.append(events.Decoded(ts=ts, command=frame.command,
                                  name=frame.name, data=decoded))
    return out


def replay_events(entries: Iterable[CaptureEntry], *,
                  clock: FixedClock | None = None,
                  include_tx: bool = False) -> list[events.Event]:
    """Deterministically replay a capture into typed events (no BLE)."""
    clock = clock or FixedClock()
    assembler = njy.FrameAssembler()
    out: list[events.Event] = []
    for entry in entries:
        if entry.direction == "tx" and not include_tx:
            continue
        out.extend(_events_for(entry, assembler, clock))
    return out


def replay_file(path: str | Path, *, include_tx: bool = False) -> list[events.Event]:
    return replay_events(load_capture(path), include_tx=include_tx)