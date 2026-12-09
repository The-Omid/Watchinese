"""FitPro BLE client (Step 4).

Does not flash anything. It only performs normal app-level GATT operations:
initialise, request heart rate, and optionally send a notification.
"""

from __future__ import annotations

import asyncio
import time
from typing import Callable, Optional

from bleak import BleakClient

from . import fitpro

WARN = (
    "This client only sends normal FitPro app commands. It never writes "
    "firmware. Flashing is Step 5 and is gated behind docs/05-roadmap-and-risks.md."
)


class FitProClient:
    def __init__(
        self,
        address: str,
        *,
        service_uuid: str | None = None,
        tx_uuid: str | None = None,
        rx_uuid: str | None = None,
        request_response: bool = True,
        auto_ack: bool = True,
        on_frame: Optional[Callable[[fitpro.Frame, dict], None]] = None,
        log: Callable[[str], None] = print,
    ) -> None:
        self.address = address
        self.service_uuid = service_uuid.lower() if service_uuid else None
        self.tx_uuid = tx_uuid.lower() if tx_uuid else None
        self.rx_uuid = rx_uuid.lower() if rx_uuid else None
        self.request_response = request_response
        self.auto_ack = auto_ack
        self.on_frame = on_frame
        self.log = log
        self.client: BleakClient | None = None
        self.mtu = 23
        self.assembler = fitpro.FrameAssembler()
        self.readings: list[dict] = []
        self.frames: list[dict] = []
        self._tasks: set[asyncio.Task] = set()
        self._write_lock = asyncio.Lock()
        self._disconnected = False

    # --- connection ------------------------------------------------------

    async def connect(self, timeout: float = 25.0) -> None:
        self.client = BleakClient(self.address, timeout=timeout,
                                  disconnected_callback=self._on_disconnect)
        await self.client.connect()
        if not self.client.is_connected:
            raise RuntimeError(f"could not connect to {self.address}")

        if hasattr(self.client, "request_mtu"):
            try:
                await self.client.request_mtu(517)
            except Exception:
                pass
        self.mtu = self._current_mtu()

        if not (self.tx_uuid and self.rx_uuid):
            self._resolve_chars()
        await self.client.start_notify(self.rx_uuid, self._on_notify)
        self.log(f"Connected {self.address}  MTU={self.mtu}  TX={self.tx_uuid}  RX={self.rx_uuid}")

    def _current_mtu(self) -> int:
        for source in (self.client, getattr(self.client, "_backend", None)):
            value = getattr(source, "mtu_size", None) or getattr(source, "_mtu_size", None)
            if value:
                return int(value)
        return 23

    @property
    def chunk_size(self) -> int:
        return max(20, self.mtu - 3)

    def _resolve_chars(self) -> None:
        assert self.client is not None
        candidates: list[tuple[str, str, str]] = []
        for svc in self.client.services:
            s = str(svc.uuid).lower()
            if s.startswith("6e400001-"):
                suffix = s[len("6e400001"):]
                tx = "6e400002" + suffix
                rx = "6e400003" + suffix
                chars = {str(c.uuid).lower(): c for c in svc.characteristics}
                if tx in chars and rx in chars:
                    candidates.append((s, tx, rx))
            # Generic fallback: one writable + one notifying characteristic.
            writable = [c for c in svc.characteristics
                        if {"write", "write-without-response"} & set(c.properties)]
            notify = [c for c in svc.characteristics
                      if {"notify", "indicate"} & set(c.properties)]
            if len(writable) == 1 and len(notify) == 1 and not candidates:
                candidates.append((s, str(writable[0].uuid).lower(), str(notify[0].uuid).lower()))

        if self.service_uuid:
            candidates.sort(key=lambda c: c[0] != self.service_uuid)
        if not candidates:
            raise RuntimeError(
                "Could not find a FitPro/NUS UART pair. Run step1_identify.py and pass "
                "--service-uuid/--tx-uuid/--rx-uuid explicitly."
            )
        self.service_uuid, self.tx_uuid, self.rx_uuid = candidates[0]

    def _on_disconnect(self, _client: BleakClient) -> None:
        self._disconnected = True
        self.log("Disconnected.")

    async def disconnect(self) -> None:
        for task in list(self._tasks):
            task.cancel()
        if self.client and self.client.is_connected:
            try:
                await self.client.stop_notify(self.rx_uuid)
            except Exception:
                pass
            try:
                await self.client.disconnect()
            except Exception:
                pass

    # --- receive ---------------------------------------------------------

    def _on_notify(self, _sender, data: bytearray) -> None:
        for frame in self.assembler.feed(data):
            decoded = fitpro.decode_frame(frame)
            self.frames.append(decoded)
            if decoded.get("type") == "heart_rate":
                self.readings.append(decoded)
            self.log(f"RX {frame}  |  {decoded}")
            if self.on_frame:
                try:
                    self.on_frame(frame, decoded)
                except Exception as exc:
                    self.log(f"on_frame callback failed: {exc}")
            if self.auto_ack and frame.kind == "data" and frame.group in fitpro.ACK_GROUPS:
                task = asyncio.create_task(self._ack(frame))
                self._tasks.add(task)
                task.add_done_callback(self._tasks.discard)

    async def _ack(self, frame: fitpro.Frame) -> None:
        try:
            await self._write(fitpro.build_ack(frame), response=True)
        except Exception as exc:
            self.log(f"ACK failed: {exc}")

    # --- send ------------------------------------------------------------

    async def _write(self, data: bytes, response: bool | None = None) -> None:
        assert self.client is not None and self.tx_uuid
        use_response = self.request_response if response is None else response
        async with self._write_lock:
            try:
                await self.client.write_gatt_char(self.tx_uuid, data, response=use_response)
            except Exception:
                if not use_response:
                    raise
                await self.client.write_gatt_char(self.tx_uuid, data, response=False)

    async def send_packet(self, packet: bytes, response: bool | None = None) -> None:
        """Write a framed packet, splitting it if it exceeds the ATT payload."""
        for piece in fitpro.chunk(packet, self.chunk_size):
            await self._write(piece, response=response)
            await asyncio.sleep(0.02)

    async def send(self, group: int, command: int,
                   payload: bytes | bytearray = b"", *, response: bool | None = None) -> None:
        await self.send_packet(fitpro.build_packet(group, command, payload), response=response)

    # --- high-level operations -------------------------------------------

    async def initialize(self, language: int = 0x01, delay: float = 0.2) -> None:
        """Gadgetbridge's FitPro init sequence.

        Some watches refuse sensor/activity commands until this runs. It only
        sets time, language and notification config.
        """
        sequence = [
            (fitpro.GROUP_GENERAL, fitpro.CMD_INIT1, bytes([0x02])),
            (fitpro.GROUP_GENERAL, fitpro.CMD_SET_TIME, fitpro.make_set_time_payload()),
            (fitpro.GROUP_REQUEST_DATA, fitpro.CMD_INIT1, b""),
            (fitpro.GROUP_REQUEST_DATA, fitpro.CMD_INIT2, b""),
            (fitpro.GROUP_GENERAL, fitpro.CMD_SET_LANGUAGE, bytes([language])),
            (fitpro.GROUP_GENERAL, fitpro.CMD_INIT3, bytes([0x01])),
            (fitpro.GROUP_REQUEST_DATA, 0x01, b""),
            (fitpro.GROUP_REQUEST_DATA, 0x0F, b""),
            (fitpro.GROUP_REQUEST_DATA, fitpro.CMD_GET_HW_INFO, b""),
            (fitpro.GROUP_BAND_INFO, fitpro.CMD_RX_BAND_INFO, b""),
        ]
        for group, command, payload in sequence:
            await self.send(group, command, payload)
            await asyncio.sleep(delay)

    async def request_heart_rate(self, duration: float = 30.0) -> list[dict]:
        """Start on-demand HR, listen, then stop. Returns decoded readings."""
        before = len(self.readings)
        await self.send(fitpro.GROUP_GENERAL, fitpro.CMD_HEART_RATE_MEASUREMENT, bytes([0x01]))
        deadline = time.monotonic() + duration
        while time.monotonic() < deadline and not self._disconnected:
            await asyncio.sleep(0.2)
        try:
            await self.send(fitpro.GROUP_GENERAL, fitpro.CMD_HEART_RATE_MEASUREMENT, bytes([0x00]))
        except Exception:
            pass
        return self.readings[before:]

    async def send_notification(self, sender: str = "", subject: str = "",
                                body: str = "", icon: str = "sms") -> None:
        packet = fitpro.make_notification(icon=icon, sender=sender, subject=subject, body=body)
        await self.send_packet(packet)

    async def read_battery(self) -> Optional[int]:
        if not self.client:
            return None
        uuid = "00002a19-0000-1000-8000-00805f9b34fb"
        try:
            exists = any(str(c.uuid).lower() == uuid
                         for s in self.client.services for c in s.characteristics)
            if not exists:
                return None
            data = await self.client.read_gatt_char(uuid)
            return data[0] if data else None
        except Exception:
            return None

    def services(self) -> list[dict]:
        assert self.client is not None
        return [
            {
                "uuid": str(s.uuid).lower(),
                "characteristics": [
                    {"uuid": str(c.uuid).lower(), "properties": sorted(c.properties)}
                    for c in s.characteristics
                ],
            }
            for s in self.client.services
        ]