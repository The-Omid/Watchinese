# Developing on Watchinese

This page is the short version of the repository rules. The authoritative,
step-by-step version is the repo skill:
[`skills/watchinese/SKILL.md`](../skills/watchinese/SKILL.md). [`AGENTS.md`](../AGENTS.md)
points agents at it.

The skill loads automatically for requests that fix, update, improve, refactor,
or extend this repository. Read it before changing protocol code.

## The loop

1. **Classify** the request: bug, feature, docs, refactor, or OTA.
2. **Read** only the owning files (`docs/06-njy-protocol.md`,
   `arrowwatch/njy.py`, and the matching script).
3. **Reproduce** with a unit test using real bytes, or a live run if the watch
   is connected. If there is no hardware, say so and test offline.
4. **Change minimally.** Logic in `arrowwatch/`, thin CLIs in `scripts/`,
   builders only when the vendor app builds them.
5. **Verify** with `npm run check`.
6. **Document** the protocol doc, findings, README table, and `CHANGELOG.md`.
7. **Log** the run in [`07-maintenance-log.md`](07-maintenance-log.md) with the
   same version.
8. **Update the skill** [`skills/watchinese/SKILL.md`](../skills/watchinese/SKILL.md)
   with any new command, corrected offset, tool, gate, or trap.
9. **Commit** once, with code + tests + docs + log + skill together.

## The gate

```powershell
npm run check
```

`tools/check_repo.py` runs every rule that can be automated:

| Gate | Enforces |
|---|---|
| compile | every Python file compiles |
| tests | the unit suite passes |
| files | required project files exist |
| docs | every `docs/*.md` is linked from `README.md` |
| version | `package.json` version appears in `CHANGELOG.md` and the log |
| git | no APKs, `jadx_*`, or capture data are tracked |
| ignores | `.gitignore` still excludes local artifacts |
| skill | `README.md` points at the skill |

Exit code 0 is required before a commit.

## Versions and the log

- User-visible fix -> patch bump. Feature -> minor bump.
- Every bump needs a `CHANGELOG.md` entry and a maintenance-log entry
  `## <version> - <date> - <title>`.
- The maintenance log is append-only, newest first. Do not rewrite old entries;
  correct them with a new one if needed.

## Safety

- Never send `cmd 200`, `201`, or `202` (OTA). Firmware work is refused by
  policy; see [`05-roadmap-and-risks.md`](05-roadmap-and-risks.md).
- Never claim a hardware result you did not observe.
- Leave unknown protocol fields marked unverified, with the evidence you have.

## Adding a doc

1. Create `docs/NN-name.md`.
2. Link it from the Documentation list in `README.md` (the `check` gate fails
   otherwise).
3. Bump the version, update `CHANGELOG.md`, append a log entry.
4. Add it to the repo map in `skills/watchinese/SKILL.md` if agents need it.

## Adding a command or decoder

1. Confirm the vendor app builds it (`jadx` output under `jadx_*/`) or capture
   it live.
2. Add the constant and a `make_*` builder to `arrowwatch/njy.py`.
3. Add a `decode()` branch and a unit test with the real frame.
4. Add the row to `docs/06-njy-protocol.md`.
5. Expose it in `scripts/step4_njy.py` (and `scripts/connect_test.py` if it is a
   connection-level action).
6. Add the command to *Protocol quick facts* in
   `skills/watchinese/SKILL.md`.
7. Run `npm run check`, then log and commit.

## Adding a tool

- Put it in `tools/`, add `--help`, and keep it dependency-free beyond
  `requirements.txt`.
- If it produces data, write to `captures/` so it stays untracked.
- Add it to the README structure and scripts table if user-facing.
- Add it to the repo map in `skills/watchinese/SKILL.md`.