"""NJY / RuiYu protocol used by the Arrow AR415PRO (MActive Pro SDK).

Confirmed on hardware 2026-12-10:
  service 000001ff-3c17-d293-8e48-14fe2e4da212
  write   ff02, notify ff03
  advert  manufacturer id 0xBCBC, service data 000001ff = 02 46 33 57 00

Frame (from com.example.blesdk.protocol.cmd.ruiyu.cmd.CmdMergeImpl
.createBaseCmdByte and confirmed with a live response):

    0  0xBC magic
    1  command
    2  control: 1=read, 2=write, 3=sync/response
    3  payload length
    4.. payload
    last checksum = sum(payload) & 0xFF

Example (device info request / response):

    BC 3E 01 01 00 00
    BC 3E 03 0C 4E4A2D4633572D322E302E32 B2   -> "NJ-F3W-2.0.2"
"""

from __future__ import annotations

import asyncio
import struct
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Callable, Iterable, Optional

MAGIC = 0xBC
CTRL_READ = 1
CTRL_WRITE = 2
CTRL_SYNC = 3
CTRL_RESPONSE = 4

SERVICE_UUID = "000001ff-3c17-d293-8e48-14fe2e4da212"
WRITE_UUID = "0000ff02-0000-1000-8000-00805f9b34fb"
NOTIFY_UUID = "0000ff03-0000-1000-8000-00805f9b34fb"
MANUFACTURER_ID = 0xBCBC

# Command ids (com.example.blesdk.protocol.cmd.ruiyu.CmdConstKt).
CMD_FIND_WATCH = 0
CMD_NOTIFICATION = 11
CMD_MESSAGE_REPLY = 29
CMD_PRODUCT_ID = 60
CMD_TP_VERSION = 61
CMD_FIRMWARE = 62
CMD_UI_VERSION = 63
CMD_GSENSOR = 64
CMD_USER_INFO = 65
CMD_UNIT_SYSTEM = 66
CMD_DATETIME = 67
CMD_TIME_MODE = 68
CMD_TEMP_UNIT = 69
CMD_LANGUAGE = 70
CMD_TIME_STYLE = 71
CMD_BATTERY = 72
CMD_TARGET_STEP = 73
CMD_HOUR_STEP = 74
CMD_HISTORY_SPORT = 75
CMD_NOTIFICATIONS = 76
CMD_DISPLAY_TIME = 77
CMD_SLEEP_DATA = 79
CMD_SPORT_RECORD = 80
CMD_SPORT_DATA = 81
CMD_WEATHER = 82
CMD_WEATHER_FORECAST = 83
CMD_RAISE_WRIST = 84
CMD_DISTURB = 85
CMD_LONG_SIT = 86
CMD_DRINK_WATER = 87
CMD_WASH_HAND = 88
CMD_SCHEDULE = 89
CMD_ALARM = 90
CMD_TEMP = 91
CMD_HR = 92
CMD_BP = 93
CMD_SPO2 = 94
CMD_HR_DAY = 95
CMD_SPO2_DAY = 96
CMD_TEMP_DAY = 97
CMD_ALL_DAY_FLAG = 98
CMD_HR_BP_SPO2 = 99
CMD_TAKE_PHOTO = 100
CMD_CTRL_MUSIC = 101
CMD_BAND_CONFIG = 102
CMD_PHONE_SYSTEM = 103
CMD_SYNC_REQUEST = 105
CMD_FIND_PHONE = 106
CMD_BP_DAY = 107
CMD_QRCODE = 108
CMD_RECEIPT_CODE = 109
CMD_WOMEN_HEALTH = 110
CMD_PHONE_CTRL = 111
CMD_UNBIND = 112
CMD_HR_ECG = 120
CMD_DEVICE_FUN = 121
CMD_WATCH_CALL = 122
CMD_OTA_START = 200
CMD_OTA_DATA = 201
CMD_OTA_END = 202

COMMAND_NAMES = {
    CMD_FIND_WATCH: "find_watch", CMD_NOTIFICATION: "notification", CMD_MESSAGE_REPLY: "measure",
    CMD_PRODUCT_ID: "product_id", CMD_FIRMWARE: "firmware", CMD_DATETIME: "datetime",
    CMD_BATTERY: "battery", CMD_SLEEP_DATA: "sleep", CMD_HR: "heart_rate",
    CMD_BP: "blood_pressure", CMD_SPO2: "spo2", CMD_HR_DAY: "heart_rate_day",
    CMD_SPO2_DAY: "spo2_day", CMD_HR_BP_SPO2: "hr_bp_spo2", CMD_BP_DAY: "blood_pressure_day",
    CMD_ALL_DAY_FLAG: "all_day_flag", CMD_UNBIND: "unbind", CMD_HR_ECG: "hr_ecg",
    CMD_OTA_START: "ota_start", CMD_OTA_DATA: "ota_data", CMD_OTA_END: "ota_end",
}

ECG_STATUS = {0: "sample", 1: "not_worn", 2: "result", 3: "ended"}

# App message type -> on-wire msg id. The app calls sendMessage(msgType, ...)
# and writes MessageIdImpl.translateMessageId(msgType); unmapped types become
# 0. App types come from StringUtils.getIdbyPackageNames_TJ: 1 in-call,
# 2 missed call, 3 SMS, 7 QQ, 9 WeChat, 10 WhatsApp, 11 Gmail, 15 Twitter,
# 16 Facebook, 17 Messenger, 20 KakaoTalk.
MESSAGE_ID_MAP = {1: 1, 2: 2, 3: 3, 4: 14, 7: 5, 8: 10, 9: 4, 10: 11,
                  14: 12, 15: 8, 16: 6, 17: 7, 18: 9, 20: 13}
NOTIFICATION_CONTENT_MAX = 120


@dataclass
class Frame:
    raw: bytes
    command: int
    control: int
    payload: bytes
    checksum: int
    checksum_ok: bool

    @property
    def name(self) -> str:
        return COMMAND_NAMES.get(self.command, f"cmd_{self.command}")

    def __str__(self) -> str:
        ok = "" if self.checksum_ok else " BAD-CHECKSUM"
        return (f"{self.name} cmd=0x{self.command:02x} ctrl={self.control} "
                f"len={len(self.payload)} payload={self.payload.hex()}{ok}")


def checksum(payload: bytes) -> int:
    return sum(payload) & 0xFF


def build(command: int, payload: bytes | bytearray | Iterable[int] = b"",
          control: int = CTRL_READ) -> bytes:
    data = bytes(payload)
    return bytes([MAGIC, command & 0xFF, control & 0xFF, len(data) & 0xFF]) + data + bytes([checksum(data)])


def read(command: int) -> bytes:
    return build(command, b"\x00", CTRL_READ)


def write(command: int, payload: bytes = b"\x00\x00") -> bytes:
    return build(command, payload, CTRL_WRITE)


def parse(raw: bytes) -> Optional[Frame]:
    if len(raw) < 5 or raw[0] != MAGIC:
        return None
    length = raw[3]
    total = length + 5
    if len(raw) < total:
        return None
    payload = raw[4:4 + length]
    return Frame(raw=raw[:total], command=raw[1], control=raw[2],
                 payload=payload, checksum=raw[4 + length],
                 checksum_ok=checksum(payload) == raw[4 + length])


class FrameAssembler:
    MAX_FRAME = 1024

    def __init__(self) -> None:
        self.buf = bytearray()

    def feed(self, chunk: bytes | bytearray) -> list[Frame]:
        self.buf += bytes(chunk)
        out: list[Frame] = []
        while self.buf:
            if self.buf[0] != MAGIC:
                del self.buf[0]
                continue
            if len(self.buf) < 5:
                break
            total = self.buf[3] + 5
            if total < 5 or total > self.MAX_FRAME:
                del self.buf[0]
                continue
            if len(self.buf) < total:
                break
            frame = parse(bytes(self.buf[:total]))
            if frame:
                del self.buf[:total]
                out.append(frame)
            else:
                del self.buf[0]
        return out


# --- builders -------------------------------------------------------------

def set_time_payload(dt: datetime | None = None) -> bytes:
    """Unix seconds + local UTC offset, little-endian, matching setTime(67)."""
    dt = dt or datetime.now().astimezone()
    offset = int(dt.utcoffset().total_seconds()) if dt.utcoffset() else 0
    seconds = int(dt.timestamp()) + offset
    return struct.pack("<I", seconds & 0xFFFFFFFF)


def make_set_time(dt: datetime | None = None) -> bytes:
    return build(CMD_DATETIME, set_time_payload(dt), CTRL_WRITE)


def translate_message_id(msg_type: int) -> int:
    """App message type -> wire msg id, matching MessageIdImpl.translateMessageId."""
    return MESSAGE_ID_MAP.get(msg_type & 0xFF, 0)


def truncate_utf8(text: str, limit: int = NOTIFICATION_CONTENT_MAX) -> bytes:
    """UTF-8 bytes capped at `limit`, never splitting a character.

    The app cuts raw bytes at 120; cutting at a character boundary keeps a
    multi-byte character (accent, CJK, emoji) intact instead of leaving an
    invalid tail.
    """
    data = text.encode("utf-8")
    if len(data) <= limit:
        return data
    return data[:limit].decode("utf-8", "ignore").encode("utf-8")


def make_notification(msg_type: int, title: str = "", content: str = "",
                      *, translate: bool = True) -> bytes:
    """Cmd 11, payload = [msgId, titleLen-2, contentLen, "Title: ", content].

    `msg_type` is the app message type and is translated by default. Pass
    `translate=False` to send an already-translated wire id from a capture.
    Blank content and payloads over 255 bytes raise `ValueError`; the app
    silently drops the former.
    """
    if not content.strip().replace(" ", ""):
        raise ValueError("the app drops notifications with blank content")
    wire_id = translate_message_id(msg_type) if translate else msg_type & 0xFF
    title_bytes = (title + ": ").encode("utf-8") if title else b": "
    content_bytes = truncate_utf8(content)
    payload = bytes([wire_id, max(0, len(title_bytes) - 2) & 0xFF,
                     len(content_bytes) & 0xFF])
    payload += title_bytes + content_bytes
    if len(payload) > 255:
        raise ValueError("notification payload exceeds the one-byte length field "
                         f"({len(payload)} > 255); shorten the title")
    return build(CMD_NOTIFICATION, payload, CTRL_WRITE)


def make_find_watch(on: bool = True) -> bytes:
    return build(CMD_FIND_WATCH, bytes([1 if on else 0, 1 if on else 0]), CTRL_WRITE)


# --- decoders -------------------------------------------------------------

def _ascii(data: bytes) -> str:
    return data.decode("ascii", "replace").strip("\x00")


def decode(frame: Frame, now: datetime | None = None) -> dict:
    base = {"type": frame.name, "command": frame.command, "control": frame.control,
            "payload_hex": frame.payload.hex(), "checksum_ok": frame.checksum_ok}
    p = frame.payload
    if frame.command in (CMD_FIRMWARE, CMD_PRODUCT_ID, CMD_TP_VERSION, CMD_UI_VERSION):
        base["text"] = _ascii(p)
    elif frame.command == CMD_BATTERY:
        base["battery"] = p[0] if p else None
        base["raw_tail"] = p[1:].hex()
    elif frame.command == CMD_NOTIFICATION and len(p) >= 3:
        title_len = p[1] + 2
        content_len = p[2]
        title = p[3:3 + title_len]
        content = p[3 + title_len:3 + title_len + content_len]
        base["msg_id"] = p[0]
        base["title"] = title.decode("utf-8", "replace")
        base["content"] = content.decode("utf-8", "replace")
    elif frame.command == CMD_HR and p:
        base["heart_rate"] = p[0]
    elif frame.command == CMD_BP and len(p) >= 2:
        base["systolic"] = p[0]
        base["diastolic"] = p[1]
    elif frame.command == CMD_SPO2 and p:
        base["spo2"] = p[0]
    elif frame.command == CMD_HR_ECG and len(p) >= 2:
        base["ecg_status"] = ECG_STATUS.get(p[0], p[0])
        base["ecg_value"] = p[1]
    elif frame.command in (CMD_HR_DAY, CMD_SPO2_DAY, CMD_BP_DAY):
        base["samples"] = _day_samples(frame.command, p, now)
    elif frame.command == CMD_SLEEP_DATA:
        base["raw_len"] = len(p)
    return base


def _day_samples(command: int, payload: bytes, now: datetime | None = None) -> list[dict]:
    """48 half-hour slots starting at local midnight (30-min history buffers)."""
    now = now or datetime.now().astimezone()
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    out = []
    if command == CMD_BP_DAY:
        # ReceiveDataImpl case 107 reads the pair as [diastolic, systolic],
        # unlike live cmd 93 which is [systolic, diastolic].
        for i in range(0, min(len(payload) // 2, 48)):
            dia, sys_ = payload[2 * i], payload[2 * i + 1]
            if sys_ or dia:
                out.append({"index": i, "time": _slot_time(midnight, i),
                            "systolic": sys_, "diastolic": dia})
    else:
        for i, value in enumerate(payload[:48]):
            if value:
                key = "heart_rate" if command == CMD_HR_DAY else "spo2"
                out.append({"index": i, "time": _slot_time(midnight, i), key: value})
    return out


def _slot_time(midnight: float, index: int) -> str:
    dt = datetime.fromtimestamp(midnight + index * 1800)
    return dt.strftime("%H:%M")


# --- transport ------------------------------------------------------------

class NjyClient:
    def __init__(self, address: str, *, write_uuid: str | None = None,
                 notify_uuid: str | None = None,
                 on_frame: Optional[Callable[[Frame, dict], None]] = None,
                 log: Callable[[str], None] = print) -> None:
        self.address = address
        self.write_uuid = (write_uuid or WRITE_UUID).lower()
        self.notify_uuid = (notify_uuid or NOTIFY_UUID).lower()
        self.on_frame = on_frame
        self.log = log
        self.client = None
        self.assembler = FrameAssembler()
        self.frames: list[dict] = []
        self._waiters: dict[int, list[asyncio.Future]] = {}
        self._write_lock = asyncio.Lock()
        self._disconnected = False
        self.mtu = 23

    async def connect(self, timeout: float = 30.0) -> None:
        from bleak import BleakClient
        self.client = BleakClient(self.address, timeout=timeout,
                                  disconnected_callback=self._on_disconnect)
        await self.client.connect()
        if not self.client.is_connected:
            raise RuntimeError(f"could not connect to {self.address}")
        if hasattr(self.client, "request_mtu"):
            try:
                await self.client.request_mtu(191)
            except Exception:
                pass
        self.mtu = int(getattr(self.client, "mtu_size", 23) or 23)
        await self.client.start_notify(self.notify_uuid, self._on_notify)
        self.log(f"Connected {self.address}  MTU={self.mtu}  TX={self.write_uuid}  RX={self.notify_uuid}")

    def _on_disconnect(self, _client) -> None:
        self._disconnected = True
        self.log("Disconnected.")

    def _on_notify(self, _sender, data: bytearray) -> None:
        for frame in self.assembler.feed(data):
            decoded = decode(frame)
            self.frames.append(decoded)
            self.log(f"RX {frame}  |  {decoded}")
            if self.on_frame:
                try:
                    self.on_frame(frame, decoded)
                except Exception as exc:
                    self.log(f"on_frame callback failed: {exc}")
            waiters = self._waiters.get(frame.command)
            if waiters:
                fut = waiters.pop(0)
                if not fut.done():
                    fut.set_result(frame)

    async def send(self, packet: bytes, response: bool = False) -> None:
        async with self._write_lock:
            await self.client.write_gatt_char(self.write_uuid, packet, response=response)

    async def request(self, command: int, payload: bytes = b"\x00",
                      control: int = CTRL_READ, timeout: float = 5.0) -> Frame:
        loop = asyncio.get_running_loop()
        fut: asyncio.Future = loop.create_future()
        self._waiters.setdefault(command, []).append(fut)
        try:
            await self.send(build(command, payload, control))
            return await asyncio.wait_for(fut, timeout=timeout)
        finally:
            waiters = self._waiters.get(command, [])
            if fut in waiters:
                waiters.remove(fut)

    async def device_info(self) -> dict:
        info = {}
        for cmd in (CMD_FIRMWARE, CMD_PRODUCT_ID, CMD_TP_VERSION, CMD_UI_VERSION):
            try:
                frame = await self.request(cmd)
                info[frame.name] = _ascii(frame.payload)
            except asyncio.TimeoutError:
                info[COMMAND_NAMES.get(cmd, str(cmd))] = None
        return info

    async def battery(self) -> Optional[int]:
        try:
            frame = await self.request(CMD_BATTERY)
            return frame.payload[0] if frame.payload else None
        except asyncio.TimeoutError:
            return None

    async def read_day(self, command: int) -> list[dict]:
        frame = await self.request(command)
        return _day_samples(command, frame.payload)

    async def send_notification(self, msg_type: int, title: str, content: str) -> None:
        """Push one cmd-11 message. `msg_type` is the app type, not the wire id."""
        await self.send(make_notification(msg_type, title, content))

    async def set_phone_type(self, phone_type: int = 2) -> None:
        """Cmd 103: 2 = Android. The app sends this right after the time sync."""
        await self.send(build(CMD_PHONE_SYSTEM, bytes([phone_type, phone_type]), CTRL_WRITE))

    async def start_measurement(self, on: bool = True) -> None:
        """Cmd 29: the app's realTimeECG(29, isOpen). Confirmed to stream cmd 120."""
        await self.send(build(CMD_MESSAGE_REPLY, bytes([1 if on else 0, 1]), CTRL_WRITE))

    async def device_fun(self) -> Optional[dict]:
        try:
            frame = await self.request(CMD_DEVICE_FUN)
            return decode(frame)
        except asyncio.TimeoutError:
            return None

    async def listen(self, seconds: float) -> None:
        await asyncio.sleep(seconds)

    async def disconnect(self) -> None:
        if self.client and self.client.is_connected:
            try:
                await self.client.stop_notify(self.notify_uuid)
            except Exception:
                pass
            try:
                await self.client.disconnect()
            except Exception:
                pass
