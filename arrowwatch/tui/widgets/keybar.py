"""One-line, context-aware keyboard legend (ASCII-safe with --plain)."""

from __future__ import annotations

from textual.widgets import Static

DEFAULT_KEYS = ["q quit", "? help", "Esc back", "Ctrl+P palette",
                "SAFE: OTA blocked"]

# Each screen shows the keys that actually work there. Keep entries short:
# the bar is one line and is clipped on narrow terminals.
CONTEXT_KEYS = {
    "dashboard": ["q quit", "d connect", "y sync", "f find", "i info",
                  "? help", "Ctrl+P palette"],
    "multi": ["q quit", "d scan/stop", "w next watch", "m single mode",
              "y sync all", "f find all", "i info all", "? help"],
    "notifications": ["Esc back", "Enter send", "Tab next field",
                      "Send / template / clear", "120 B body cap"],
    "health": ["Esc back", "live 105", "today 95/96/107",
               "ECG start/stop 29", "HR/SpO2/BP need the watch app"],
    "activity": ["Esc back", "Steps 74", "Sleep 79", "Sport 75",
                 "Workouts 80"],
    "settings": ["Esc back", "Tab next", "Enter press", "frame shown per write",
                 "OTA never sent"],
    "cards": ["Esc back", "QR 108/109", "Weather 83", "Women 110",
              "230 B QR cap"],
    "inspector": ["Esc back", "type to filter", "Clear", "Export JSON",
                  "Replay last safe RX"],
    "replay": ["Esc back", "type a capture path", "Load", "Publish to screens"],
    "blocked": ["Esc back", "200/201/202 refused", "read-only alternatives"],
    "help": ["Esc back", "q back", "scroll with arrows / PgUp / PgDn"],
}


class KeyBar(Static):
    def update_keys(self, plain: bool = False, context: str | None = None) -> None:
        sep = " | " if plain else "  "
        keys = CONTEXT_KEYS.get(context or "dashboard", DEFAULT_KEYS)
        self.update(sep.join(keys))
