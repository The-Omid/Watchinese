# AGENTS.md

Instructions for any AI agent or human working in this repository. This file is
the entry point; the authoritative rules live in the repo skill.

## Read first

1. **[`skills/watchinese/SKILL.md`](skills/watchinese/SKILL.md)** - the repo
   skill. It applies to every fix, update, improvement, refactor, feature, or
   documentation request. Load and follow it before changing anything.
2. [`docs/06-njy-protocol.md`](docs/06-njy-protocol.md) - the verified protocol.
3. [`docs/00-findings.md`](docs/00-findings.md) - verified vs. assumed.
4. [`docs/05-roadmap-and-risks.md`](docs/05-roadmap-and-risks.md) - safety gates.
5. [`docs/11-interface-hooks-and-pc-bridge.md`](docs/11-interface-hooks-and-pc-bridge.md)
   - why there is no watch-app runtime or touch/audio/display stream, and what
   the PC bridge does expose.
6. [`docs/13-multi-watch.md`](docs/13-multi-watch.md) - multi-watch scanning,
   broadcast/fan-out and the per-watch safety limits.

## What this repo is

An open-source BLE research toolkit for the **Arrow AR415PRO** smartwatch
(NJY / RuiYu protocol, `0xBC` frames). Research uses BLE and static APK analysis
only. **No ADB. No root.** Firmware flashing is not implemented and is refused
by policy.

## Hard rules

- **Evidence over memory.** Every protocol claim must trace to a capture, a
  decompiled class, or a live run. Otherwise mark it unverified.
- **No OTA.** Never send `cmd 200`, `201`, or `202`. See
  [`docs/05-roadmap-and-risks.md`](docs/05-roadmap-and-risks.md).
- **No fabricated hardware results.** If no watch is connected, say so.
- **Keep the tree clean.** `apk/`, `jadx_*/`, and `captures/*` stay untracked.

## The run contract

Every successful run, in one commit:

1. makes the minimal change,
2. adds or updates a test with real bytes,
3. updates the owning doc,
4. adds a [`CHANGELOG.md`](CHANGELOG.md) entry under the `package.json` version,
5. appends one entry to
   [`docs/07-maintenance-log.md`](docs/07-maintenance-log.md),
6. **updates [`skills/watchinese/SKILL.md`](skills/watchinese/SKILL.md)** with
   any new command, corrected offset, new tool, new gate, or new trap,
7. passes `npm run check`.

Step 6 is how the skill stays current: each important fact discovered by a run
is written back into the skill so the next agent starts from it.

## Gate

```powershell
npm run check
# or: python tools/check_repo.py
```

`tools/check_repo.py` compiles, runs tests, verifies required files, checks that
every `docs/*.md` is linked from `README.md`, checks version sync across
`package.json` / `CHANGELOG.md` / maintenance log, and verifies no artifacts are
tracked. Exit code 0 is required before committing.

## Where things live

| Path | Contents |
|---|---|
| `arrowwatch/` | `njy.py` (AR415PRO), `fitpro.py` (reference), `bridge.py` (PC hooks), `group.py` (multi-watch), `cloud.py` (firmware metadata), `probe.py`, `client.py`, `scanner.py`, `chipdetect.py` |
| `scripts/` | CLI entry points |
| `tools/` | decoder, probes, `check_repo.py` |
| `skills/watchinese/` | the repo skill |
| `docs/` | protocol notes, guides, maintenance log |
| `tests/` | unit tests |

Human-readable version of this workflow:
[`docs/08-developing.md`](docs/08-developing.md).