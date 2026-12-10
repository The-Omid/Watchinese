"""Always-visible status bar: link, identity, battery, counters and guard."""

from __future__ import annotations

from textual.widgets import Static


def battery_meter(percent: int | None, width: int = 10) -> str:
    # Parentheses, not square brackets: Textual Static parses Rich markup.
    if percent is None:
        return "(" + "-" * width + ") --%"
    filled = max(0, min(width, round(width * percent / 100)))
    return "(" + "#" * filled + "-" * (width - filled) + f") {percent}%"


class StatusBar(Static):
    def __init__(self, *args, **kwargs) -> None:
        kwargs.setdefault("markup", False)
        super().__init__(*args, **kwargs)

    def update_status(self, *, link: str = "DISCONNECTED", watch: str = "-",
                      address: str = "-", battery: int | None = None,
                      firmware: str = "-", clock: str = "",
                      tx: int = 0, rx: int = 0, simulated: bool = False,
                      multi: bool = False, plain: bool = False) -> None:
        dot = "o" if plain else ("*" if link == "READY" else
                                 ("!" if link == "DEGRADED" else "."))
        mode = ("SIMULATED" if simulated else
                ("MULTI" if multi else "SAFE"))
        battery_text = battery_meter(battery, width=6)
        self.update(
            f"{dot} {link:<12} {watch} {address}  batt {battery_text}  "
            f"fw {firmware}  TX {tx} RX {rx}  {clock}  {mode}")