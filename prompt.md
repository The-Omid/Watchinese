# Watchinese PC console - complete implementation prompt

You are the implementing agent. Your job is to build a complete, animated,
keyboard-first terminal client for the Arrow **AR415PRO** smartwatch on Windows
(or any PC with a BLE adapter), using the verified NJY protocol in this repo.
This file is both the specification and the execution prompt. Work through the
milestones in order, one focused commit per milestone.

## 0. Mission

Replace the current one-shot scripts with one application:

- `watchinese` - an animated TUI console that exposes every safe capability in
  [docs/09-capabilities.md](docs/09-capabilities.md).
- A reusable protocol client that is complete enough to be used headlessly
  (JSON/CSV/JSONL output) without the TUI.
- A simulator/replay mode so the whole UI can be developed and tested with no
  watch attached.

Non-goals, permanently: firmware flashing, `cmd 200/201/202`, ADB, root,
watchface/contact writes, cloud account features. Do not fabricate hardware
results.

## 1. Read before writing code (mandatory, in this order)

1. `AGENTS.md` - the run contract.
2. `skills/watchinese/SKILL.md` - evidence rules, OTA gate, verification matrix.
3. `docs/06-njy-protocol.md` - wire format and confirmed frames.
4. `docs/09-capabilities.md` - the full wired/partial/no/blocked matrix.
5. `docs/00-findings.md` and `docs/05-roadmap-and-risks.md` - evidence and gates.
6. `arrowwatch/njy.py`, `scripts/connect_test.py`, `scripts/step4_njy.py`.
7. `docs/07-maintenance-log.md` and `CHANGELOG.md` - what already happened.

If a claim is not in a doc, a capture, or a decompiled class, mark it
unverified and do not build UI that implies it works.

## 2. Current state

- `arrowwatch/njy.py` has the `0xBC` codec, an assembler, a few decoders, and a
  minimal `NjyClient`.
- `scripts/connect_test.py` has the connect/handshake/notification/find flow.
- `scripts/step4_njy.py` has device info, history reads, notifications, ECG.
- `docs/09-capabilities.md` lists ~45 capabilities and the limits.
- There is no persistent store, no event bus, no simulator, no TUI, no command
  registry, and no safety allowlist beyond "do not send OTA".

## 3. Hard constraints

- **Evidence over memory.** Every new decoder or builder gets a doc citation
  (`class + method` or a captured frame) and a test with real bytes.
- **No OTA.** `cmd 200/201/202` must be rejected by a central
  `assert_safe_command()` before any write, not merely hidden in the UI.
- **No find-watch on connect.** Find is an explicit action (`f` / `npm run
  find`). Notification and connection flows must pass `--no-find`.
- **No automatic network.** The vendor capability endpoint
  (`http://api.microwear.com/`, `cmdID 2111`) is opt-in only, clearly labelled,
  and never called during connect or startup.
- **Windows/bleak facts.** `BleakClient(..., disconnected_callback=...)`; no
  `set_disconnected_callback`. Frames start `0xBC`; checksum is
  `sum(payload) & 0xFF`.
- **Keep FitPro working.** `arrowwatch/fitpro.py` and `scripts/step4_client.py`
  must keep their behaviour.
- **Core stays importable without the TUI.** `arrowwatch/` must not import
  Textual. The TUI is an optional layer.
- **One run, one commit.** Code + tests + docs + `CHANGELOG.md` + one
  maintenance-log entry + skill update, then `npm run check` exits 0.

## 4. Product definition

### 4.1 CLI surface

```
watchinese                     # launch TUI, scan/connect interactively
watchinese tui [--simulate FILE] [--theme NAME] [--no-animation]
watchinese scan                # list BLE devices, no connect
watchinese info                # device/firmware/battery/config
watchinese notify --title T --body B [--type SMS|WHATSAPP|...]
watchinese health [--hr|--spo2|--bp|--ecg SECONDS]
watchinese activity [--steps|--sleep|--sport|--workouts] [--json|--csv]
watchinese settings [--show|--set key=value]
watchinese cards qr --content "..."
watchinese inspect             # raw frame log, filter, replay safe frames
watchinese replay FILE         # offline capture replay
watchinese capabilities --fetch  # opt-in vendor lookup, prints raw JSON
```

`watchinese` with no subcommand launches the TUI. Every subcommand must have a
`--json` variant and must work without Textual installed.

### 4.2 UX principles

- Keyboard-first; mouse is optional. `Ctrl+P` opens a command palette.
- One status bar always shows: link state, watch name/address, battery, firmware,
  time, TX/RX counters, and a "SAFE" badge.
- Destructive/blocked actions are visibly disabled with the reason.
- Every write shows the exact frame hex and the decoded result.
- Empty states explain what to do next ("No watch connected - press d").
- Errors are actionable: what failed, which command, what to try.
- Respect `NO_COLOR`, `--no-animation`, `--plain`, and `TERM=dumb`.

### 4.3 TUI screens

| Key | Screen | Purpose | Primary data |
|---|---|---|---|
| `g` | Dashboard | identity, link, battery, last health values | 60/62/63/72/92-94/81 |
| `n` | Notifications | compose/send, templates, recent pushes | 11 |
| `h` | Health | live HR/SpO2/BP/ECG + day charts | 92-96/107/120 |
| `a` | Activity | steps, sleep, sport history, workouts | 74/75/79/80 |
| `s` | Settings | time, units, language, wrist, DND, reminders, alarms | 67-73/84-87/90/98 |
| `c` | Cards | QR/ID/collection, weather editor | 83/108/109 |
| `p` | Protocol inspector | live TX/RX, filters, checksum, replay | all |
| `r` | Replay | load a JSONL capture, step/play | offline |
| `x` | Blocked | watchface/contact/OTA explanation | 200-202 |
| `?` | Help | keys, safety, evidence links | - |

Global keys: `q` quit, `d` connect/disconnect, `y` sync, `f` find watch
(explicit), `Esc` back, `Tab` focus, `Ctrl+P` palette.

### 4.4 Animation and theme

Default theme **Watchinese Neon**: near-black slate background, cyan primary,
amber accents, green success, red alert. Provide `watchinese-dark`,
`watchinese-light`, `mono`.

Animations, all optional and capped at ~30 fps:

- **Boot:** logo draws with a scanline; version/serial fade in. Skipped by
  `--no-animation`.
- **Scan:** radar sweep or pulsing dots with RSSI bars; each new device slides
  into the list.
- **Connect:** staged handshake list (notify -> time -> firmware -> product ->
  config -> phone type -> sleep) with a progress line; failure shakes the panel
  and shows the failing step.
- **Dashboard:** connection dot breathes; battery meter fills; heart icon
  pulses at the last BPM; ECG trace scrolls right-to-left.
- **Notifications:** a toast slides in from the right and auto-dismisses;
  unread badges count.
- **Transitions:** short fade/slide between screens; keep under 150 ms.
- **Reduced motion:** `--no-animation` disables all timers/transitions and makes
  snapshot tests deterministic.

### 4.5 Accessibility

- Never encode state in color alone; pair with text and a glyph.
- ASCII fallback for box drawing when `TERM` or locale is limited.
- Minimum 80x24 layout; reflow panels below 100 columns.
- Screen-reader-friendly labels on every widget; no glyph-only buttons.

## 5. Architecture

### 5.1 Dependency policy

- Core: stdlib + `bleak` only.
- TUI: add `textual` (recommended) in `requirements-tui.txt`; import it only
  inside `arrowwatch/tui/` and `scripts/watchinese.py`.
- Tests: `unittest` + Textual's `App.run_test()`; no pytest-only features.
- Pin minimum versions, not exact versions. Document why each dependency exists.

### 5.2 Module map

| Path | Responsibility |
|---|---|
| `arrowwatch/njy.py` | keep codec/transport; add only what belongs on the wire |
| `arrowwatch/commands.py` | `CommandSpec`, builder/decoder registry, categories, safety |
| `arrowwatch/decoders.py` | pure decoders for 11, 60-63, 67, 72, 74, 75, 79, 80, 81, 83, 90, 92-98, 102, 105-112, 120-122 |
| `arrowwatch/models.py` | dataclasses: DeviceInfo, Battery, HeartSample, BpSample, Spo2Sample, EcgSample, SleepNight, StepBucket, SportSession, Alarm, Reminder, QrCard, Weather |
| `arrowwatch/session.py` | connection state machine, write queue, timeouts, reconnect, event bus |
| `arrowwatch/safety.py` | allowlist, `BLOCKED_COMMANDS`, `assert_safe_command`, redaction |
| `arrowwatch/store.py` | SQLite schema, migrations, queries, CSV/JSON export |
| `arrowwatch/simulator.py` | JSONL replay transport, scripted responses, deterministic clock |
| `arrowwatch/events.py` | typed events: Connected, Frame, Decoded, NotificationSent, HealthPush, Error |
| `arrowwatch/tui/app.py` | Textual App, screens, bindings, theme, animation controller |
| `arrowwatch/tui/widgets/` | status bar, log pane, chart, toast, keybar, device list |
| `scripts/watchinese.py` | CLI entry point, subcommands, TUI launch |
| `tests/` | golden bytes, state machine, safety, store, simulator, TUI snapshots |

### 5.3 Command registry and safety

```python
@dataclass(frozen=True)
class CommandSpec:
    cmd: int
    name: str
    ctrl: int
    category: str          # system, notify, health, activity, settings, cards
    build: Callable[..., bytes] | None
    decode: Callable[[Frame], dict] | None
    capability: str        # wired, push, partial, no, blocked
    evidence: str          # class+method or capture id
```

- `COMMANDS` is the single source of truth used by the TUI, CLI, docs, and
  tests.
- `assert_safe_command(cmd)` raises `BlockedCommand` for `{200, 201, 202}` and
  any future firmware/resource write.
- The TUI must call the same guard; do not duplicate a UI-only check.

### 5.4 Session state machine

```
DISCONNECTED -> SCANNING -> CONNECTING -> SUBSCRIBING -> HANDSHAKING
             -> READY <-> DEGRADED -> RECONNECTING
             -> CLOSING -> DISCONNECTED
```

- Handshake: notify -> time -> firmware -> product -> device config -> phone
  type -> sleep, with per-step timeout and a visible result.
- One write queue; pace writes (20-50 ms) and never block the UI thread.
- Requests use future/timeout with `asyncio.wait_for`; unsolicited pushes go to
  the event bus.
- Reconnect uses backoff and never replays non-idempotent writes (notifications,
  alarms, find) automatically.
- On disconnect, the UI keeps the last data and marks it stale.

### 5.5 Store

SQLite (`watchinese.db`, gitignored) with tables:

- `frames(id, ts, direction, cmd, ctrl, raw_hex, checksum_ok)`
- `health(ts, kind, value1, value2, source)`
- `sleep(day, start_ts, end_ts, deep_min, light_min, awake_min)`
- `steps(ts, steps, calories, distance)`
- `workouts(start_ts, type, duration, kcal, distance, steps, xl, hs)`
- `notifications(ts, title, body, app_type, wire_id, ok)`
- `settings(key, value_json)`

Migrations are ordered `001_...sql`; a `schema_version` table is required.
Export: `--json`, `--csv`, and raw JSONL. Never store personal notification
content longer than the user asks; provide `watchinese store prune`.

### 5.6 Simulator / replay

- Replay a JSONL capture (`{ts, direction, raw}`) through the same decoder and
  event bus.
- `--simulate FILE` makes the app fully usable offline; the UI shows
  `SIMULATED` in the status bar.
- Scripted responses: `--script tests/data/connect.jsonl` can answer writes so
  the handshake UI is testable.
- Deterministic clock (`--fixed-clock`) for snapshot tests.

### 5.7 Logging and export

- Human log pane + JSONL file in `captures/session_*.jsonl`.
- Redact personal text by default in shared exports (`--include-content` to
  opt in).
- Frame inspector supports filter by cmd/name/direction/checksum, copy hex,
  and replay of **safe** frames only.

### 5.8 Server capability lookup (optional, opt-in)

- `watchinese capabilities --fetch` asks for confirmation, then posts
  `{device, hardwareInfo}` with `cmdID 2111` to the vendor host.
- Cache the raw JSON; never auto-fetch; never send the watch MAC or personal
  data; document the privacy boundary.
- Treat the response as unverified server data, not protocol truth.

## 6. Protocol completeness

Every row below is already classified in `docs/09-capabilities.md`. Implement
the wired rows first, then the partial ones.

**Builders/decoders to add in Phase 1 (wired):**

- System: 60, 61, 62, 63, 66, 67, 68, 69, 70, 72, 73, 102, 103, 112.
- Notifications: 11 (title/body, app type translation, 120-byte UTF-8 cap).
- Health: 29, 92, 93, 94, 95, 96, 98, 105, 107, 120.
- Activity: 74, 75, 79, 80, 81.
- Settings: 0, 84, 85, 86, 87, 90, 98.
- Cards: 83, 108, 109, 110.
- Interaction: 100, 106, 111, 122.

**Read-only:** 60, 61, 62, 63, 72, 74, 75, 79, 80, 95, 96, 102, 107, 121.

**Push-only:** 81, 92, 93, 94, 105, 120.

**Blocked:** 200, 201, 202 (watchface/contact/firmware). Show the block screen,
never send.

**Known traps to encode in tests:**

- Cmd 107 day BP pairs are `[diastolic, systolic]`; live 93 is
  `[systolic, diastolic]`.
- Cmd 11 message type is an app type, translated by `MessageIdImpl`; unknown
  apps go to wire id 0.
- Cmd 105 step count should be decoded as LE32 `payload[0..3]`; the app's own
  parse duplicates a byte.
- Cmd 98 ignores the interval entity; do not imply interval control.
- Cmd 85 hard-codes a 12:00-13:30 DND window.
- Cmd 90 has four 5-byte alarm slots; type 1 = one-off, 3 = weekly.
- Notification body is capped at 120 UTF-8 bytes; blank bodies are invalid.

## 7. Screen specifications

### 7.1 Dashboard (`g`)

Panels: identity (name/address/firmware/product/UI), link (state, RSSI, MTU,
uptime), battery (percent + mV + charging guess), last health values, quick
actions. Actions: `d` connect, `y` sync, `f` find (explicit), `t` set time.
Animations: breathing dot, battery fill, heart pulse. Empty state: "No watch -
press d to scan". Stale data is dimmed, never silently refreshed.

### 7.2 Notifications (`n`)

Composer: title, body, app type picker (SMS, WhatsApp, WeChat, QQ, Messenger,
Facebook, Twitter, Kakao, call, missed call), byte counter (120 max), preview of
the exact frame, Send. Templates: "Connected", "Test", custom. History table
from the store. On send: TX frame + decoded result; if no ACK is defined, say
"sent, no acknowledgement expected". Never claim the watch displayed it.

### 7.3 Health (`h`)

Tabs: Live (HR/SpO2/BP cards + ECG waveform), Today (48-slot charts for 95/96/
107), ECG (start/stop cmd 29, sample stream 120, status legend). Live data only
appears while the watch measures; show that hint when idle. ECG chart scrolls
at 30 fps, grid + current value + min/max/avg. Export JSON/CSV.

### 7.4 Activity (`a`)

Tabs: Steps (74, 24 bars), Sleep (79, stage timeline + totals), Sport (75,
daily totals + hourly bars), Workouts (80, table with type/time/duration/kcal/
distance). Empty states explain that the watch must have recorded data. Export.

### 7.5 Settings (`s`)

Sections: Time (67), Units/time format/temp unit (66/68/69), Language (70),
Step goal (73), Raise wrist (84), DND (85, show fixed window), Drink water (87),
Sedentary (86), Heart monitoring (98, enable only), Alarms (90, four slots with
edit/delete). Every row shows the exact frame before writing.

### 7.6 Cards (`c`)

QR/ID/collection card: content editor, type selector, 230-byte cap, preview,
send 108/109, success callback. Weather: type/temp picker for cmd 83; label
"today only". Women's health: mode/cycle/dates form for cmd 110. All writes show
the frame and result.

### 7.7 Protocol inspector (`p`)

Split view: frame table (time, dir, cmd, ctrl, len, checksum) + detail pane
(decoded JSON, raw hex, evidence link). Filters, pause/resume, clear, copy,
export JSONL, replay a safe selected frame. Unsafe commands are disabled with a
tooltip explaining the OTA gate.

### 7.8 Blocked (`x`)

Explain exactly why watchface/contact/firmware writes are disabled, what the
app uses them for, and what evidence would be required to revisit. No send
button.

### 7.9 Replay (`r`) and Help (`?`)

Replay loads a JSONL capture, scrubs/steps frames, and drives all screens.
Help lists keys, safety rules, supported commands, and known limits, linking to
`docs/06` and `docs/09`.

## 8. Milestones

Each milestone is one focused commit and must pass `npm run check`.

### Phase 0 - Scaffold and safety
- Add `commands.py`, `models.py`, `safety.py`, `events.py`, config loader.
- Add `scripts/watchinese.py` with `scan` and `info` only.
- Tests: registry completeness, blocked commands, config parsing.
- Acceptance: `watchinese --help` works; `assert_safe_command(200)` raises.

### Phase 1 - Protocol completeness
- Add all builders/decoders listed in section 6; golden-byte tests for each.
- Update `docs/06`, `docs/09`, `CHANGELOG`, maintenance log, skill.
- Acceptance: every `wired` row has a test; every `partial` row is marked and
  has a TODO with the missing field list.

### Phase 2 - Session, store, simulator
- Implement the state machine, write queue, timeouts, event bus, SQLite store,
  JSONL replay, and scripted responses.
- Tests: fake transport, reconnect, timeout, simulator replay, schema.
- Acceptance: `watchinese replay tests/data/connect.jsonl` emits the expected
  events with no BLE.

### Phase 3 - TUI shell
- Add Textual, theme, status bar, keybar, command palette, help, transitions,
  `--no-animation`, `--plain`.
- Tests: headless launch, snapshot of dashboard/help, reduced-motion.
- Acceptance: `watchinese tui --simulate ...` runs offline and looks correct at
  80x24 and 120x40.

### Phase 4 - Core screens
- Dashboard, notifications, health, activity.
- Tests: screen actions in simulator; notification frame golden test; health
  chart data mapping.
- Acceptance: full workflows work offline; no hardware required.

### Phase 5 - Settings and cards
- Settings forms, alarms, reminders, QR, weather, women's health.
- Tests: every builder golden frame; blocked commands never emitted.
- Acceptance: settings round-trip in simulator; no unsafe write path.

### Phase 6 - Inspector, export, polish
- Protocol inspector, filters, safe replay, CSV/JSON export, store prune,
  redaction, final animations.
- Tests: export round-trip, redaction, replay safety.
- Acceptance: a session can be recorded, inspected, exported, and replayed.

### Phase 7 - Hardware validation and release
- Live checklist with a real watch: connect, handshake, notification, HR/SpO2/
  BP/ECG, sleep/steps/sport, settings, alarms, QR, weather. Record exact frames.
- Correct any decoder that disagrees with hardware; never guess.
- Final docs, `CHANGELOG`, maintenance log, skill, version bump.
- Acceptance: `npm run check` green; a live run is documented with `RX > 0`
  and the exact frames. If no watch is available, say so and leave the
  hardware items unchecked.

## 9. Test plan

- `tests/test_codec.py`, `tests/test_njy.py` - existing coverage stays.
- `tests/test_commands.py` - registry invariants: unique ids, builders return
  `0xBC`, checksums valid, blocked ids rejected.
- `tests/test_builders.py` - golden frames for 11, 67, 73, 83, 84, 85, 86, 87,
  90, 98, 108, 110.
- `tests/test_decoders.py` - golden decoded dicts for 60, 62, 72, 90, 92-96,
  102, 105, 107, 120, 122; include real captures from `docs/06`.
- `tests/test_safety.py` - 200/201/202 blocked at the lowest level; no find on
  connect; no auto network.
- `tests/test_session.py` - state transitions with a fake transport; timeout and
  reconnect; no replay of non-idempotent writes.
- `tests/test_store.py` - schema, migrations, export, prune.
- `tests/test_simulator.py` - replay determinism, fixed clock.
- `tests/test_tui.py` - headless App launches, key navigation, notification
  composer validation, blocked screen, `--no-animation` snapshots.
- `tools/check_repo.py` - add a gate that `prompt.md` and the TUI entry point
  exist, and that `arrowwatch/` does not import `textual` at module scope.

Use `tests/data/` for golden frames and captures. Do not commit vendor APKs,
personal notification text, or large captures.

## 10. Documentation and release contract

For each phase:

1. Update the owning doc (`docs/06`, `docs/09`, or a new `docs/10-tui.md`).
2. Add a `CHANGELOG.md` entry under the current version.
3. Append one entry to `docs/07-maintenance-log.md` (template in the skill).
4. Update `skills/watchinese/SKILL.md` with any new command, offset, tool,
   gate, or trap.
5. Run `npm run check` and require exit 0.
6. Commit once, conventional prefix, no artifacts.

## 11. Definition of done

- `watchinese` launches a polished, animated TUI at 80x24 and 120x40.
- All safe capabilities in `docs/09` are reachable from the UI and CLI.
- Every builder/decoder has a real-byte test and a doc citation.
- A full offline session works via `--simulate` / `replay`.
- A live session works on Windows with bleak and is logged with exact frames.
- `cmd 200/201/202` cannot be sent even if a UI bug tries; the guard is tested.
- No automatic find-watch, no automatic network, no fabricated results.
- `npm run check` passes; the tree is clean; docs, changelog, maintenance log,
  and skill are in sync.

## 12. Defaults and open decisions

Defaults chosen here; change only with the owner's agreement:

- TUI framework: **Textual** (optional dependency, core stays stdlib + bleak).
- Store: **SQLite** via stdlib `sqlite3`.
- Config: **TOML** (`watchinese.toml`), `tomllib` on 3.11+.
- Theme: **Watchinese Neon** + dark/light/mono.
- Palette: keyboard-first; mouse optional.
- Notification default type: SMS (app type 3), consistent with `npm run notify`.
- Find-watch: explicit only.
- Server capability lookup: opt-in `capabilities --fetch`, never automatic.

## 13. Appendix - exact safe frames

Use these as golden tests; all are in `docs/06` and `docs/09`:

```
read firmware        BC 3E 01 01 00 00
read product         BC 3C 01 01 00 00
read battery         BC 48 01 01 00 00
set time             BC 43 02 04 <unix+tz LE32> <sum>
phone type           BC 67 02 02 02 02 04
notification         BC 0B 02 <len> <wireId> <titleLen-2> <bodyLen> <"Title: "> <body> <sum>
find watch on        BC 00 02 02 01 01 02
find watch off       BC 00 02 02 00 00 00
ECG start            BC 1D 02 02 01 01 02
ECG stop             BC 1D 02 02 00 01 01
```

If a hardware run disagrees with any of these, stop, capture the actual frame,
fix the doc and the test, then continue.