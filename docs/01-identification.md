# Step 1 - Identification

Goal: prove the Arrow speaks the FitPro GATT protocol, capture its full GATT
table, and fingerprint the chipset family before any write operation.

## Preconditions

- Watch charged, on your wrist or next to the laptop.
- FitPro (or WearFit Pro / MActive) closed on the phone.
- Watch **unpaired/forgotten** in the phone's Bluetooth settings. A BLE device
  usually accepts one central at a time; a phone holding the link makes the
  Windows connection fail or time out.
- Windows: Settings -> Bluetooth -> remove the watch if it is listed.
- On macOS/Linux the address is a UUID and the same instructions apply.

## Run

```powershell
python -m pip install -r requirements.txt
python scripts/step1_identify.py --name arrow
```

Or non-interactive:

```powershell
python scripts/step1_identify.py --address AA:BB:CC:DD:EE:FF
```

What it does:

1. `BleakScanner.discover(return_adv=True)` for 10 s and prints name, address,
   RSSI, and **advertised service UUIDs** (these can reveal the OTA service
   before you connect).
2. Connects, requests a larger MTU, enumerates every service and
   characteristic with properties.
3. Runs three independent checks:
   - FitPro app protocol: presence of `6e400001-...dcca9d` or `...dcca9e`.
   - OpenWearOTA family lookup over the service UUID set.
   - SHB/SLB sub-mode over the characteristic UUID set.
4. Saves `captures/gatt_<name>_<timestamp>.json` and a Markdown table.

## How to read the result

Example of a positive identification:

```
Service 6e400001-b5a3-f393-e0a9-e50e24dcca9d
  Char  6e400002-...  [write, write-without-response]
  Char  6e400003-...  [notify]
  --- identification ---
  FitPro app protocol (6e400001...9d/9e): True
  OpenWearOTA chip family: SHB/SLB (...)
  SHB/SLB sub-mode: SHB_APP
```

Decision table:

| Observation | Meaning | Next action |
|---|---|---|
| `6e400001` present, no OTA UUID | Normal FitPro app mode. | Step 2/4. OTA mode must be entered by the vendor app or a firmware command. |
| `6e400001` + `00010203-...1912` | Telink in OTA mode. | OpenWearOTA can flash **after** Step 5 gate. |
| `5833ff02/03/04` present | SHB OTA mode. | `SHB_OTA`; OpenWearOTA has a driver. |
| `0000fed5/fed7/fed8` present | SLB upgrade mode. | `SLB_UPGRADE`; OpenWearOTA has a driver. |
| `000001ff-3c17-...` + advertised id `0xBCBC` | **NJY / RuiYu** (MActive Pro). This is the AR415PRO. | Use `scripts/step4_njy.py`. Not a FitPro or OpenWearOTA family. |
| `0000ae00` present | JieLi RCSP fingerprint. | If `000001ff` is also present, the advertisement decides; NJY wins on AR415PRO. |
| `00010203-...` **not** present | Watch is in app mode. | Do not expect OTA yet. |
| No `6e400001` and no family UUID | Different stack (possibly SiFli or a proprietary service). | Inspect the GATT dump; Step 3. Do not flash. |

Important: the presence or absence of an OTA service is a **mode**, not
necessarily a chip identity. Many watches expose the OTA service only after
the app sends a handover command and the watch reboots its bootloader.

## What to record

The script writes both formats. Keep in the capture:

- Advertised name, address, RSSI, TX power.
- Advertised service UUIDs and manufacturer data.
- Full GATT table (service, characteristic, properties, handle).
- MTU actually negotiated.
- OpenWearOTA verdict and any name hints.
- Date/time and phone/app state (e.g. "FitPro 6.x installed, force-stopped").

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `No BLE devices matched` | Name is not what you expect, or the watch is connected to the phone. | Run without `--name`, unpair on phone. |
| Connect timeout | Phone still holds the link; Windows cache. | Force-stop FitPro, toggle Windows Bluetooth, remove device, retry. |
| `Could not find a FitPro/NUS UART pair` | Different service layout. | Read the GATT dump, then pass `--service-uuid/--tx-uuid/--rx-uuid` in Step 4. |
| Services list is empty | Connect succeeded but GATT cache is stale. | Reboot the watch and the laptop's Bluetooth adapter. |
| Two devices with similar names | Clone watches nearby. | Use `--address` from the table. |

## Next

Proceed to `02-sniffing-nrf-connect.md`. Do not write anything to the watch in
Step 1.
