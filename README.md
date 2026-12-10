# Watchinese

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![Target](https://img.shields.io/badge/BLE-Arrow%20AR415PRO-informational)](#verified-target)

An open-source BLE research toolkit for the **Arrow AR415PRO** smartwatch.
It documents how the watch was reverse-engineered, provides a reusable Python
implementation of its **NJY / RuiYu** protocol, and ships CLI tools for
connecting, reading device data, sending notifications, and logging every
packet.

Research is done with BLE and static APK analysis only. **No ADB. No root.**

> Not affiliated with Arrow, MActive, or any vendor. Use at your own risk.
> Firmware flashing is not implemented.

## Verified target

| Item | Value |
|---|---|
| Watch | Arrow **AR415PRO** |
| Firmware | `NJ-F3W-2.0.2`, product `F3W`, UI `U5B_1.5` |
| Companion app | **MActive Pro 1.4.0** |
| Protocol | **NJY / RuiYu**, frames start `0xBC` |
| Service | `000001ff-3c17-d293-8e48-14fe2e4da212` |
| Write / notify | `0000ff02-...` / `0000ff03-...` |
| Advertisement | manufacturer `0xBCBC`, service data `000001ff = 02 46 33 57 00` |

The FitPro `0xCD` protocol is implemented as a reference for other watches
(`arrowwatch/fitpro.py`), but the AR415PRO does **not** use it.

## What works

- Auto-connect, MTU negotiation, GATT discovery, and full packet logging.
- MActive Pro handshake: time sync, firmware/product/device-function reads,
  Android phone-type, sleep read.
- Device info, battery, firmware and UI versions.
- Notifications with a custom title and body (`cmd 11`), using the app's
  message-type numbers (SMS, WhatsApp, WeChat, ...).
- The watch's find-my-watch alert.
- NJY codec: frame build/parse, checksums, chunk reassembly, command map.
- Read-only history queries for HR, SpO2, and blood pressure.
- `cmd 29` measurement trigger and decoding of the resulting `cmd 120` stream.
- Interactive console while connected (`i`, `b`, `t`, `n`, `f`, `s`, `q`).

## Not yet

- Sleep/sport payload decoding (`cmd 79`, `75`, `81`).
- Starting real-time HR/SpO2/BP from the phone (the app has no such command).
- Microphone/audio; the JieLi service suggests a separate audio path.
- OTA/firmware. Commands `200/201/202` exist but are not reversed. Do not send
  them.

## Requirements

- Python 3.10+
- A BLE adapter supported by [bleak](https://github.com/hbldh/bleak)
  (Windows WinRT, macOS, Linux BlueZ)
- Node.js only to use the `npm run ...` shortcuts. The Python scripts work
  without Node.
- Optional TUI: `python -m pip install -r requirements-tui.txt` (Textual).
  The core package imports without it.

Close MActive Pro on the phone and unpair/forget the watch in the PC's
Bluetooth settings before connecting. A BLE device normally accepts one central
at a time.

## Install

```powershell
git clone https://github.com/The-Omid/Watchinese.git
cd Watchinese
python -m pip install -r requirements.txt
```

## Quick start

```powershell
# Console client: scan/info (BLE) and offline replay
python scripts/watchinese.py --help
python scripts/watchinese.py scan --json
python scripts/watchinese.py info --name AR415
python scripts/watchinese.py replay tests/data/connect.jsonl --json

# Optional Textual console (shell + dashboard/help; no watch needed)
python -m pip install -r requirements-tui.txt
python scripts/watchinese.py tui --simulate tests/data/connect.jsonl

# Auto-connect, handshake, notification, full packet log
npm run connect
npm run connect:quick        # 20 s hold

# Find-my-watch is a separate command; it does not send a notification
npm run find

# Equivalent without npm
python scripts/connect_test.py --seconds 120

# Custom notification: app type 3 = SMS, UTF-8 body up to 120 bytes
python scripts/connect_test.py --title "Watchinese" \
    --message "Hello from the PC" --msg-id 3

# Shortcut: connect for 15 s and send "Hello from Watchinese"
npm run notify

# Interactive session: press ? for keys
npm run connect:interactive

# Identify and dump GATT
npm run identify:arrow
# or: python scripts/step1_identify.py --name AR415

# NJY device info / history / measurement
npm run njy                  # scan, info, battery, history
npm run njy:ecg              # trigger cmd 29 and decode cmd 120
python scripts/step4_njy.py --address 24:06:11:50:01:A7 --listen 10

# Decode a capture
npm run decode:example
# or: python tools/decode_hex.py "BC 3E 03 0C 4E4A2D4633572D322E302E32 B2"

# Tests
npm run test
```

The npm shortcuts use fixed defaults. Some Windows shells swallow `--` and
custom flags, so pass flags through the direct `python scripts/...` form.

Artifacts:

```
captures/connect_*.log           timestamped connection pipeline + TX/RX packets
captures/connect_*.summary.json  result, reply list, device info, battery
captures/njy_*.jsonl             per-frame JSONL from step4_njy
captures/gatt_*.json/.md         GATT dumps from step1_identify
```

## Scripts

| npm | Direct | Purpose |
|---|---|---|
| `npm run watchinese` | `python scripts/watchinese.py` | Console client; `scan` and `info` today |
| `npm run watchinese:scan` | `... scan` | List BLE devices without connecting (`--json`) |
| `npm run watchinese:info` | `... info` | Read device/firmware/battery/config (`--json`) |
| - | `python scripts/watchinese.py replay FILE` | Replay a JSONL capture offline (`--json`) |
| `npm run watchinese:tui` | `python scripts/watchinese.py tui` | Textual console (optional dependency) |
| `npm run watchinese:simulate` | `... tui --simulate tests/data/connect.jsonl` | Console with no watch |
| - | `... notify --body "Hi" [--type sms]` | Send one cmd-11 notification (no find) |
| - | `... health [--hr/--spo2/--bp] [--ecg 30]` | Day histories or ECG stream |
| - | `... activity [--steps/--sleep/--sport/--workouts] [--csv]` | Activity history |
| - | `... settings --show` / `--set key=value` | Read config or write settings |
| - | `... cards qr --content "..."` | QR/ID card (108/109) |
| - | `... find` | Find-watch alert (explicit) |
| - | `... inspect --seconds 10` | Listen and dump raw frames |
| - | `... store prune --days 30` | Delete old rows from `watchinese.db` |
| - | `... capabilities [--fetch --yes]` | Local command registry; opt-in vendor lookup |
| `npm run connect` | `python scripts/connect_test.py` | Auto-connect + handshake + notification + log |
| `npm run connect:hold` | `... --seconds 300` | Hold the link for 5 minutes |
| `npm run connect:interactive` | `... --interactive` | Single-key command session |
| `npm run notify` | `... --seconds 15 --title Watchinese --message "Hello from Watchinese" --msg-id 3 --no-find` | Connect and send a custom notification |
| `npm run find` | `... --seconds 15 --find --no-notify-connected` | Connect and play find-my-watch only |
| `npm run identify` | `python scripts/step1_identify.py` | Scan, GATT dump, chip fingerprint |
| `npm run identify:arrow` | `... --name AR415` | Same, filtered to the Arrow |
| `npm run njy` | `python scripts/step4_njy.py` | NJY device/history/notification client |
| `npm run njy:ecg` | `... --no-set-time --ecg-seconds 30` | Trigger and decode a measurement |
| `npm run fitpro` | `python scripts/step4_client.py` | FitPro reference client |
| `npm run decode` | `python tools/decode_hex.py` | Decode `0xCD` / `0xBC` frames |
| `npm run decode:example` | `... "<sample frame>"` | Decode a known NJY frame |
| `npm run test` | `python -m unittest discover -s tests -v` | Unit tests |
| `npm run check` | `python tools/check_repo.py` | All repo gates (compile, tests, docs, version, git, skill) |

`connect_test.py` options include `--address`, `--name`, `--seconds`,
`--handshake/--no-handshake`, `--notify-connected/--no-notify-connected`,
`--find` (find-watch alert, off by default), `--find-seconds`,
`--interactive/--no-interactive`,
`--title`, `--message`, `--msg-id` (app message type: 1 in-call, 2 missed
call, 3 SMS, 7 QQ, 9 WeChat, 10 WhatsApp, ...), `--json`, `--log`, and
`--summary`. The wire id for `cmd 11` is translated from `--msg-id` exactly as
`MessageIdImpl.translateMessageId` does in MActive Pro.

## Project structure

```
Watchinese/
├── arrowwatch/            reusable Python package (stdlib + bleak, no Textual)
│   ├── njy.py             NJY/RuiYu codec + client (AR415PRO)
│   ├── commands.py        command registry + capability/evidence metadata
│   ├── decoders.py        pure incoming-frame decoders
│   ├── safety.py          OTA block list and assert_safe_command guard
│   ├── models.py          typed dataclasses (device, health, activity, cards)
│   ├── events.py          typed events + event bus
│   ├── session.py         state machine, write queue, reconnect
│   ├── store.py           SQLite store, migrations, export, prune
│   ├── simulator.py       JSONL replay transport + fixed clock
│   ├── migrations/        ordered NNN_*.sql schema files
│   ├── config.py          watchinese.toml loader + safe defaults
│   ├── tui/               optional Textual app, widgets and themes
│   ├── fitpro.py          FitPro 0xCD codec (reference)
│   ├── client.py          FitPro BLE client
│   ├── scanner.py         scan + GATT dump
│   └── chipdetect.py      OpenWearOTA/NJY fingerprints
├── scripts/               CLI entry points
│   ├── watchinese.py      console client (scan/info now; TUI later)
│   ├── connect_test.py
│   ├── step1_identify.py
│   ├── step4_njy.py
│   └── step4_client.py
├── tools/
│   ├── decode_hex.py      FitPro/NJY frame decoder
│   ├── probe_gatt.py      read-only GATT inspection
│   ├── raw_exchange.py    one-shot hex write + notify capture
│   └── check_repo.py      repo gates (npm run check)
├── skills/watchinese/     repo skill (rules for every agent run)
├── docs/                  protocol notes, guides, maintenance log
├── tests/                 codec and decoder tests
├── captures/              logs and dumps (only README is tracked)
├── AGENTS.md              agent entry point -> skill + run contract
├── package.json           npm script shortcuts
├── requirements.txt
├── LICENSE
└── CHANGELOG.md
```

`apk/`, `jadx_*/`, and `tools/jadx/` are local analysis artifacts (vendor APKs,
decompiled output, the jadx CLI) and are gitignored. Re-download jadx from its
releases page if you need to decompile again.

## Protocol in one screen

NJY frames use a 5-byte header and a one-byte checksum:

```
0xBC | command | control | payload_len | payload... | sum(payload) & 0xFF
```

Confirmed examples:

```
BC 3E 01 01 00 00 -> BC 3E 03 0C "NJ-F3W-2.0.2" B2   firmware
BC 48 01 01 00 00 -> BC 48 03 05 46 EC 0E 00 00 38   battery
BC 1D 02 02 01 01 02 -> BC 78 03 02 00 40 40         measurement / ECG
```

`control`: `1` read, `2` write, `3` sync/response. Full command map and
decoding notes: [`docs/06-njy-protocol.md`](docs/06-njy-protocol.md).

## Documentation

- [Hardware findings](docs/00-findings.md)
- [Step 1 - identification](docs/01-identification.md)
- [Step 2 - sniffing without root](docs/02-sniffing-nrf-connect.md)
- [Step 3 - APK reverse-engineering](docs/03-app-reverse-engineering.md)
- [Step 4 - FitPro protocol reference](docs/04-protocol-and-client.md)
- [Step 5 - roadmap and brick-risk gates](docs/05-roadmap-and-risks.md)
- [NJY protocol (AR415PRO)](docs/06-njy-protocol.md)
- [Maintenance log](docs/07-maintenance-log.md)
- [Developing on Watchinese](docs/08-developing.md)
- [Capability map](docs/09-capabilities.md)
- [Console architecture: session, store, simulator](docs/10-console.md)

## Development rules (repo skill)

This repo ships its own agent skill at
[`skills/watchinese/SKILL.md`](skills/watchinese/SKILL.md), referenced from
[`AGENTS.md`](AGENTS.md). It loads for any fix, update, refactor, or feature
request and enforces the same rules a human maintainer follows:

- evidence-backed protocol claims only (capture, decompiled class, or live run)
- the absolute no-OTA gate (`cmd 200/201/202` are never sent)
- a verification matrix and a single gate: `npm run check`
- docs, `CHANGELOG.md`, one [maintenance-log](docs/07-maintenance-log.md) entry,
  and a skill update per successful run, in the same commit

Short human version: [Developing on Watchinese](docs/08-developing.md).
Run the gate with `npm run check`.

## Safety

The scripts only use normal app commands. They never write firmware.
Commands `200`, `201`, and `202` are the OTA path and are intentionally not
implemented. Do not send them until the format is fully reversed and a
recovery path exists. Firmware risk is documented in
[`docs/05-roadmap-and-risks.md`](docs/05-roadmap-and-risks.md).

## Contributing

Issues and pull requests are welcome. Useful contributions:

- Captures of sleep/sport/notification traffic from MActive Pro.
- Confirmation of the `cmd 121` device-function fields.
- A verified real-time HR/SpO2/BP start command.
- Corrections to the protocol notes, with raw frames or decompiled evidence.

Please do not submit vendor APKs, personal notification text, or anything that
cannot be shared legally. Protocol claims should cite a capture or a class and
method from the decompiled app.

## License

MIT - see [LICENSE](LICENSE). Copyright (c) 2026 **The-Omid**.

Repository: <https://github.com/The-Omid/Watchinese>