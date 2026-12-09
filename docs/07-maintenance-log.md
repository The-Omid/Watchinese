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