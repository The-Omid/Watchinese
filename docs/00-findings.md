# Findings and source verification

Date: 2026-12-09. Hardware result added 2026-12-10.

> **Correction (2026-12-10):** the Arrow **AR415PRO** does not speak FitPro.
> It pairs with **MActive Pro 1.4.0** and uses the **NJY/RuiYu** protocol on
> service `000001ff-...` (`ff02`/`ff03`), frames starting `0xBC`. The FitPro
> `6e400001` service is absent. See `06-njy-protocol.md`. Everything below
> about FitPro remains correct for *other* FitPro-family watches, but it is not
> the AR415PRO protocol.

Everything below was checked against the actual upstream files, not from memory.

## 1. Source status

| Resource in the brief | Reality (verified) | What we use |
|---|---|---|
| `openwearota` | PyPI package `openwearota` 0.0.1a2, GPLv3, author `NVMe`. Installs and imports. | Chipset UUID table and OTA driver reference. |
| `gadgetbridge-tools` | No GitHub repo of that name resolves (404). | Gadgetbridge's own `FitProConstants.java` / `FitProDeviceSupport.java` are the authoritative protocol source. |
| `RyzeWaveWatch` | `davidbuzz/RyzeWaveWatch` exists: Kotlin, source-available (PolyForm Noncommercial), and documents a *different* watch (Ryze Wave). | Architectural example only; its protocol is not FitPro. |
| FitPro protocol docs in Gadgetbridge | Present at `app/src/main/java/nodomain/freeyourgadget/gadgetbridge/{devices,service/devices}/fitpro/`. | Directly extracted into `arrowwatch/fitpro.py`. |
| `src-sifli` | Not verified in any public source at this time. SiFli is a real MCU vendor (SF32LB family). | Treated as a search target, not an assumed fact. |

Working references:

- Gadgetbridge: <https://github.com/Freeyourgadget/Gadgetbridge>
- OpenWearOTA: `python -m pip install openwearota`
- MFitX (cited in Gadgetbridge's FitPro comments): <https://github.com/vanous/MFitX>
- RyzeWaveWatch: <https://github.com/davidbuzz/RyzeWaveWatch>

Licensing: Gadgetbridge is AGPL-3.0, OpenWearOTA is GPL-3.0. The wire-format
facts are reimplemented here; if you redistribute this code, review those
licenses. This workspace is for personal research on hardware you own.

## 2. GATT layout

Gadgetbridge `FitProConstants.java` lines 50-53:

```
service  6e400001-b5a3-f393-e0a9-e50e24dcca9d
TX       6e400002-b5a3-f393-e0a9-e50e24dcca9d   (app -> watch)
RX       6e400003-b5a3-f393-e0a9-e50e24dcca9d   (watch -> app, notify)
```

OpenWearOTA's generic UART bridge uses the Nordic-style `...dcca9e` suffix
(`openwearota/uart.py` lines 5-7). Many watches advertise one or the other, so
`arrowwatch/client.py` resolves either suffix for a `6e400001-...` service and
falls back to "one writable + one notifying characteristic".

## 3. Frame format

Gadgetbridge `FitProConstants.java` lines 24-48:

```
offset 0  0xCD magic
offset 1  2 bytes big-endian total length = 5 + payload_len
offset 3  command group
offset 4  0x01 delimiter / version
offset 5  command
offset 6  2 bytes big-endian payload length
offset 8  payload
```

Length check on a real example (`FitProConstants.java` line 204):

```
CD 00 09 12 01 01 00 04 A5 83 73 DB
   ^^^^^ = 9 = 5 + 4-byte payload       ^^^^^^^^ payload
```

`craftData()` (`FitProDeviceSupport.java` lines 845-859) confirms the formula:

```java
result[1] = (DATA_TEMPLATE.length + data.length - 3) >> 8;
result[2] = (DATA_TEMPLATE.length + data.length - 3) & 0xff;
```

`DATA_TEMPLATE.length` is 8, so `length = payload + 5`.

ACK (`FitProDeviceSupport.java` lines 533-540):

```
DC 00 05 <group> 01 <size_hi> <size_lo> 01
                  size = BE16(received[1], received[2]) + 3
```

Real init trace (`FitProConstants.java` line 217): `dc 00 05 1a 01 00 0c 01`
acks a packet whose length field was `0x0009` (`9 + 3 = 0x0C`).

## 4. Heart-rate exchange

Start/stop on-demand measurement (`FitProDeviceSupport.java` lines 975-979):

```
CD 00 06 12 01 18 00 01 01     group 0x12, cmd 0x18, payload 01 (on)
CD 00 06 12 01 18 00 01 00     payload 00 (off)
```

The watch pushes group `0x15`, command/param `0x0E`. Two captures from
`FitProConstants.java` lines 226-228:

```
cd 00 11 15 01 0e 00 0c 2a f8 00 01 00 00 31 2c 62 75 54 47
cd 00 11 15 01 0e 00 0c 2b 04 00 01 00 01 43 94 62 5c 48 53
```

`handleHR()` (lines 413-432) indexes the **raw** packet:

| Field | Raw index | Payload index (raw-8) | Sample 1 |
|---|---|---|---|
| timestamp (BE32, seconds) | 12..15 | 4..7 | `00 00 31 2C` = 12588 = 03:29:48 |
| SpO2 (claimed) | 13 | 5 | `00` |
| pressure high | 17 | 9 | `75` = 117 |
| pressure low | 18 | 10 | `54` = 84 |
| heart rate | 19 | 11 | `47` = 71 bpm |

**SpO2 caveat:** raw[13] is part of the 4-byte timestamp. In both captures it
is `0x00`/`0x01`, which cannot be a percentage. Gadgetbridge exposes it as
SpO2 anyway. `arrowwatch/fitpro.py` reports `spo2_raw` always and `spo2` only
when it is 50-100, and labels it as needing confirmation. Do not trust SpO2
until you capture a real reading yourself.

## 5. Notification format

`FitProDeviceSupport.onNotification()` lines 611-644:

```
payload = icon, 0x00, 0x00, sender, 0x20, subject, 0x20, body, 0x20
```

- UTF-8, separator `0x20`, truncated to 250 **characters**.
- Sent as group `0x12`, command `0x12`, split into MTU-sized writes.
- Icons: SMS 1, QQ 2, WeChat 3, Facebook 4, Twitter 5, LINE 7, WhatsApp 8,
  Instagram 0x10.

An enable-flag command exists too (`CMD_NOTIFICATIONS_ENABLE = 0x07`, payload
of eleven `0x01` bytes) and is part of the app's normal configuration.

## 6. Initialisation sequence

`FitProDeviceSupport.initializeDevice()` lines 209-233. The watch expects the
commands in this order, with roughly 200 ms between them:

```
12 0A [02]      general init
12 01 [time]    set date/time
1A 0A           request data
1A 0C
12 15 [lang]    set language
12 FF [01]
1A 01
1A 0F
1A 10           hardware info
20 02           band info
```

Without this, some watches reject activity/sensor commands or drop the link.

## 7. Chipset fingerprints (OpenWearOTA 0.0.1a2)

From `openwearota/detect.py` lines 42-58:

| Family | Service UUID fingerprint |
|---|---|
| RealSil RTL876x | `00006287-3c17-d293-8e48-14fe2e4da212` |
| Telink | `00010203-0405-0607-0809-0a0b0c0d1912` |
| JieLi | `0000ae00-0000-1000-8000-00805f9b34fb` |
| Beken | `f000ffc0-0451-4000-b000-000000000000` |
| OnMicro | `00001234-...` or `6e40ff01-b5a3-f393-e0a9-e50e24dcca9e` |
| SHB/SLB | `5833ff01-...` or `0000feb3-...` |

SHB/SLB sub-mode (`detect_shb_slb_mode`, lines 73-86) is decided from
characteristics `FED5/FED7/FED8` (SLB upgrade) versus `FF02/FF03/FF04`
(SHB app/OTA).

OpenWearOTA 0.0.1a2 has **no SiFli driver**. If the Arrow is SF32LB-based, the
toolkit can identify the GATT but cannot flash it. That is a hard stop for
Step 5, not something to work around blind.

## 8. Open questions to close with your own captures

1. Does the Arrow advertise `...dcca9d` or `...dcca9e`? (Step 1 answers this.)
2. Which chip family fingerprint appears, if any? (Step 1.)
3. Does the watch require the init sequence before answering `0x18`? (Step 4
   with `--init` / `--no-init`.)
4. Is raw[13] genuinely SpO2 on this model? (Capture a reading with a known
   reference oximeter.)
5. Is the microphone exposed over BLE at all, or only recorded locally / used
   for calls through a proprietary profile? (Step 3 app analysis.)
6. If SiFli: what OTA service and framing does its SDK use? (Step 3, then a new
   driver; do not attempt with OpenWearOTA.)

## 9. Verified vs. assumed

| Claim | Confidence | Evidence |
|---|---|---|
| Frame layout and ACK | High | Two independent Gadgetbridge files + captures |
| Heart-rate offsets | High for HR/pressure; Low for SpO2 | Code + captures |
| Notification payload | High | `onNotification()` implementation |
| Init sequence | High | `initializeDevice()` implementation |
| Chipset UUID table | Medium | OpenWearOTA; firmware-version dependent |
| Arrow is SiFli | **Unsupported** | Brief's assertion only; MActive Pro's NJY update path uses Realtek DFU (section 11), but the chip is still unverified |
| Arrow accepts FitPro protocol at all | **Refuted** | No `6e400001`; `0xCD` frames ignored. See section 10 |

## 10. Hardware result - AR415PRO (2026-12-10)

Connected over BLE and confirmed with live reads/writes.

| Item | Value |
|---|---|
| Advertised name | `AR415PRO` |
| Address | `24:06:11:50:01:A7` |
| Manufacturer data | company id `0xBCBC` (48316), value = MAC |
| Service data | `000001ff-...` = `02 46 33 57 00` |
| Firmware (cmd 62) | `NJ-F3W-2.0.2` |
| Product id (cmd 60) | `F3W` |
| UI version (cmd 63) | `U5B_1.5 U5B_1.5` |
| Battery (cmd 72) | 71% at capture |
| App | MActive Pro 1.4.0 (contains `0000ae00` + `000001ff`) |

GATT services: GAP, GATT, `cc353442-be58-4ea2-876e-11d8d6976366`,
`000001ff-3c17-d293-8e48-14fe2e4da212` (ff02/ff03), `0000ae00` (ae01/ae02).

Why MActive Pro: its DEX contains both `0000ae00` and `000001ff`, and
`ProtocolUtil.isNJYWatch()` keys off the advertised `BCBC` id. FitPro 2.0.7
contains `6e400001` and `0000ff02` but not the NJY branch.

Confirmed NJY frame:

```
BC cmd ctrl len payload checksum(sum payload)
BC 3E 01 01 00 00                      -> read firmware
BC 3E 03 0C "NJ-F3W-2.0.2" B2          <- response
```

The `0000ae00` service is a JieLi RCSP fingerprint and a `000001ff` service is
an NJY/RuiYu fingerprint; the watch exposes both, so a UUID-only detector is
ambiguous. The advertisement (`0xBCBC`) resolves it to NJY.

Notification push is confirmed in the app: `CmdMergeImpl.sendMessage` builds
cmd 11 as `[wireId, titleLen-2, contentLen, "Title: ", UTF-8 body]`, where
`wireId` is `MessageIdImpl.translateMessageId(appMessageType)`.
`NotificationDataManager` sends one frame per notification. The NJY branch has
no message-history sync command; `SyncDataCallBack.syncRuiYuDevice` requests
health/sport history only (SpO2, BP, sleep, sport, steps, HR).

Unresolved: `cc353442-be58-4ea2-876e-11d8d6976366` / `c551c36a-...` is not in
any Arrow-hosted APK (FitPro, MActive, MActive Pro, Wear Pro, RDfit, WearFit
Pro, FereFit). FitPro `0xCD` frames and JieLi RCSP `FE DC BA` info queries both
got no response on this unit.

## 11. Firmware-update correction (static, 2026-12-10)

The "Arrow is SiFli" line in §6/§9 was an assumption from the brief, and the
"firmware uses JieLi RCSP `ae00`" shorthand is incomplete. Static analysis of
MActive Pro 1.4.0 shows the NJY branch does this:

- `UserInfoModel.getDFUVersion` posts `cmdID 5305` to
  `http://api.microwear.com/api/` and stores `ApkResultVo`.
- `DlgInstallFota.onDownloadSuccess` calls `RuiYuSdkManage.dfuUpdate(path)` for
  `isNJYWatch()`. `RuiYuSdkManage` wraps the **Realtek** DFU SDK (`RtkDfu`,
  `GattDfuAdapter`, `DfuConfig`), not `jl_bt_ota`.

That is evidence for a Realtek-family firmware update path, not proof of the
chip on this exact unit: the GATT dump did not show the `00006287` Realtek
service, and the DFU image was not captured. The chip family remains
**unverified**; do not flash anything based on this note. See
`docs/06` §8a and `docs/11`.
