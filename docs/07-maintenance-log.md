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