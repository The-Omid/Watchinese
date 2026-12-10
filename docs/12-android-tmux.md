# Running the console on Android (Termux + tmux)

Date: 2026-12-10. This guide builds `dist/watchinese`, a **single executable
file** with **no pip dependencies**, and runs it in tmux on Android.

## What the phone build is

`tools/build_phone.py` packs the `arrowwatch` package and the CLI into a Python
zipapp:

```
dist/watchinese       one file: shebang + zip (about 100 KiB)
dist/connect.jsonl    small synthetic capture for the offline demo
```

The lite console (`watchinese tui --lite`, `arrowwatch/tui/lite.py`) uses only
the standard library: no Textual, no bleak, no curses, no compiled extensions.
It renders plain ASCII in the alternative screen buffer and reads single keys
through `termios` on Android/Linux or `msvcrt` on Windows.

**The one prerequisite is Termux's `python` package.** "Zero dependencies"
means zero `pip install` steps; Python itself is the interpreter that runs the
zipapp. If you need a native ELF with no interpreter at all, that is a port,
not a build flag, and this repository does not ship one.

## "No BLE found" on the phone: use the PC bridge

Android does not expose its BLE stack to terminal apps, so `bleak` cannot see
the adapter inside Termux. This is not a bug in the build and there is no
package that fixes it. The supported path is the **PC bridge**: the PC keeps
the BLE link and the phone connects to it over the LAN.

On the PC (in the repo, with the watch awake and MActive Pro closed):

```powershell
python scripts/watchinese.py bridge --listen 0.0.0.0:8765 `
    --token change-this-secret --allow-find --poll 30
```

- `--listen 0.0.0.0` exposes the socket on every interface; a token is
  mandatory for non-loopback listeners. Pick a real secret.
- `--poll 30` asks the watch for the combined `cmd 105` block (HR / SpO2 / BP /
  steps / ECG) every 30 s and broadcasts it as `health.live`.
- `--allow-find` is required if you want to play the find-watch alert from the
  phone. It is off by default because it makes noise.
- The PC firewall must allow inbound TCP 8765 on the private network. Windows
  prompts the first time; choose "Private networks", or add a rule for the
  Python interpreter.
- Find the PC's LAN address with `ipconfig` (Windows) or `ip addr`
  (Linux/macOS). The phone and the PC must be on the same network; do not use
  `127.0.0.1` on the phone.

On the phone, in the same tmux session:

```sh
./watchinese tui --lite --bridge 192.168.1.20:8765 --bridge-token change-this-secret
```

The status bar shows `bridge UP` and the dashboard shows the PC link state. The
phone reconnects automatically with backoff. What works from the phone:

| Key | Through the bridge |
|---|---|
| `n` | send a cmd-11 notification (the PC builds and writes the frame) |
| `f` | find-watch alert (PC needs `--allow-find`) |
| `y` | read 105 + 95/96/107 (read-only allowlist) |
| `i` | read battery/firmware/product/config (72/62/60/102) |
| `h` | health values and day-history bars from the broadcast events |
| `p` | every event frame the PC broadcasts |
| `d` | bridge status (BLE itself stays on the PC) |

Reads are limited to `bridge.READ_ONLY_COMMANDS`; `y`/`i` cannot send a write.
ECG start/stop is a write (`cmd 29`) and stays on the PC. The token is sent in
clear text over TCP: use a trusted LAN or `ssh -L` tunnel. Without a PC, the
phone remains offline-first:

- `--simulate FILE` drives the real session/decoder path from a capture.
- The replay screen (`r`) loads any JSONL capture.
- The inspector (`p`) shows decoded frames, health and device fields.
- `watchinese notify/health/info/...` still work on a PC with bleak.

## 1. Build on the PC

From the repository root:

```powershell
npm run build
# or: python tools/build_phone.py
```

The builder verifies its own output by running the artifact: `--version`,
`capabilities --json`, and a real SQLite migration via `store prune`. A broken
zip, a missing module or an unreadable migration fails the build.

Artifacts land in `dist/` (gitignored). Options:

```powershell
python tools/build_phone.py --out C:\temp\watchinese --no-demo
```

## 2. Install the phone side

Use a Termux build from F-Droid or the Termux GitHub releases; the Play Store
build is obsolete and its packages fail. Then:

```sh
pkg update
pkg install python tmux
python --version          # 3.10+ is required
```

## 3. Copy the files

Pick one:

```sh
# A. Serve from the PC (run this in the repo root on the PC)
python -m http.server 8000
# then on the phone:
pkg install curl
mkdir -p ~/watchinese && cd ~/watchinese
curl -O http://<PC-LAN-IP>:8000/dist/watchinese
curl -O http://<PC-LAN-IP>:8000/dist/connect.jsonl
```

```sh
# B. scp (install openssh on both sides; sshd on the phone via `sshd`)
scp dist/watchinese dist/connect.jsonl <phone>:./
```

```sh
# C. Shared storage: copy with a file manager or USB, then move it into $HOME.
termux-setup-storage
cp ~/storage/downloads/watchinese ~/watchinese/
```

Keep the binary in `$HOME` (for example `~/watchinese/`). `/sdcard` is often
mounted `noexec`, so a copied binary there will not run.

```sh
cd ~/watchinese
chmod +x watchinese
./watchinese --version
```

## 4. Run it in tmux

```sh
tmux new -s watch
./watchinese tui --lite
```

Or with the bundled capture, so the dashboard has data immediately:

```sh
./watchinese tui --lite --simulate connect.jsonl
```

Or against the PC bridge for a real watch:

```sh
./watchinese tui --lite --bridge 192.168.1.20:8765 --bridge-token change-this-secret
```

Detach with `Ctrl-b d`, reattach with `tmux attach -t watch`. Interactive
commands:

| Key | Action |
|---|---|
| `q` | quit |
| `?` | help |
| `g` | dashboard |
| `n` | notification composer (cmd 11) |
| `h` | health; `y` refresh, `e` start ECG, `E` stop |
| `p` | protocol inspector |
| `r` | replay a JSONL capture |
| `x` | blocked commands |
| `Esc` | back to the dashboard |
| `Up/Down`, `PgUp/PgDn`, `Home/End` | scroll |

On the notification screen `Tab` moves between Title, Body and App type;
`Up/Down` changes the type; `Enter` sends or reports `NOT SENT (no link)` with
the exact frame hex.

The Termux extra-keys row provides `Esc`, arrows and `Tab`; enable it from the
Termux drawer ("Extra keys"). Without those keys, tmux can send them for you:

```sh
tmux send-keys -t watch Escape
tmux send-keys -t watch Up
```

## 5. Suggested tmux settings

`~/.tmux.conf`:

```tmux
set -g default-terminal "tmux-256color"
set -g mouse on
set -sg escape-time 10
set -g history-limit 5000
set -g status-style "bg=colour236,fg=colour250"
set -g status-left "[watch] "
set -g status-right "%H:%M"
```

Then `tmux source-file ~/.tmux.conf`. A phone in portrait is often 40-50
columns; the lite UI reflows to the terminal, and `watchinese render` logic is
tested down to 20x8.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `needs an interactive terminal; run it inside tmux` | Start it inside tmux or a real terminal emulator. Pipes and captured output are refused. |
| `permission denied` | `chmod +x watchinese`; keep it in `$HOME`, not `/sdcard`. |
| `ModuleNotFoundError: No module named ...` | Rebuild with `npm run build`; the artifact must contain `arrowwatch/`. Do not run the artifact from an extracted partial tree. |
| Garbled box drawing | The lite UI is ASCII only; check `LANG`/`LC_ALL` (Termux defaults to UTF-8). |
| Wrong size after rotating | The screen redraws once per second and on every key; press any key or `g`. |
| Notification says `NOT SENT (no link)` | Either start the PC bridge and pass `--bridge HOST:PORT`, or accept the offline preview. BLE is unavailable in Termux. |
| `bridge ... unavailable: Connection refused` | The bridge process is not listening on that IP/port: check `--listen 0.0.0.0:8765`, the PC's LAN IP, and the firewall. |
| `bridge: bad token` / connection closes immediately | `--bridge-token` does not match the PC's `--token`. |
| `bridge: read failed: no watch link` | The PC has not connected to the watch. Keep it awake, close MActive Pro, and confirm the PC console shows `READY`. |
| `bridge: find failed: find-watch is disabled` | Restart the PC bridge with `--allow-find`. |
| `store` errors | The zipapp reads migrations from the package; rebuild if you added a `NNN_*.sql` file. |

## Updating

Rebuild on the PC, copy the new `watchinese` over the old one, and restart the
tmux session. Version check:

```sh
./watchinese --version
```

## Safety

The phone build carries the same core guard as every other entry point:
`cmd 200/201/202` (dial/contact transfer) and firmware writes are refused
before a byte is queued. Replay and simulation never use BLE. Find-watch is
still an explicit key (`f`) and is never automatic.