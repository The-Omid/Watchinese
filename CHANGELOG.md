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