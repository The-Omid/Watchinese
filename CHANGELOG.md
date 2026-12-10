# Changelog

All notable changes to this project are documented here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Planned
- Sleep and sport payload decoders (`cmd 79`, `75`, `81`).
- Battery voltage decoding and device-function field mapping (`cmd 121`).
- Real-time HR/SpO2/BP capture once the watch-side measurement trigger is mapped.
- Dial/contact (`cmd 200/201/202`) format analysis, read-only first.

## [0.12.0] - 2026-12-10

### Added
- `arrowwatch/tui/lite.py`: stdlib-only ASCII console (`watchinese tui --lite`)
  for Termux/Android tmux and minimal terminals. Dashboard, notifications,
  health, inspector, replay, help and the blocked-command screen; no Textual,
  no curses, no bleak imports at module scope. Keys use `termios` (POSIX) or
  `msvcrt` (Windows), output is width-aware and reflows down to 20x8.
- `arrowwatch/tui/text.py`: shared display-width `clip`/`pad`, `short` and
  `bars` helpers; `tui/common.py` now re-exports them for the Textual screens.
- `tools/build_phone.py` + `npm run build` / `build:phone`: build
  `dist/watchinese`, a single-file zipapp with zero pip dependencies, and
  verify it by running `--version`, `capabilities --json` and a real SQLite
  migration. The demo capture is copied to `dist/connect.jsonl`.
- Phone-to-PC bridge client in the lite console:
  `watchinese tui --lite --bridge HOST:PORT --bridge-token TOKEN` (or
  `[ui] bridge` / `bridge_token` in `watchinese.toml`). The phone receives live
  events, sends notifications and find-watch, and runs read-only reads, so a
  real watch works from Termux even though Android exposes no BLE API.
- Bridge control protocol: read-only `read` commands (limited to
  `bridge.READ_ONLY_COMMANDS`), plus `health.heart_rate_day`,
  `health.spo2_day` and `health.blood_pressure_day` events with decoded
  samples.
- `docs/12-android-tmux.md`: Termux install, build/copy, tmux setup, the PC
  bridge workflow ("no BLE found" explained), keys, troubleshooting and the BLE
  limitation. `docs/11` documents the `read` control and the phone example.
- `watchinese tui` now falls back to the lite console in an interactive
  terminal when Textual is missing; it still refuses in non-interactive
  shells so scripts cannot hang.
- `arrowwatch/group.py`: multi-watch orchestration with one session/bus per
  watch, address dedup, NJY advertisement filtering, open-ended auto-add
  scanning, per-watch broadcast results and read fan-out.
- TUI multi-watch mode: `m` toggles it, `d` starts/stops the continuous scan,
  `w` selects the next watch, the dashboard lists targets, and writes/reads
  broadcast to every ready watch. `tui --many`, `--scan-interval` and
  `--max-watches` start it from the CLI.
- `watchinese group`: headless multi-watch scan/connect with optional
  `--notify`, `--find` and `--poll`, plus `--json`/`--once`.
- `docs/13-multi-watch.md`: usage, architecture, safety and limits.

### Changed
- `arrowwatch/store.py` reads migrations from the package through
  `importlib.resources` when `arrowwatch/` is not on disk, so the zipapp can
  migrate SQLite.
- `scripts/watchinese.py` only inserts the repo root into `sys.path` in the
  source layout, so the same file works as the zipapp's `__main__.py`.
- `tests/test_lite.py`, `tests/test_bridge.py`, `tests/test_build_phone.py` and
  a `--lite` parser test cover rendering, keys, the offline/not-sent path,
  simulated send, replay, the key decoder, the bridge client (including a real
  TCP round-trip), the read-only control allowlist and the built artifact.

### Notes
- The phone build is offline-capable by necessity: Android/Termux exposes no
  BLE API, so live `bleak` reads stay on a PC. The bridge is the supported
  remote path; the lite console never invents a hardware result, and every
  write still passes `safety.assert_safe_command`.
- Bridge reads are read-only and token-protected on non-loopback listeners, but
  the token travels in clear text: use a trusted LAN or an SSH tunnel.
- The artifact is a zipapp (one executable file) and needs Termux's `python`
  package. It is not a native ELF and no firmware path was added.
- Multi-watch is offline-tested with fake sessions only. No two-watch hardware
  run exists, so adapter connection limits and scan-while-connected behavior
  remain unverified. SQLite persists the selected watch only because the schema
  has no source column.

## [0.11.0] - 2026-12-10

### Added
- `arrowwatch/bridge.py`: confirmed watch events (camera/find-phone buttons,
  call control, HR/BP/SpO2/ECG, 105 snapshot, battery, device reads) become
  stable JSON events; JSON hook rules support `log`, `notify`, `webhook` and
  shell-free `exec`; a loopback JSON-lines control socket accepts `ping`,
  `status`, `notify` and opt-in `find`.
- `watchinese bridge [--listen HOST:PORT] [--rules FILE] [--replay FILE]`:
  live or offline PC event stream and hook runner.
- `arrowwatch/cloud.py` + `watchinese update-check`: read-only vendor firmware
  metadata query (`cmdID 5305`) that reports `updateFlag`/`url`/`appVersion`
  without downloading or sending anything to the watch. Opt-in only, no MAC.
- `arrowwatch/probe.py` + `tools/probe_unknown_service.py`: read-only probe for
  `cc353442-...` / `c551c36a-...` and other unidentified GATT services.
- `docs/11-interface-hooks-and-pc-bridge.md`: feasibility matrix for the
  watch-app store, touchpad, microphone and secondary-monitor ideas.
- Expanded TUI help (`?`) into a scrollable full reference: every global key,
  per-screen fields/buttons, startup flags, headless commands, safety and
  limits. The bottom keybar is now context-aware, and `i` refreshes device info
  (battery/firmware/product/config) from the dashboard.

### Changed
- Corrected the firmware-update path: for the NJY branch the app hands the
  image to the Realtek DFU SDK (`RuiYuSdkManage`/`RtkDfu`), not to the NJY
  `0xBC` frames. `cmd 200/201/202` are the dial/contact transfer.
- `docs/06`, `docs/09`, `README.md`, `docs/10` and the repo skill now state
  that the vendor "store" is a dial/face market, not a generic watch-app store,
  and that no touch/audio/display stream exists on this branch.

### Notes
- No watch was connected; the bridge, update check and probe are covered by
  offline unit tests. The final TUI help/keybar edits could not be re-run after
  the sandbox execution classifier became unavailable, so run `npm run check`
  before committing. `cmd 200/201/202`, firmware downloads and flashing remain
  blocked. The unknown service is still unverified.

## [0.10.1] - 2026-12-10

### Added
- Cmd 105 is now requestable: `njy.make_sync_request()` sends the app's
  `syncHomeData` read, and `health`/the TUI dashboard request it after connect.
  The Health screen has "Refresh live (105)".
- CLI `health` prints the combined 105 block (HR, SpO2, BP, steps) when the
  watch answers.
- TUI health values update from a 105 snapshot as well as pushes.

### Changed
- Registry: cmd 105 is `wired` with a builder, not push-only.
- Documentation records why live HR/SpO2/BP need the watch app: for NJY,
  `syncHeartRateData`/`syncOxData`/`syncBloodPressure` read `95/96/107`, and
  `syncRealTimeHeartRateData` has no NJY branch. Only ECG (`29`) can be
  started from the phone. Cmd 105 is a snapshot request, not a measurement.
- Health screen hint and `docs/06`/`docs/09` now state this explicitly.

### Notes
- Whether a 105 read returns fresh measurements or the last stored/home block
  is **not hardware-verified**; no watch was attached.

## [0.10.0] - 2026-12-10

### Added
- Boot splash (skipped with `--no-animation`), a handshake result summary on
  the dashboard, and the exact find-watch frame hex in the toast.
- Interactive `d` scan/connect when no address is configured; `tui --script`
  (capture as scripted replies) and `--fixed-clock` (deterministic snapshots).
- TUI data screens: notifications composer with byte counter/frame preview and
  session history; health live/Today/ECG views; activity steps/sleep/sport/
  workouts; settings (time, units, 12/24h, temp, language, step goal, wrist,
  DND, reminders, all-day HR, four alarm slots); cards (QR/receipt, weather,
  women's health); protocol inspector with filter/export/safe replay; replay
  screen that publishes decoded frames onto the real event bus.
- Headless CLI: `notify`, `health`, `activity` (`--csv`), `settings`
  (`--show`/`--set KEY=VALUE`), `cards qr|weather|women`, `find`, `inspect`,
  `store prune`, and `capabilities` (local registry by default; `--fetch` is
  an explicit, confirmed vendor POST that never sends the watch address).
- TUI persistence: frames and sent notifications go to `watchinese.db` when a
  store is open; exports redact notification text unless opted in.
- `tests/test_cli.py`: parser coverage, settings-frame golden checks, alarm
  parsing and activity flattening.

### Changed
- Settings `alarm=` reads the watch's current four slots and updates only the
  requested slot; it refuses to write if the current slots cannot be read.
- `watchinese.db*` is gitignored; `captures/` remains the only generated
  output directory.

### Notes
- No watch was attached in this run. The TUI headless tests skip when Textual
  is absent; the screens are not hardware-validated. Sleep/workout offsets
  remain best-effort until Phase 7.

## [0.9.0] - 2026-12-10

### Added
- Optional Textual console (`requirements-tui.txt`, `arrowwatch/tui/`): shell
  with an always-visible status bar (link, watch, battery meter, firmware,
  TX/RX, clock, SAFE/SIMULATED badge), keybar, dashboard, help, blocked screen,
  Textual command palette (`Ctrl+P`), and four themes (`watchinese-neon`,
  `watchinese-dark`, `watchinese-light`, `mono`).
- `watchinese tui [--simulate FILE] [--theme NAME] [--no-animation] [--plain]`;
  `watchinese` with no subcommand now launches the TUI.
- Reduced motion via `--no-animation`, `--plain`, `NO_COLOR` and `TERM=dumb`;
  ASCII glyphs in plain mode.
- `python scripts/watchinese.py tui --simulate tests/data/connect.jsonl` runs
  the handshake offline through `ReplayTransport`.
- `tests/test_tui.py`: theme CSS checks always run; headless `App.run_test()`
  tests skip cleanly when Textual is not installed.

### Changed
- `requirements-tui.txt` documents Textual as the only optional dependency;
  `arrowwatch/` outside `tui/` still imports without it (gate enforced).
- `tests/data/connect.jsonl` now also answers the config (`102`) and sleep
  (`79`) handshake steps.

## [0.8.0] - 2026-12-10

### Added
- `arrowwatch/session.py`: `DISCONNECTED -> CONNECTING -> SUBSCRIBING ->
  HANDSHAKING -> READY` with `DEGRADED`/`RECONNECTING`/`CLOSING`, a single
  write queue with pacing, per-request timeouts, event-bus publication,
  handshake step results, and a `BleTransport`. Link loss drops queued writes
  so notifications/alarms/find are never replayed automatically.
- `arrowwatch/store.py` + `arrowwatch/migrations/001_init.sql`: SQLite schema
  (`frames`, `health`, `sleep`, `steps`, `workouts`, `notifications`,
  `settings`, `schema_version`), inserts, settings, JSON/CSV export with
  redaction, and `prune`.
- `arrowwatch/simulator.py`: JSONL capture loader/writer, `ReplayTransport`
  with scripted responses, `replay_events()`, and `FixedClock`.
- `watchinese replay FILE [--json]`; `tests/data/connect.jsonl` is a tiny
  synthetic capture for offline checks.
- Tests: session state/handshake/timeout/blocked/reconnect, store schema and
  exports, simulator determinism and scripted handshake.
- `docs/10-console.md`: architecture, state machine, store and simulator.

### Changed
- `check_repo.py` allows small synthetic `tests/data/*.jsonl` captures and
  requires the session/store/simulator/migration files.
- `.gitignore` exempts `tests/data/*.jsonl` (generated captures stay ignored).

## [0.7.0] - 2026-12-10

### Added
- `arrowwatch/decoders.py`: pure decoders for notifications, versions, battery
  voltage/status, live HR/BP/SpO2/ECG, the 48-slot day histories, hourly steps
  (`74`), seven-day sport (`75`), sleep (`79`), workouts (`80`), live sport
  (`81`), combined live data (`105`), device config (`102`), alarms (`90`),
  QR acks, watch MAC (`122`) and the two mapped `121` bytes.
- Wire builders in `arrowwatch/njy.py`: units (`66`), time mode (`68`), temp
  unit (`69`), language (`70`), step goal (`73`), raise wrist (`84`), DND
  (`85`), reminders (`86/87`), four-slot alarms (`90`), all-day flag (`98`),
  weather (`83`), QR/receipt cards (`108/109`), women's health (`110`),
  phone control (`111`), camera (`100`) and unbind (`112`).
- `tests/test_builders.py`: golden frames for every new builder (including the
  documented find/ECG/phone-type frames).
- `tests/test_decoders.py`: golden decoded dicts with decompiled offsets.

### Changed
- `njy.decode` now delegates to `arrowwatch/decoders.py`; `_day_samples` stays
  as a compatibility wrapper.
- Cmd 107 samples are stored only when **both** diastolic and systolic are
  non-zero, matching `ReceiveDataImpl` case 107.
- `docs/06` §11 records every builder payload and decoder offset; `docs/09`
  records the Phase 1 coverage and the two hardware caveats.

### Notes
- Sleep/workout timestamps include the app's hard-coded 28800 s (UTC+8)
  subtraction and have not been checked against a live capture.
- Commands `200/201/202` still have no builder; the registry marks them
  `blocked` and `safety.assert_safe_command` rejects them.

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