# AR415PRO / MActive Pro capability map

Date: 2026-12-10. Target: Arrow AR415PRO, firmware `NJ-F3W-2.0.2`.
Source: static analysis of MActive Pro 1.4.0 (`jadx_mactivepro/sources`).
No live watch was connected, so every "wired" row below means the app contains
the NJY code path; hardware behaviour still needs confirmation.

## Short version

The NJY link is not a generic sensor pipe. It exposes **processed health
history**, **phone notifications and call events**, **reminders/alarms**,
**QR cards**, **today's weather**, **find phone/watch**, and **remote camera**.
It does **not** expose raw accelerometer data, skin temperature, stress/HRV,
music control, touch coordinates, a microphone stream, a display stream, or
notification history in this app. Watchface/contact upload uses the
`200/201/202` range that this repository deliberately does not send. Firmware
update is a separate path: the NJY branch hands an image to the Realtek DFU SDK
(`RuiYuSdkManage` -> `RtkDfu`), not the `0xBC` frame protocol. The vendor
"store" is a dial/face market, not a generic watch-app store.

Status: **wired** = the app builds/handles it for NJY; **push** = watch sends
it unprompted; **partial** = protocol exists but the toolkit decoder is missing;
**no** = constant exists but no NJY code path; **blocked** = policy.

One correction from this pass: day blood pressure (`107`) pairs are stored
`[diastolic, systolic]` (`ReceiveDataImpl` case 107), the reverse of live `93`,
which is `[systolic, diastolic]`. The toolkit decoder is fixed to match.

## Frame details the first pass missed

- **Control field.** `CmdControlConstKt` defines read 1, write 2, sync 3,
  response 4; replies observed on hardware use 3.
- **Checksums are per-builder.** `CmdMergeImpl.createBaseCmdByte` has no
  checksum slot; each builder appends one byte (`sum(payload) & 0xFF`) or
  leaves the last array slot for it. Alarms use a 21-byte payload with the
  usual trailing checksum. Dial/contact chunks also carry a checksum, but the
  `201` reply is a 4-byte received-size counter rather than an ACK. The `0xAA`
  framing in `ConnectManager.phaserRecvBuffer` belongs to the G98 lane, not
  NJY.
- **`cmd 90` alarms.** One frame with a leading `0xFF` and four 5-byte slots:
  `[on, type, cycle, hour, minute]`. `type` is 1 for a one-off and 3 for
  weekly; `cycle` is a 7-day bitmask (`AlarmCycleImpl.getRYAlarmCycle`).
- **`cmd 98` all-day monitoring.** Payload `[1, status]`, where status is the
  enable value; the builder ignores the entity's sampling interval.
- **Reminders (86/87).** Payload `[enabled, interval, startHour, startMin,
  endHour, endMin]`. The app uses 5-minute steps for NJY. The receiver does
  not parse the reminder window back, so the watch-side setting is unknown.
- **`cmd 72` battery.** Payload `[percent, voltage LE16, status LE16]`. The two
  captures in `docs/06` decode to 71% / 3800 mV and 70% / 3820 mV, so bytes
  1-2 are almost certainly millivolts. The app reads only `payload[0]`.
- **`cmd 60` raw version.** The product id is ASCII (`F3W`), but
  `DeviceInfo.rawVersion` stores its hex (`463357`); that hex is what the
  server capability query sends as `hardwareInfo`.
- **`cmd 84` raise wrist.** Payload is `[on, 0, 0, 0, 0]`.
- **`cmd 76` notification enable.** Constant exists, but no NJY builder writes
  it. The per-app allowlist lives in `SharedPreferences`
  (`SEND_MESSAGE_APPLIST`), not on the watch.
- **`cmd 102` device config reply.** `ReceiveDataImpl` case 102 reads
  language, dial id, dial count, 12/24h, unit, temp unit and display time from
  raw frame bytes 18-25 and the hand-on flag from raw byte 116.
- **`cmd 121` device function.** The reply's header is not handled, the app
  reads only raw bytes 18-19 (payload 14-15: `isPhotoVedio`, `keyIsNoTime`)
  and discards the rest. The bytes are a capability bitmap whose bit order is
  unknown.
- **`cmd 122` watch MAC** is decoded as six bytes into a classic-BT address;
  `MainActivity` then calls `createBond` for the call path.
- **`cmd 106` find phone** pushes `[1]`; the app plays the system ringtone via
  `FindPhoneMusicManage`.
- **`cmd 100` remote camera.** Payload `[state]`: 0 closes, 1 shutter, 2 opens.
  The watch can open the phone camera; the press comes back to the same
  callback.
- **`cmd 109` is shared.** `108` for QR type < 10, `109` for type >= 10, with
  the QR type remapped by `pushQRCode`.
- **Women's health (`110`).** Payload `[mode, 1, advance, enabled, duration,
  cycle, beginUnixtTZ LE32, remindSeconds LE32]`.
- **Weather (`83`).** Payload `[type, temp]` for today only; the type comes
  from `StringUtils.getWeatherTypeHT` (0-12) and `tempLimit` is 0/1, but the
  builder writes neither `tempLimit` nor the forecast.
- **Dial/contact chunks (`200/201/202`).** `200` is `[type, len LE32,
  chunkCount LE16]`, where type 0 is a dial thumbnail, 1 a full dial and 2
  contacts. `201` chunks carry a 16-bit id plus 220 bytes; the full chunk is
  `BC C9 02 DE <id LE16> <220 bytes> <sum>` (222-byte payload). `202` echoes
  the transfer type, and the reply's first byte is a status (0 = success).
  Dial pixels are RGB565, byte-swapped, drawn inside a circle.
- **Feature flags are versioned server data.** `UserInfoModel.getAdapterDevice`
  posts `{device: <firmware>, hardwareInfo: "hardwareInfo=<raw>&lcd=<..>&toolVersion=<..>"}`
  with `cmdID 2111` to `http://api.microwear.com/`. The reply's `sizeId` drives
  the dial and photo sizes.
- **Unused builders are test stubs.** `createWeekDaySports` (`BC 4B 01 01 00`,
  a cmd 75 request with no checksum), `setAllDayTest` (cmd 98),
  `setSingleData` (`[75, 98, 110, 70]`, likely a sample HR/SpO2/BP tuple),
  `setSportData` (16-byte sample), `setWeatherForecast` (cmd 82 sample) and
  `sendContacts` (hardcoded demo names) have no callers. Treat them as test
  stubs, not protocol truth.

## What you can get or do

| Area | Capability | Direction | Cmd | Output / effect | Status |
|---|---|---|---|---|---|
| System | Product / firmware / TP / UI version | read | 60/61/62/63 | `F3W`, `NJ-F3W-2.0.2`, touch/UI strings | app reads 60/62; this toolkit also reads 61/63 |
| System | Battery | read | 72 | percent in payload[0] | wired |
| System | Set time | write | 67 | Unix seconds + UTC offset; reply asks for re-sync | wired |
| System | Phone OS type | write | 103 | `2` = Android | wired |
| System | Read device config | read | 102 | language, dial id/count, 12/24h, units, temp unit, display time, hand-on byte | wired (read-only) |
| System | Units / time format / temp unit / language | write | 66/68/69/70 | settings | wired |
| System | Daily step goal | write | 73 | target steps | wired |
| System | User profile (age/height/weight/gender) | write | 65 | profile | **no** (builder exists, NJY branch absent) |
| System | Unbind | write | 112 | clears pairing | wired |
| System | Classic-BT pairing | watch -> phone | 122 | watch MAC; app calls `createBond` for call audio | wired |
| Notifications | Push a notification | write | 11 | title + body, UTF-8 body up to 120 bytes; app type -> wire msg id | wired |
| Notifications | Notification adapter | phone-side | - | all posted notifications, filtered by the app allowlist; SMS is remapped; WhatsApp with null tag is skipped | wired (phone) |
| Notifications | Incoming call | write | 11 (type 1) | caller name + number | wired |
| Notifications | Answer / hang up on watch | write | 111 | `1` answer, `0` hang up | wired |
| Notifications | Watch hangs up phone call | watch -> phone | 111 | phone ends the call | wired |
| Notifications | Notification history sync | - | none | none; only live cmd 11 pushes | **no** |
| Notifications | Watch-side notification enable | write | 76 | constant only; the allowlist is phone-side | **no** |
| Interaction | Find phone | watch -> phone | 106 | phone plays its ringtone | wired |
| Interaction | Remote camera | both ways | 100 | watch opens phone camera / fires shutter / closes page | wired |
| Interaction | Music control | watch -> phone | 101 | constant only; `AudioCallback` is used by the HTSmart branch, not NJY | **no** |
| Interaction | Find watch | write | 0 | watch alert/vibration | wired |
| Interaction | Raise wrist / screen-on | write | 84 | on/off | wired |
| Interaction | Do-not-disturb | write | 85 | on/off; builder hard-codes a 12:00-13:30 window | wired; app hides the menu for NJY |
| Interaction | Alarms | read/write | 90 | up to 4 alarms, on/off, cycle, hour/minute | wired |
| Interaction | Drink-water reminder | write | 87 | enable, interval, window | wired |
| Interaction | Sedentary reminder | write | 86 | enable, interval, window | wired |
| Interaction | QR / ID / collection card | write | 108/109 | QR content, success callback; app caps at 230 bytes | wired |
| Interaction | Weather | write | 83 | today only: type + temp; forecast builder 82 is unused | partial |
| Interaction | Women's health | write | 110 | mode, cycle, advance, dates, reminder | wired (write only) |
| Health | Real-time heart rate | push | 92 | bpm | wired |
| Health | Heart-rate day history | read | 95 | 48 half-hour slots since local midnight | wired |
| Health | All-day HR flag | write | 98 | sends `[1, status]`; the builder ignores the interval entity | wired (interval not sent) |
| Health | Real-time SpO2 | push | 94 | percent | wired |
| Health | SpO2 day history | read | 96 | 48 half-hour slots | wired |
| Health | Real-time blood pressure | push | 93 | systolic + diastolic | wired |
| Health | Blood-pressure day history | read | 107 | 48 pairs | wired |
| Health | ECG / PPG | write start, push | 29 / 120 | start/stop measurement; status 0 sample, 1 not worn, 2 result, 3 end | wired (app consumes ECG; PPG callback unused) |
| Health | Combined live packet | read request or push | 105 | steps, HR, SpO2, BP, ECG value in one frame | wired (app parses; `syncHomeData` reads 105) |
| Health | Sleep | read | 79 | start/end, stage durations, deep/light totals | wired (app parses; toolkit decoder missing) |
| Health | Hourly steps | read | 74 | 24 hourly steps + calories | wired (app parses; toolkit decoder missing) |
| Health | Sport history | push | 75 | app logs "seven-day data"; daily totals + hourly steps/calories in a 121-byte packet | incoming only; an unused request stub exists |
| Health | Workout records | read | 80 | type, start, duration, kcal, distance, `xl`/`hs` fields (names not fully mapped) | wired (app parses; toolkit decoder missing) |
| Health | Real-time step packet | push | 81/105 | steps, distance, kcal, duration | wired |
| Health | Temperature | - | 91/97 | constant only; app has a temperature screen for other models | **no** for NJY |
| Health | Stress / HRV | - | none | not present in this SDK | **no** |
| Health | Raw accelerometer XYZ | - | 64 | constant only; no NJY handler | **no** |
| Assets | Custom watchface / dial centre | write | 200/201/202 (type 1) | 220-byte chunks; image size from server `sizeId` | **blocked** |
| Assets | Contacts push | write | 200/201/202 (type 2) | name + phone, 19 bytes each, 20-byte records | **blocked** |
| Assets | Dial/face market | server -> app -> watch | 200/201/202 (type 1) | `DialListPresenter` lists server dials; `DlgInstall` downloads and pushes | **blocked** (send); catalog static |
| Assets | Firmware update | server -> Realtek DFU | cmdID 5305 metadata; `RtkDfu` image | `UserInfoModel.getDFUVersion`; `DlgInstallFota` -> `RuiYuSdkManage.dfuUpdate` | **blocked** |
| Assets | Android app update | server | cmdID 5504 | `ApkResultVo` for the phone APK, not the watch | not a watch feature |
| Interaction | Touch coordinates | - | none | only `TP_VERSION` (61); no touch handler | **no** |
| Interaction | Microphone stream | - | none over BLE | NJY branch has no recorder/stream; calls are classic BT (`122` -> `createBond`) | **no (BLE)** |
| Interaction | Display stream | - | none | only static dial transfer and text/card pushes | **no** |
| Interaction | PC bridge events | host (PC/phone) | 100/106/111/92/93/94/120/105 + reads | JSON lines, hooks and loopback control over the BLE link; see `docs/11` | toolkit only (offline-tested) |

Constant-only and unmapped on NJY: `64` GSensor, `76` notification enable,
`77` display time, `88` wash hands, `89` schedule, `91/97` temperature,
`99` combined HR/BP/SpO2, `101` music, `108` add-friend alias (the same id is
used for QR type < 10).

## Limits that matter

1. **The app is multi-family.** `IAppSendCmdToDeviceWrapper` has many methods
   with no `isNJYWatch()` branch (`setUserInfo`, `setContactNum`,
   `syncSleepDetailData`, `setSleepRange`, `addEmergencyContact`,
   `syncTelCallStatue`, `syncDial`, image/style upload, `switchSpeed`).
   Calling them on this watch sends nothing or the wrong family's frame.
2. **Feature flags come from the vendor server.** `DeviceAdapterBean` gates
   cards (heart, SpO2, BP, ECG, sleep, temperature, music, photo, dial centre,
   contacts, firmware update, weather, wrist screen) and is fetched by firmware
   version plus `hardwareInfo`. The AR415PRO response was not captured, so the
   app may hide a capability that the firmware still implements, or vice versa.
3. **Health data is processed, not raw.** HR/SpO2/BP arrive as one value per
   push; ECG is sampled; sleep/steps are history. There is no raw PPG, stress,
   HRV, or temperature stream on this branch.
4. **The watch initiates most live data.** Real-time HR/BP/SpO2/ECG appear only
   while the watch is measuring (start it on the watch face, or use cmd 29 for
   ECG). The phone cannot start HR/BP/SpO2: `syncHeartRateData`/`syncOxData`/
   `syncBloodPressure` read `95`/`96`/`107`, and `syncRealTimeHeartRateData`
   has no NJY branch. Only `syncRealTimeECG` starts a measurement. Cmd `105`
   can be requested (`syncHomeData`) for a combined snapshot, but it is not a
   measurement start and its freshness is hardware-unverified. Day histories
   (`95/96/107`) are today-only and take no date parameter; `74` returns
   today's hours; `79` takes a day selector; `75` is labeled seven-day but its
   parser handles one 24-hour block per frame.
5. **No notification history.** cmd 11 pushes are one-shot. The app keeps a
   local `NotificationSyncList` only to handle actions/deletes; it never
   replays it to the watch.
6. **Classic Bluetooth is separate.** Calls and call audio are classic BT
   (cmd 122 triggers bonding), not BLE. BLE carries call *events*, not audio.
   The manifest asks for notification-listener, SMS/call-log/contacts,
   answer-call, camera, location, Bluetooth and internet permissions, but not
   `RECORD_AUDIO`; the app never records phone audio.
7. **One central at a time.** MActive Pro must be disconnected before this
   toolkit connects. The watch will not answer while the phone holds the link.
8. **`cmd 121` is mostly unmapped.** The 56-byte device-function reply declares
   capabilities, but the app reads only two bytes (photo/video, key/no-time).
   Decoding it is the best route to a firmware-level capability list.
9. **Cloud features are not watch features.** Health reports, family, medals,
   courses, dial centre, weather and firmware checks need an account and
   network in the app; they are not available over the NJY link.
10. **`200/201/202` are blocked here.** The app uses them for watchfaces and
    contacts. Firmware update is separate: `DlgInstallFota` gives the image to
    the Realtek DFU SDK (`RuiYuSdkManage` -> `RtkDfu`) when `isNJYWatch()`.
    This repository sends neither path until the failure modes and a recovery
    path are reversed.
11. **There is no watch-app store.** `DialMarkeFragment`/`DialListPresenter`
    download dials, and `DlgInstall` pushes them through `200/201/202`; the
    APK update (`cmdID 5504`) is for the Android app. No generic watch-app
    package, runtime, or install command exists in this SDK.
12. **No touch/audio/display stream.** The only touch fact is `TP_VERSION`
    (cmd 61). The NJY branch has no audio recorder/stream, and no frame or
    screen command. Calls use classic BT. The unidentified
    `cc353442`/`c551c36a` service is the only unexamined surface; probe it
    read-only before assuming anything.
13. **The PC bridge is the usable new interface.** `watchinese bridge` exposes
    confirmed events and accepts `notify`/`find` controls; see
    [`11-interface-hooks-and-pc-bridge.md`](11-interface-hooks-and-pc-bridge.md).
    It does not add watch firmware capabilities.

## Watch -> phone event map

| Cmd | Payload | Callback / storage | App action |
|---|---|---|---|
| 62 | firmware string | `DeviceInfoCallBack` | stores version |
| 72 | battery percent | `BatteryCallBack` | updates UI |
| 90 | four alarm slots | `ClockInfoCallback` | alarm list |
| 92/93/94 | HR / BP / SpO2 | `RealTime*CallBack` + DB | live cards |
| 95/96/107 | 48-slot histories | DB only | day charts |
| 100 | 0/1/2 | `TakePhotoCallback` | close / shutter / open camera |
| 102 | config block | `HandOnCallback` + prefs | settings readback |
| 105 | combined live block | DB + `SyncDataCallBack.SyncEnd` | all live cards |
| 106 | `1` | `FindPhoneCallback` | plays phone ringtone |
| 108/109 | ack | `PushQRCodeCallback` | success/failure UI |
| 111 | `0` | - | ends the phone call |
| 120 | status + value | `RealTimeECGCallBack` | ECG chart |
| 121 | 2 mapped bytes | prefs | photo/key flags |
| 122 | 6-byte MAC | `Mac3CallBack` | `createBond` for calls |
| 74/75/79/80/81 | history/live blocks | DB only | charts, no callback |
| 200/201/202 | transfer status | `PushDialCallback` | dial/contact progress |

## Oddities and dead ends found in this pass

- **SMS is notification-driven on NJY.** `SmsService` has branches for the
  other families but none for NJY; SMS arrives through the notification
  listener with the `com.android.mms` package remapped to a pseudo-SMS id.
  Without notification access the watch gets no SMS.
- **Missed-call summary has no NJY branch.** `CallService` MSG 100 falls
  through to the G98 handler. Incoming, answer and hang-up do work.
- **Notification actions are not sent.** The cmd 11 payload has no action
  field; `NotificationSyncList.addNotificationData` has no callers.
- **Some apps collapse to message id 0.** Gmail (11), Viber (22) and Snapchat
  (26) have no `MessageIdImpl` entry, and unknown packages return -1; all
  become wire id 0, so the watch may show a generic icon.
- **`setContactNum` is not NJY-aware.** It writes a `WatchCmdUtil` frame, so
  the contact count is not set over NJY; contacts rely on the `200/201/202`
  transfer.
- **`syncRealTimeStepData` is not NJY-aware.** It builds a Realtek
  `CommCmdUtil` frame; the real-time step data that does arrive is push 81/105.
- **`getFindMe` sends `[0, 0]`** (`commonControlWrite(0)`), while the live
  confirmed alert in this repo uses `[1, 1]`; the app's stop path writes a raw
  `{0}`. Both start/stop encodings deserve a capture.
- **`cmd 67` reply re-sends the time.** `ReceiveDataImpl` case 67 calls
  `syncTime()` again. If the watch echoes every write this would loop, so the
  echo is probably conditional; do not assume it is safe to poll.
- **`cmd 105` step count is decoded with a duplicated byte** (`byteArray[6]`
  twice) instead of a clean LE32. Decode steps as `[0..3]` LE32 yourself.
- **`cmd 98`, reminders and DND are coarse.** Interval/threshold fields that
  the UI collects are not written; DND's window is hard-coded.
- **The server capability response is the real gate.** Even a wired command
  may be hidden if `DeviceAdapterBean` says 0 for that firmware; the opposite
  is also possible.
- **HTSmart-only extras.** Body temperature (`HeTangSDKManage.getTemperatureBody`)
  and music control (`AudioCallback` dispatch) exist only in the HTSmart
  branch. Their presence in the APK does not mean the NJY watch supports them.

## Toolkit coverage (Phase 1)

`arrowwatch/njy.py` now builds every wired write listed above except the
blocked transfer paths, and `arrowwatch/decoders.py` decodes `11`, `60-63`,
`72`, `74-75`, `79-81`, `90-98`, `100`, `102`, `105-109`, `111`, `120-122`.
Exact frames and offsets are in `docs/06` §11 and locked by
`tests/test_builders.py` / `tests/test_decoders.py`. Version 0.11.0 adds the
host-side bridge, the read-only vendor firmware metadata check and the
unknown-service probe; none of them adds a watch firmware command.

Two caveats from the decompiled code:

- The app's small boolean/position builders write a one-byte payload, but the
  hardware-confirmed cmd 29 and cmd 103 frames use two bytes. Those captures
  are the toolkit's source of truth.
- Sleep (`79`) and workout (`80`) timestamps have a hard-coded 28800 s (UTC+8)
  subtraction in the app, and the sleep stage aggregation is internally
  inconsistent. The decoders expose the raw stage list and mark the layout
  best-effort until a live capture confirms it.

## Next useful work

1. Decode the full `cmd 121` reply; it is the firmware's own capability bitmap.
2. Hardware-verify the `74`/`75`/`79`/`80`/`105` decoders with one real
   capture each; correct any offset that disagrees.
3. Capture one real-time HR/SpO2/BP session to confirm the app records every
   push, and test whether a read of `105` returns fresh values or only the
   last/home snapshot. Also test whether enabling all-day HR (`98`) produces
   periodic `92` pushes without opening the watch app.
4. Leave `200/201/202` blocked until the dial/contact type field and failure
   modes are reversed with a recovery path.
5. Probe `cc353442-be58-4ea2-876e-11d8d6976366` / `c551c36a-...` read-only with
   `tools/probe_unknown_service.py` while touching the screen and during a
   call; a silent run is unverified, not proof of absence.
6. Confirm the PC bridge on hardware: camera/find-phone events, notification
   delivery, and 105 polling. See `docs/11`.

## Evidence

- `com.example.blesdk.protocol.cmd.ruiyu.CmdConstKt` - command ids.
- `CmdMergeImpl` - builders (time, notification, alarms, reminders, QR, ECG,
  weather, women's health, dial/contact chunks).
- `AppSendCmdToDeviceWrapper` - which methods have an `isNJYWatch()` branch.
- `ReceiveDataImpl` - incoming handlers, status codes, payload fields.
- `CallBackManager`, `RealTime*CallBack`, `TakePhotoCallback`,
  `FindPhoneCallback`, `ClockInfoCallback`, `Mac3CallBack`, `HandOnCallback` -
  output events.
- `NJJNoticeService`, `NotificationDataManager`, `CallService`, `SmsService`,
  `AppListActivity` - notification/call adapter and allowlist.
- `DeviceFragment`, `CommonSetPresenter`, `WeatherUtil`, `SyncQRCodePresenter`,
  `PushRyDataHelper`, `MainActivity` - user-facing wiring.
- `DeviceAdapterBean`, `UserInfoModel.getAdapterDevice` - server capability
  flags keyed on firmware/hardware.
- `UserInfoModel.getDFUVersion`, `ApkResultVo`, `ServerConst` - firmware
  metadata query (`cmdID 5305`) and reply shape.
- `DlgInstallFota`, `RuiYuSdkManage`, `RtkDfu` / `GattDfuAdapter` - NJY
  firmware install path (Realtek DFU, not the NJY frame path).
- `DialMarkeFragment`, `DialListActivity`, `DialListPresenter`, `DlgInstall`,
  `PushRyDataHelper`, `DialOperator` - dial market and `200/201/202` transfer.
- `arrowwatch/bridge.py`, `arrowwatch/cloud.py`, `tools/probe_unknown_service.py`
  - the PC bridge, read-only update check, and unknown-service probe added in
  this pass.