"""Pure decoders for incoming NJY frames.

Offsets below are quoted from the decompiled MActive Pro handler
``ReceiveDataImpl.handleReceiveData`` and use *raw frame* indices; a payload
index is the raw index minus four. Where the app's own arithmetic is buggy
(cmd 105's duplicated byte) the decoder follows the clean interpretation and
the evidence string says so. No hardware run has confirmed the sleep stage
aggregation yet; fields derived from it are marked in ``docs/06``.
"""

from __future__ import annotations

from datetime import datetime

from . import njy


def _u8(data: bytes, offset: int, default: int = 0) -> int:
    return data[offset] if 0 <= offset < len(data) else default


def _le16(data: bytes, offset: int) -> int:
    if offset < 0 or offset + 2 > len(data):
        return 0
    return int.from_bytes(data[offset:offset + 2], "little")


def _le32(data: bytes, offset: int) -> int:
    if offset < 0 or offset + 4 > len(data):
        return 0
    return int.from_bytes(data[offset:offset + 4], "little")


def _text(payload: bytes) -> str:
    return payload.decode("ascii", "replace").strip("\x00")


def _base(frame: njy.Frame) -> dict:
    return {"type": frame.name, "command": frame.command,
            "control": frame.control, "payload_hex": frame.payload.hex(),
            "checksum_ok": frame.checksum_ok}


def decode_frame(frame: njy.Frame, now: datetime | None = None) -> dict:
    """Decode one frame into a JSON-ready dict keyed by command."""
    out = _base(frame)
    cmd, p = frame.command, frame.payload

    if cmd in (njy.CMD_FIRMWARE, njy.CMD_PRODUCT_ID, njy.CMD_TP_VERSION,
               njy.CMD_UI_VERSION):
        out["text"] = _text(p)
        if cmd == njy.CMD_PRODUCT_ID:
            out["product"] = _text(p)

    elif cmd == njy.CMD_DATETIME:
        out["resync_requested"] = True

    elif cmd == njy.CMD_BATTERY:
        out["battery"] = _u8(p, 0) or None
        if len(p) >= 5:
            out["voltage_mv"] = _le16(p, 1)
            out["battery_status"] = _le16(p, 3)

    elif cmd == njy.CMD_NOTIFICATION and len(p) >= 3:
        title_len = p[1] + 2
        content_len = p[2]
        out["msg_id"] = p[0]
        out["title"] = p[3:3 + title_len].decode("utf-8", "replace")
        out["content"] = p[3 + title_len:3 + title_len + content_len].decode(
            "utf-8", "replace")

    elif cmd == njy.CMD_HR:
        out["heart_rate"] = _u8(p, 0)
    elif cmd == njy.CMD_BP:
        out["systolic"] = _u8(p, 0)
        out["diastolic"] = _u8(p, 1)
    elif cmd == njy.CMD_SPO2:
        out["spo2"] = _u8(p, 0)

    elif cmd == njy.CMD_HR_ECG:
        out["ecg_status"] = njy.ECG_STATUS.get(_u8(p, 0), _u8(p, 0))
        out["ecg_value"] = _u8(p, 1)

    elif cmd in (njy.CMD_HR_DAY, njy.CMD_SPO2_DAY, njy.CMD_BP_DAY):
        out["samples"] = day_samples(cmd, p, now)

    elif cmd == njy.CMD_HOUR_STEP:
        out["hours"] = hourly_steps(p)

    elif cmd == njy.CMD_HISTORY_SPORT:
        out["day"] = sport_history(p)

    elif cmd == njy.CMD_SLEEP_DATA:
        out["sleep"] = sleep_night(p)

    elif cmd == njy.CMD_SPORT_RECORD:
        out["workouts"] = sport_records(p)

    elif cmd == njy.CMD_SPORT_DATA:
        out["sport"] = live_sport(p)

    elif cmd == njy.CMD_SYNC_REQUEST:
        out["live"] = combined_live(p)

    elif cmd == njy.CMD_BAND_CONFIG:
        out["config"] = device_config(p)

    elif cmd == njy.CMD_DEVICE_FUN:
        out["is_photo_video"] = _u8(p, 14)
        out["key_is_no_time"] = _u8(p, 15)
        out["raw_len"] = len(p)

    elif cmd == njy.CMD_WATCH_CALL:
        out["mac"] = ":".join(f"{b:02x}" for b in p[:6])

    elif cmd == njy.CMD_ALARM:
        out["alarms"] = alarms(p)

    elif cmd == njy.CMD_TAKE_PHOTO:
        state = _u8(p, 0)
        out["photo_state"] = {0: "close", 1: "shutter", 2: "open"}.get(state, state)

    elif cmd == njy.CMD_FIND_PHONE:
        out["find_phone"] = _u8(p, 0) == 1

    elif cmd == njy.CMD_PHONE_CTRL:
        out["watch_hung_up"] = _u8(p, 0) == 0

    elif cmd in (njy.CMD_QRCODE, njy.CMD_RECEIPT_CODE):
        # ReceiveDataImpl case 108/109: raw[3] (the length byte) == 1.
        out["success"] = len(p) == 1

    elif cmd == njy.CMD_WOMEN_HEALTH:
        out["women_health_ack"] = True

    return out


def day_samples(command: int, payload: bytes,
                now: datetime | None = None) -> list[dict]:
    """48 half-hour slots from local midnight (ReceiveDataImpl 95/96/107)."""
    now = now or datetime.now().astimezone()
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    out: list[dict] = []
    if command == njy.CMD_BP_DAY:
        # Raw loop i6=1..48 reads raw[2*i6] and raw[2*i6+1] -> payload pairs.
        # The app stores a pair only when both values are non-zero.
        for i in range(min(len(payload) // 2, 48)):
            dia, sys_ = payload[2 * i], payload[2 * i + 1]
            if sys_ and dia:
                out.append({"index": i, "time": _slot_time(midnight, i),
                            "diastolic": dia, "systolic": sys_})
    else:
        key = "heart_rate" if command == njy.CMD_HR_DAY else "spo2"
        for i, value in enumerate(payload[:48]):
            if value:
                out.append({"index": i, "time": _slot_time(midnight, i), key: value})
    return out


def _slot_time(midnight: float, index: int) -> str:
    return datetime.fromtimestamp(midnight + index * 1800).strftime("%H:%M")


def hourly_steps(payload: bytes) -> list[dict]:
    """Cmd 74: 24 buckets. Raw index ``hour*4``; payload offset ``(hour-1)*4``.

    Steps and calories are LE16 (ReceiveDataImpl case 74); the app derives
    distance as ``steps * 0.6``.
    """
    out = []
    for hour in range(1, 25):
        off = (hour - 1) * 4
        steps = _le16(payload, off)
        calories = _le16(payload, off + 2) / 10.0
        out.append({"hour": hour - 1, "steps": steps,
                    "calories": calories, "distance": int(steps * 0.6)})
    return out


def sport_history(payload: bytes) -> dict | None:
    """Cmd 75: a 121-byte raw frame (116-byte payload) for one 24-hour day.

    Raw[4..7] = timestamp, [8..11] total steps, [12..15] distance/10,
    [16..19] kcal/10, [20..23] duration/10; 24 pairs at raw[24+2i] (steps
    LE16) and raw[24+48+2i] (kcal/10 LE16). A length-1 payload means "no data".
    """
    if len(payload) <= 1:
        return None
    if len(payload) < 116:
        return {"raw_len": len(payload), "truncated": True}
    hours = []
    for slot in range(24):
        off = 20 + slot * 2
        steps = _le16(payload, off)
        calories = _le16(payload, off + 48) / 10.0
        hours.append({"hour": slot, "steps": steps, "calories": calories})
    return {"timestamp": _le32(payload, 0), "steps": _le32(payload, 4),
            "distance": _le32(payload, 8) / 10.0,
            "kcal": _le32(payload, 12) / 10.0,
            "duration": _le32(payload, 16) / 10.0, "hours": hours}


def sleep_night(payload: bytes) -> dict | None:
    """Cmd 79. Times are raw[16..19]/[20..23] minus a hard-coded 28800 s.

    Stages are ``(status, minutes)`` pairs from raw[24] onward. Status 2 is
    deep, 1 light, 0 awake (the app's own aggregation is ambiguous; see the
    note in docs/06). A length-1 payload means "no sleep data".
    """
    if len(payload) <= 1:
        return None
    if len(payload) < 20:
        return {"raw_len": len(payload), "truncated": True}
    start = _le32(payload, 12) - 28800
    end = _le32(payload, 16) - 28800
    stages = []
    for i in range(20, len(payload) - 1, 2):
        status, minutes = payload[i], payload[i + 1]
        if minutes:
            stages.append({"status": status, "minutes": minutes})
    deep = sum(s["minutes"] for s in stages if s["status"] == 2)
    light = sum(s["minutes"] for s in stages if s["status"] == 1)
    awake = sum(s["minutes"] for s in stages if s["status"] == 0)
    day = datetime.fromtimestamp(end).strftime("%Y-%m-%d") if end > 0 else ""
    return {"day": day, "start_ts": start or None, "end_ts": end or None,
            "deep_min": deep, "light_min": light, "awake_min": awake,
            "stages": stages}


def sport_records(payload: bytes) -> list[dict]:
    """Cmd 80: one workout per frame (ReceiveDataImpl case 80).

    Raw[4] sport type, [5] xl, [12..15] start-28800, [16..19] hs,
    [20..23] bs, [24..27] kcal/10, [28..31] lc/10. The app never sets a
    duration, so none is invented here.
    """
    if len(payload) <= 1:
        return []
    if len(payload) < 28:
        return []
    return [{
        "sport_type": _u8(payload, 0),
        "xl": _u8(payload, 1),
        "start_ts": _le32(payload, 8) - 28800,
        "hs": _le32(payload, 12),
        "bs": _le32(payload, 16),
        "kcal": _le32(payload, 20) / 10.0,
        "lc": _le32(payload, 24) / 10.0,
    }]


def live_sport(payload: bytes) -> dict:
    """Cmd 81: raw[4..7] steps LE32, [8..11] distance/10, [12..15] kcal/10,
    [16..19] duration (the app formats it as (value/1000)*30)."""
    return {"steps": _le32(payload, 0),
            "distance": _le32(payload, 4) / 10.0,
            "kcal": _le32(payload, 8) / 10.0,
            "duration_raw": _le32(payload, 12)}


def combined_live(payload: bytes) -> dict:
    """Cmd 105: steps as a clean LE32 at payload[0..3] (the app duplicates a
    byte). Raw[16]=HR, [17]=SpO2, [18]=systolic, [19]=diastolic, [20]=ECG."""
    return {"steps": _le32(payload, 0),
            "kcal": _le32(payload, 4) / 10.0,
            "distance": _le32(payload, 8) / 10.0,
            "heart_rate": _u8(payload, 12),
            "spo2": _u8(payload, 13),
            "systolic": _u8(payload, 14),
            "diastolic": _u8(payload, 15),
            "ecg_value": _u8(payload, 16)}


def device_config(payload: bytes) -> dict:
    """Cmd 102: ReceiveDataImpl reads raw bytes 18-25 and 116."""
    return {
        "language": _u8(payload, 14),
        "dial_id": _u8(payload, 15),
        "dial_count": _u8(payload, 16),
        "time_24h": _u8(payload, 18),
        "unit_system": _u8(payload, 19),
        "temp_unit": _u8(payload, 20),
        "display_time": _u8(payload, 21),
        "hand_on": _u8(payload, 112),
    }


def alarms(payload: bytes) -> list[dict]:
    """Cmd 90: raw length 26, leading 0xFF, four 5-byte slots at raw 5/10/15/20."""
    if len(payload) < 21:
        return []
    out = []
    for index in range(4):
        off = 1 + index * 5
        out.append({"index": index,
                    "enabled": payload[off] == 1,
                    "type": payload[off + 1],
                    "cycle": payload[off + 2],
                    "hour": payload[off + 3],
                    "minute": payload[off + 4]})
    return out