# AR415PRO / NJY protocol (confirmed on hardware)

Date: 2026-12-10. Watch address `24:06:11:50:01:A7`, advertised name `AR415PRO`.
Everything in this page was confirmed against the watch and the decompiled
MActive Pro 1.4.0 APK, not inferred from the FitPro protocol.

## 1. Why the FitPro protocol did not work

FitPro 2.0.7 exposes `6e400001-...dcca9d` and the `0xCD` frame format. The
AR415PRO does **not** advertise that service. Sending `0xCD` HR frames to its
characteristics produced silence. The correct app is **MActive Pro 1.4.0**,
which contains both `0000ae00` (JieLi) and `000001ff` (NJY/RuiYu) support.

The watch's advertisement identifies the branch:

```
name: AR415PRO
manufacturer data: company 0xBCBC (48316), value 24:06:11:50:01:A7
service data: 000001ff-... = 02 46 33 57 00
```

`0xBCBC` is the NJY magic checked by
`com.example.blesdk.protocol.ProtocolUtil.isNJYWatch()` ("BCBC").

## 2. GATT

| Service | Characteristic | Properties | Role |
|---|---|---|---|
| `000001ff-3c17-d293-8e48-14fe2e4da212` | `0000ff02-...` | write-no-response | app -> watch |
| `000001ff-3c17-d293-8e48-14fe2e4da212` | `0000ff03-...` | notify | watch -> app |
| `0000ae00-...` | `ae01` / `ae02` | write / notify | JieLi RCSP (unused by this app branch) |
| `cc353442-be58-4ea2-876e-11d8d6976366` | `c551c36a-...` | read/write/notify | unidentified; not in any Arrow APK |

MTU 247 is negotiated; the SDK asks for 191-512.

## 3. Frame format

From `CmdMergeImpl.createBaseCmdByte` and confirmed by a live response:

```
0     0xBC magic
1     command
2     control: 1=read, 2=write, 3=sync/response
3     payload length
4..   payload
last  checksum = sum(payload) & 0xFF
```

Examples:

```
request device info:  BC 3E 01 01 00 00
response:             BC 3E 03 0C 4E4A2D4633572D322E302E32 B2
                      payload = "NJ-F3W-2.0.2", checksum B2 = sum(payload)
```

Notes:

- The watch answers reads with `control=3` even though the app constant
  `BLE_CTRL_RESPONSE` is 4. Accept both.
- Requests send a one-byte `00` payload; the checksum is then `00`.
- There is no length field for the header itself; total = length + 5.

## 4. Command map

From `com.example.blesdk.protocol.cmd.ruiyu.CmdConstKt`:

| Cmd | Name | Use |
|---|---|---|
| 60 | PRODUCT_ID | `"F3W"` |
| 61 | TP_VERSION | touch panel version |
| 62 | FIRMWARE_VER | `"NJ-F3W-2.0.2"` |
| 63 | UI_VER | `"U5B_1.5 U5B_1.5"` |
| 64 | GSENSOR_XYZ | accelerometer |
| 65 | USER_INFO | age/height/weight |
| 66 | UNIT_SYSTEM | metric/imperial |
| 67 | DATETIME | Unix seconds + UTC offset, LE |
| 70 | LANGUAGE | language id |
| 71 | TIME_STYLE | 12/24h |
| 72 | BATTERY | payload[0] = percent |
| 73 | TARGET_STEP | step goal |
| 74 | HOUR_STEP | hourly steps |
| 75 | HISTORY_SPORT_DATA | sport history |
| 76 | NOTIFICATIONS | notification enable/config |
| 79 | SLEEP_DATA | sleep |
| 81 | SPORT_DATA | live sport |
| 82/83 | WEATHER / FORECAST | weather |
| 85 | DISTURB | DND |
| 90 | ALARM | alarms |
| 92 | HR | real-time heart rate (pushed) |
| 93 | BP | real-time blood pressure (pushed) |
| 94 | SPO2 | real-time SpO2 (pushed) |
| 95 | HR_DAY | 48 half-hour slots |
| 96 | SPO2_DAY | 48 half-hour slots |
| 98 | ALL_DAY_FLAG | all-day monitoring flag |
| 99 | HR_BP_SPO2 | combined real-time |
| 103 | PHONE_SYSTEM | 2 = Android |
| 105 | SYNC_REQUEST | full sync |
| 107 | BP_DAY | 48 pairs |
| 108/109 | QRCODE | QR content |
| 112 | UNBIND | remove pairing |
| 120 | HR_ECG | ECG |
| 121 | DEVICE_FUN | device function info |
| 200/201/202 | OTA_START/DATA/END | firmware/dial transfer |

## 5. Confirmed exchanges

```
-> BC 3E 01 01 00 00                         firmware read
<- BC 3E 03 0C "NJ-F3W-2.0.2" B2

-> BC 3C 01 01 00 00                         product id read
<- BC 3C 03 03 "F3W" D0

-> BC 3F 01 01 00 00                         UI version read
<- BC 3F 03 0F "U5B_1.5 U5B_1.5" ...

-> BC 48 01 01 00 00                         battery read
<- BC 48 03 05 47 D8 0E 00 00 38             battery = 0x47 = 71%

-> BC 5F 01 01 00 00                         HR day read
<- BC 5F 03 30 <48 bytes> 00                 all zero when no data
```

`BC 5F 03 30 ...` is a 53-byte frame: 48 payload bytes, 24 hours at 30-minute
slots, index 0 = local midnight. SpO2 (96) uses the same layout. BP (107) is 48
pairs in **[diastolic, systolic]** order (`ReceiveDataImpl` case 107); live BP
(93) is the opposite, `[systolic, diastolic]`.

## 6. Time and phone type

The app's connect sequence (`ConnectManager`): open notify -> sync time ->
device info -> phone type -> sleep data.

```
time:        BC 43 02 04 <unix+tz, LE32> <sum>
phone type:  BC 67 02 02 02 02 04        (2 = Android)
```

`set_time_payload()` and `NjyClient.set_phone_type()` implement both.

## 7. Notifications

From `CmdMergeImpl.sendMessage` (cmd 11):

```
payload = [msgIdWire, titleLen-2, contentLen, titleBytes, contentBytes]
frame   = BC 0B 02 <payloadLen> <payload> <sum(payload)>
```

- `msgType` is an **app** message type, translated by
  `MessageIdImpl.translateMessageId` before it reaches the wire:
  1->1, 2->2, 3->3, 4->14, 7->5, 8->10, 9->4, 10->11, 14->12, 15->8,
  16->6, 17->7, 18->9, 20->13; any other value becomes 0.
- `StringUtils.getIdbyPackageNames_TJ` supplies those app types:
  1 in-call, 2 missed call, 3 SMS, 7 QQ, 9 WeChat, 10 WhatsApp, 11 Gmail,
  15 Twitter, 16 Facebook, 17 Messenger, 20 KakaoTalk, 22 Viber,
  26 Snapchat. Types with no translation entry (11, 22, 26) go out as 0.
- `titleBytes` = UTF-8 of `"Title: "` (the `": "` is included;
  `titleLen-2` is the title byte length; an empty title still sends `": "`
  with length 0).
- `contentBytes` = UTF-8 content. The app cuts raw bytes at 120. The Python
  builder cuts at a UTF-8 character boundary and keeps <= 120 bytes, so a
  multi-byte character is never split.
- The app drops a notification whose content is empty after trimming and
  removing spaces (`sendMessage` returns null).

`NjyClient.send_notification(msg_type, title, content)` builds it;
`make_notification(..., translate=False)` sends a captured wire id verbatim.
The write succeeds; whether the watch displays it depends on its notification
setting and on MActive Pro not holding the link.

### No message-history sync command

The NJY branch has no command that replays old notifications. MActive Pro
pushes each new notification as its own cmd 11 frame
(`NotificationDataManager` -> `ProtocolUtil.setNotify(msgType, title,
content)`), and its connect-time `SyncDataCallBack` only requests health/sport
history (`syncRuiYuDevice`: SpO2, BP, sleep, sport, steps, HR). The watch's
message list is therefore filled only by live cmd 11 pushes. A "sync messages"
action on the watch has no matching command in this app; treat it as
unverified until a capture shows otherwise.

### Visible connection proof (`scripts/connect_test.py`)

The watch's own "connected" icon may be driven by classic Bluetooth, not the
BLE link, so the connection test sends one visible sign after the handshake:

- a notification, default title **Connected** and body
  `Watchinese link is up`; override with `--title`, `--message`, and
  `--msg-id` (app message type, default 3 = SMS)

The find-watch alert (`BC 00 02 02 01 01 02`, held for 2 s, then off) is a
**separate** opt-in action: pass `--find` or run `npm run find`. It is not part
of the notification test, because playing an alert is a disruptive side effect
that a message test should not trigger. On the AR415PRO the find-watch alert is
the confirmed *visible* sign (the watch shows/plays it), while a vibration-only
test did not produce a noticeable vibration.

The script logs every `TX[n]` and `RX[n]` frame, the parsed command, and which
replies arrived (`firmware`, `product`, `device_fun`, `sleep`). If the log shows
`RX=0`, the BLE link is up but the watch is not answering; if it shows
`REPLY ... TIMEOUT`, that command is not supported on this firmware.

While connected, single keys control it (TTY only):
`?` help, `i` device info, `b` battery, `t` set time, `n` notification,
`f` find-watch, `s` status, `q` quit.

Artifacts: `captures/connect_*.log` and `captures/connect_*.summary.json`.
Run it via `npm run connect` or `python scripts/connect_test.py`.

## 8. Real-time sensors

The app never *starts* a measurement for NJY. It only reads history (95/96/107)
and handles pushed real-time frames:

| Cmd | Payload | Meaning |
|---|---|---|
| 92 | `[bpm]` | heart rate |
| 93 | `[systolic, diastolic]` | blood pressure |
| 94 | `[spo2]` | blood oxygen |

These arrive on ff03 while the watch is measuring (start it from the watch
face). `scripts/step4_njy.py --listen 30` logs them. History buffers stay zero until
the watch has recorded something.

### Triggering a measurement from Python

The app's `syncRealTimeECG` sends cmd **29** with payload `[isOpen, 1]`:

```
start:  BC 1D 02 02 01 01 02
stop:   BC 1D 02 02 00 01 01
```

Confirmed on hardware: this starts a measurement and the watch streams cmd
**120** (`hr_ecg`), payload `[status, value]`:

| status | meaning |
|---|---|
| 0 | sample (value = ECG/PPG sample) |
| 1 | not worn, measurement ended |
| 2 | result (value = averaged result) |
| 3 | active end |

Observed frames: `BC 78 03 02 00 40 40` (sample 0x40) and
`BC 78 03 02 03 00 03` (ended immediately when the watch was off the wrist).
Wear the watch for a real run:

```powershell
python scripts/step4_njy.py --address ... --ecg-seconds 30
```

Status codes come from `ReceiveDataImpl` case 120.

## 9. What is still unknown

- Whether commands 92/93/94 can be triggered from the phone; no builder exists
  in MActive Pro.
- The purpose of `cc353442-be58-4ea2-876e-11d8d6976366` / `c551c36a-...`.
  It is not in FitPro, MActive Pro, Wear Pro, RDfit, WearFit Pro, FereFit or
  MActive. It may be a secondary subsystem or a different app generation.
- OTA on this watch: cmd 200/201/202 exist, but the app's OTA path and image
  format have not been reversed. Do not experiment with OTA commands yet.
- Exact sleep/sport payload layouts. Confirmed commands exist; decoders are
  next.

## 10. Safety

Reads, time sync, phone type and notifications are normal app operations.
Do not send cmd 121, 200, 201 or 202 until their semantics are confirmed; 200+
is the OTA path and can change firmware.
