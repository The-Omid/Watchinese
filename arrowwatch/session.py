"""Connection state machine, one write queue, request/timeout and reconnect.

The session never imports Textual and never owns UI state. It publishes typed
events on :class:`arrowwatch.events.EventBus`; the CLI and TUI render them.
Every outgoing frame passes :func:`arrowwatch.safety.assert_safe_command`
before it reaches the queue, so the OTA gate does not depend on the caller.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Awaitable, Callable, Optional, Protocol

from . import decoders, events, njy, safety

# Writes that must never be replayed automatically after a reconnect.
NON_IDEMPOTENT_COMMANDS = frozenset({0, 11, 86, 87, 90, 100, 108, 109, 110, 111})


class SessionState(str, Enum):
    DISCONNECTED = "DISCONNECTED"
    SCANNING = "SCANNING"
    CONNECTING = "CONNECTING"
    SUBSCRIBING = "SUBSCRIBING"
    HANDSHAKING = "HANDSHAKING"
    READY = "READY"
    DEGRADED = "DEGRADED"
    RECONNECTING = "RECONNECTING"
    CLOSING = "CLOSING"


class SessionNotReady(RuntimeError):
    pass


@dataclass(frozen=True)
class HandshakeStep:
    step: str
    ok: bool
    detail: str = ""

    def as_dict(self) -> dict:
        return {"step": self.step, "ok": self.ok, "detail": self.detail}


class Transport(Protocol):
    """What the session needs from BLE or the simulator."""

    async def connect(self) -> None: ...
    async def disconnect(self) -> None: ...
    async def write(self, packet: bytes) -> None: ...
    async def start_notify(self, callback: Callable[[bytes], None]) -> None: ...
    async def stop_notify(self) -> None: ...


class BleTransport:
    """bleak transport for the AR415PRO's ff02/ff03 characteristics."""

    def __init__(self, address: str, *, write_uuid: str | None = None,
                 notify_uuid: str | None = None,
                 on_disconnect: Callable[[str], None] | None = None,
                 mtu: int = 191) -> None:
        self.address = address
        self.write_uuid = (write_uuid or njy.WRITE_UUID).lower()
        self.notify_uuid = (notify_uuid or njy.NOTIFY_UUID).lower()
        self.on_disconnect = on_disconnect
        self.mtu = mtu
        self.client = None

    async def connect(self) -> None:
        from bleak import BleakClient

        def _closed(_client) -> None:
            if self.on_disconnect:
                self.on_disconnect("link lost")

        self.client = BleakClient(self.address, timeout=30.0,
                                  disconnected_callback=_closed)
        await self.client.connect()
        if not self.client.is_connected:
            raise RuntimeError(f"could not connect to {self.address}")
        if hasattr(self.client, "request_mtu"):
            try:
                await self.client.request_mtu(self.mtu)
            except Exception:
                pass

    async def start_notify(self, callback: Callable[[bytes], None]) -> None:
        def _sender(_sender, data: bytearray) -> None:
            callback(bytes(data))
        await self.client.start_notify(self.notify_uuid, _sender)

    async def stop_notify(self) -> None:
        if self.client and self.client.is_connected:
            try:
                await self.client.stop_notify(self.notify_uuid)
            except Exception:
                pass

    async def write(self, packet: bytes) -> None:
        await self.client.write_gatt_char(self.write_uuid, packet, response=False)

    async def disconnect(self) -> None:
        if self.client and self.client.is_connected:
            try:
                await self.client.disconnect()
            except Exception:
                pass


class Session:
    def __init__(self, transport: Transport, *, bus: events.EventBus | None = None,
                 clock: Callable[[], float] = time.time,
                 pace_ms: int = 30, request_timeout: float = 5.0,
                 log: Callable[[str], None] | None = None) -> None:
        self.transport = transport
        self.bus = bus or events.EventBus()
        self.clock = clock
        self.pace_ms = pace_ms
        self.request_timeout = request_timeout
        self.log = log or (lambda _msg: None)
        self.state = SessionState.DISCONNECTED
        self.handshake: list[HandshakeStep] = []
        self.assembler = njy.FrameAssembler()
        self._waiters: dict[int, list[asyncio.Future]] = {}
        self._queue: asyncio.Queue[bytes] = asyncio.Queue()
        self._worker: asyncio.Task | None = None
        self._tx_count = 0
        self._rx_count = 0

    # --- state ---------------------------------------------------------
    def _set_state(self, new: SessionState) -> None:
        old = self.state
        if old is new:
            return
        self.state = new
        self.bus.publish(events.StateChanged(old=old.value, new=new.value))

    @property
    def tx_count(self) -> int:
        return self._tx_count

    @property
    def rx_count(self) -> int:
        return self._rx_count

    def _now(self) -> float:
        return self.clock()

    def _now_dt(self) -> datetime:
        # Naive local time is enough for the 48-slot day decoders; skipping
        # astimezone() keeps deterministic fixed-clock tests fast on Windows.
        return datetime.fromtimestamp(self._now())

    # --- connect / handshake ------------------------------------------
    async def connect(self, *, handshake: bool = True) -> list[HandshakeStep]:
        if self.state not in (SessionState.DISCONNECTED, SessionState.DEGRADED,
                              SessionState.RECONNECTING):
            raise RuntimeError(f"cannot connect from {self.state.value}")
        if self._worker and not self._worker.done():
            self._worker.cancel()
            try:
                await self._worker
            except (asyncio.CancelledError, Exception):
                pass
        self._worker = None
        self._set_state(SessionState.CONNECTING)
        try:
            await self.transport.connect()
        except Exception as exc:
            self._set_state(SessionState.DISCONNECTED)
            self.bus.publish(events.ErrorEvent(message=f"connect failed: {exc}"))
            raise

        self._set_state(SessionState.SUBSCRIBING)
        self.assembler = njy.FrameAssembler()
        if hasattr(self.transport, "on_disconnect"):
            self.transport.on_disconnect = self._handle_disconnect
        await self.transport.start_notify(self._on_chunk)

        self._queue = asyncio.Queue()
        self._worker = asyncio.create_task(self._writer_loop())
        self.bus.publish(events.Connected(address=getattr(self.transport, "address", ""),
                                          name=getattr(self.transport, "name", "")))
        self.handshake = []
        if handshake:
            self._set_state(SessionState.HANDSHAKING)
            self.handshake = await self._run_handshake()
        if self.state in (SessionState.HANDSHAKING, SessionState.SUBSCRIBING):
            self._set_state(SessionState.READY)
        return self.handshake

    async def _run_handshake(self) -> list[HandshakeStep]:
        steps: list[HandshakeStep] = []

        async def attempt(name: str, awaitable: Awaitable) -> object | None:
            try:
                result = await awaitable
                steps.append(HandshakeStep(name, True))
                return result
            except Exception as exc:
                steps.append(HandshakeStep(name, False, str(exc)))
                return None

        await attempt("time", self.write_frame(njy.make_set_time()))
        await attempt("firmware", self.request(njy.CMD_FIRMWARE,
                                               timeout=self.request_timeout))
        await attempt("product", self.request(njy.CMD_PRODUCT_ID,
                                              timeout=self.request_timeout))
        await attempt("config", self.request(njy.CMD_BAND_CONFIG,
                                             timeout=self.request_timeout))
        await attempt("phone_type", self.write_frame(
            njy.build(njy.CMD_PHONE_SYSTEM, b"\x02\x02", njy.CTRL_WRITE)))
        await attempt("sleep", self.request(njy.CMD_SLEEP_DATA,
                                           timeout=min(1.5, self.request_timeout)))
        return steps

    # --- receive path --------------------------------------------------
    def _on_chunk(self, data: bytes) -> None:
        for frame in self.assembler.feed(data):
            self._rx_count += 1
            decoded = decoders.decode_frame(frame, now=self._now_dt())
            self.bus.publish(events.FrameEvent(
                ts=self._now(), direction="rx", raw_hex=frame.raw.hex(),
                command=frame.command, control=frame.control,
                payload_hex=frame.payload.hex(), name=frame.name,
                checksum_ok=frame.checksum_ok))
            self.bus.publish(events.Decoded(ts=self._now(), command=frame.command,
                                            name=frame.name, data=decoded))
            self._publish_health(frame, decoded)
            waiters = self._waiters.get(frame.command)
            if waiters:
                fut = waiters.pop(0)
                if not fut.done():
                    fut.set_result(frame)

    def _publish_health(self, frame: njy.Frame, decoded: dict) -> None:
        mapping = {
            njy.CMD_HR: ("heart_rate", "heart_rate"),
            njy.CMD_SPO2: ("spo2", "spo2"),
        }
        if frame.command in mapping:
            metric, key = mapping[frame.command]
            self.bus.publish(events.HealthPush(ts=self._now(), metric=metric,
                                               sample={key: decoded.get(key)}))
        elif frame.command == njy.CMD_BP:
            self.bus.publish(events.HealthPush(
                ts=self._now(), metric="blood_pressure",
                sample={"systolic": decoded.get("systolic"),
                        "diastolic": decoded.get("diastolic")}))
        elif frame.command == njy.CMD_HR_ECG:
            self.bus.publish(events.HealthPush(
                ts=self._now(), metric="ecg",
                sample={"status": decoded.get("ecg_status"),
                        "value": decoded.get("ecg_value")}))

    # --- write path -----------------------------------------------------
    async def write_frame(self, packet: bytes) -> njy.Frame:
        """Queue one frame after the safety guard; wait until it is written."""
        frame = njy.parse(packet)
        if frame is None:
            raise ValueError(f"not an NJY frame: {packet.hex()}")
        safety.assert_safe_command(frame.command)
        if self.state in (SessionState.DISCONNECTED, SessionState.CLOSING,
                          SessionState.DEGRADED):
            raise SessionNotReady(f"session is {self.state.value}")
        if self._worker is None or self._worker.done():
            self._worker = asyncio.create_task(self._writer_loop())
        await self._queue.put(packet)
        await self._queue.join()
        return frame

    async def _writer_loop(self) -> None:
        while True:
            packet = await self._queue.get()
            try:
                await self.transport.write(packet)
                self._tx_count += 1
                frame = njy.parse(packet)
                if frame is not None:
                    self.bus.publish(events.FrameEvent(
                        ts=self._now(), direction="tx", raw_hex=frame.raw.hex(),
                        command=frame.command, control=frame.control,
                        payload_hex=frame.payload.hex(), name=frame.name,
                        checksum_ok=frame.checksum_ok))
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self.bus.publish(events.ErrorEvent(message=f"write failed: {exc}"))
            finally:
                self._queue.task_done()
            if self.pace_ms:
                await asyncio.sleep(self.pace_ms / 1000.0)

    async def request(self, command: int, payload: bytes = b"\x00",
                      control: int = njy.CTRL_READ,
                      timeout: float | None = None) -> njy.Frame:
        loop = asyncio.get_running_loop()
        fut: asyncio.Future = loop.create_future()
        self._waiters.setdefault(command, []).append(fut)
        timeout = self.request_timeout if timeout is None else timeout
        try:
            await self.write_frame(njy.build(command, payload, control))
            return await asyncio.wait_for(fut, timeout=timeout)
        except asyncio.TimeoutError:
            self.bus.publish(events.ErrorEvent(
                ts=self._now(), message=f"timeout waiting for cmd {command}",
                command=command))
            raise
        finally:
            waiters = self._waiters.get(command, [])
            if fut in waiters:
                waiters.remove(fut)

    async def send_notification(self, msg_type: int, title: str, body: str) -> bytes:
        packet = njy.make_notification(msg_type, title, body)
        frame = await self.write_frame(packet)
        self.bus.publish(events.NotificationSent(
            ts=self._now(), title=title, body=body, app_type=msg_type,
            wire_id=frame.payload[0], frame_hex=packet.hex()))
        return packet

    async def find_watch(self, on: bool = True) -> bytes:
        packet = njy.make_find_watch(on)
        await self.write_frame(packet)
        return packet

    # --- disconnect / reconnect ---------------------------------------
    def _handle_disconnect(self, reason: str = "link lost") -> None:
        if self.state in (SessionState.DISCONNECTED, SessionState.CLOSING):
            return
        self._set_state(SessionState.DEGRADED)
        self._fail_waiters(SessionNotReady("link lost"))
        self._drop_queue()
        if self._worker and not self._worker.done():
            self._worker.cancel()
        self.bus.publish(events.Disconnected(ts=self._now(), reason=reason))

    def _fail_waiters(self, exc: Exception) -> None:
        for waiters in self._waiters.values():
            for fut in waiters:
                if not fut.done():
                    fut.set_exception(exc)
        self._waiters.clear()

    def _drop_queue(self) -> None:
        """Discard queued writes so nothing non-idempotent is replayed."""
        while True:
            try:
                self._queue.get_nowait()
            except asyncio.QueueEmpty:
                break
            else:
                self._queue.task_done()

    async def disconnect(self) -> None:
        self._set_state(SessionState.CLOSING)
        if self._worker:
            self._worker.cancel()
            try:
                await self._worker
            except (asyncio.CancelledError, Exception):
                pass
            self._worker = None
        try:
            if hasattr(self.transport, "stop_notify"):
                await self.transport.stop_notify()
        except Exception:
            pass
        try:
            await self.transport.disconnect()
        except Exception:
            pass
        self._set_state(SessionState.DISCONNECTED)
        self.bus.publish(events.Disconnected(ts=self._now(), reason="closed"))

    async def reconnect(self, attempts: int = 3,
                        base_delay: float = 0.5) -> bool:
        """Reconnect with backoff. Never replays queued/non-idempotent writes."""
        self._set_state(SessionState.RECONNECTING)
        for attempt in range(attempts):
            if attempt:
                await asyncio.sleep(base_delay * (2 ** (attempt - 1)))
            try:
                await self.connect()
                return True
            except Exception as exc:
                self.bus.publish(events.ErrorEvent(
                    ts=self._now(), message=f"reconnect {attempt + 1} failed: {exc}"))
        self._set_state(SessionState.DISCONNECTED)
        return False

    async def __aenter__(self) -> "Session":
        await self.connect()
        return self

    async def __aexit__(self, *exc_info) -> None:
        await self.disconnect()