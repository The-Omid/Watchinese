# Step 5 - Advanced roadmap and brick-risk gates

Read this before touching firmware. The earlier steps only use normal app
commands. This document is the boundary between "talking to the watch" and
"rewriting it".

## Risk ladder

| Stage | Goal | Risk | Reversible? | Gate |
|---|---|---|---|---|
| 1 | Init + heart rate | Low | Yes (reboot) | None |
| 2 | Phone -> watch notifications | Low | Yes | None |
| 3 | Steps/sleep/activity sync | Low | Yes | None |
| 4 | Microphone / audio | Medium-high | Data/privacy, not brick | Legal + feasibility review |
| 5 | Custom watchface / resources | Medium | Usually yes via OTA | Confirm model + resource format |
| 6 | Custom firmware | **High - can brick** | No guarantee | Full checklist + explicit written confirmation |

A reboot fixes stages 1-3. Nothing fixes a bad bootloader except SWD/UART pads.

> **Update 2026-12-10 (static evidence):** the NJY branch's app does not send
> firmware through the `0xBC` frames. `DlgInstallFota` gives the image to the
> Realtek DFU SDK (`RuiYuSdkManage` -> `RtkDfu`), and the update metadata comes
> from `cmdID 5305`. That is evidence for a Realtek-family update path, not a
> confirmed chip or a safe flashing route. Nothing here is implemented; the
> no-OTA gate stays absolute. See `docs/00` §11 and `docs/06` §8a.

---

## Stage 1-3 - normal protocol (safe)

Already implemented in `scripts/step4_client.py`:

- Init sequence, time sync, language.
- On-demand heart rate + ACK.
- Notification message.

Next additions are mechanical: capture the app doing the operation, add the
group/command to `fitpro.py`, decode the response, verify. Keep the init
sequence exactly as Gadgetbridge does; it exists to stop the watch from
dropping the link or draining the battery.

Success criteria: 60 s of HR without a disconnect, notification appears on the
watch, and the JSONL log decodes correctly.

---

## Stage 4 - microphone

Be pessimistic until the app proves otherwise.

1. **Feasibility first.** Search the decompiled app for `AudioRecord`,
   `MediaRecorder`, `BluetoothHeadset`, `SCO`, `HFP`, `LE Audio`,
   `startRecording`, `opus`, `adpcm`. There are three very different designs:
   - recording on the watch and transferring a file later;
   - a phone-call audio path (HFP/SCO or LE Audio), not a data characteristic;
   - a proprietary streaming characteristic.
   Only the third is a BLE "sensor" you can read with `bleak`.
2. **Bandwidth reality.** FitPro UART is a small-payload characteristic.
   Raw PCM at 8 kHz/16-bit is 16 kB/s, far above practical throughput on these
   links. Expect compressed frames (ADPCM/Opus) or short clips, if anything.
3. **Legal/ethical.** Recording people without consent is illegal in many
   jurisdictions. Do not build a covert recorder. Test only with consenting
   adults and no bystanders.
4. **Hardware.** The mic may be wired only to the call DSP and never exposed to
   the BLE stack. If the app has no streaming code, stop; there is nothing to
   reverse.

Deliverable: a clear "streaming exists / does not exist" answer with the class
and method evidence. Do not spend weeks on a capability the hardware lacks.

On the AR415PRO specifically: the `0000ae00` service is a JieLi RCSP
fingerprint, which is the kind of chip used for call audio. If the microphone
is real, it is more likely exposed over classic Bluetooth (HFP/SCO/SPP) than
over the NJY BLE channel. Check the phone's Bluetooth profile list for the
watch before spending time on BLE audio.

---

## Stage 5 - custom watchface / resources

Most FitPro watches accept a resource partition (watchface images, fonts)
separately from the application firmware.

- Capture the app's watchface upload (Step 2). It is usually a different
  command group or a separate service than firmware OTA.
- The image format is often a raw/RLE bitmap with a small header; the app
  contains the encoder. Extract it from the APK and reproduce it.
- Risk: a malformed resource can make the watch boot-loop into a blank face.
  Most devices keep a default face and recover on the next OTA; some do not.
- Keep the original resource file from the vendor app as the rollback.

Gate before writing: model confirmed, resource format confirmed, original file
saved, and the watch is above 50% battery.

---

## Stage 6 - custom firmware

This is the only stage that can permanently brick the watch unless you can
solder to the SWD/UART pads.

### Hard prerequisites (all must be true)

- [ ] Step 1 done on this exact watch: GATT dump saved, OTA service and chip
      family identified.
- [ ] Step 3 done: the app's OTA class and frame format documented.
- [ ] The chip family is supported by your flashing tool. OpenWearOTA 0.0.1a2
      supports SHB/SLB, PhyPlus, Telink, JieLi, Beken, RealSil (transfer),
      OnMicro (detection/best-effort only). **It has no SiFli or NJY driver.**
      The AR415PRO is NJY/RuiYu, so OpenWearOTA cannot flash it.
- [ ] The firmware image was built with the SDK for **that exact chip and
      product id**, not merely "a FitPro watch".
- [ ] The image is not AES-secured (`hexe16` in the name). OpenWearOTA cannot
      flash those without the per-product key.
- [ ] You have the vendor's original OTA/firmware file, or a full flash dump,
      as a recovery image.
- [ ] Power is stable: watch above 50%, laptop on mains, BLE adapter close.
- [ ] You accept that a failed flash may require opening the watch and using
      SWD/UART, and that this may be impossible on your unit.
- [ ] You have read the confirmation gate below.

### OpenWearOTA usage

```powershell
python -m pip install openwearota

# Identify only. This is the safest command.
openwearota scan

# Detect + flash. Read its warning; it cannot verify that the file matches
# your chip. Do not use -y until you have done a dry run on a sacrificial unit.
openwearota flash AA:BB:CC:DD:EE:FF firmware.bin

# Only after custom UART firmware is installed:
openwearota uart AA:BB:CC:DD:EE:FF
```

`openwearota` prints the detected family and, for SHB OTA, the mode
(`SHB_APP`, `SHB_OTA`, `SLB_UPGRADE`). If it says `SHB_APP`, the watch is in
normal mode and must be handed over to the bootloader first; do not force a
flash from app mode.

### Why "it detected FitPro" is not enough

The same FitPro app drives at least seven silicon families. The app protocol
being identical says nothing about the flash layout. Flashing a PhyPlus image
to a Telink watch, or a different product id to the same chip, is the classic
brick. OpenWearOTA itself warns that it cannot verify the image.

### Recovery expectations

| Failure | Recovery |
|---|---|
| OTA rejected (product id/CRC) | Watch unchanged; fix the image. |
| Power loss mid-flash | Bootloader may still accept a retry. Do not reboot repeatedly. |
| Bootloader erased / bad image | Usually needs SWD/UART pads; sometimes a boot pin combination. Not guaranteed. |
| AES-secured image | Not flashable without the key. Stop. |
| SiFli watch | No OpenWearOTA driver. Do not attempt. |

### Confirmation gate

Before any write, you (the owner) must state, in your own words:

```
I CONFIRM FLASH <watch address> <chip family> <firmware file> <sha256>
```

and confirm that:

1. the chip family was confirmed by both GATT and the app;
2. the firmware was built for this product id;
3. a recovery image exists;
4. you accept the brick risk and have a hardware recovery plan.

This workspace does not automate firmware writes. The gate is deliberately
manual because the failure is physical and often irreversible.

---

## Recommended order

1. Finish Stage 1-3 and keep logs for a week.
2. Answer the microphone feasibility question from the APK (cheap, no risk).
3. Capture a real OTA from the vendor app into `captures/` before you need it.
4. Only then consider Stage 5, and only with a recovery image.
5. Stage 6 last, on a second unit if possible.

## What to document at each stage

- Date, watch model, firmware version, app version.
- GATT dump and chip verdict.
- Raw frames and decoded fields.
- What worked, what did not, and the exact command that changed behavior.
- For any write: the pre-write backup, sha256 of the image, and the result.
