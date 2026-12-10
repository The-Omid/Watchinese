# Maintenance log

Every model or maintainer run that successfully changes this repository appends
one entry here, newest first, in the same commit as the change. The entry must
match the `package.json` version. The run must also update
[`skills/watchinese/SKILL.md`](../skills/watchinese/SKILL.md) with any fact that
should survive to the next run.

Entry template:

```markdown
## <version> - <YYYY-MM-DD> - <short title>

- Request: <what was asked>
- Changed: <files>
- Evidence: <test names / live frames / class+method>
- Verified: `npm run check` (N tests) [, live run: <what>]
- Hardware: <watch connected | none>
- Notes: <caveats, follow-ups>
```

---

## 0.12.0 - 2026-12-10 - Zero-dependency phone console, single-file build, multi-watch mode

- Request: run the TUI on an Android phone inside Termux/tmux as a fast,
  zero-dependency build; make the project compatible; add a build command and
  loading instructions. Then: the phone said "no BLE found" - fix it and make
  the phone usable. Also: connect to one or many watches, keep scanning while
  the app is open, auto-add every watch found, and broadcast commands to all.
- Changed: `arrowwatch/tui/lite.py`, `arrowwatch/tui/text.py`,
  `arrowwatch/tui/common.py`, `arrowwatch/tui/app.py`,
  `arrowwatch/tui/screens.py`, `arrowwatch/tui/widgets/keybar.py`,
  `arrowwatch/tui/widgets/status_bar.py`, `arrowwatch/group.py`,
  `arrowwatch/bridge.py`, `arrowwatch/store.py`, `arrowwatch/config.py`,
  `scripts/watchinese.py`, `tools/build_phone.py`, `tools/check_repo.py`,
  `tests/test_lite.py`, `tests/test_build_phone.py`, `tests/test_group.py`,
  `tests/test_bridge.py`, `tests/test_cli.py`, `tests/test_tui.py`,
  `docs/12-android-tmux.md`, `docs/13-multi-watch.md`,
  `docs/11-interface-hooks-and-pc-bridge.md`, `docs/10-console.md`,
  `README.md`, `CHANGELOG.md`, `package.json`, `arrowwatch/__init__.py`,
  `skills/watchinese/SKILL.md`, `docs/07-maintenance-log.md`.
- Evidence: `tests/test_lite.py` (render at 40x14/20x8, event reducer, keys,
  offline NOT SENT `bc0b`, simulated connect/send, replay, escape/UTF-8
  decoder, bridge state mapping, bridge reads/notify/find, a real TCP
  round-trip with a fake bridge server); `tests/test_build_phone.py` (zip
  contents, `--version`, `capabilities --json`, SQLite migration through the
  zipapp); `tests/test_bridge.py` (`read` allowlist rejects 11/200/999, day
  history events, server relay and no-link result); `tests/test_group.py`
  (add/connect, address dedup, NJY advertisement filter, broadcast across two
  fake sessions, blocked 200 before any write, per-watch request failure,
  max cap, removal); `tests/test_tui.py` (multi-mode toggle and context
  keybar).
- Verified: `npm run check` (226 tests, 12 gates); built `dist/watchinese`
  (about 100 KiB) and ran `--version`, `capabilities --json`,
  `replay dist/connect.jsonl`; the multi-watch layer is offline-tested with
  fake sessions, not on hardware. `tests.test_group` + `tests.test_tui`
  (21 tests) also pass explicitly.
- Hardware: none. No watch, no Android device and no PC-bridge LAN session was
  used. The bridge client and server were tested over loopback TCP only.
  Whether one adapter can hold N links, and how the watches behave while being
  scanned and connected, still needs a live two-watch run.
- Notes: Termux exposes no Android BLE API; the phone reaches the watch through
  `watchinese bridge --listen ... --token ...` on the PC, and the bridge `read`
  control is restricted to read-only command ids. The artifact is a zipapp
  (one executable file) that needs Termux's `python` package; it is not a
  native ELF. ECG start/stop remains a PC-side write. Multi-watch mode is
  Textual/PC-side: `m` toggles it, `d` starts/stops the continuous scan, `w`
  switches the selected watch, writes broadcast and reads fan out with
  `replied/total`. SQLite persists the selected watch only because the schema
  has no source column; in-memory logs carry the address. The group never
  bypasses the OTA guard.

## 0.11.0 - 2026-12-10 - PC bridge, read-only vendor firmware check, interface feasibility

- Request: find a way to add new watch interfaces, hooks and PC transfer, and
  use the vendor firmware/store/wallpaper APIs to enable tools such as a
  touchpad, microphone or secondary monitor; implement the safe parts. Also
  expand the in-TUI help so every feature and shortcut is documented.
- Changed: `arrowwatch/bridge.py`, `arrowwatch/cloud.py`, `arrowwatch/probe.py`,
  `arrowwatch/tui/app.py`, `arrowwatch/tui/screens.py`,
  `arrowwatch/tui/common.py`, `arrowwatch/tui/theme.py`,
  `arrowwatch/tui/widgets/keybar.py`, `scripts/watchinese.py`,
  `tools/probe_unknown_service.py`, `tools/check_repo.py`,
  `tests/test_bridge.py`,
  `tests/test_cloud.py`, `tests/test_probe.py`, `tests/test_cli.py`,
  `tests/test_tui.py`, `docs/11-interface-hooks-and-pc-bridge.md`,
  `docs/00-findings.md`, `docs/05-roadmap-and-risks.md`,
  `docs/06-njy-protocol.md`, `docs/09-capabilities.md`, `docs/10-console.md`,
  `README.md`, `AGENTS.md`, `package.json`, `arrowwatch/__init__.py`,
  `CHANGELOG.md`, `skills/watchinese/SKILL.md`,
  `docs/07-maintenance-log.md`.
- Evidence: `UserInfoModel.getDFUVersion` (`cmdID 5305`, `hardwareInfo` format),
  `ParamsRequest.buildParams`, `ApkResultVo`, `DevicePresenter.getDFUInfo`;
  `DlgInstallFota.onDownloadSuccess` -> `RuiYuSdkManage.dfuUpdate` (Realtek
  `RtkDfu`, not NJY frames); `DialListPresenter`/`DialMarkeFragment` ->
  `DlgInstall` -> `PushRyDataHelper` -> `CmdMergeImpl.startSendDial` (cmd 200),
  `sendDialData` (201), `endSendDialData` (202); `CmdConstKt.TP_VERSION` only
  for touch; `AudioCallback` is HTSmart-only; `docs/00` §10 for the unknown
  service.
- Verified: the full offline suite completed earlier in this run (183 tests,
  OK) for the bridge, cloud and probe modules. The final additions (the notify
  loop guard and the TUI help/keybar assertions) could not be re-run because
  the sandbox execution classifier became unavailable; re-run `npm run check`
  before committing.
- Hardware: none. The bridge, update check and probe are static/offline only;
  no notification delivery, button event, HFP profile or unknown-service frame
  was observed on a watch.
- Notes: firmware install uses Realtek DFU and remains blocked; `200/201/202`
  (dial/contact transfer) remain blocked. The vendor "store" is a dial market,
  not a watch-app runtime. Touch coordinates, a BLE mic stream and a display
  stream have no evidence. Next evidence: probe `cc353442`/`c551c36a`, read the
  full `cmd 121` bitmap, and check classic-BT HFP for PC audio.

## 0.10.1 - 2026-12-10 - On-demand health snapshot (cmd 105) and measurement limits

- Request: health values do not calculate/update until the watch's own app is
  opened; make the console refresh them and document why.
- Changed: `arrowwatch/njy.py`, `arrowwatch/commands.py`,
  `scripts/watchinese.py`, `arrowwatch/tui/app.py`,
  `arrowwatch/tui/screens.py`, `docs/06-njy-protocol.md`,
  `docs/09-capabilities.md`, `docs/10-console.md`,
  `tests/data/connect.jsonl`, `tests/test_builders.py`,
  `tests/test_simulator.py`, `tests/test_tui.py`, `package.json`,
  `arrowwatch/__init__.py`, `CHANGELOG.md`, `skills/watchinese/SKILL.md`,
  `docs/07-maintenance-log.md`.
- Evidence: `AppSendCmdToDeviceWrapper.syncHeartRateData` ->
  `commonControlRead(95)`; `syncOxData` -> 96; `syncBloodPressure` -> 107;
  `syncRealTimeHeartRateData` sends `CommCmdUtil` cmd 34 with no NJY branch;
  only `syncRealTimeECG` starts a measurement (`29`). `syncHomeData` ->
  `CmdMergeImpl.syncData` = `commonControlRead(105)`, called from
  `SyncDataCallBack.syncStart`; `ReceiveDataImpl` case 105 parses the combined
  block. `HeartActivity`/`OxgActivity`/`PaActivity` sync history only;
  `EcgActivity` starts cmd 29.
- Verified: `npm run check` (147 tests, 12 gates); offline replay and TUI tests
  consume a synthetic 105 reply.
- Hardware: none; whether a 105 read returns fresh values or the last stored
  snapshot is unverified. HR/SpO2/BP still cannot be started from the phone on
  this firmware.
- Notes: the console now requests 105 after connect and on "Refresh live
  (105)", and shows the combined snapshot. All-day HR (`98`) remains the only
  phone-side setting that may encourage periodic monitoring; its push
  behaviour is not hardware-verified.

## 0.10.0 - 2026-12-10 - Data screens, inspector and headless CLI

- Request: complete the remaining console milestones - core screens
  (notifications/health/activity), settings and cards, inspector/export/replay,
  and the full headless CLI surface from `prompt.md` §4.1.
- Changed: `arrowwatch/tui/app.py`, `arrowwatch/tui/screens.py`,
  `arrowwatch/tui/common.py`, `scripts/watchinese.py`, `tests/test_cli.py`,
  `docs/10-console.md`, `README.md`, `.gitignore`, `package.json`,
  `CHANGELOG.md`, `skills/watchinese/SKILL.md`,
  `docs/07-maintenance-log.md`.
- Evidence: layouts from `docs/06` §11 and `docs/09`; the TUI writes through
  `tui/common.send_packet` -> `Session.write_frame` -> `assert_safe_command`.
- Verified: `npm run check` (146 tests, 12 gates); TUI screens mount at 80x24
  and 120x40, offline sends report "not sent", and the CLI parser/settings
  tests pass.
- Hardware: none; no live run, so the Phase 7 checklist stays unchecked.
- Notes: `settings --set alarm=...` reads the current alarms first and refuses
  to overwrite them if the read fails. `capabilities --fetch` requires `--yes`
  or an interactive confirmation, never sends the MAC, caches the raw reply,
  and labels it unverified. Unimplemented capability rows still have no UI
  send path.

## 0.9.0 - 2026-12-10 - TUI shell

- Request: implement Phase 3 of `prompt.md` - Textual shell, theme, status
  bar, keybar, command palette, help, transitions, `--no-animation`, `--plain`.
- Changed: `arrowwatch/tui/app.py`, `arrowwatch/tui/theme.py`,
  `arrowwatch/tui/widgets/status_bar.py`, `arrowwatch/tui/widgets/keybar.py`,
  `arrowwatch/tui/__init__.py`, `arrowwatch/tui/widgets/__init__.py`,
  `requirements-tui.txt`, `tests/test_tui.py`, `tests/data/connect.jsonl`,
  `scripts/watchinese.py`, `docs/10-console.md`, `README.md`, `package.json`,
  `tools/check_repo.py`, `CHANGELOG.md`, `skills/watchinese/SKILL.md`,
  `docs/07-maintenance-log.md`.
- Evidence: Textual stable APIs (`App`, `Screen`, `Static`, `Binding`,
  `run_test`); themes are class-scoped CSS so they do not depend on the
  Textual theme registry; data screens are explicitly deferred.
- Verified: `npm run check` (146 tests, 12 gates). Textual 8.2.8 was installed
  and the headless TUI tests pass at 80x24 and 120x40.
- Hardware: none.
- Notes: `watchinese` with no subcommand now launches the TUI. Unimplemented
  screens notify which milestone adds them; no fake screen or capability is
  shown. `NO_COLOR`/`TERM=dumb` force plain + reduced motion.

## 0.8.0 - 2026-12-10 - Session, store and offline simulator

- Request: implement Phase 2 of `prompt.md` - connection state machine, write
  queue, SQLite store, JSONL replay and scripted responses.
- Changed: `arrowwatch/session.py`, `arrowwatch/store.py`,
  `arrowwatch/simulator.py`, `arrowwatch/migrations/001_init.sql`,
  `arrowwatch/events.py`, `scripts/watchinese.py`, `docs/10-console.md`,
  `tests/test_session.py`, `tests/test_store.py`, `tests/test_simulator.py`,
  `tests/data/connect.jsonl`, `.gitignore`, `README.md`, `package.json`,
  `tools/check_repo.py`, `CHANGELOG.md`, `skills/watchinese/SKILL.md`,
  `docs/07-maintenance-log.md`.
- Evidence: state machine and handshake order from `ConnectManager`;
  `ReceiveDataImpl` for the decoded pushes; the store schema follows
  `prompt.md` §5.5. Replay is synthetic, no hardware.
- Verified: `npm run check` (146 tests, 12 gates).
- Hardware: none; `watchinese replay tests/data/connect.jsonl` runs with no
  adapter.
- Notes: every write goes through `assert_safe_command` inside
  `Session.write_frame`. Reconnect drops queued writes; it never re-sends
  notifications, alarms, find, QR, or camera commands. CSV/JSON exports redact
  notification text unless `include_content=True`.

## 0.7.0 - 2026-12-10 - Protocol completeness: builders and decoders

- Request: implement Phase 1 of `prompt.md` - every wired builder/decoder with
  a doc citation and a real-byte test.
- Changed: `arrowwatch/njy.py`, `arrowwatch/decoders.py`,
  `arrowwatch/commands.py`, `tests/test_builders.py`, `tests/test_decoders.py`,
  `docs/06-njy-protocol.md`, `docs/09-capabilities.md`, `tools/check_repo.py`,
  `package.json`, `CHANGELOG.md`, `skills/watchinese/SKILL.md`,
  `docs/07-maintenance-log.md`.
- Evidence: `CmdMergeImpl` (`setUnitFormat`, `setHourFormat`, `setLanguage`,
  `setTargetSteps`, `handScreenOn`, `noDisturb`, `setCommonNotify`,
  `setAlarmClock(List)`, `setSynsHeat`, `setRealWeather`, `pushQRCode`,
  `setFemaleHealthCmd`, `handUpPhone`, `setTakePhoto`, `unbind`) and
  `ReceiveDataImpl` cases 72, 74, 75, 79, 80, 81, 90, 92-96, 102, 105, 107,
  108/109, 111, 120-122.
- Verified: `npm run check` (146 tests, 12 gates).
- Hardware: none; offsets are from the decompiled APK, not a live capture.
- Notes: the app's one-byte boolean/position builders conflict with the
  hardware-confirmed cmd 29/103 frames; the captured two-byte forms win. Sleep
  and workout decoders are best-effort because the app subtracts a hard-coded
  28800 s and its sleep aggregation is inconsistent (documented in `docs/06`
  §11). No `200/201/202` builder exists.

## 0.6.0 - 2026-12-10 - Console scaffold: registry, safety, models, config

- Request: build the animated PC console from `prompt.md`, milestone by
  milestone, starting with Phase 0 (scaffold and safety).
- Changed: `arrowwatch/commands.py`, `arrowwatch/models.py`,
  `arrowwatch/events.py`, `arrowwatch/safety.py`, `arrowwatch/config.py`,
  `scripts/watchinese.py`, `tests/test_commands.py`, `tests/test_safety.py`,
  `tests/test_config.py`, `tools/check_repo.py`, `package.json`, `README.md`,
  `CHANGELOG.md`, `skills/watchinese/SKILL.md`, `docs/07-maintenance-log.md`.
- Evidence: `CmdConstKt`, `CmdMergeImpl`, `ReceiveDataImpl`,
  `AppSendCmdToDeviceWrapper` as already recorded in `docs/06` and `docs/09`;
  registry rows carry the same citations.
- Verified: `npm run check` (54 tests, new TUI-free core gate).
- Hardware: none; no BLE commands were sent in this run.
- Notes: `assert_safe_command(200/201/202)` raises `BlockedCommand` before any
  transport. `watchinese scan`/`info` have `--json`; the TUI subcommand still
  reports that it arrives in Phase 3. Writers and the full decoder set are
  intentionally left for the protocol-completeness milestone.

## 0.5.0 - 2026-12-10 - Capability map from the MActive Pro APK

- Request: huge investigation of the MActive Pro APK and watch abilities, with
  a short markdown table of every possible use and its limits, plus a complete
  implementation plan for an animated PC console/client.
- Changed: `docs/09-capabilities.md`, `docs/06-njy-protocol.md`,
  `arrowwatch/njy.py`, `tests/test_njy.py`, `prompt.md`, `README.md`,
  `CHANGELOG.md`, `package.json`, `skills/watchinese/SKILL.md`,
  `docs/07-maintenance-log.md`.
- Evidence: `CmdConstKt`, `CmdMergeImpl` (including unused builders),
  `AppSendCmdToDeviceWrapper`, `ReceiveDataImpl` (exact byte offsets),
  `CallBackManager`, `NJJNoticeService`, `NotificationDataManager`,
  `CallService`, `SmsService`, `DeviceFragment`, `CommonSetPresenter`,
  `CommonSetImpl`, `WeatherUtil`, `SyncQRCodePresenter`, `PushRyDataHelper`,
  `DeviceAdapterBean`, `UserInfoModel.getAdapterDevice`,
  `ParamsRequest`, `FirmWareUpdateActivity`.
- Verified: `npm run check` (31 tests, docs index includes the new report).
- Hardware: none; this run is static APK analysis only.
- Notes: corrected cmd 107 day BP to `[diastolic, systolic]` (live 93 is the
  reverse). The report separates wired commands from constant-only ids and
  blocked `200/201/202` paths. Actual feature flags for `NJ-F3W-2.0.2` come
  from the vendor server (`cmdID 2111`) and were not captured; no network
  request was made to that endpoint.

## 0.4.1 - 2026-12-10 - Separate find-my-watch from notification tests

- Request: `npm run notify` was also playing find-my-watch; make find-watch a
  separate command, fix it, and keep tests reasonable.
- Changed: `scripts/connect_test.py` (`--find` off by default),
  `package.json` (`notify` passes `--no-find`; new `find` script),
  `tests/test_connect_cli.py`, `README.md`, `docs/06-njy-protocol.md`,
  `CHANGELOG.md`, `skills/watchinese/SKILL.md`, `docs/07-maintenance-log.md`.
- Evidence: `connect_test.build_parser()` default; `package.json` scripts;
  find-watch builder `BC 00 02 02 01 01 02` in `make_find_watch`.
- Verified: `npm run check` (30 tests).
- Hardware: none; the BLE scan still returned 0 devices.
- Notes: the interactive `f` key still runs find-watch inside a held session;
  that is manual and explicit. `npm run find` sends no notification.

## 0.4.0 - 2026-12-10 - Notification message ids, custom text, no history sync

- Request: find how to send a notification with custom text, cover the watch's
  "sync messages" behaviour in the connection test, and add an npm shortcut
  that sends a custom message.
- Changed: `arrowwatch/njy.py`, `scripts/connect_test.py`,
  `scripts/step4_njy.py`, `tools/decode_hex.py`, `tests/test_njy.py`,
  `docs/06-njy-protocol.md`, `docs/00-findings.md`, `README.md`,
  `CHANGELOG.md`, `package.json`, `skills/watchinese/SKILL.md`,
  `docs/07-maintenance-log.md`.
- Evidence: `CmdMergeImpl.sendMessage` (payload layout and 120-byte cut),
  `MessageIdImpl.translateMessageId` (app type -> wire id),
  `StringUtils.getIdbyPackageNames_TJ` (package -> app type),
  `NotificationDataManager.SendNotficationDataThread` (one cmd 11 push per
  notification), `SyncDataCallBack.syncRuiYuDevice` (health/sport only, no
  message sync).
- Verified: `npm run check` (25 tests); offline decode of
  `make_notification(10, "Alice", "Hello 👋")` gives `msg_id` 11,
  `checksum_ok=True`, title `Alice: `, content `Hello 👋`.
- Hardware: none during this run; a 6 s BLE scan returned 0 devices, so no
  live frame was captured.
- Notes: the app cuts content at raw byte 120; the builder cuts at a UTF-8
  boundary. Blank bodies and payloads over 255 bytes raise `ValueError`. The
  watch's "sync messages" action has no command in MActive Pro 1.4.0's NJY
  branch; only live cmd 11 pushes fill its message list.

## 0.3.0 - 2026-12-10 - Repository skill, self-check gate, maintenance log

- Request: add a repo skill for fix/update/improve requests, reference it in
  docs, keep the script maintainable, and record successful runs.
- Changed: `skills/watchinese/SKILL.md`, `AGENTS.md`, `tools/check_repo.py`,
  `docs/07-maintenance-log.md`, `docs/08-developing.md`, `README.md`,
  `CHANGELOG.md`, `package.json`, `.gitignore`.
- Evidence: `tools/check_repo.py` gates mirror the rules in the skill;
  doc-index check enforces README links to every `docs/*.md`; skill-contract
  check enforces the Step 6b self-update section and the AGENTS.md reference.
- Verified: `npm run check` (19 tests, 11 gates).
- Hardware: none (tooling and docs only).
- Notes: skill moved from `.kilo/` to `skills/watchinese/` so all agents read it
  via `AGENTS.md`; no `.kilo/` directory is created. New gate must stay in sync
  with `REQUIRED_FILES`.

## 0.2.0 - 2026-12-10 - AR415PRO NJY protocol and connect toolkit

- Request: identify the Arrow watch, connect, send a visible sign, log packets,
  and package the repo.
- Changed: `arrowwatch/njy.py`, `scripts/connect_test.py`,
  `scripts/step4_njy.py`, `tools/probe_gatt.py`, `tools/raw_exchange.py`,
  `tools/decode_hex.py`, `arrowwatch/chipdetect.py`, `scripts/step1_identify.py`,
  `docs/00-findings.md`, `docs/06-njy-protocol.md`, `README.md`, `LICENSE`,
  `CHANGELOG.md`, `package.json`, `.gitattributes`.
- Evidence: live frames against `24:06:11:50:01:A7`:
  `BC 3E 01 01 00 00 -> BC 3E 03 0C "NJ-F3W-2.0.2" B2`,
  `BC 48 01 01 00 00 -> BC 48 03 05 <battery>`,
  `BC 1D 02 02 01 01 02 -> BC 78 03 02 ...`.
  App source: `com.example.blesdk.protocol.cmd.ruiyu.cmd.CmdMergeImpl`,
  `CmdConstKt`, `ReceiveDataImpl`, `ConnectManager`.
- Verified: `npm run test` (19 tests), live connect with `RX > 0` and replies
  `firmware`, `product`, `device_fun`, `sleep`.
- Hardware: AR415PRO `NJ-F3W-2.0.2`, product `F3W`.
- Notes: find-watch alert is the visible sign; vibration-only did not register.
  OTA `cmd 200/201/202` not implemented.

## 0.1.0 - 2026-12-09 - FitPro research toolkit

- Request: initial BLE identification, sniffing guide, APK reversing guide, and
  a FitPro client for the "Arrow" watch.
- Changed: `arrowwatch/fitpro.py`, `arrowwatch/client.py`,
  `arrowwatch/scanner.py`, `arrowwatch/chipdetect.py`, `scripts/step1_identify.py`,
  `scripts/step4_client.py`, `tools/decode_hex.py`, `docs/00` through `docs/05`,
  `tests/test_codec.py`.
- Evidence: Gadgetbridge `FitProConstants.java` / `FitProDeviceSupport.java`;
  OpenWearOTA 0.0.1a2 `detect.py`; unit tests on captured frames.
- Verified: `python -m unittest discover -s tests` (10 tests).
- Hardware: none at first; later hardware showed the AR415PRO is not FitPro.
- Notes: FitPro code retained as a reference for other watches; see the
  correction in `docs/00-findings.md`.