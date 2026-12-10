---
name: watchinese
description: Use for any fix, update, improvement, refactor, new feature, protocol change, or documentation request in the Watchinese repository (Arrow AR415PRO / NJY BLE toolkit). Enforces evidence-based protocol work, the no-OTA safety gate, a verification matrix, doc + changelog sync, one maintenance-log entry and a skill self-update per successful run.
---

# Watchinese repository skill

This repository reverse-engineers the **Arrow AR415PRO** smartwatch over BLE.
It is a research repo: every protocol claim must trace to a capture, a decompiled
class, or a live hardware exchange. Guessing is the main failure mode here.

This skill lives at `skills/watchinese/SKILL.md` and is referenced from
[`AGENTS.md`](../../AGENTS.md). It is the durable memory of the repo: keep it
current (Step 6b) so the next agent starts from verified facts.

## When this applies

Any request that changes this repo:

- fix / bug / "not working"
- update / improve / refactor
- add a command, decoder, script, or tool
- protocol or documentation change
- "make it work with my watch"

Also applies when the request is vague ("improve this", "continue"). Classify it
first using the table in *Step 0*.

## Read before editing

In this order, and only what the task needs:

1. `docs/06-njy-protocol.md` - the protocol that is actually verified.
2. `docs/00-findings.md` - what is verified vs. assumed, incl. the correction
   that this watch is **NJY, not FitPro**.
3. `arrowwatch/njy.py` - codec, command map, client.
4. `docs/05-roadmap-and-risks.md` - safety gates before anything OTA-shaped.
5. `CHANGELOG.md` and `docs/07-maintenance-log.md` - what already happened.
6. `docs/09-capabilities.md` - what the app/watch can actually do, with the
   wired vs constant-only vs blocked split.

`docs/06-njy-protocol.md` is the source of truth for wire format. If code and
docs disagree, one of them is a bug: fix it and cite the evidence.

## Non-negotiable rules

1. **Evidence over memory.** Do not state a byte offset, command id, or reply
   format unless it is in the docs with a citation, in a capture under
   `captures/`, or produced by a live run you just did. If you cannot verify
   it, write "unverified" and stop.
2. **The OTA gate is absolute.** Never send `cmd 200`, `201`, `202`, or any
   firmware/resource write. Never implement flashing. If a request implies it,
   refuse, point to `docs/05-roadmap-and-risks.md`, and offer the read-only
   alternative.
3. **No fabricated hardware results.** If no watch is connected, say so
   explicitly and ship unit-tested code only. Never invent a log line.
4. **Windows/bleak facts are load-bearing.** `bleak` 3.x uses
   `BleakClient(..., disconnected_callback=...)`; there is no
   `set_disconnected_callback`. Frames start `0xBC`; checksum is
   `sum(payload) & 0xFF`.
5. **Don't break the reference implementation.** `arrowwatch/fitpro.py` is a
   FitPro reference for other watches and must keep working; the AR415PRO does
   not use it.
6. **Keep the tree clean.** `apk/`, `jadx_*/`, `tools/jadx/`, and generated
   `captures/*` stay untracked. Do not commit vendor APKs or personal data.
7. **One run, one log entry.** Every successful change appends to
   `docs/07-maintenance-log.md` in the same commit (see *Step 6*).
8. **Keep the skill current.** Every successful attempt and every important
   fact (new command, corrected offset, confirmed reply, new failure mode)
   updates this file in the same commit (see *Step 6b*). This skill is the
   durable memory of the repo; a run that changes the repo without updating it
   is incomplete.

## Repo map

| Path | Role | Change here when... |
|---|---|---|
| `arrowwatch/njy.py` | NJY codec, frames, client | protocol behavior changes |
| `arrowwatch/commands.py` | command registry: id, ctrl, category, capability, evidence, builder/decoder | adding/changing a command |
| `arrowwatch/models.py` | typed dataclasses for device/health/activity/cards | new decoded record shape |
| `arrowwatch/events.py` | typed session events (frame, decoded, health, error) | session/UI event changes |
| `arrowwatch/safety.py` | `BLOCKED_COMMANDS`, `assert_safe_command`, redaction | any write path |
| `arrowwatch/config.py` | `watchinese.toml` loader + safe defaults | config change |
| `scripts/watchinese.py` | console entry point (`scan`, `info`, later TUI) | CLI surface |
| `arrowwatch/fitpro.py` | FitPro `0xCD` reference codec | FitPro-family work only |
| `arrowwatch/client.py` | FitPro BLE client | FitPro transport only |
| `arrowwatch/scanner.py` | scan + GATT dump | discovery/reporting |
| `arrowwatch/chipdetect.py` | fingerprints | new family/UUID evidence |
| `scripts/connect_test.py` | connect pipeline, custom notification, optional find, keys, logs | connection UX |
| `scripts/step4_njy.py` | NJY CLI | device/history/notification ops |
| `scripts/step1_identify.py` | identify CLI | GATT reporting |
| `scripts/step4_client.py` | FitPro CLI | reference client |
| `tools/decode_hex.py` | `0xCD`/`0xBC` decoder | decoding |
| `tools/probe_gatt.py` | read-only GATT probe | inspection |
| `tools/raw_exchange.py` | one-shot hex write/replay | manual replay |
| `tools/check_repo.py` | repo self-check | gates/checks |
| `tests/` | unit tests | every code change |
| `docs/` | protocol notes + guides | every behavior change |

## Workflow

### Step 0 - classify

| Request | Do |
|---|---|
| "Not working" / bug | reproduce first (test or live run), then minimal fix |
| New command/decoder | confirm the app builds it, then implement + test |
| Docs/README | edit docs, run `npm run check`, log |
| Refactor | behavior must not change; tests must still pass |
| OTA/firmware | refuse, cite `docs/05-roadmap-and-risks.md` |
| Unclear | ask one focused question, then proceed |

### Step 1 - read

Read the two or three files that own the behavior. Do not read the whole repo.

### Step 2 - reproduce

- Codec/protocol: add or extend a unit test with real bytes.
- Transport: run the relevant script against the watch if it is available;
  otherwise state "no hardware" and rely on tests.
- Capture the exact failing frame or trace. Paste it into the test.

### Step 3 - change minimally

- Prefer the smallest diff that fixes the cause.
- New commands: add a constant to `arrowwatch/njy.py`, a decoder branch in
  `decode()`, and a builder only if the app has one.
- Keep `scripts/` as thin CLIs; logic belongs in `arrowwatch/`.
- No comments that restate the code. Comments only for protocol facts with a
  citation.

### Step 4 - verify

Run the matrix for the change type, then the full gate:

```powershell
npm run check
```

`tools/check_repo.py` compiles, runs all tests, checks required files, verifies
README indexes every doc, checks the changelog and maintenance log mention the
current version, and checks for tracked artifacts. It must exit 0.

### Step 5 - document

Update, in the same commit:

| Change | Also update |
|---|---|
| New/changed command or decoder | `docs/06-njy-protocol.md` + command table |
| New discovery | `docs/00-findings.md` |
| New script/flag | `README.md` scripts table |
| Anything user-visible | `CHANGELOG.md` under `Unreleased` |
| New risk | `docs/05-roadmap-and-risks.md` |

### Step 6 - log the run

Append one entry to `docs/07-maintenance-log.md`, newest first, using the
template below. This is the "every model run updates it" contract. The entry
must be part of the same commit as the change.

```markdown
## <version> - <YYYY-MM-DD> - <short title>

- Request: <what was asked>
- Changed: <files>
- Evidence: <test names / live frames / class+method>
- Verified: `npm run check` (N tests) [, live run: <what>]
- Hardware: <watch connected | none>
- Notes: <caveats, follow-ups>
```

Increment `package.json` version when the change is user-visible
(patch for fixes, minor for features) and keep `CHANGELOG.md` in step.

### Step 6b - update this skill

This file is loaded by every agent that works on the repo, so it must stay
true. In the same commit as any successful attempt or important fact, edit
`skills/watchinese/SKILL.md`:

| What you learned | Update |
|---|---|
| A new command id, control value, or reply format | *Protocol quick facts*, and `docs/06-njy-protocol.md` |
| A corrected byte offset or field | *Protocol quick facts* + the doc, and note the correction |
| A new builder/decoder in `njy.py` | *Repo map* and the workflow's Step 3 |
| A new script, tool, or gate | *Repo map* and, if gated, *Verification matrix* |
| A new failure mode or trap | *Failure handling* / *Do not* |
| A new safety constraint | *Non-negotiable rules* + `docs/05-roadmap-and-risks.md` |
| A change to the run contract itself | this section and `docs/08-developing.md` |

Rules for editing the skill:

- Keep it compact. It is read on every run; do not paste captures into it.
- One fact per line, with the evidence source (`docs/06`, class+method, frame).
- Remove or correct stale statements instead of stacking contradictions.
- Never loosen the OTA gate or the evidence rule.
- If you cannot update the skill for a legitimate reason, say so in the
  maintenance-log entry under `Notes`.

### Step 7 - commit

One focused commit. Conventional prefix (`feat:`, `fix:`, `docs:`, `chore:`,
`test:`). Include code, tests, docs, changelog, the log entry, and the skill
update together. Never commit APKs, `jadx_*`, or capture data. Do not push
unless asked.

## Verification matrix

| Change | Must run |
|---|---|
| Anything | `npm run check` |
| `arrowwatch/njy.py` | `npm run test` + decode a real frame |
| `arrowwatch/scan*` / `chipdetect` | identify against the watch, or note no hardware |
| `scripts/connect_test.py` | one live run; confirm `RX > 0` and replies |
| `tools/decode_hex.py` | decode one `0xBC` and one `0xCD` sample |
| docs only | `npm run check` (doc index + version checks) |

## Protocol quick facts

- Service `000001ff-3c17-d293-8e48-14fe2e4da212`, write `ff02`, notify `ff03`.
- Frame: `0xBC | cmd | ctrl | len | payload... | sum(payload)&0xFF`.
- `ctrl`: 1 read, 2 write, 3 sync/response.
- Replies come back with `ctrl=3`; accept 3 and 4.
- Check `frame.checksum_ok`; a bad checksum means the capture is corrupt.
- Banned: `cmd 200`, `201`, `202` (OTA). `cmd 121` is read-only but its 56-byte
  reply is only partly mapped - treat unknown fields as unverified.
- Cmd 11 notification payload:
  `[wireId, titleLen-2, contentLen, UTF8("Title: "), UTF8(body)]`. Body is
  capped at 120 bytes; `make_notification` cuts at a UTF-8 boundary and
  translates the app message type by default (`translate=False` = captured
  wire id). Evidence: `CmdMergeImpl.sendMessage`, `MessageIdImpl`.
- App message types -> wire ids: 1->1, 2->2, 3->3, 7->5, 9->4, 10->11,
  16->6, 17->7, 20->13; unmapped (incl. 11, 22, 26) -> 0. App types: 1 in-call,
  2 missed call, 3 SMS, 7 QQ, 9 WeChat, 10 WhatsApp, 11 Gmail, 15 Twitter,
  16 Facebook, 17 Messenger, 20 KakaoTalk.
- No notification-history sync command exists in the NJY branch. The app
  pushes one cmd 11 per notification and on connect only syncs health/sport
  history (`SyncDataCallBack.syncRuiYuDevice`). A watch "sync messages" action
  has no matching command; do not invent one.
- Feature availability is server-gated: `DeviceAdapterBean` (fetched by
  firmware version + `hardwareInfo` in `UserInfoModel.getAdapterDevice`)
  controls which app cards/menus appear. Do not infer a wire command from a
  server flag, or vice versa; `docs/09-capabilities.md` has both sides.
- Many `IAppSendCmdToDeviceWrapper` methods have no `isNJYWatch()` branch
  (user info, contacts count, sleep detail/range, emergency contacts, dial
  image/style upload). Check the wrapper before assuming an API works.
- Cmd 107 day BP pairs are `[diastolic, systolic]`; live cmd 93 is
  `[systolic, diastolic]`. Do not share one decoder. Evidence:
  `ReceiveDataImpl` cases 107 and 93.
- `setContactNum` writes a WatchCmdUtil frame and `syncRealTimeStepData`
  writes a Realtek `CommCmdUtil` frame; neither is NJY. Contacts and real-time
  steps must use the `200/201/202` transfer or the 81/105 pushes.
- Feature flags can be queried from `http://api.microwear.com/` with
  `cmdID 2111` (`device` = firmware, `hardwareInfo` = raw product hex), but do
  not call it without the owner's permission and do not assume the reply.
- `arrowwatch/commands.py::COMMANDS` is the single source of truth for command
  metadata. Add a row there before wiring a CLI or TUI action.
- Every write path calls `safety.assert_safe_command(cmd)`; `200/201/202` raise
  `BlockedCommand` before the transport sees a byte. Do not add a UI-only check.
- The core (`arrowwatch/` except `arrowwatch/tui/`) must import without
  Textual; `tools/check_repo.py` gates module-scope Textual imports.
- `watchinese scan` / `watchinese info` (both `--json`) are the Phase 0 CLI;
  they never send find-watch and `info` is read-only.

## Failure handling

- Watch not found/connected: report it, keep the code path tested offline, and
  never claim a hardware success.
- A command times out: log `REPLY ... TIMEOUT`, do not loop it indefinitely.
- Notification TX succeeds but the watch shows nothing: check the app message
  type and the watch's message settings; never claim it was displayed without
  seeing it. There is no history-sync command to retry.
- Printing a decoded emoji/CJK body on Windows cp1252 raises
  `UnicodeEncodeError`; `tools/decode_hex.py` calls `use_utf8_stdio()`. Keep
  new output paths UTF-8 safe.
- A doc claims something the code does not: treat as a bug, fix both, note it
  in the log.
- Unsure whether a byte means X: leave it unverified and add a follow-up under
  `CHANGELOG.md` -> `Unreleased -> Planned`.

## Do not

- Do not add ADB or root steps.
- Do not silently change protocol constants to "make it work".
- Do not write an app message type directly as the cmd 11 `msgId`; translate it
  with `MESSAGE_ID_MAP` / `translate_message_id` like the app does.
- Do not bundle find-watch into notification or connection tests. It is opt-in
  (`--find`, `npm run find`) because it plays an alert on the watch; `notify`
  must pass `--no-find`.
- Do not bump the version without a log entry, or add a log entry without a
  version.
- Do not reformat unrelated files in a focused change.
- Do not bypass `arrowwatch/safety.py`; a blocked id must raise even if a UI
  bug or a replay file asks for it.
