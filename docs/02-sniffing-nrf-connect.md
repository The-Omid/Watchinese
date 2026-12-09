# Step 2 - Sniffing and analysis without root

There are three ways to see the bytes. They answer different questions, and
only one of them can see the **FitPro app's** traffic.

| Method | Sees FitPro app traffic? | Root | ADB | Hardware |
|---|---|---|---|---|
| nRF Connect Logger | No - only nRF Connect's own GATT operations | No | No | Phone |
| Android HCI snoop in a bug report | Yes | No | No | Phone |
| nRF Sniffer (nRF52840 dongle) | Yes, over the air | No | No | Dongle |

Read the first row carefully: **nRF Connect's logger is not a passive BLE
sniffer.** It records the connect/write/notify operations that nRF Connect
itself performs. It is excellent for documenting a replay, and useless for
recording the vendor app. Use it together with Method B or C.

---

## Method A - nRF Connect + nRF Logger (for replay capture)

1. Install **nRF Connect for Mobile** and **nRF Logger** (both Nordic).
2. Open nRF Connect -> Settings (gear) -> enable logging to nRF Logger.
   If prompted "Log to nRF Logger?", accept.
3. Scanner -> find the watch -> **Connect**. The GATT table opens.
4. Find the FitPro service (`6e400001-...dcca9d` or `...dcca9e`).
   - Tap the notify characteristic (`6e400003-...`). Press the **subscribe**
     icon (three downward arrows). It turns green/live.
   - Tap the write characteristic (`6e400002-...`). Press the **up arrow**.
5. Replay one command. Select **Write** (not "Write no response" first), value
   format **HEX**, and send:

   ```
   CD 00 06 12 01 18 00 01 01
   ```

   This is the FitPro "start heart-rate measurement" frame (group `0x12`,
   command `0x18`, payload `01`).
6. Watch the notify characteristic. You should see frames starting `CD 00 11 15
   01 0E 00 0C ...` roughly once per second. Stop the measurement with:

   ```
   CD 00 06 12 01 18 00 01 00
   ```
7. Open nRF Logger -> the session -> **Export/Share** as text. Save it under
   `captures/`.
8. Decode the export:

   ```powershell
   python tools/decode_hex.py captures/nrf_logger_session.txt
   ```

If notifications never arrive, see "Troubleshooting" below.

---

## Method B - Android HCI snoop log (the one that sees FitPro)

This uses Android's built-in HCI logger. No root and no ADB: you generate a
bug report on the phone and share the zip to your PC.

1. Enable Developer options (Settings -> About phone -> tap Build number 7x).
2. Developer options -> **Enable Bluetooth HCI snoop log** (wording varies:
   "Bluetooth HCI snoop log" / "Enable Bluetooth HCI snoop log"). On some
   builds it lives under "Networking".
3. Toggle Bluetooth off and on once so logging starts.
4. Open FitPro, connect to the watch, start a heart-rate measurement, wait
   ~30 s, stop, close the app.
5. Developer options -> **Take bug report** (or "Generate bug report"). Choose
   the full/interactive report. This can take several minutes and produces a
   large zip.
6. Transfer the zip to the PC (USB file transfer, email, cloud - no ADB).
7. Unzip and locate `btsnoop_hci.log` (often under
   `FS/data/misc/bluetooth/logs/`, `bluetooth/`, or `btsnoop_hci.log`).
8. Open it in Wireshark.

Notes:

- Some OEM builds omit the log from the bug report. If it is missing, use
  Method C.
- The snoop log contains the link keys used by the phone, so Wireshark can
  decrypt the ATT payload even if the link is encrypted.
- `.log` can also be opened by `btmon`/`btsnoop` tools, but Wireshark is the
  practical choice on Windows.

### Wireshark filters

```
btatt                                  all ATT
btatt.opcode == 0x12                   Write Request   (app -> watch)
btatt.opcode == 0x52                   Write Command   (no response)
btatt.opcode == 0x1b                   Handle Value Notification (watch -> app)
btatt.handle == 0x0012                 one characteristic handle
```

To feed a packet to the decoder: right-click the ATT packet -> **Copy** ->
**... as Hex Dump**, then:

```powershell
python tools/decode_hex.py "paste hex here"
```

Or export **File -> Export Packet Dissections -> As Plain Text** and pass the
file to `tools/decode_hex.py`.

---

## Method C - nRF Sniffer for Bluetooth LE (best capture)

Hardware: an nRF52840 dongle (or nRF51) flashed with Nordic's sniffer firmware.

1. Install the **nRF Sniffer for Bluetooth LE** extcap plugin for Wireshark.
2. Select the dongle as the capture interface.
3. Start capture, then reproduce the operation in FitPro.
4. Filter with `btatt` as above.

Limitation: if the watch and phone use an encrypted link, over-the-air capture
shows ciphertext unless you supply the LTK. Method B avoids that problem
because the phone logs after decryption.

---

## Manual replay recipe (nRF Connect)

Use this to confirm the protocol independently of the Python client.

| Step | Action | Value |
|---|---|---|
| 1 | Subscribe to `6e400003` | - |
| 2 | Write to `6e400002` (with response) | `CD 00 06 12 01 18 00 01 01` |
| 3 | Observe notifications | `CD 00 11 15 01 0E 00 0C ...` |
| 4 | Decode HR | payload byte 11 = bpm, bytes 4..7 = BE32 seconds |
| 5 | Stop | `CD 00 06 12 01 18 00 01 00` |

Example notification and its decode:

```
cd 00 11 15 01 0e 00 0c 2a f8 00 01 00 00 31 2c 62 75 54 47
                                                      ^^ heart rate = 0x47 = 71
                                                   ^^    ^^ pressure = 0x75 / 0x54
                                           ^^^^^^^^^ timestamp = 0x0000312C
```

`python tools/decode_hex.py "<that hex>"` prints the same breakdown.

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| Notifications stay silent after subscribe | Wrong characteristic, or the watch needs the init sequence first | Verify `6e400003`; run Step 4 with `--init`; try the full init sequence in nRF Connect |
| Write returns `GATT_WRITE_NOT_PERMITTED` | Used "Write" on a no-response-only characteristic, or not bonded | Try "Write no response"; remove bond and re-pair |
| Link drops on the first write | Watch is still connected to FitPro | Force-stop FitPro, turn off phone Bluetooth, retry |
| Decoded values are nonsense | Frame is chunked across notifications, or wrong service | Feed the whole log to `decode_hex.py`; it reassembles chunks |
| Wireshark shows only encrypted bytes | Over-the-air capture without LTK | Use the Android HCI log (Method B) |

## What to record

For every capture, note:

- Date/time, phone model, Android version, FitPro version.
- Watch name/address, firmware version (from the app's device page).
- Operation performed (e.g. "start HR from app", "notification from WhatsApp").
- Capture method (nRF Logger / bug report / sniffer).
- Raw hex, decoded fields, and any anomaly.

Save under `captures/` and reference the filename in your notes. Do not paste
personal notification text into a public repo.
