"""Read-only vendor firmware metadata check.

Static evidence only, from MActive Pro 1.4.0:

* ``UserInfoModel.getDFUVersion`` posts ``cmdID 5305`` with
  ``{dfuVersion, hardwareInfo?}`` to ``http://api.microwear.com/api/``.
* ``ParamsRequest.buildParams`` wraps every request as
  ``{msgType, deviceType, osType, mac, lang, version, cmdID, data}``.
* ``DevicePresenter.getDFUInfo`` treats ``updateFlag >= 0`` as an update and
  ``FirmWareUpdateActivity`` downloads the returned ``url``.

This module reports what the server says. It never downloads an image and never
sends anything to the watch. Network use is opt-in; the watch address is not
sent (the app sends its MAC, this client deliberately sends an empty one).
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass

VENDOR_URL = "http://api.microwear.com/api/"
DFU_CMD_ID = 5305
APK_CMD_ID = 5504
DEFAULT_PRODUCT_HEX = "463357"  # "F3W" as hex (DeviceInfo.rawVersion)


class NetworkOptInRequired(PermissionError):
    """Raised when a caller tries a vendor request without opting in."""


class VendorLookupError(RuntimeError):
    """The vendor host returned an unusable response."""


@dataclass(frozen=True)
class DfuQuery:
    dfu_version: str
    product_hex: str = DEFAULT_PRODUCT_HEX
    lcd: int = 0
    tool_version: str = ""
    include_hardware_info: bool = True
    lang: str = "en"
    version: str = "1.0.0"

    def hardware_info(self) -> str:
        return (f"hardwareInfo={self.product_hex}&lcd={self.lcd}"
                f"&toolVersion={self.tool_version}")


@dataclass(frozen=True)
class DfuResult:
    success: bool
    code: str | None
    message: str | None
    update_flag: int | None
    update_available: bool
    app_version: str | None
    url: str | None
    config_dial: str | None
    raw: dict

    def as_dict(self) -> dict:
        return {
            "success": self.success,
            "code": self.code,
            "message": self.message,
            "update_flag": self.update_flag,
            "update_available": self.update_available,
            "app_version": self.app_version,
            "url": self.url,
            "config_dial": self.config_dial,
            "raw": self.raw,
        }


def build_http_params(data: dict, cmd_id: int, *,
                      mac: str = "", lang: str = "en",
                      version: str = "1.0.0") -> dict:
    """Match ``ParamsRequest.buildParams`` without a user token or MAC."""
    return {
        "msgType": 0,
        "deviceType": 100,
        "osType": 1,
        "mac": mac,
        "lang": lang,
        "version": version,
        "cmdID": cmd_id,
        "data": data,
    }


def build_dfu_body(query: DfuQuery) -> bytes:
    data: dict = {"dfuVersion": query.dfu_version}
    if query.include_hardware_info:
        data["hardwareInfo"] = query.hardware_info()
    envelope = build_http_params(data, DFU_CMD_ID, lang=query.lang,
                                 version=query.version)
    return json.dumps(envelope, separators=(",", ":")).encode("utf-8")


def _as_int(value) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def parse_dfu_response(payload: bytes | str | dict) -> DfuResult:
    """Parse ``RespData<ApkResultVo>``; accept a bare data object too."""
    if isinstance(payload, bytes):
        payload = payload.decode("utf-8", "replace")
    if isinstance(payload, str):
        try:
            obj = json.loads(payload)
        except json.JSONDecodeError as exc:
            raise VendorLookupError(f"vendor reply is not JSON: {exc.msg}") from exc
    elif isinstance(payload, dict):
        obj = payload
    else:
        raise VendorLookupError("vendor reply must be bytes, str or dict")
    if not isinstance(obj, dict):
        raise VendorLookupError("vendor reply is not a JSON object")

    data = obj.get("data")
    if not isinstance(data, dict):
        data = obj
    update_flag = _as_int(data.get("updateFlag", data.get("update_flag")))
    success = bool(obj.get("success", True))
    return DfuResult(
        success=success,
        code=str(obj["code"]) if obj.get("code") is not None else None,
        message=obj.get("messsage") or obj.get("message"),
        update_flag=update_flag,
        # DevicePresenter: null or updateFlag < 0 means no update. A failed
        # envelope is never treated as an advertised update.
        update_available=(success and update_flag is not None
                          and update_flag >= 0),
        app_version=data.get("appVersion") or data.get("app_version"),
        url=data.get("url"),
        config_dial=data.get("configDial") or data.get("config_dial"),
        raw=obj,
    )


def fetch_dfu_check(query: DfuQuery, *, allow_network: bool = False,
                    timeout: float = 15.0, opener=None) -> DfuResult:
    """POST the DFU metadata query. Read-only: no image is downloaded."""
    if not allow_network:
        raise NetworkOptInRequired(
            "vendor lookup is opt-in; pass allow_network=True after the user "
            "confirms")
    opener = opener or urllib.request.urlopen
    request = urllib.request.Request(
        VENDOR_URL,
        data=build_dfu_body(query),
        headers={"Content-Type": "application/json",
                 "Accept": "application/json"},
        method="POST",
    )
    try:
        with opener(request, timeout=timeout) as response:
            body = response.read()
    except (urllib.error.URLError, OSError) as exc:
        raise VendorLookupError(f"vendor lookup failed: {exc}") from exc
    return parse_dfu_response(body)


def query_from_identity(firmware: str, product_payload: bytes, *,
                        lcd: int = 0, tool_version: str = "") -> DfuQuery:
    """Build a query from live cmd 62/60 reads (product bytes -> hex)."""
    return DfuQuery(dfu_version=firmware.strip("\x00 "),
                    product_hex=product_payload.hex().upper(),
                    lcd=lcd, tool_version=tool_version)