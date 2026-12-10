# Console architecture: session, store, simulator

Date: 2026-12-10. Companion to the console design notes. The core is standard
library + `bleak`; Textual is imported only by the optional
`arrowwatch/tui/` package, never by the core.

## Layers

```
scripts/watchinese.py        CLI (scan, info, replay; TUI later)
        |
arrowwatch/session.py        state machine, one write queue, requests, reconnect
        |            \
arrowwatch/events.py   arrowwatch/safety.py
        |            (assert_safe_command on every write)
arrowwatch/decoders.py
        |
arrowwatch/njy.py            wire codec (0xBC frames)
        |
BleTransport (bleak)  or  ReplayTransport (simulator)
```

`arrowwatch/commands.py` is the metadata source of truth (id, control,
category, capability, evidence, builder/decoder). `arrowwatch/models.py` holds
the typed records used by the store and the TUI.

## Session state machine

```
DISCONNECTED -> CONNECTING -> SUBSCRIBING -> HANDSHAKING -> READY
                                  |               |
                                  +----------> DEGRADED <--- link loss
                                                   |
                                              RECONNECTING -> CONNECTING ...
CLOSING -> DISCONNECTED
```

Handshake, in order: time write, firmware read (`62`), product read (`60`),
device-config read (`102`), phone-type write (`103`), sleep read (`79`). Each
step has a timeout and returns a `HandshakeStep(step, ok, detail)`; a missing
reply fails that step but the link can still reach `READY`.

- One `asyncio.Queue` feeds one writer task; writes are paced (`pace_ms`,
  default 30 ms). The UI never writes to the characteristic directly.
- `request()` registers a future per command and uses `asyncio.wait_for`;
  unsolicited pushes go straight to the event bus.
- Every frame passes `safety.assert_safe_command` in `write_frame()`. A blocked
  id raises before the queue, so a UI or replay bug cannot send it.
- On link loss the session moves to `DEGRADED`, fails pending futures, drops
  the queued writes (notifications, alarms, find, QR) and publishes
  `Disconnected`. `reconnect()` backs off and never replays those writes.
- Events: `Connected`, `Disconnected`, `StateChanged`, `FrameEvent`, `Decoded`,
  `NotificationSent`, `HealthPush`, `ErrorEvent`.

## Store

`watchinese.db` (gitignored) via stdlib `sqlite3`. Migrations are ordered
`arrowwatch/migrations/NNN_*.sql`; `schema_version(version, applied_ts)` is
required and checked on every open. Tables: `frames`, `health`, `sleep`,
`steps`, `workouts`, `notifications`, `settings`.

```python
with Store("watchinese.db") as db:
    db.insert_frame(ts, "rx", raw_hex, cmd, ctrl, checksum_ok)
    db.insert_health("heart_rate", 72)
    db.export_json()                 # notification text redacted
    db.export_json(include_content=True)
    db.export_csv("health", "health.csv")
    db.prune(days=30)                # or all_notifications=True
```

Notification title/body are stored so the user can inspect their own session,
but every export redacts them unless `include_content=True` is passed.
`watchinese store prune` is the CLI wrapper added in a later milestone.

## Simulator and replay

Captures are JSONL lines of `{ts, direction, raw}`. `--simulate FILE` (TUI) and
`watchinese replay FILE` use the same loader and the same decoder path.

- `ReplayTransport` implements the transport interface: it records writes and,
  with `auto_respond=True`, answers a write from the first unused RX entry with
  the same command. That makes the handshake and screen actions testable with
  no adapter.
- `replay_events()` feeds frames through the real assembler and decoders and
  returns `FrameEvent` + `Decoded` objects. It performs no BLE operation.
- `FixedClock` gives snapshots deterministic timestamps (`--fixed-clock`).

```powershell
python scripts/watchinese.py replay tests/data/connect.jsonl
python scripts/watchinese.py replay tests/data/connect.jsonl --json
```

`tests/data/connect.jsonl` is a tiny synthetic capture (firmware, product,
battery). Larger captures stay under `captures/` and are gitignored.

## Tests

| File | Covers |
|---|---|
| `tests/test_session.py` | state order, handshake, timeout, blocked write, reconnect without replay |
| `tests/test_store.py` | schema/migrations, inserts, settings, redacted exports, prune |
| `tests/test_simulator.py` | capture parsing, deterministic replay, scripted handshake |

`npm run check` runs all of them plus the core-is-TUI-free gate.

## TUI shell (Phase 3)

Textual is an **optional** dependency (`requirements-tui.txt`); the core never
imports it. `watchinese` with no subcommand, or `watchinese tui`, launches the
console.

```powershell
python -m pip install -r requirements-tui.txt
python scripts/watchinese.py tui --simulate tests/data/connect.jsonl
python scripts/watchinese.py tui --script tests/data/connect.jsonl --fixed-clock
python scripts/watchinese.py tui --theme watchinese-light --no-animation
python scripts/watchinese.py tui --plain       # ASCII, reduced motion
```

With no configured `watch.address`, `d` scans for an `AR415`/`0xBCBC`
advertisement and connects to the strongest match. `f` is still the only
find-watch path.

- Boot splash (skipped by `--no-animation`): short logo/scanline panel, then
  the dashboard.
- Status bar (always visible): link state, watch name/address, battery meter,
  firmware, TX/RX counters, clock and a `SAFE` badge (`SIMULATED` when
  replaying). It is text plus a glyph, never color alone.
- Dashboard: identity, link/guard, last health values, quick actions; the
  connection dot breathes and the heart glyph pulses unless animation is off.
- Help (`?`) is a scrollable full reference: every global key, every screen's
  fields/buttons, startup flags, headless commands, the OTA gate, limits and
  evidence links. The arrow keys / PgUp / PgDn scroll it; `Esc` or `q` closes
  it. The bottom keybar is context-aware and shows the keys that work on the
  current screen. `i` refreshes device info (battery 72, firmware 62, product
  60, config 102) without leaving the dashboard. Blocked (`x`) explains
  `200/201/202` and the read-only alternatives.
- Multi-watch (`m`, or `tui --many`): one `Session` per watch, an open-ended
  scan that auto-adds matching AR415/NJY advertisements, `w` to switch the
  selected watch, broadcast writes and per-watch read results. See
  [`13-multi-watch.md`](13-multi-watch.md).
- Themes: `watchinese-neon` (default), `watchinese-dark`,
  `watchinese-light`, `mono`; aliases `neon`, `dark`, `light`. Each theme is a
  class-scoped CSS block, so switching does not depend on the Textual theme
  registry.
- `--no-animation`, `--plain`, `NO_COLOR` and `TERM=dumb` disable timers and
  use ASCII glyphs. The layout targets 80x24 and reflows at 120x40.
- `Ctrl+P` opens Textual's command palette. Every screen named in the help is
  implemented; nothing renders an empty placeholder.

The Phase 3 tests (`tests/test_tui.py`) run headless with `App.run_test()`
when Textual is installed and skip cleanly when it is not.

## Data screens (Phases 4-5)

- **Notifications (`n`)**: title/body inputs, app-type picker (SMS default),
  live UTF-8 byte counter against the 120-byte cap, exact cmd 11 frame preview,
  template, send, and a session history table. A send result always says
  "sent, no acknowledgement is defined"; a frame is never sent while
  disconnected and the screen says so.
- **Health (`h`)**: live HR/SpO2/BP/ECG values from pushes, "Refresh live
  (105)" for the combined home snapshot, a Today view that reads the 48-slot
  histories (`95/96/107`) and renders ASCII bars, and ECG start/stop through
  cmd 29. The idle hint states the verified limit: MActive Pro cannot start
  HR/SpO2/BP measurement on NJY, so the watch's own app must do it; only ECG
  has a start command here. The auto-connect also requests 105 once so recent
  values appear without a click.
- **Activity (`a`)**: hourly steps (`74`), sleep (`79`), seven-day sport
  (`75`) and workouts (`80`), rendered from `decoders.py` with totals and
  bars. Scripted reads that time out leave the previous data in place with a
  warning.
- **Settings (`s`)**: time, units, 12/24h, temperature unit, language, step
  goal, raise wrist, DND (with its fixed 12:00-13:30 window), sedentary and
  drink reminders, all-day HR, and four alarm slots. Every action writes a log
  line with the exact frame hex and whether it was sent.
- **Cards (`c`)**: QR/ID/receipt card (`108/109`, 230-byte cap), today's
  weather (`83`) and women's health (`110`). No forecast is written.

All screen writes go through `tui/common.py::send_packet`, which calls
`safety.assert_safe_command` before the session queue. Command 200/201/202 has
no UI path at all; the Blocked screen only explains it.

## Inspector, export and replay (Phase 6)

- **Inspector (`p`)**: live TX/RX list, filter by cmd/name/hex, decoded JSON of
  the last frame, clear, export (SQLite JSON when a store is open, else JSONL
  of the frame log), and "replay last safe RX" which re-sends a raw frame only
  after the safety guard. Blocked ids are refused with an error toast.
- Frames and notifications sent from the TUI are also written to
  `watchinese.db` when it opens; notification text is stored but every export
  redacts it unless the caller opts in.
- **Replay (`r`)**: load a JSONL capture and publish its decoded events onto the
  real event bus, driving the dashboard and inspector without BLE.

## Headless CLI

Every safe capability is reachable without Textual. All commands accept
`--json`; `activity` also accepts `--csv`.

```powershell
python scripts/watchinese.py scan --json
python scripts/watchinese.py info --address 24:06:11:50:01:A7 --json
python scripts/watchinese.py notify --body "Hello" --type sms
python scripts/watchinese.py health --hr --spo2 --bp
python scripts/watchinese.py health --ecg 30
python scripts/watchinese.py activity --steps --csv
python scripts/watchinese.py settings --show
python scripts/watchinese.py settings --set units=metric --set step_goal=8000
python scripts/watchinese.py cards qr --content "https://example.test"
python scripts/watchinese.py find --seconds 2
python scripts/watchinese.py inspect --seconds 10 --filter 0x3e
python scripts/watchinese.py store prune --days 30
python scripts/watchinese.py capabilities
python scripts/watchinese.py capabilities --fetch --yes
python scripts/watchinese.py bridge --replay tests/data/connect.jsonl --json
python scripts/watchinese.py bridge --listen 127.0.0.1:8765 --rules hooks.json
python scripts/watchinese.py update-check --address 24:06:11:50:01:A7 --yes
```

`settings --set` keys: `time`, `units`, `time_format`, `temp`, `language`,
`step_goal`, `raise_wrist`, `dnd`, `sedentary`, `drink`, `all_day_hr`,
`unbind`, `alarm`. Alarm writes read the current four slots first and update
only the named index; if the read fails the write is refused.

`capabilities --fetch` and `update-check` are the only built-in network paths.
Both require `--yes` (or an interactive confirmation), never include the watch
address, cache the raw reply under `captures/`, and label the result as
unverified server data. `update-check` reports whether the vendor advertises a
firmware update; it does not download an image or send anything to the watch.
A bridge `webhook` hook is also a network call, but only when the user's rule
file enables it.

## PC bridge

`watchinese bridge` normalises confirmed watch events into JSON lines, applies
JSON hook rules (`log`, `notify`, `webhook`, `exec`), and can serve a loopback
JSON-lines control socket. The socket accepts `ping`, `status`, `notify` and
`find` (only with `--allow-find`); `exec` is refused unless `--allow-exec`.
`--replay FILE` runs the same path offline. Full event/rule reference:
[`docs/11-interface-hooks-and-pc-bridge.md`](11-interface-hooks-and-pc-bridge.md).

## Phase 7 hardware checklist (unchecked - no watch attached)

No AR415PRO was connected during this run, so none of these is claimed:

- [ ] connect and reach `READY` with `RX > 0`
- [ ] handshake steps all reply (time, 62, 60, 102, 103, 79) and battery reads
- [ ] notification displays on the watch (exact cmd 11 frame recorded)
- [ ] live HR / SpO2 / BP pushes and cmd 120 ECG stream
- [ ] sleep (`79`), hourly steps (`74`), sport (`75`), workouts (`80`)
- [ ] settings writes (units, 12/24h, temp, language, goal, wrist, DND,
      reminders, all-day HR) and alarm read/modify
- [ ] QR card, today's weather, women's health
- [ ] inspector replay of a real safe frame

Until these are checked with a capture, the sleep/workout decoders and the
settings payloads remain best-effort. `npm run check` is green; that is not a
hardware result.

## Limits in this milestone

- No hardware run exists yet for the new screens; `docs/09` still marks
  sleep/workout layout as best-effort. Phase 7 (live checklist) is unchecked
  until a watch is attached.
- The screens use Textual's stable `Static`/`Input`/`Button`/`Select` widgets;
  there is no mouse-only interaction and every state also has a text label.
- Textual is optional. Without it, `watchinese tui` falls back to the lite
  console in an interactive terminal; `watchinese tui --lite` selects it
  explicitly. `scan`, `info`, `replay` and the whole core still work.

## Lite console (zero dependencies)

`arrowwatch/tui/lite.py` is a second front end for terminals where installing
Textual is undesirable: Termux on Android, recovery shells, locked-down
machines. It imports only the standard library and renders plain ASCII.

```
arrowwatch/tui/lite.py     LiteApp (state, keys, render) + terminal loop
arrowwatch/tui/text.py     width-aware clip/pad/short/bars (shared)
tools/build_phone.py       zipapp builder -> dist/watchinese
```

Design points:

- `LiteApp.on_event` reduces the same `EventBus` events as the Textual app, so
  the simulator, session and decoders are shared; only rendering differs.
- `LiteApp.render(width, height)` returns exactly `height` lines of `width`
  display columns. Tests drive it (and `handle_key`) without a terminal and
  cover 40x14 and 20x8 layouts, including CJK-width clipping.
- `run_lite` owns the terminal: the alternative screen buffer, `termios`
  cbreak on POSIX, `msvcrt` plus VT mode on Windows, arrow/escape decoding,
  and a 1 s clock tick.
- A daemon asyncio loop thread runs session work; the bus callbacks mutate the
  app state, and the render loop drains keys every 200 ms.
- Writes still go through `Session.write_frame` and
  `safety.assert_safe_command`; notifications preview the exact frame and say
  `NOT SENT (no link)` when there is no READY session.
- The zipapp contains no Textual and no bleak, so `python dist/watchinese`
  works from Termux's `python` package alone. SQLite migrations are read from
  the package through `importlib.resources` when the checkout is not on disk.
- Termux has no BLE API: the phone build is for replay, simulation, frame
  inspection and the (offline) command preview. Live reads stay on the PC; see
  [`docs/12-android-tmux.md`](12-android-tmux.md).