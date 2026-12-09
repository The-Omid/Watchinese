# Watchinese - Arrow AR415PRO BLE research toolkit

Reverse-engineering workspace for the "Arrow" AR415PRO smartwatch. Everything
here uses BLE and static app analysis. **No ADB, no root.**

## Actual target (verified on hardware)

| Item | Value |
|---|---|
| Watch | Arrow **AR415PRO** (`24:06:11:50:01:A7`) |
| Firmware | `NJ-F3W-2.0.2`, product `F3W`, UI `U5B_1.5` |
| Companion app | **MActive Pro 1.4.0** (not FitPro) |
| Protocol | **NJY / RuiYu**, frames start `0xBC` |
| Service | `000001ff-3c17-d293-8e48-14fe2e4da212`, write `ff02`, notify `ff03` |
| Advertisement | manufacturer `0xBCBC`, service data `000001ff = 02 46 33 57 00` |

The FitPro `0xCD` protocol and `6e400001` service do **not** exist on this unit.
Details and raw captures: `docs/06-njy-protocol.md`.

| Step | Deliverable | File |
|---|---|---|
| 1. Identify | Scan, dump GATT, fingerprint | `step1_identify.py` |
| 2. Sniff | nRF Connect / Android HCI snoop guide | `docs/02-sniffing-nrf-connect.md` |
| 3. Reverse the app | jadx workflow, search patterns | `docs/03-app-reverse-engineering.md` |
| 4a. NJY client | Device info, battery, history, notifications | `step4_njy.py` |
| 4b. FitPro client | Reference implementation for other watches | `step4_client.py` |
| 5. Advanced | Roadmap and brick-risk gates | `docs/05-roadmap-and-risks.md` |

## Install

```powershell
python -m pip install -r requirements.txt
```

Python 3.10+. On Windows the BLE stack is WinRT. Close MActive Pro on the phone
and unpair/forget the watch in Windows Bluetooth settings before connecting.

## Quick start

```powershell
# Identify. Saves captures/gatt_*.json and .md
python step1_identify.py --name AR415

# Connection test only: scan, connect, handshake, hold, and log every step
python connect_test.py --seconds 120
# log: captures/connect_*.log

# Talk to the watch (time sync, device info, battery, history, notification)
python step4_njy.py --address 24:06:11:50:01:A7 --listen 10
python step4_njy.py --address 24:06:11:50:01:A7 `
  --notify "hello from Python" --notify-title Test --msg-id 1

# Listen for real-time HR/SpO2/BP pushes while you start a measurement on the watch
python step4_njy.py --address 24:06:11:50:01:A7 --no-set-time --listen 30

# Trigger a measurement from Python and decode the cmd-120 stream (wear the watch)
python step4_njy.py --address 24:06:11:50:01:A7 --no-set-time --ecg-seconds 30

# Reference FitPro client (other watches)
python step4_client.py --address AA:BB:CC:DD:EE:FF --hr-seconds 30

# Decode a hex dump from nRF Connect or Wireshark
python tools/decode_hex.py "BC 3E 03 0C 4E4A2D4633572D322E302E32 B2"
```

Every session writes `captures/njy_*.jsonl` or `captures/session_*.jsonl` with
timestamp, raw hex and decoded fields.

## Safety

`step1_identify.py`, `step4_njy.py`, `step4_client.py` and the tools only use
normal app commands. They never write firmware. Commands `121`, `200`, `201`
and `202` are treated as unknown/dangerous (OTA path); do not send them.
Firmware flashing is **not implemented** and is gated by
`docs/05-roadmap-and-risks.md`.

## Sources

- Gadgetbridge `FitProConstants.java` / `FitProDeviceSupport.java` (master,
  fetched 2026-12-09) - `arrowwatch/fitpro.py`.
- OpenWearOTA 0.0.1a2 (PyPI) - chipset table in `arrowwatch/chipdetect.py`.
- MActive Pro 1.4.0 APK from <https://arrowwatch.ir/software-download/> -
  decompiled with jadx 1.5.7; NJY protocol in `arrowwatch/njy.py`.
- `davidbuzz/RyzeWaveWatch` - architectural example (different watch, Kotlin).
- `vanous/MFitX` - cited by Gadgetbridge's FitPro comments.

The repo names `gadgetbridge-tools` and `RyzeWaveWatch` (unqualified) in the
brief do not resolve. See `docs/00-findings.md`.

## Layout

```
arrowwatch/   protocol codecs (fitpro, njy), chip detection, scanner, clients
tools/        hex decoder, read-only GATT probe, raw hex write/replay
docs/         step-by-step guides and findings
captures/     GATT dumps, session logs, nRF/Wireshark exports
apk/          vendor APKs (gitignored)
jadx_*/       decompiled output (gitignored)
```