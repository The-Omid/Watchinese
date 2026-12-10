# Interfaces, hooks and the PC bridge

Date: 2026-12-10. Target: Arrow AR415PRO, firmware `NJ-F3W-2.0.2`.
Evidence: static analysis of MActive Pro 1.4.0 (`jadx_mactivepro/sources`) and
the live-verified NJY exchange in [`06-njy-protocol.md`](06-njy-protocol.md).
**No watch was connected for this pass.** Every hardware statement below is
therefore a plan or an explicitly labelled static finding, not a live result.

## 1. The short answer

The watch does **not** expose a generic app runtime, touch coordinates, a
microphone stream, or a display stream over the NJY BLE link. The vendor "store"
in this APK is a **watch-face (dial) market plus paid dials**, not an app store.
Firmware update for this branch does not use the NJY `0xBC` frames at all; the
app hands an image to the Realtek DFU SDK.

What is real and usable today is a **PC-side bridge**: the watch's confirmed
events (camera/find-phone buttons, call control, health pushes, battery, device
reads) become JSON lines for a PC tool, and a PC tool can send normal
notifications to the watch. That is the honest "new interface" this firmware
offers without firmware replacement.

## 2. Evidence: what the app actually does

| Claim | Evidence (class + method) |
|---|---|
| Firmware metadata is a server query, not a watch command | `UserInfoModel.getDFUVersion` posts `cmdID 5305` with `{dfuVersion, hardwareInfo}`; `ParamsRequest.buildParams` adds the envelope; `ServerConst.TOKEN_ID_GET_UPDATE_DFU_INFO = 5305` |
| Hardware info format | `UserInfoModel.getDFUVersion`: `hardwareInfo=<rawVersion>&lcd=<lcd>&toolVersion=<toolVersion>` for `isNJYWatch()` |
| Reply shape | `ApkResultVo`: `url`, `updateFlag`, `appVersion`, `configDial`; `DevicePresenter.getDFUInfo` treats `updateFlag >= 0` as an update |
| NJY firmware install uses Realtek DFU | `DlgInstallFota.onDownloadSuccess`: `isNJYWatch()` -> `RuiYuSdkManage.dfuUpdate(str)`; `RuiYuSdkManage` initialises `RtkDfu` / `GattDfuAdapter` and sets `DfuConfig` |
| Watch-face/contact transfer is `200/201/202` | `DlgInstall` -> `PushRyDataHelper` -> `CmdMergeImpl.startSendDial` (`cmd 200`), `sendDialData` (`201`), `endSendDialData` (`202`); type 1 = dial, 2 = contacts |
| Transfer chunking | `startSendDial`: `[type, len LE32, chunkCount LE16]`; each `201` chunk carries a 16-bit id plus 220 bytes; `202` echoes the type |
| The "store" is a dial market | `DialMarkeFragment`, `DialListActivity`, `DialListPresenter` -> `dialDataSort` / `dialDetail`; `userClick` -> `showInstallDialog(fileUrl, imageUrl, id)` -> `DlgInstall` |
| The APK update is the *Android* app | `UserInfoModel.getApkInfo` posts `cmdID 5504` with `appVersion`; `MainPresenter` uses it for the phone app |
| There is no watch-app package/install command | No generic app-runtime class or package transfer exists in the NJY branch; `AppListActivity` is the phone notification allowlist, `ApkVo`/`ApkResultVo` are phone-app metadata |
| Touch is only a version string | `CmdConstKt.TP_VERSION = 61`; no touch-coordinate command or handler exists in `CmdConstKt`/`ReceiveDataImpl` |
| Audio is not on the NJY link | `AudioCallback` is dispatched only by `HeTangSDKManage` (HTSmart branch); the NJY branch has no audio recorder or stream; calls use classic BT (`cmd 122` -> `createBond`) |
| Display has no frame command | `ReceiveDataImpl` has text/cards/health handlers, no framebuffer or screen-stream handler; the only image path is the static dial transfer above |
| The unknown service is still unknown | `cc353442-be58-4ea2-876e-11d8d6976366` / `c551c36a-...` appears in no Arrow APK; `docs/00` §10 |

## 3. Feasibility matrix

| Idea | Verdict | Reason | Safe action |
|---|---|---|---|
| Read firmware / product / UI version | **Yes** | cmd 62/60/63 are live-verified | `watchinese info` |
| Check whether a firmware update exists | **Yes, metadata only** | `cmdID 5305`; response is a URL + flag | `watchinese update-check` (opt-in) |
| Download the firmware image | **Out of scope** | The image is vendor binary and flashing is blocked | Do not automate |
| Install firmware | **Blocked** | Realtek DFU; a bad image can brick the watch | Refused by policy |
| Install a custom watch face / wallpaper | **Protocol known, blocked** | `200/201/202` resource transfer; failure modes not reversed | Offline analysis only; no send |
| Install a "watch app" from a store | **Does not exist** | The store is dials; no app runtime or package format | Document; no implementation |
| Patch the Android app UI | **Possible, but not a watch capability** | It can unhide server-gated screens or call existing SDK methods, not add watch firmware commands | Static analysis only; no ADB/root |
| Touchpad | **No evidence** | No touch-coordinate command; TP version only | `tools/probe_unknown_service.py` while touching the screen |
| Microphone | **Not over BLE** | No recorder/stream in the NJY branch; classic BT HFP is the likely call path | Pair the watch to the PC as a headset; test the OS profile list |
| Secondary monitor | **No** | No display-stream command; BLE bandwidth cannot carry frames | Use text notifications as a status channel |
| PC hooks / event transfer | **Yes** | Confirmed events exist and are already decoded | `watchinese bridge` |
| Watch as a two-button pad | **Partially** | `cmd 100` (camera) and `cmd 106` (find phone) are user actions | Bridge events + rules |

### Why a secondary monitor is not a BLE feature

A 240x240 RGB565 frame is `240 * 240 * 2 = 115,200` bytes. Even at an
optimistic 20 kB/s over BLE, one frame takes ~5.8 s; the NJY protocol has no
frame/stream command anyway, and `200/201/202` writes a stored resource, not a
live surface. The only display-shaped channels are text notifications (`cmd 11`),
QR/ID cards (`108/109`) and the dial image transfer (blocked).

### Why patching the Android app does not unlock the watch

The APK is the phone half. It can choose which commands to send and which
server-gated cards to show (`DeviceAdapterBean`), but the watch firmware still
only implements its command table. Patching the APK cannot create a touch
handler, audio codec or framebuffer protocol that the firmware does not expose.
Runtime hooking would also require Frida/root/ADB, which this repository's
policy excludes.

## 4. What was built

### 4.1 `watchinese bridge`

`arrowwatch/bridge.py` normalises confirmed incoming frames into stable events,
applies JSON rules, and can serve a loopback JSON-lines socket.

Events:

| Event | Source | Data |
|---|---|---|
| `watch.camera` | cmd 100 | `state` = `close` / `shutter` / `open` |
| `watch.find_phone` | cmd 106 | `pressed` |
| `watch.call_control` | cmd 111 | `action` = `answer` / `hang_up` |
| `health.heart_rate` | cmd 92 | `heart_rate` |
| `health.blood_pressure` | cmd 93 | `systolic`, `diastolic` |
| `health.spo2` | cmd 94 | `spo2` |
| `health.ecg` | cmd 120 | `status`, `value` |
| `health.live` | cmd 105 | steps, kcal, distance, HR, SpO2, BP, ECG |
| `health.sport` | cmd 81 | live sport block |
| `device.battery` | cmd 72 | `percent`, `voltage_mv` |
| `device.product` / `device.firmware` / `device.ui_version` | 60/62/63 | text |
| `device.functions` | cmd 121 | photo/key flags, raw length |
| `device.config` | cmd 102 | language, dial id/count, units, hand-on |
| `device.alarms` | cmd 90 | four slots |
| `cards.ack` | 108/109 | `success` |
| `link.connected` / `link.disconnected` / `link.state` / `link.error` | session | link metadata |
| `pc.notification_sent` | bridge | title, body, app type |

The event set is deliberately narrow: sleep and workout frames are not exported
while their decoders are best-effort. Day histories export as
`health.heart_rate_day`, `health.spo2_day` and
`health.blood_pressure_day` with their decoded `samples`. With `--poll N`, the
bridge also sends the app's read-only `cmd 105` snapshot request every N
seconds.

```powershell
# Live event stream (read-only until a rule or PC control writes)
python scripts/watchinese.py bridge --address 24:06:11:50:01:A7 --json

# Also serve PC tools on localhost
python scripts/watchinese.py bridge --listen 127.0.0.1:8765 --token secret

# Serve a phone on the LAN (BLE stays on the PC)
python scripts/watchinese.py bridge --listen 0.0.0.0:8765 --token secret \
    --allow-find --poll 30

# Replay a capture offline
python scripts/watchinese.py bridge --replay tests/data/connect.jsonl --json
```

On the phone (Termux has no BLE API):

```sh
watchinese tui --lite --bridge <PC-LAN-IP>:8765 --bridge-token secret
```

Control messages (one JSON object per line) are `ping`, `status`, `notify`
(`title`, `body`, `app_type`), `read` (`command`, `timeout`; read-only ids
only) and `find` (`seconds`; only with `--allow-find`). `read` accepts the
verified `CTRL_READ` ids in `bridge.READ_ONLY_COMMANDS` (60/61/62/63/72/90/
102/105/121/95/96/107/74/75/79/80); a write, OTA id or unverified id is
rejected before the watch sees a frame. The reply is broadcast as a normal
event, so every connected phone sees the same data. `find` is opt-in because it
plays an alert. The socket binds to loopback by default; a non-loopback
`--listen` is refused without `--token`.

### 4.2 Hook rules

Rules are a JSON array (or `{"hooks": [...]}`):

```json
{
  "hooks": [
    {"name": "hr-log", "on": "health.heart_rate", "action": "log"},
    {
      "name": "shutter-webhook",
      "on": "watch.camera",
      "when": {"state": "shutter"},
      "action": "webhook",
      "params": {"url": "http://127.0.0.1:9000/shutter"}
    },
    {
      "name": "find-phone-notify",
      "on": "watch.find_phone",
      "action": "notify",
      "params": {"title": "Watch", "body": "Find-phone pressed", "app_type": 3}
    },
    {
      "name": "shutter-key",
      "on": "watch.camera",
      "when": {"state": "shutter"},
      "action": "exec",
      "params": {"argv": ["python", "-c", "print('shutter')"]}
    }
  ]
}
```

- `on` is an event kind or `*`.
- `when` matches dotted fields in `event.data`.
- `notify` / `webhook` bodies support `{field}` and `{data.field}` templates.
- `exec` is refused unless the bridge runs with `--allow-exec`; it uses
  `subprocess` without a shell. Prefer `argv` over `command` on Windows.
- Notifications are rate-limited (`--notify-min-interval`, default 1 s).
- A `notify` rule never fires on the bridge's own `pc.notification_sent`
  event, so a `*` rule cannot loop.

### 4.3 `watchinese update-check`

Reads the watch's own firmware/product (if `--address` is given) and posts the
same metadata query the app uses. It prints whether the server advertises an
update and caches the raw reply. It **never downloads** the image and **never
sends anything to the watch**.

```powershell
python scripts/watchinese.py update-check --address 24:06:11:50:01:A7 --yes
python scripts/watchinese.py update-check --dfu-version NJ-F3W-2.0.2 --json --yes
```

The request deliberately sends `"mac": ""`; the app sends the watch MAC, this
client does not. The vendor host is the app's own `http://api.microwear.com/api/`
and the reply is unverified server data.

### 4.4 `tools/probe_unknown_service.py`

A read-only GATT probe for `cc353442-...` and any other unidentified service.
It lists characteristics, reads the readable ones and subscribes to
notify/indicate. It writes nothing. Use it while touching the screen, starting a
call, or opening a watch screen; record a silent run as "unverified", not
"absent".

```powershell
python tools/probe_unknown_service.py --address 24:06:11:50:01:A7 --seconds 30
python tools/probe_unknown_service.py --service cc353442 --seconds 60 --jsonl captures/unknown.jsonl
```

## 5. Safety boundaries

- `cmd 200/201/202` remain hard-blocked in `arrowwatch/safety.py`; the bridge
  calls `bridge.safe_frame()` before every write and the guard raises first.
- No firmware download, flash, or OTA path is implemented.
- No ADB, root, or runtime app hooking is implemented.
- The bridge server is loopback-only by default; `find` is opt-in; `exec` is
  opt-in and shell-free.
- Hook webhooks can carry health data; enabling one is the owner's decision.

## 6. Research plan (what would change the verdict)

1. **Probe the unknown service.** Capture `cc353442` / `c551c36a` while touching
   the screen and during a call. If it carries a touch or audio stream, document
   the frames; until then it is unverified.
2. **Read `cmd 121` fully.** The 56-byte device-function bitmap is the firmware's
   own capability list; the app maps only two bytes.
3. **Check classic-BT profiles.** On Windows, pair the watch and inspect the
   Hands-Free/Headset profiles. If HFP is present, the PC can use the watch as a
   headset through the OS; this is not a BLE feature.
4. **Capture a real dial `.bin`.** The transfer container is reversed at the
   frame level (type/len/chunks), but the image header and pixel layout are not.
   Keep `200/201/202` blocked until a recovery path exists.
5. **Hardware-verify the bridge.** Confirm camera/find-phone events, notification
   delivery, and 105 polling with a watch attached. This pass had no hardware.

## 7. Files

- `arrowwatch/bridge.py` - event normalisation, hook rules, action runner,
  loopback control server.
- `arrowwatch/cloud.py` - read-only DFU metadata query and response parser.
- `arrowwatch/probe.py` - unknown-service filter.
- `scripts/watchinese.py` - `bridge` and `update-check` commands.
- `tools/probe_unknown_service.py` - read-only GATT probe.
- `tests/test_bridge.py`, `tests/test_cloud.py`, `tests/test_probe.py` -
  offline coverage; no network or BLE is used.