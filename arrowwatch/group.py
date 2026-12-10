"""Multi-watch orchestration for NJY devices.

One BLE central can hold several watch links at once. :class:`WatchGroup`
keeps one :class:`~arrowwatch.session.Session` per watch, deduplicates by
address, can keep scanning while the app is open, and fans a command out to
every ready watch. Reads are collected per address so one slow watch cannot
hide another watch's reply.

The group is transport-agnostic: tests inject a fake ``scan_func`` and fake
sessions. Every outgoing frame still passes
:func:`arrowwatch.safety.assert_safe_command` through ``Session.write_frame``;
blocked ids raise before any watch is contacted.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Iterable, Mapping

from . import events, njy, safety
from .session import BleTransport, Session, SessionState

ScanFunc = Callable[[float], Awaitable[Iterable[Any]]]
GroupEventCallback = Callable[[str, events.Event], None]
ChangeCallback = Callable[[], None]


@dataclass
class WatchTarget:
    """One watch known to the group."""

    address: str
    name: str = ""
    session: Session | None = None
    bus: events.EventBus | None = None
    state: str = SessionState.DISCONNECTED.value
    rssi: int | None = None
    battery: int | None = None
    firmware: str = ""
    product: str = ""
    health: dict = field(default_factory=dict)
    handshake: list[dict] = field(default_factory=list)
    last_seen: float = 0.0
    connected_at: float | None = None
    last_error: str = ""
    subscription: Callable | None = field(default=None, repr=False)

    @property
    def ready(self) -> bool:
        return (self.session is not None
                and self.session.state is SessionState.READY)

    def as_dict(self) -> dict:
        return {
            "address": self.address,
            "name": self.name,
            "state": self.state,
            "ready": self.ready,
            "rssi": self.rssi,
            "battery": self.battery,
            "firmware": self.firmware,
            "product": self.product,
            "last_seen": self.last_seen,
            "last_error": self.last_error,
            "health": dict(self.health),
        }


@dataclass(frozen=True)
class BroadcastResult:
    address: str
    ok: bool
    error: str = ""

    def as_dict(self) -> dict:
        return {"address": self.address, "ok": self.ok, "error": self.error}


def is_watch_advertisement(adv: Any, name_filter: str | None = "AR415",
                           require_njy: bool = True) -> bool:
    """True only for an advertisement that looks like this watch family.

    The name filter is a substring match. With ``require_njy`` the advert must
    also carry the ``0xBCBC`` manufacturer id or the ``000001ff`` service, so a
    phone or another band is never auto-added just because it is nearby.
    """
    name = str(getattr(adv, "name", "") or "")
    if name_filter and name_filter.lower() not in name.lower():
        return False
    if not require_njy:
        return True
    manufacturer = getattr(adv, "manufacturer_data", {}) or {}
    keys = {str(key) for key in manufacturer}
    if str(njy.MANUFACTURER_ID) in keys:
        return True
    service_uuids = getattr(adv, "service_uuids", ()) or ()
    return any(str(uuid).lower().startswith("000001ff")
               for uuid in service_uuids)


class WatchGroup:
    """Manage several watch sessions and broadcast to them."""

    def __init__(self, *, name_filter: str | None = "AR415",
                 require_njy: bool = True, max_watches: int = 0,
                 scan_interval: float = 5.0,
                 clock: Callable[[], float] = time.time,
                 on_event: GroupEventCallback | None = None,
                 on_change: ChangeCallback | None = None,
                 session_factory: Callable[[str], Session] | None = None) -> None:
        self.name_filter = name_filter
        self.require_njy = require_njy
        self.max_watches = max(0, int(max_watches))
        self.scan_interval = max(0.5, float(scan_interval))
        self.clock = clock
        self.on_event = on_event
        self.on_change = on_change
        self.session_factory = session_factory
        self.targets: dict[str, WatchTarget] = {}
        self.last_scan_error: str = ""
        self.scanning = False

    # --- lookup --------------------------------------------------------
    @staticmethod
    def _key(address: str) -> str:
        return str(address).strip().lower()

    def get(self, address: str) -> WatchTarget | None:
        return self.targets.get(self._key(address))

    @property
    def ready_targets(self) -> list[WatchTarget]:
        return [t for t in self.targets.values() if t.ready]

    @property
    def primary(self) -> WatchTarget | None:
        ready = self.ready_targets
        return ready[0] if ready else None

    def as_dict(self) -> list[dict]:
        return [t.as_dict() for t in self.targets.values()]

    # --- membership ----------------------------------------------------
    async def add(self, address: str, name: str = "", *,
                  connect: bool = True, session: Session | None = None,
                  rssi: int | None = None) -> WatchTarget:
        """Add or refresh one watch; connect unless a session is supplied."""
        key = self._key(address)
        existing = self.targets.get(key)
        if existing is not None:
            existing.last_seen = self.clock()
            if name:
                existing.name = name
            if rssi is not None:
                existing.rssi = rssi
            if (connect and existing.session is not None
                    and existing.session.state in (SessionState.DISCONNECTED,
                                                   SessionState.DEGRADED)):
                await self._connect_target(existing)
            self._changed()
            return existing

        if self.max_watches and len(self.targets) >= self.max_watches:
            raise ValueError(f"watch limit reached ({self.max_watches})")

        if session is not None:
            bus = session.bus
        else:
            session = (self.session_factory(address)
                       if self.session_factory is not None
                       else Session(BleTransport(address)))
            bus = session.bus
        target = WatchTarget(address=address, name=name, session=session,
                             bus=bus, rssi=rssi, last_seen=self.clock(),
                             state=session.state.value)
        target.subscription = lambda event, a=address: self._on_bus_event(a, event)
        bus.subscribe(target.subscription)
        self.targets[key] = target
        self._changed()
        if connect:
            await self._connect_target(target)
        return target

    async def _connect_target(self, target: WatchTarget) -> None:
        if target.session is None:
            return
        try:
            steps = await target.session.connect()
            target.handshake = [step.as_dict() for step in steps]
            target.state = target.session.state.value
            target.connected_at = self.clock()
            target.last_error = ""
        except Exception as exc:
            target.state = target.session.state.value
            target.last_error = str(exc)
        self._changed()

    async def remove(self, address: str, *, disconnect: bool = True) -> bool:
        target = self.targets.pop(self._key(address), None)
        if target is None:
            return False
        if target.subscription is not None and target.bus is not None:
            target.bus.unsubscribe(target.subscription)
        if (disconnect and target.session is not None
                and target.session.state is not SessionState.DISCONNECTED):
            try:
                await target.session.disconnect()
            except Exception:
                pass
        self._changed()
        return True

    async def disconnect_all(self) -> None:
        for address in list(self.targets):
            await self.remove(address)

    async def connect_all(self) -> None:
        for target in list(self.targets.values()):
            if target.session is not None and not target.ready:
                await self._connect_target(target)

    # --- event attribution --------------------------------------------
    def _on_bus_event(self, address: str, event: events.Event) -> None:
        target = self.get(address)
        if target is None:
            return
        target.last_seen = self.clock()
        changed = False
        if isinstance(event, events.StateChanged):
            target.state = event.new
            changed = True
        elif isinstance(event, events.Connected):
            target.name = event.name or target.name
            target.connected_at = self.clock()
            changed = True
        elif isinstance(event, events.Disconnected):
            target.state = SessionState.DISCONNECTED.value
            changed = True
        elif isinstance(event, events.ErrorEvent):
            target.last_error = event.message
            changed = True
        elif isinstance(event, events.Decoded):
            data = event.data
            if event.command == njy.CMD_BATTERY:
                target.battery = data.get("battery")
            elif event.command == njy.CMD_FIRMWARE:
                target.firmware = data.get("text") or target.firmware
            elif event.command == njy.CMD_PRODUCT_ID:
                target.product = (data.get("product") or data.get("text")
                                  or target.product)
            elif event.command == njy.CMD_SYNC_REQUEST:
                target.health.update(data.get("live") or {})
        elif isinstance(event, events.HealthPush):
            target.health[event.metric] = event.sample
        if self.on_event is not None:
            try:
                self.on_event(address, event)
            except Exception:
                pass
        if changed:
            self._changed()

    def _changed(self) -> None:
        if self.on_change is not None:
            try:
                self.on_change()
            except Exception:
                pass

    # --- fan-out -------------------------------------------------------
    async def broadcast(self, packet: bytes, *,
                        only_ready: bool = True) -> list[BroadcastResult]:
        """Write one frame to every ready watch; collect per-watch results."""
        frame = njy.parse(packet)
        if frame is None:
            raise ValueError("not an NJY frame")
        safety.assert_safe_command(frame.command)
        targets = (self.ready_targets if only_ready else
                   [t for t in self.targets.values() if t.session is not None])
        if not targets:
            return []

        async def send(target: WatchTarget) -> BroadcastResult:
            try:
                await target.session.write_frame(packet)
                return BroadcastResult(target.address, True)
            except Exception as exc:
                return BroadcastResult(target.address, False, str(exc))

        return list(await asyncio.gather(*(send(t) for t in targets)))

    async def request_all(self, command: int, payload: bytes = b"\x00",
                          control: int = njy.CTRL_READ,
                          timeout: float | None = None
                          ) -> dict[str, njy.Frame | Exception]:
        """Send one read request to every ready watch and collect replies."""
        targets = self.ready_targets
        if not targets:
            return {}

        async def request(target: WatchTarget) -> tuple[str, njy.Frame | Exception]:
            try:
                return (target.address,
                        await target.session.request(command, payload=payload,
                                                     control=control,
                                                     timeout=timeout))
            except Exception as exc:
                return target.address, exc

        return dict(await asyncio.gather(*(request(t) for t in targets)))

    # --- discovery -----------------------------------------------------
    async def scan_once(self, *, scan_func: ScanFunc | None = None,
                        timeout: float = 8.0) -> list[WatchTarget]:
        """Run one scan and add/refresh matching watches."""
        if scan_func is None:
            from . import scanner as scanner_mod
            scan_func = scanner_mod.scan
        try:
            advertisements = list(await scan_func(timeout))
        except Exception as exc:
            self.last_scan_error = str(exc)
            return []
        self.last_scan_error = ""
        added: list[WatchTarget] = []
        seen: set[str] = set()
        for adv in advertisements:
            address = str(getattr(adv, "address", "") or "")
            if not address:
                continue
            key = self._key(address)
            if key in seen:
                continue
            seen.add(key)
            if not is_watch_advertisement(
                    adv, name_filter=self.name_filter,
                    require_njy=self.require_njy):
                continue
            name = str(getattr(adv, "name", "") or "")
            rssi = getattr(adv, "rssi", None)
            is_new = key not in self.targets
            if is_new and self.max_watches and len(self.targets) >= self.max_watches:
                continue
            target = await self.add(address, name, connect=True, rssi=rssi)
            if is_new:
                added.append(target)
        if seen:
            self._changed()
        return added

    async def scan_loop(self, *, scan_func: ScanFunc | None = None,
                        timeout: float = 8.0,
                        interval: float | None = None) -> None:
        """Keep scanning until the task is cancelled or the app closes."""
        interval = self.scan_interval if interval is None else max(0.5, interval)
        self.scanning = True
        self._changed()
        try:
            while True:
                await self.scan_once(scan_func=scan_func, timeout=timeout)
                await asyncio.sleep(interval)
        finally:
            self.scanning = False
            self._changed()
