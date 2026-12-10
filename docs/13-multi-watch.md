# Multi-watch mode

Date: 2026-12-10. Target: Arrow AR415PRO, firmware `NJ-F3W-2.0.2`.
No watch was attached for this pass; the group layer is offline-tested with
fake transports and the TUI tests run headless.

## 1. What "many" means

A single watch normally accepts one BLE central, but one PC BLE adapter can
hold **several watch links at once**. Multi-watch mode opens one
`Session` per watch instead of one shared connection:

```
PC (central)
  ├── Session A  bus A  ── watch A (AR415PRO)
  ├── Session B  bus B  ── watch B (AR415PRO)
  └── Session C  bus C  ── watch C (AR415PRO)
```

`arrowwatch/group.py::WatchGroup` owns the targets, deduplicates by address,
keeps scanning while the app is open, and fans commands out. It does not change
the NJY wire format and never sends a new command.

## 2. TUI

| Key | Action |
|---|---|
| `m` | toggle multi-watch mode |
| `d` | in multi mode: start the open-ended scan; press again to stop and disconnect |
| `w` | select the next ready watch (identity/health panels) |
| `y` / `i` / `f` | broadcast sync / device-info / find to every ready watch |
| `n` / `s` / `c` / `p` / `r` | writes broadcast to every ready watch |

Start directly in multi mode:

```powershell
python scripts/watchinese.py tui --many
python scripts/watchinese.py tui --many --scan-interval 3 --max-watches 4
```

`watch.multi = true` in `watchinese.toml` does the same at startup. The status
bar shows `MULTI`; the dashboard lists up to five targets with `*` for ready
and `-` for connecting/disconnected, plus `ready/total`.

### Scan and add

`d` starts `WatchGroup.scan_loop()`:

- every `watch.scan_interval` seconds (default 5 s), it runs the normal
  `scanner.scan()`;
- advertisements must match `watch.name` (default `AR415`) **and** carry the
  NJY fingerprint (`0xBCBC` manufacturer id or `000001ff` service);
- an address already in the target list is refreshed, not re-added;
- a new address gets its own bus and session, then the normal handshake;
- scanning continues until `d` stops it or the app closes. A failed connection
  is recorded on the target and retried on a later scan.

`--max-watches N` caps the list; `0` means no cap. The adapter itself may have
a lower simultaneous-connection limit; Windows commonly allows around seven
per adapter but this is hardware/driver specific.

### Broadcast vs fan-out

- **Writes** (`notify`, settings, cards, find, ECG, replay) use
  `WatchGroup.broadcast()`: one `write_frame` per ready watch, collected into a
  per-watch result. A blocked `200/201/202` raises before any watch is touched.
- **Reads** (`72`, `60`, `62`, `102`, `95`, `96`, `107`, `105`, `74`, `75`,
  `79`, `80`) use `WatchGroup.request_all()`: one request per ready watch, with
  a per-watch timeout. A slow or missing watch returns an exception value; it
  does not hide another watch's reply.
- The TUI reports `replied/total` for reads and `sent to N` for writes.

## 3. Headless CLI

```powershell
# Scan for 30 s, connect to every AR415 found, then disconnect
python scripts/watchinese.py group --seconds 30

# Broadcast one notification once, keep scanning for 60 s
python scripts/watchinese.py group --seconds 60 --notify "Lab is open" --type sms

# Seed one address, broadcast find, poll 105 every 30 s
python scripts/watchinese.py group --address 24:06:11:50:01:A7 `
    --find --poll 30 --seconds 120

# One scan only, then print the target table and exit
python scripts/watchinese.py group --once --json
```

`group` prints each connected target and every broadcast result. It uses the
same `WatchGroup` as the TUI, so the filtering, dedup and safety rules are
identical.

## 4. Config

```toml
[watch]
name = "AR415"
multi = true          # start the TUI in multi mode
scan_interval = 5.0   # seconds between auto-add scans
max_watches = 0       # 0 = no cap
# address = "24:06:11:50:01:A7"   # optional seed target
```

`watch.address` is a seed in multi mode (it is added before scanning); in
single mode it is the only target.

## 5. Event attribution and logs

Each target has its own `EventBus`. `WatchGroup.on_event(address, event)` keeps
the watch address, so the TUI stores per-watch state for the dashboard and the
switcher. In-memory frame/decoded logs carry an `address` field.

SQLite currently stores frames/notifications for the **selected** watch only:
the `frames` and `notifications` tables have no source column. Writing all
watches into one table would silently mix them, so the TUI deliberately does
not persist non-selected target frames. A future migration can add a `source`
column if per-watch history in SQLite is needed.

## 6. Safety and limits

- The OTA gate is absolute: `cmd 200/201/202` raise before any broadcast.
- Find-watch remains opt-in (`f`, `--find`); it plays an alert on every ready
  watch.
- Multi mode still requires MActive Pro to be disconnected, one central per
  watch.
- Continuous scanning costs radio time and battery. Increase
  `scan_interval` or stop with `d` when the set is stable.
- A watch that disconnects becomes `DEGRADED`/`DISCONNECTED`; queued writes are
  dropped (same non-replay rule as single mode). The next scan can reconnect it.
- The lite/Termux console is offline-first; multi-watch live connections stay
  on a PC with bleak.

## 7. Evidence and tests

- `arrowwatch/group.py` - `WatchGroup`, `WatchTarget`, `BroadcastResult`,
  advertisement filter.
- `arrowwatch/tui/app.py` - `m`/`w` actions, per-target state, broadcast reads.
- `arrowwatch/tui/common.py` - `send_packet` broadcast and `request_all`.
- `scripts/watchinese.py group` - headless fan-out.
- `tests/test_group.py` - add/dedup/filter, broadcast, blocked OTA, per-watch
  request failure, max cap, removal.
- `tests/test_tui.py` - multi-mode toggle and context keybar.

No hardware result is claimed: whether a specific adapter can hold N links,
and how the watches behave when scanned while connected, still needs a live
run with two or more AR415PRO units.