# Step 3 - Reverse-engineering the FitPro app

Goal: find the manufacturer SDK inside the APK, identify the exact service and
command builder it uses, and locate the firmware-transfer entry points. Static
analysis first; dynamic instrumentation is optional and is the only part that
gets harder without root.

## 3.1 Get the APK without ADB or root

Pick one:

- **APKMirror / APKPure** in a browser. Search the app name, download the APK
  (or the split bundle), and verify the package name on the page.
- **apkeep** on the PC (downloads from Google Play given the package id):
  ```powershell
  apkeep -a <package.name> -d . .
  ```
- **APK Extractor** on the phone: share the installed APK to the PC.

Find the package name from the Play Store URL (`id=...`), or on the phone from
App info -> the package is shown at the bottom on many builds. Do not guess;
FitPro/WearFit/MActive clones use different ids and different SDK versions.

If you get split APKs (`base.apk` + `split_config.*.apk`), either:

```powershell
# jadx can read several inputs at once
jadx -d jadx_out base.apk split_config.en.apk split_config.arm64_v8a.apk
```

or merge them first with APKEditor:

```powershell
java -jar APKEditor.jar m -i splits\ -o merged.apk
jadx -d jadx_out merged.apk
```

`jadx` needs Java 11+. Use the latest release; older builds choke on newer DEX.

## 3.2 Decompile

```powershell
jadx -d jadx_out --show-bad-code app.apk
```

- `--show-bad-code` keeps methods jadx cannot fully decompile; you still get
  the strings and call structure.
- For interactive cross-referencing, open the same APK in `jadx-gui`.
- Keep the original `resources.arsc`/`res` output; strings and icon ids live
  there.

## 3.3 First-pass searches

Run these from the decompile output. `rg` is much faster than `grep` on
Windows.

```powershell
# GATT UUIDs (the strongest anchor)
rg -n "6e400001|6e400002|6e400003|dcca9d|dcca9e" jadx_out

# packet builders / characteristic plumbing
rg -ni "craftData|buildPacket|startTransfer|sendData|pushData|writeCharacteristic|onCharacteristicChanged|setValue" jadx_out

# OTA / firmware vocabulary
rg -ni "ota|dfu|firmware|upgrade|flash|bootloader|partition" jadx_out

# SiFli hints (the brief's src-sifli lead)
rg -ni "sifli|sf32|sfbl|sfbleservice|sftool|sf_ota" jadx_out

# magic byte and group constants
rg -n "0xcd|0xCD|0x12|0x15" jadx_out
```

What each hit means:

| Pattern | Meaning |
|---|---|
| `6e400001-...` | This APK speaks the FitPro UART protocol. Confirms Step 1. |
| `onCharacteristicChanged` | Central receive path. Open it; the `switch` on byte 3 is the command-group dispatch. |
| `craftData` / a method writing `0xCD` | Packet builder. Compare with `arrowwatch/fitpro.py`. |
| `startTransfer` / `sendData` / `push...` | Firmware or large-payload transport. Candidate OTA entry point. |
| `sifli` / `SF32` / `sftool` | SiFli SDK. OpenWearOTA has **no** SiFli driver. Stop and document. |
| `System.loadLibrary` / `native` | The real logic may be in `lib/*.so`; see 3.5. |

## 3.4 Follow the call graph

In `jadx-gui`:

1. Open the class with `onCharacteristicChanged` (or the UUID search hit).
2. Note the constants used in the `switch`. Compare them with the tables in
   `docs/00-findings.md`. Mismatches are interesting: the clone app may use a
   newer protocol revision.
3. Right-click a command-builder method -> **Find usages** to walk upward to
   the UI action (e.g. "start HR button").
4. Right-click a constant -> **Find usages** to find every command that shares
   the group.
5. Open the class that owns the write characteristic. Its `write(...)` caller
   chain is the complete "app -> watch" command surface.

Record every finding as a row:

| Class | Method | Evidence | Meaning |
|---|---|---|---|
| `...FitProSDK` | `craftData` | writes `0xCD`, length at [1:2] | frame builder |
| `...BleService` | `onCharacteristicChanged` | switch on byte 3 / 5 | RX dispatch |
| `...OtaManager` | `startTransfer` | called from firmware-update screen | OTA entry |

## 3.5 Native libraries and assets

If Java is a thin wrapper:

```powershell
unzip -l app.apk | Select-String "\.so$"
# extract, then:
strings lib\arm64-v8a\lib*.so | Select-String -Pattern "ota|dfu|sifli|6e40000|firmware"
```

Look for JNI method names, service UUIDs and error strings. Ghidra is the free
tool for the disassembly; you usually do not need it just to confirm the
protocol.

Check `assets/` too: JSON config, firmware descriptors, product-id tables, and
sometimes a full protocol document or Lua/JS bundle.

## 3.6 Dynamic analysis, given no root

`frida-server` needs root. Without it you have two options:

1. **Static + HCI log** (recommended). The Android HCI snoop from
   `docs/02-sniffing-nrf-connect.md` gives you the same bytes with no
   instrumentation. Pair it with the decompiled call graph.
2. **Repackaged Frida Gadget** (`objection patchapk`, or manual smali patch).
   This does not need root, but it re-signs the APK, which many vendor apps
   detect. Use a spare phone and a throwaway account; do not do this on a
   device you rely on. It is optional.

Logcat is still available without root for the app's own process:

```powershell
# If you have a logcat reader app on the phone, filter by the app's pid/package.
```

Do not use ADB for any of this; the phone-side apps and file transfer cover it.

## 3.7 If the app is obfuscated

- Class/method names become `a.a.a`, but **string constants survive**. Search
  for UUIDs, `CD`, error messages, and URLs.
- Search `res/values/strings.xml` and `resources.arsc` for SDK names.
- Search for the SDK's package prefix in the manifest and in `META-INF`.
- Compare the app's DEX against a known FitPro version; diffing two versions
  often reveals the protocol class even when names are stripped.

## 3.8 SiFli branch

If Step 1 showed no FitPro-family OTA UUID and Step 3 finds `com.sifli.*`,
`SFBLEService`, `sftool`, or `SF32`:

- The watch is likely SiFli SF32LB-based (common in newer low-cost watches).
- OpenWearOTA 0.0.1a2 cannot flash it. Do not improvise a flash.
- Your deliverable becomes: document the SiFli service UUIDs, the OTA frame
  format, and the handover command, then write a driver (or contribute the
  capture upstream).
- Record the exact classes and methods so the next step is reproducible.

## 3.9 Deliverable checklist

- [ ] Package name, version, APK sha256.
- [ ] Whether `6e400001` is present in the DEX.
- [ ] The RX dispatch class/method and its command table.
- [ ] The packet builder class/method.
- [ ] Any OTA/DFU class, method and UI entry point.
- [ ] Native libraries and the strings that mention OTA/SiFli.
- [ ] A table of "class -> method -> evidence -> meaning".
- [ ] Confirmation (or refutation) of the chip family from Step 1.

Do not proceed to firmware work until this table is complete and the chip
family is confirmed by both the app and the GATT fingerprint.
