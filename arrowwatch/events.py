"""Typed events published by the session layer and consumed by the UI.

Events are immutable snapshots with a ``kind`` tag and a ``to_dict()`` that
serialises cleanly to JSONL. The core never imports Textual; the TUI observes
these objects through a plain callback or an asyncio queue.
"""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field
from typing import ClassVar


@dataclass(frozen=True)
class Event:
    ts: float = field(default_factory=time.time)

    kind: ClassVar[str] = "event"

    def to_dict(self) -> dict:
        data = asdict(self)
        data["kind"] = self.kind
        return data


@dataclass(frozen=True)
class Connected(Event):
    kind: ClassVar[str] = "connected"
    address: str = ""
    name: str = ""


@dataclass(frozen=True)
class Disconnected(Event):
    kind: ClassVar[str] = "disconnected"
    reason: str = ""


@dataclass(frozen=True)
class StateChanged(Event):
    kind: ClassVar[str] = "state_changed"
    old: str = ""
    new: str = ""


@dataclass(frozen=True)
class FrameEvent(Event):
    """One raw frame in either direction. ``direction`` is ``tx`` or ``rx``."""

    kind: ClassVar[str] = "frame"
    direction: str = ""
    raw_hex: str = ""
    command: int = -1
    control: int = -1
    payload_hex: str = ""
    name: str = ""
    checksum_ok: bool = True


@dataclass(frozen=True)
class Decoded(Event):
    kind: ClassVar[str] = "decoded"
    command: int = -1
    name: str = ""
    data: dict = field(default_factory=dict)


@dataclass(frozen=True)
class NotificationSent(Event):
    kind: ClassVar[str] = "notification_sent"
    title: str = ""
    body: str = ""
    app_type: int = 3
    wire_id: int = 0
    frame_hex: str = ""


@dataclass(frozen=True)
class HealthPush(Event):
    kind: ClassVar[str] = "health_push"
    metric: str = ""          # heart_rate, blood_pressure, spo2, ecg
    sample: dict = field(default_factory=dict)


@dataclass(frozen=True)
class ErrorEvent(Event):
    kind: ClassVar[str] = "error"
    message: str = ""
    command: int | None = None


EVENT_TYPES = (Connected, Disconnected, StateChanged, FrameEvent, Decoded,
               NotificationSent, HealthPush, ErrorEvent)


class EventBus:
    """Tiny synchronous fan-out with a bounded history for the inspector.

    The session publishes; the CLI, simulator and TUI subscribe. Callbacks must
    not block (the TUI posts to its own message loop). A raising subscriber is
    isolated so one bad consumer cannot stop the session.
    """

    def __init__(self, history: int = 5000) -> None:
        self._subscribers: list = []
        self._history: list[Event] = []
        self._history_limit = history

    def subscribe(self, callback) -> None:
        self._subscribers.append(callback)

    def unsubscribe(self, callback) -> None:
        if callback in self._subscribers:
            self._subscribers.remove(callback)

    def publish(self, event: Event) -> Event:
        self._history.append(event)
        if len(self._history) > self._history_limit:
            del self._history[:len(self._history) - self._history_limit]
        for callback in list(self._subscribers):
            try:
                callback(event)
            except Exception:
                pass
        return event

    @property
    def history(self) -> list[Event]:
        return list(self._history)

    def clear(self) -> None:
        self._history.clear()