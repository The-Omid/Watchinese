"""One-line keyboard legend, ASCII-safe when --plain is used."""

from __future__ import annotations

from textual.widgets import Static


class KeyBar(Static):
    def update_keys(self, plain: bool = False) -> None:
        sep = " | " if plain else "  "
        keys = [
            "q quit", "d connect", "y sync", "f find", "g dashboard",
            "? help", "Ctrl+P palette", "SAFE: OTA blocked",
        ]
        self.update(sep.join(keys))