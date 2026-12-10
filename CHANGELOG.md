# Changelog

All notable changes to this project are documented here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Planned
- Sleep and sport payload decoders (`cmd 79`, `75`, `81`).
- Battery voltage decoding and device-function field mapping (`cmd 121`).
- Real-time HR/SpO2/BP capture once the watch-side measurement trigger is mapped.
- OTA (`cmd 200/201/202`) format analysis, read-only first.

## [0.6.0] - 2026-12-10

### Added
- Console scaffold: `arrowwatch/commands.py` (single command registry with
  category, control, capability and evidence per row), `arrowwatch/models.py`
  (typed device/health/activity/card records), `arrowwatch/events.py` (typed
  session events), `arrowwatch/safety.py` (central OTA guard + redaction), and
  `arrowwatch/config.py` (`watchinese.toml`, safe defaults).
- `scripts/watchinese.py` with `scan` and `info`, both with `--json`; the
  entry point imports bleak lazily and works without Textual installed.
- `npm run watchinese`, `watchinese:scan`, `watchinese:info`.
- `tools/check_repo.py` gates: `prompt.md` and the console entry point are
  required, and the core package (excluding `arrowwatch/tui/`) may not import
  Textual.
- Tests: registry invariants, the OTA guard, redaction, and TOML config
  parsing/refusal of `auto_find_watch`.

### Notes
- `assert_safe_command(200/201/202)` raises `BlockedCommand`; the registry
  marks the same ids `blocked` with no builder or decoder.
- Builders for the remaining wired writes and the full decoder set land in the
  protocol-completeness milestone.

## [0.5.0] - 2026-12-10

### Added
- `docs/09-capabilities.md`: one evidence-based table of every NJY capability
  found in MActive Pro 1.4.0 - health sensors, notifications/calls, reminders,
  alarms, QR cards, weather, interaction commands, dial/contact/firmware paths,
  and the limits of each.
- The report records which `IAppSendCmdToDeviceWrapper` methods have no NJY
  branch, which commands are constant-only, and that `DeviceAdapterBean`
  feature flags are fetched from the vendor server by firmware/hardware info.
- Deeper pass adds exact payload layouts (alarms, reminders, config, combined
  live block, sleep/steps/sport history, dial chunks), a watch -> phone event
  map, the server capability request shape (`cmdID 2111`), and the app's
  unused test builders and NJY gaps.
- `prompt.md`: complete implementation prompt/plan for the animated PC console,
  reusable protocol client, SQLite store, simulator/replay mode, safety guard,
  test plan, and phased milestones.

### Fixed
- Blood-pressure day history (`cmd 107`) is decoded as `[diastolic, systolic]`,
  matching `ReceiveDataImpl` case 107. Live `cmd 93` is `[systolic,
  diastolic]`; the two are not the same order.

## [0.4.1] - 2026-12-10

### Fixed
- `npm run notify` and the default connection test no longer play the
  find-watch alert. `connect_test.py --find` now defaults to off, so a message
  or connection test has no disruptive side effect.
- Find-my-watch is its own `npm run find` command
  (`--find --no-notify-connected`), separate from notification and connection
  tests.

### Added
- `tests/test_connect_cli.py`: locks the opt-in `--find` default and the
  separation between the `notify` and `find` npm scripts.

## [0.4.0] - 2026-12-10

### Added
- `njy.translate_message_id` and `MESSAGE_ID_MAP`: app message type -> wire
  msg id, copied from `MessageIdImpl.translateMessageId`.
- `njy.truncate_utf8`: UTF-8-safe 120-byte content cut for notifications.
- Notification decoding in `njy.decode` (`msg_id`, `title`, `content`), so a
  cmd 11 frame can be verified with `tools/decode_hex.py`.
- `scripts/connect_test.py --title`, plus `--msg-id` help for the app message
  types. `scripts/step4_njy.py` prints the exact notification frame.
- `npm run notify`: a 15 s connect that sends the custom text
  `Hello from Watchinese` as an SMS-type notification (`--msg-id 3`).
- `tools/decode_hex.py` switches stdout/stderr to UTF-8 on Windows, so a
  notification body with emoji or CJK text decodes without a cp1252 crash.

### Changed
- `make_notification` / `NjyClient.send_notification` now take an **app**
  message type and translate it, matching the app, instead of writing the byte
  verbatim. Use `translate=False` for a captured wire id.
- Default notification type is 3 (SMS) in both CLIs; `--msg-id 1` is an
  in-call message, not SMS.
- Content is truncated at a UTF-8 character boundary rather than mid-character.
  Payloads over 255 bytes and blank bodies raise `ValueError` (the app drops
  the latter).

### Documented
- `docs/06-njy-protocol.md`: message-id mapping, blank-content drop, and the
  finding that the NJY branch has no notification-history sync command;
  `SyncDataCallBack` only pulls health/sport history.

## [0.3.0] - 2026-12-10

### Added
- Repository skill `skills/watchinese/SKILL.md`: rules for fix, update,
  refactor, and feature requests, including the no-OTA gate, the verification
  matrix, and the per-run skill/maintenance-log contract.
- `AGENTS.md` as the agent entry point, pointing at the skill and the run
  contract.
- `tools/check_repo.py` and `npm run check`: compile, tests, required files, doc
  index, version sync, tracked-artifact, gitignore, and skill-contract gates.
- `docs/07-maintenance-log.md`: append-only log, one entry per successful run.
- `docs/08-developing.md`: human-readable development guide.

### Changed
- `package.json` version bumped to `0.3.0` with a `check` script.
- `README.md` documents the development rules, the skill, and the new docs.
- Skill lives at `skills/watchinese/` (no `.kilo/` directory), so every agent
  reaches it through `AGENTS.md`.
- The run contract now requires a skill update on every successful attempt or
  important fact.

## [0.2.0] - 2026-12-10

### Added
- Hardware identification of the Arrow **AR415PRO**: `NJ-F3W-2.0.2`,
  product `F3W`, UI `U5B_1.5`.
- NJY/RuiYu protocol implementation in `arrowwatch/njy.py`: `0xBC` framing,
  checksums, assembler, command map, decoders, and client.
- `scripts/step4_njy.py` for device info, battery, time sync, phone type,
  history reads, notifications, and the `cmd 29` measurement trigger.
- `scripts/connect_test.py`: auto-connect, full MActive Pro handshake, packet
  accounting (`TX[n]`/`RX[n]`), reply tracking, "Connected" notification,
  find-watch alert, interactive key commands, and JSON summary.
- `tools/probe_gatt.py` (read-only GATT inspection) and
  `tools/raw_exchange.py` (one-shot hex write/replay).
- `tools/decode_hex.py` auto-detects FitPro (`0xCD`) vs NJY (`0xBC`).
- `docs/06-njy-protocol.md` with confirmed exchanges and command map.
- `package.json` npm scripts, `LICENSE` (MIT), and this changelog.

### Changed
- `scripts/step1_identify.py` now reports NJY and ambiguous fingerprints
  (`njy, jieli`) using advertised data.
- BLE API updated for bleak 3.1 (`disconnected_callback` constructor argument).
- CLI entry points moved to `scripts/`.
- Project documentation rewritten around the verified AR415PRO target.

### Fixed
- FitPro-only identification falsely implied the AR415PRO used FitPro; the
  watch uses MActive Pro / NJY instead.
- JieLi RCSP fingerprint is reported as a candidate, not proof, when the NJY
  service is also present.
- Windows disconnect handling in both clients.

## [0.1.0] - 2026-12-09

### Added
- Initial FitPro research toolkit: `arrowwatch/fitpro.py` (`0xCD` codec),
  `arrowwatch/client.py`, `arrowwatch/scanner.py`, `arrowwatch/chipdetect.py`.
- `scripts/step1_identify.py` (scan, GATT dump, OpenWearOTA chip fingerprint).
- `scripts/step4_client.py` (FitPro init, heart-rate request, notification).
- `tools/decode_hex.py` for FitPro frame dumps.
- Documentation for identification, nRF Connect / HCI snooping, jadx reversing,
  the FitPro protocol, and the firmware risk gates.
- Unit tests for the FitPro codec, ACK, assembler, notifications, and time sync.

### Notes
- `gadgetbridge-tools` and the unqualified `RyzeWaveWatch` repository from the
  original brief do not resolve; Gadgetbridge source and
  `davidbuzz/RyzeWaveWatch` were used instead.