"""The single command registry used by the CLI, TUI, docs and tests.

Every entry names the wire id, control value, category, capability status and
an evidence citation (decompiled class+method, capture, or doc section). The
registry is descriptive: a ``wired`` row may still have ``build=None`` until
its builder lands, and the safety guard in :mod:`arrowwatch.safety` is applied
by every send path, not here.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Iterable, Optional

from . import decoders, njy

CATEGORIES = ("system", "notify", "health", "activity", "settings",
              "cards", "interaction")
CAPABILITIES = ("wired", "push", "partial", "no", "blocked")


@dataclass(frozen=True)
class CommandSpec:
    cmd: int
    name: str
    ctrl: int
    category: str
    build: Optional[Callable[..., bytes]]
    decode: Optional[Callable[[njy.Frame], dict]]
    capability: str
    evidence: str


def _read(cmd: int) -> Callable[[], bytes]:
    def build_read() -> bytes:
        return njy.read(cmd)
    build_read.__name__ = f"read_cmd_{cmd:02x}"
    return build_read


def _write(cmd: int, payload: bytes = b"\x00\x00") -> Callable[[], bytes]:
    def build_write() -> bytes:
        return njy.build(cmd, payload, njy.CTRL_WRITE)
    build_write.__name__ = f"write_cmd_{cmd:02x}"
    return build_write


def _spec(cmd: int, name: str, ctrl: int, category: str, capability: str,
          evidence: str, *, build=None, decode=None) -> CommandSpec:
    return CommandSpec(cmd=cmd, name=name, ctrl=ctrl, category=category,
                       build=build, decode=decode, capability=capability,
                       evidence=evidence)


def _reminder_builder(command: int):
    def build_reminder(enabled: bool = True, interval_min: int = 60,
                       start_hour: int = 8, start_minute: int = 0,
                       end_hour: int = 22, end_minute: int = 0) -> bytes:
        return njy.make_reminder(command, enabled, interval_min, start_hour,
                                 start_minute, end_hour, end_minute)
    build_reminder.__name__ = f"reminder_cmd_{command}"
    return build_reminder


def _alarms_builder() -> bytes:
    """Default frame: four empty slots, the app's wire shape."""
    return njy.make_alarms([])


def _qr108_builder(content: str = "") -> bytes:
    return njy.make_qr_card(0, content)


def _qr109_builder(content: str = "") -> bytes:
    return njy.make_qr_card(10, content)


# Citations used below:
#   CM  CmdMergeImpl (builders)
#   RD  ReceiveDataImpl (incoming handlers)
#   CC  CmdConstKt (command ids)
#   AW  AppSendCmdToDeviceWrapper (which paths are NJY-aware)
#   D06 docs/06-njy-protocol.md
#   D09 docs/09-capabilities.md
_SPECS: list[CommandSpec] = [
    # --- system -----------------------------------------------------------
    _spec(60, "product_id", njy.CTRL_READ, "system", "wired",
          "CC PRODUCT_ID; live capture D06 §5", build=_read(60), decode=decoders.decode_frame),
    _spec(61, "tp_version", njy.CTRL_READ, "system", "wired",
          "CC TP_VERSION; read by this toolkit", build=_read(61), decode=decoders.decode_frame),
    _spec(62, "firmware", njy.CTRL_READ, "system", "wired",
          "CC FIRMWARE_VER; live BC 3E 03 D06 §5", build=_read(62), decode=decoders.decode_frame),
    _spec(63, "ui_version", njy.CTRL_READ, "system", "wired",
          "CC UI_VER; read by this toolkit", build=_read(63), decode=decoders.decode_frame),
    _spec(64, "gsensor", njy.CTRL_READ, "health", "no",
          "CC only; no NJY handler (D09 constant-only list)"),
    _spec(65, "user_info", njy.CTRL_WRITE, "system", "no",
          "AW setUserInfo has no isNJYWatch branch (D09 limits 1)"),
    _spec(66, "unit_system", njy.CTRL_WRITE, "settings", "wired",
          "CM setUnitFormat(66); payload [0=metric,1=imperial]",
          build=njy.make_unit_system, decode=decoders.decode_frame),
    _spec(67, "datetime", njy.CTRL_WRITE, "settings", "wired",
          "CM setTime; D06 §6", build=njy.make_set_time, decode=decoders.decode_frame),
    _spec(68, "time_mode", njy.CTRL_WRITE, "settings", "wired",
          "CM setHourFormat(68); payload [0=24h,1=12h]",
          build=njy.make_time_mode, decode=decoders.decode_frame),
    _spec(69, "temp_unit", njy.CTRL_WRITE, "settings", "wired",
          "CM setHourFormat(69) reused for temp; payload [0=C,1=F]",
          build=njy.make_temp_unit, decode=decoders.decode_frame),
    _spec(70, "language", njy.CTRL_WRITE, "settings", "wired",
          "CM setLanguage(70); payload [languageId]",
          build=njy.make_language, decode=decoders.decode_frame),
    _spec(71, "time_style", njy.CTRL_WRITE, "settings", "partial",
          "CC TIME_STYLE; 12/24h path not fully mapped"),
    _spec(72, "battery", njy.CTRL_READ, "system", "wired",
          "RD battery; D09 frame details", build=_read(72), decode=decoders.decode_frame),
    _spec(73, "target_step", njy.CTRL_WRITE, "settings", "wired",
          "CM setTargetSteps(73); LE32 goal",
          build=njy.make_target_steps, decode=decoders.decode_frame),
    _spec(77, "display_time", njy.CTRL_WRITE, "system", "no",
          "CC only; no NJY builder (D09 constant-only list)"),
    _spec(88, "wash_hand", njy.CTRL_WRITE, "interaction", "no",
          "CC only; no NJY handler (D09 constant-only list)"),
    _spec(89, "schedule", njy.CTRL_WRITE, "settings", "no",
          "CC only; no NJY handler (D09 constant-only list)"),
    _spec(102, "band_config", njy.CTRL_READ, "system", "wired",
          "RD case 102 (raw bytes 18-25, 116); D09", build=_read(102),
          decode=decoders.decode_frame),
    _spec(103, "phone_system", njy.CTRL_WRITE, "system", "wired",
          "CM phone type 2=Android; D06 §6",
          build=_write(103, b"\x02\x02")),
    _spec(112, "unbind", njy.CTRL_WRITE, "system", "wired",
          "CM unbind(112) payload [1]; D09 system row",
          build=njy.make_unbind, decode=decoders.decode_frame),

    # --- notifications / interaction -------------------------------------
    _spec(11, "notification", njy.CTRL_WRITE, "notify", "wired",
          "CM sendMessage + MessageIdImpl; D06 §7",
          build=njy.make_notification, decode=decoders.decode_frame),
    _spec(76, "notifications_enable", njy.CTRL_WRITE, "notify", "no",
          "CC only; allowlist lives in SharedPreferences (D09)"),
    _spec(111, "phone_ctrl", njy.CTRL_WRITE, "notify", "wired",
          "CM handUpPhone(111): 1 answer, 0 hang up; D09",
          build=njy.make_phone_control, decode=decoders.decode_frame),
    _spec(106, "find_phone", njy.CTRL_SYNC, "interaction", "push",
          "RD case 106 pushes [1]; D09 watch->phone map", decode=decoders.decode_frame),
    _spec(0, "find_watch", njy.CTRL_WRITE, "interaction", "wired",
          "CM commonControlWrite(0); live BC 00 02 02 01 01 02",
          build=njy.make_find_watch),
    _spec(100, "take_photo", njy.CTRL_SYNC, "interaction", "wired",
          "CM setTakePhoto(100) / RD case 100: 0 close, 1 shutter, 2 open",
          build=njy.make_take_photo, decode=decoders.decode_frame),
    _spec(101, "ctrl_music", njy.CTRL_SYNC, "interaction", "no",
          "AudioCallback is HTSmart-only, not NJY (D09)"),
    _spec(122, "watch_call", njy.CTRL_SYNC, "interaction", "wired",
          "RD case 122 six-byte MAC; MainActivity.createBond; D09"),
    _spec(84, "raise_wrist", njy.CTRL_WRITE, "settings", "wired",
          "CM handScreenOn(84) payload [on,0,0,0,0]; D09",
          build=njy.make_raise_wrist, decode=decoders.decode_frame),
    _spec(85, "disturb", njy.CTRL_WRITE, "settings", "wired",
          "CM noDisturb(85) hard-codes 12:00-13:30; D09",
          build=njy.make_disturb, decode=decoders.decode_frame),
    _spec(86, "long_sit", njy.CTRL_WRITE, "settings", "wired",
          "CM setCommonNotify(86) [enabled,interval,startH,startM,endH,endM]",
          build=_reminder_builder(86), decode=decoders.decode_frame),
    _spec(87, "drink_water", njy.CTRL_WRITE, "settings", "wired",
          "CM setCommonNotify(87); same six-byte window",
          build=_reminder_builder(87), decode=decoders.decode_frame),
    _spec(90, "alarm", njy.CTRL_WRITE, "settings", "wired",
          "CM setAlarmClock(List): 0xFF + four 5-byte slots; RD case 90",
          build=_alarms_builder, decode=decoders.decode_frame),

    # --- health -----------------------------------------------------------
    _spec(29, "measure", njy.CTRL_WRITE, "health", "wired",
          "CM syncRealTimeECG payload [isOpen,1]; live BC 1D 02 02 01 01 02",
          build=_write(29, b"\x01\x01")),
    _spec(91, "temperature", njy.CTRL_READ, "health", "no",
          "CC only; temperature screen is other models (D09)"),
    _spec(92, "heart_rate", njy.CTRL_SYNC, "health", "push",
          "RD case 92 [bpm]; D06 §8", decode=decoders.decode_frame),
    _spec(93, "blood_pressure", njy.CTRL_SYNC, "health", "push",
          "RD case 93 [systolic,diastolic]; D06 §8", decode=decoders.decode_frame),
    _spec(94, "spo2", njy.CTRL_SYNC, "health", "push",
          "RD case 94 [spo2]; D06 §8", decode=decoders.decode_frame),
    _spec(95, "heart_rate_day", njy.CTRL_READ, "health", "wired",
          "RD 48 half-hour slots; D06 §5", build=_read(95), decode=decoders.decode_frame),
    _spec(96, "spo2_day", njy.CTRL_READ, "health", "wired",
          "RD 48 half-hour slots; D06 §5", build=_read(96), decode=decoders.decode_frame),
    _spec(97, "temp_day", njy.CTRL_READ, "health", "no",
          "CC only; no NJY handler (D09)"),
    _spec(98, "all_day_flag", njy.CTRL_WRITE, "health", "wired",
          "CM setSynsHeat(98) [1,status]; interval entity ignored; D09",
          build=njy.make_all_day_flag, decode=decoders.decode_frame),
    _spec(99, "hr_bp_spo2", njy.CTRL_SYNC, "health", "no",
          "CC only; combined live data arrives as cmd 105 (D09)"),
    _spec(105, "sync_request", njy.CTRL_READ, "health", "wired",
          "CM syncData() read 105 (syncHomeData); RD combined live block; "
          "steps LE32 payload[0..3]",
          build=njy.make_sync_request, decode=decoders.decode_frame),
    _spec(107, "blood_pressure_day", njy.CTRL_READ, "health", "wired",
          "RD case 107 pairs are [diastolic,systolic]; D06 §5",
          build=_read(107), decode=decoders.decode_frame),
    _spec(120, "hr_ecg", njy.CTRL_SYNC, "health", "push",
          "RD case 120 [status,value]; D06 §8", decode=decoders.decode_frame),
    _spec(121, "device_fun", njy.CTRL_READ, "system", "partial",
          "RD reads only raw bytes 18-19; bitmap order unknown; D09",
          build=_read(121), decode=decoders.decode_frame),

    # --- activity ---------------------------------------------------------
    _spec(74, "hour_step", njy.CTRL_READ, "activity", "wired",
          "RD hourly steps + calories; D09", build=_read(74), decode=decoders.decode_frame),
    _spec(75, "history_sport", njy.CTRL_READ, "activity", "partial",
          "RD case 75 (121-byte frame); request stub lacks a checksum (D09)",
          build=_read(75), decode=decoders.decode_frame),
    _spec(79, "sleep_data", njy.CTRL_READ, "activity", "wired",
          "RD sleep stages; D09", build=_read(79), decode=decoders.decode_frame),
    _spec(80, "sport_record", njy.CTRL_READ, "activity", "wired",
          "RD workout records; xl/hs names unmapped; D09",
          build=_read(80), decode=decoders.decode_frame),
    _spec(81, "sport_data", njy.CTRL_SYNC, "activity", "push",
          "RD live sport packet; D09", decode=decoders.decode_frame),

    # --- cards ------------------------------------------------------------
    _spec(82, "weather_forecast", njy.CTRL_WRITE, "cards", "no",
          "Unused setWeatherForecast stub; not protocol truth (D09)"),
    _spec(83, "weather", njy.CTRL_WRITE, "cards", "partial",
          "CM setRealWeather(83) [type,temp] today only; D09",
          build=njy.make_weather, decode=decoders.decode_frame),
    _spec(108, "qrcode", njy.CTRL_WRITE, "cards", "wired",
          "CM pushQRCode type < 10; app caps 230 bytes; D09",
          build=_qr108_builder, decode=decoders.decode_frame),
    _spec(109, "receipt_code", njy.CTRL_WRITE, "cards", "wired",
          "CM pushQRCode type >= 10 (subtracts 10); D09",
          build=_qr109_builder, decode=decoders.decode_frame),
    _spec(110, "women_health", njy.CTRL_WRITE, "cards", "wired",
          "CM setFemaleHealthCmd; 14-byte payload; D09",
          build=njy.make_women_health, decode=decoders.decode_frame),

    # --- blocked ----------------------------------------------------------
    _spec(200, "ota_start", njy.CTRL_WRITE, "system", "blocked",
          "Dial/contact/firmware transfer start; policy block (D05, D09)"),
    _spec(201, "ota_data", njy.CTRL_WRITE, "system", "blocked",
          "Transfer chunks; policy block (D05, D09)"),
    _spec(202, "ota_end", njy.CTRL_WRITE, "system", "blocked",
          "Transfer commit; policy block (D05, D09)"),
]

COMMANDS: dict[int, CommandSpec] = {}
for _item in _SPECS:
    if _item.cmd in COMMANDS:
        raise RuntimeError(f"duplicate command id {_item.cmd} in registry")
    COMMANDS[_item.cmd] = _item
del _item

BY_NAME: dict[str, CommandSpec] = {spec.name: spec for spec in COMMANDS.values()}


def spec_for(cmd: int) -> Optional[CommandSpec]:
    return COMMANDS.get(cmd)


def specs(*, category: str | None = None,
          capability: str | None = None) -> list[CommandSpec]:
    """Return registry entries, optionally filtered by category/capability."""
    out = list(COMMANDS.values())
    if category is not None:
        out = [s for s in out if s.category == category]
    if capability is not None:
        out = [s for s in out if s.capability == capability]
    return out


def names_for(cmds: Iterable[int]) -> list[str]:
    return [COMMANDS[c].name if c in COMMANDS else f"cmd_{c}" for c in cmds]