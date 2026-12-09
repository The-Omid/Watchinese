# Step 4 - Protocol reference and Python client

> **Target note:** the Arrow **AR415PRO** does not use this FitPro protocol.
> It uses NJY/RuiYu on `000001ff-...`; see `06-njy-protocol.md` and
> `scripts/step4_njy.py`. This page is the reference for other FitPro-family watches
> and for the `0xCD` codec in `arrowwatch/fitpro.py`.

Everything here is implemented in `arrowwatch/fitpro.py` (codec) and
`arrowwatch/client.py` (transport). Source of the wire format:
`docs/00-findings.md` and the Gadgetbridge files cited there.

## 4.1 Transport

| Role | UUID (Gadgetbridge variant) | Properties |
|---|---|---|
| Service | `6e400001-b5a3-f393-e0a9-e50e24dcca9d` | - |
| TX (app -> watch) | `6e400002-b5a3-f393-e0a9-e50e24dcca9d` | write, write-no-response |
| RX (watch -> app) | `6e400003-b5a3-f393-e0a9-e50e24dcca9d` | notify |

Some watches use the `...dcca9e` suffix. The client derives TX/RX from
whichever `6e400001-*` service it finds, and if there is no such service it
falls back to "the one writable + the one notifying characteristic".

Requests use write-with-response first; the client retries write-without-
response if the watch rejects it. Notifications are reassembled across chunks
by `FrameAssembler`, so a frame split at 20 bytes is handled.

## 4.2 Frame

```
0       1       2       3        4       5       6       7       8..
+-------+-------+-------+--------+-------+-------+-------+-------+--------+
| 0xCD  | len hi| len lo| group  | 0x01  | cmd   | plen  | plen  | payload|
+-------+-------+-------+--------+-------+-------+-------+-------+--------+
```

- `len = 5 + payload_len` (big-endian, covers bytes 3..end).
- `plen` = payload length (big-endian).
- `group` selects the command family; `cmd` is the operation inside it.

Example, start heart rate:

```
CD 00 06 12 01 18 00 01 01
         ^^ ^^ ^^ ^^ ^^^^^
         |  |  |  |  payload = 01 (on)
         |  |  |  payload length = 1
         |  |  command 0x18
         |  delimiter
         group 0x12
```

## 4.3 ACK

The vendor app ACKs many watch notifications. Always 8 bytes:

```
DC 00 05 <group> 01 <acked_hi> <acked_lo> 01
```

`acked = BE16(received[1], received[2]) + 3`. The client auto-ACKs groups
`0x15` (sports), `0x20` (band info) and `0x1A` (requested data), matching
Gadgetbridge. Disable with `--no-ack` if a watch dislikes it.

## 4.4 Command groups

| Group | Name | Used for |
|---|---|---|
| `0x12` | general | time, language, find band, HR start/stop, notifications, weather |
| `0x15` | sports data (watch -> app) | HR, steps, sleep, daily totals |
| `0x16` | HR settings | automatic HR schedule |
| `0x1A` | request data | hardware info, steps target, contacts |
| `0x1C` | button data (watch -> app) | find phone, camera, media keys |
| `0x20` | band info | device name/firmware |
| `0x14` | bind | bind/unbind |
| `0x1D` | reset | factory reset |

Key commands:

| Group | Command | Meaning |
|---|---|---|
| `0x12` | `0x01` | set date/time |
| `0x12` | `0x0B` | find band (payload 1/0) |
| `0x12` | `0x12` | notification message |
| `0x12` | `0x15` | set language |
| `0x12` | `0x18` | start/stop HR measurement |
| `0x12` | `0x20` | weather |
| `0x1A` | `0x10` | hardware info (LED + g-sensor strings) |
| `0x20` | `0x02` | band info (name) |

## 4.5 Heart rate

Request: `12 01 18 00 01 01` (start) / `... 01 00` (stop).

Notification: group `0x15`, command `0x0E`. Payload layout:

| Payload offset | Raw offset | Field |
|---|---|---|
| 4..7 | 12..15 | timestamp, BE32 seconds since midnight |
| 5 | 13 | byte Gadgetbridge calls SpO2 (see caveat) |
| 9 | 17 | pressure high |
| 10 | 18 | pressure low |
| 11 | 19 | heart rate (bpm) |

Sample:

```
cd 00 11 15 01 0e 00 0c 2a f8 00 01 00 00 31 2c 62 75 54 47
heart_rate=0x47=71  pressure=0x75/0x54  time=0x0000312C=03:29:48
```

**SpO2 caveat:** raw[13] is inside the timestamp. It is `00`/`01` in the
captures we have, so it cannot be a percentage. The decoder exposes
`spo2_raw` and only sets `spo2` when the value is 50-100. Verify on hardware
before trusting it.

## 4.6 Notifications

Payload:

```
icon, 0x00, 0x00, sender, 0x20, subject, 0x20, body, 0x20
```

UTF-8, `0x20` separators, truncated to 250 characters, sent as group `0x12`
command `0x12`, split at the ATT payload size.

Icons: SMS 1, QQ 2, WeChat 3, Facebook 4, Twitter 5, LINE 7, WhatsApp 8,
Instagram 0x10.

Some watches require the enable command first:

```
12 07 [01 x 11]     notifications on
12 07 [00 x 11]     notifications off
```

`FitProClient.initialize()` does not send this; add it from the app's
configuration screen if your watch ignores notifications.

## 4.7 Init sequence

`FitProClient.initialize()` sends the Gadgetbridge sequence with 200 ms gaps:

```
12 0A 02, 12 01 <time>, 1A 0A, 1A 0C, 12 15 01,
12 FF 01, 1A 01, 1A 0F, 1A 10, 20 02
```

Without it, some watches ignore `0x18` or drop the link. Use `--no-init` to
compare.

## 4.8 Client usage

```powershell
# Scan, init, 30 s of heart rate
python scripts/step4_client.py --name arrow

# Known address, no init (does the watch answer anyway?)
python scripts/step4_client.py --address AA:BB:CC:DD:EE:FF --no-init --hr-seconds 15

# Explicit characteristics if auto-detection fails
python scripts/step4_client.py --address AA:BB:CC:DD:EE:FF `
  --service-uuid 6e400001-b5a3-f393-e0a9-e50e24dcca9d `
  --tx-uuid 6e400002-b5a3-f393-e0a9-e50e24dcca9d `
  --rx-uuid 6e400003-b5a3-f393-e0a9-e50e24dcca9d

# Heart rate + a test notification
python scripts/step4_client.py --address AA:BB:CC:DD:EE:FF --hr-seconds 5 `
  --notify "hello from Python" --notify-title Test --notify-sender ArrowWatch
```

Expected output:

```
Connected AA:BB:CC:DD:EE:FF  MTU=247  TX=6e400002-...  RX=6e400003-...
GATT services: 5  family=SHB/SLB (...)  fitpro=True
Running init sequence ...
Listening for heart rate for 30s ...
RX DATA group=0x15 cmd=0x0e ... payload=...  |  {'type': 'heart_rate', ...}
--- heart rate ---
samples=24  min=68  max=94  avg=76.2 bpm
  03:29:48  71 bpm  pressure=117/84
...
Frame log: captures\session_20261209_201500.jsonl
```

The JSONL log is the artifact to keep: timestamp, raw hex, decoded fields.

## 4.9 Decoding captures

```powershell
python tools/decode_hex.py "cd 00 11 15 01 0e 00 0c 2a f8 00 01 00 00 31 2c 62 75 54 47"
python tools/decode_hex.py captures\nrf_logger_session.txt
python tools/decode_hex.py --stdin --json < dump.txt
```

It finds every run of 8+ hex byte pairs, reassembles chunked frames, and prints
DATA/ACK plus decoded HR/device-info/notification fields.

## 4.10 Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| Connect works, no notifications | Not subscribed (auto in client), or wrong RX | Run Step 1, pass `--rx-uuid` |
| `Could not find a FitPro/NUS UART pair` | Different GATT layout | Inspect Step 1 dump and pass UUIDs |
| HR request ignored | Init not run, or watch needs the app's session | `--init`; keep watch on wrist; close FitPro |
| Watch disconnects after init | MTU too large or a command it rejects | Try `--no-init`, `--no-response` |
| Garbage decoded | Chunked/glued frames | Use `FrameAssembler` (already on) and the JSONL log |
| Notification ignored | Notifications not enabled on the watch | Send `12 07` enable, or toggle in the app once |
| Battery read fails | Standard battery service absent | Harmless; ignore |

## 4.11 Extending it

The codec is deliberately data-driven. To add a command:

1. Capture the app performing it (Step 2).
2. Read group/command/payload from the frame.
3. Add constants to `fitpro.py` and a `make_*()` builder.
4. Add a `decode_*()` if the watch answers with new fields.
5. Add a row to `docs/00-findings.md` with the evidence.

Activities (steps/sleep) use group `0x15` commands `0x02`/`0x03`/`0x0C`; the
Gadgetbridge handlers in `FitProDeviceSupport.java` (`handleStepData`,
`handleSleepData`, `handleDayTotalsData`) are the reference for the payload
layout. Confirm offsets against your own capture before trusting them.
