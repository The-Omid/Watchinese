"""FitPro BLE protocol codec.

Wire format recovered from Gadgetbridge (AGPL-3.0):
  app/src/main/java/nodomain/freeyourgadget/gadgetbridge/devices/fitpro/FitProConstants.java
  app/src/main/java/nodomain/freeyourgadget/gadgetbridge/service/devices/fitpro/FitProDeviceSupport.java

Normal (app -> watch, watch -> app) frame, 8-byte header:

    offset  size  field
    0       1     0xCD magic (0xDC = ACK)
    1       2     length, big-endian = 5 + payload_len  (covers bytes 3..end)
    3       1     command group
    4       1     0x01 delimiter / protocol version
    5       1     command
    6       2     payload length, big-endian
    8       n     payload

Example (set date/time, 4-byte payload):
    cd 00 09 12 01 01 00 04 a5 83 73 db

ACK frame (app -> watch), always 8 bytes:

    0  0xDC
    1  0x00
    2  0x05
    3  command group being ACKed
    4  0x01
    5  acked length high   (= BE16(received[1], received[2]) + 3)
    6  acked length low
    7  0x01
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import Iterable, Optional

MAGIC = 0xCD
MAGIC_ACK = 0xDC
DELIMITER = 0x01

# GATT layout. Gadgetbridge uses the "...dcca9d" suffix; many FitPro watches
# advertise the Nordic-UART-style "...dcca9e". Both are supported at runtime.
FITPRO_SERVICE = "6e400001-b5a3-f393-e0a9-e50e24dcca9d"
FITPRO_TX = "6e400002-b5a3-f393-e0a9-e50e24dcca9d"
FITPRO_RX = "6e400003-b5a3-f393-e0a9-e50e24dcca9d"

NUS_SERVICE = "6e400001-b5a3-f393-e0a9-e50e24dcca9e"
NUS_TX = "6e400002-b5a3-f393-e0a9-e50e24dcca9e"
NUS_RX = "6e400003-b5a3-f393-e0a9-e50e24dcca9e"

# --- command groups -------------------------------------------------------
GROUP_GENERAL = 0x12
GROUP_BAND_INFO = 0x20
GROUP_BUTTON_DATA = 0x1C
GROUP_SPORTS_DATA = 0x15
GROUP_HEART_RATE_SETTINGS = 0x16
GROUP_REQUEST_DATA = 0x1A
GROUP_BIND = 0x14
GROUP_RESET = 0x1D

# --- commands inside GROUP_GENERAL ----------------------------------------
CMD_INIT1 = 0x0A
CMD_INIT2 = 0x0C
CMD_INIT3 = 0xFF
CMD_SET_TIME = 0x01
CMD_SET_LANGUAGE = 0x15
CMD_NOTIFICATION_MESSAGE = 0x12
CMD_NOTIFICATION_CALL = 0x11
CMD_WEATHER = 0x20
CMD_FIND_BAND = 0x0B
CMD_HEART_RATE_MEASUREMENT = 0x18
CMD_NOTIFICATIONS_ENABLE = 0x07
CMD_SET_USER_DATA = 0x04
CMD_GET_HR = 0x0D
CMD_GET_PRESS = 0x0E

# --- commands inside GROUP_REQUEST_DATA ----------------------------------
CMD_GET_HW_INFO = 0x10
CMD_GET_CONTACTS = 0x0D

# --- notifications pushed by the watch -----------------------------------
RX_FIND_PHONE = 0x01
RX_MEDIA_BACK = 0x0A
RX_MEDIA_PLAY_PAUSE = 0x0B
RX_MEDIA_FORW = 0x0C
RX_HEART_RATE_DATA = 0x0E
RX_SPORTS_DAY_DATA = 0x0C
RX_SLEEP_DATA = 0x03
RX_STEP_DATA = 0x02
CMD_RX_BAND_INFO = 0x02

# Notification icon ids (GROUP_GENERAL / CMD_NOTIFICATION_MESSAGE).
NOTIFICATION_ICONS = {
    "sms": 0x01, "qq": 0x02, "wechat": 0x03, "facebook": 0x04,
    "twitter": 0x05, "line": 0x07, "whatsapp": 0x08, "instagram": 0x10,
}

# Frames from the watch that Gadgetbridge explicitly ACKs.
ACK_GROUPS = {GROUP_SPORTS_DATA, GROUP_BAND_INFO, GROUP_REQUEST_DATA}


@dataclass
class Frame:
    raw: bytes
    kind: str                 # "data" | "ack"
    length: int = 0
    group: int = 0
    delimiter: int = 0
    command: int = 0
    payload: bytes = b""
    acked_length: int = 0

    def __str__(self) -> str:
        if self.kind == "ack":
            return f"ACK group=0x{self.group:02x} acked_len={self.acked_length}"
        return (
            f"DATA group=0x{self.group:02x} cmd=0x{self.command:02x} "
            f"len={len(self.payload)} payload={self.payload.hex()}"
        )


def build_packet(group: int, command: int, payload: bytes | bytearray | Iterable[int] = b"") -> bytes:
    """Build a normal app -> watch frame."""
    data = bytes(payload)
    total = 5 + len(data)          # value of the big-endian length field
    return (
        bytes([MAGIC, (total >> 8) & 0xFF, total & 0xFF, group & 0xFF, DELIMITER,
               command & 0xFF, (len(data) >> 8) & 0xFF, len(data) & 0xFF])
        + data
    )


def build_ack(frame: Frame) -> bytes:
    """Build the ACK the vendor app sends after a watch notification."""
    acked = (frame.length + 3) & 0xFFFF
    return bytes([MAGIC_ACK, 0x00, 0x05, frame.group & 0xFF, 0x01,
                  (acked >> 8) & 0xFF, acked & 0xFF, 0x01])


def parse_packet(raw: bytes) -> Optional[Frame]:
    """Parse one complete frame. Returns None if the bytes are not a frame."""
    if not raw:
        return None
    if raw[0] == MAGIC_ACK:
        if len(raw) < 8:
            return None
        return Frame(raw=raw, kind="ack", group=raw[3],
                     acked_length=(raw[5] << 8) | raw[6])
    if raw[0] != MAGIC or len(raw) < 8:
        return None
    length = (raw[1] << 8) | raw[2]
    payload_len = (raw[6] << 8) | raw[7]
    if len(raw) < 8 + payload_len:
        return None
    return Frame(
        raw=raw,
        kind="data",
        length=length,
        group=raw[3],
        delimiter=raw[4],
        command=raw[5],
        payload=raw[8:8 + payload_len],
    )


class FrameAssembler:
    """Reassemble frames from BLE notifications, which may be chunked or glued.

    Resynchronises on the 0xCD/0xDC magic bytes so a lost start does not
    permanently desynchronise the stream.
    """

    MAX_FRAME = 4096

    def __init__(self) -> None:
        self.buf = bytearray()

    def feed(self, chunk: bytes | bytearray) -> list[Frame]:
        self.buf += bytes(chunk)
        out: list[Frame] = []
        while True:
            while self.buf and self.buf[0] not in (MAGIC, MAGIC_ACK):
                del self.buf[0]
            if not self.buf:
                break
            if self.buf[0] == MAGIC_ACK:
                if len(self.buf) < 8:
                    break
                raw = bytes(self.buf[:8])
                del self.buf[:8]
                frame = parse_packet(raw)
                if frame:
                    out.append(frame)
                continue
            if len(self.buf) < 8:
                break
            total = ((self.buf[1] << 8) | self.buf[2]) + 3
            if total < 8 or total > self.MAX_FRAME:
                del self.buf[0]
                continue
            if len(self.buf) < total:
                break
            raw = bytes(self.buf[:total])
            del self.buf[:total]
            frame = parse_packet(raw)
            if frame:
                out.append(frame)
        return out


# --- decoders -------------------------------------------------------------

def _u16be(b: bytes, off: int) -> int:
    return (b[off] << 8) | b[off + 1]


def decode_heart_rate(frame: Frame) -> Optional[dict]:
    """Decode GROUP_SPORTS_DATA / RX_HEART_RATE_DATA notifications.

    Payload offsets (payload starts at raw byte 8, Gadgetbridge indexes raw):
      4..7  timestamp, big-endian seconds (Gadgetbridge reads raw[12..15])
      9     pressure high (raw[17])
      10    pressure low  (raw[18])
      11    heart rate    (raw[19])
    Gadgetbridge also exposes raw[13] as SpO2, but that byte is part of the
    timestamp and observed captures show 0/1, so SpO2 is reported as unknown
    unless it falls in a plausible range. Confirm on your own capture.
    """
    p = frame.payload
    if len(p) < 12:
        return None
    seconds = int.from_bytes(p[4:8], "big")
    spo2_raw = p[5]
    return {
        "type": "heart_rate",
        "heart_rate": p[11],
        "pressure_high": p[9],
        "pressure_low": p[10],
        "spo2_raw": spo2_raw,
        "spo2": spo2_raw if 50 <= spo2_raw <= 100 else None,
        "seconds": seconds,
        "time": f"{seconds // 3600:02d}:{(seconds % 3600) // 60:02d}:{seconds % 60:02d}",
    }


def decode_device_info(frame: Frame) -> Optional[dict]:
    p = frame.payload
    if len(p) < 7:
        return None
    n = p[6]
    name = p[7:7 + n].decode("utf-8", "replace") if 7 + n <= len(p) else ""
    return {"type": "device_info", "name": name}


def decode_hardware(frame: Frame) -> Optional[dict]:
    """GROUP_REQUEST_DATA / CMD_GET_HW_INFO: length-prefixed LED, gsensor."""
    p = frame.payload
    if len(p) < 2:
        return None
    off = 0
    n = p[off]
    led = p[off + 1:off + 1 + n].decode("utf-8", "replace")
    off += 1 + n
    if off >= len(p):
        return {"type": "hardware", "led": led, "gsensor": ""}
    n2 = p[off]
    gsensor = p[off + 1:off + 1 + n2].decode("utf-8", "replace")
    return {"type": "hardware", "led": led, "gsensor": gsensor}


def decode_notification(frame: Frame) -> Optional[dict]:
    """GROUP_GENERAL / CMD_NOTIFICATION_MESSAGE as sent by the vendor app."""
    p = frame.payload
    if len(p) < 3:
        return None
    text = p[3:].decode("utf-8", "replace")
    parts = [x for x in text.split("\x20") if x]
    return {
        "type": "notification",
        "icon": p[0],
        "sender": parts[0] if len(parts) > 0 else "",
        "subject": parts[1] if len(parts) > 1 else "",
        "body": " ".join(parts[2:]) if len(parts) > 2 else "",
    }


def decode_frame(frame: Frame) -> dict:
    """Best-effort human-readable decode used by the CLI tools."""
    if frame.kind == "ack":
        return {"type": "ack", "group": frame.group, "acked_length": frame.acked_length}
    base = {
        "type": "data",
        "group": frame.group,
        "command": frame.command,
        "payload_hex": frame.payload.hex(),
    }
    decoded = None
    if frame.group == GROUP_SPORTS_DATA and frame.command == RX_HEART_RATE_DATA:
        decoded = decode_heart_rate(frame)
    elif frame.group == GROUP_BAND_INFO and frame.command == CMD_RX_BAND_INFO:
        decoded = decode_device_info(frame)
    elif frame.group == GROUP_REQUEST_DATA and frame.command == CMD_GET_HW_INFO:
        decoded = decode_hardware(frame)
    elif frame.group == GROUP_GENERAL and frame.command == CMD_NOTIFICATION_MESSAGE:
        decoded = decode_notification(frame)
    if decoded:
        base.update(decoded)
    return base


# --- builders for common app -> watch operations --------------------------

def make_heart_rate_request(on: bool = True) -> bytes:
    return build_packet(GROUP_GENERAL, CMD_HEART_RATE_MEASUREMENT, bytes([1 if on else 0]))


def make_find_band(on: bool = True) -> bytes:
    return build_packet(GROUP_GENERAL, CMD_FIND_BAND, bytes([1 if on else 0]))


def make_notification(icon: str | int = "sms", sender: str = "",
                      subject: str = "", body: str = "") -> bytes:
    """Build the notification payload exactly as FitProDeviceSupport.onNotification.

    Layout: icon, 0x00, 0x00, sender, 0x20, subject, 0x20, body, 0x20
    The vendor app truncates the decoded string to 250 characters.
    """
    icon_id = NOTIFICATION_ICONS.get(icon, icon) if isinstance(icon, str) else icon
    out = bytearray([icon_id & 0xFF, 0x00, 0x00])
    if sender:
        out += sender.encode("utf-8") + b"\x20"
    if subject:
        out += subject.encode("utf-8") + b"\x20"
    if body:
        out += body.encode("utf-8") + b"\x20"
    text = out.decode("utf-8", "replace")
    if len(text) > 250:
        out = bytearray(text[:250].encode("utf-8"))
    return build_packet(GROUP_GENERAL, CMD_NOTIFICATION_MESSAGE, bytes(out))


def make_set_time_payload(dt=None) -> bytes:
    """GROUP_GENERAL / CMD_SET_TIME payload: 4-byte packed datetime, big-endian."""
    from datetime import datetime
    dt = dt or datetime.now()
    value = (dt.second & 0x3F)
    value |= ((dt.year - 2000) & 0x3F) << 26
    value |= (dt.month & 0x0F) << 22
    value |= (dt.day & 0x1F) << 17
    value |= (dt.hour & 0x1F) << 12
    value |= (dt.minute & 0x3F) << 6
    return struct.pack(">I", value)


def make_set_time(dt=None) -> bytes:
    return build_packet(GROUP_GENERAL, CMD_SET_TIME, make_set_time_payload(dt))


def chunk(data: bytes, size: int) -> Iterable[bytes]:
    for i in range(0, len(data), size):
        yield data[i:i + size]
