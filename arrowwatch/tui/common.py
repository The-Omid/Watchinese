"""Shared Textual helpers: themed screens, status refresh, safe sends."""

from __future__ import annotations

from textual.screen import Screen

from .. import njy, safety
from ..session import SessionState
from .theme import theme_class
from .widgets.keybar import KeyBar
from .widgets.status_bar import StatusBar


class ThemedScreen(Screen):
    def apply_theme(self) -> None:
        theme = getattr(self.app, "theme_name", "watchinese-neon")
        self.add_class(theme_class(theme))

    def update_status(self) -> None:
        state = getattr(self.app, "state", {})
        if not state:
            return
        try:
            self.query_one("#status", StatusBar).update_status(
                link=state.get("link", "DISCONNECTED"),
                watch=state.get("watch", "-"),
                address=state.get("address", "-"),
                battery=state.get("battery"),
                firmware=state.get("firmware", "-"),
                clock=state.get("clock", ""),
                tx=state.get("tx", 0), rx=state.get("rx", 0),
                simulated=getattr(self.app, "simulated", False),
                plain=getattr(self.app, "plain", False))
            self.query_one("#keybar", KeyBar).update_keys(
                plain=getattr(self.app, "plain", False))
        except Exception:
            # Status widgets are optional while a screen is still composing.
            pass

    def refresh_panels(self) -> None:
        self.update_status()


async def send_packet(app, packet: bytes, label: str = "") -> tuple[bool, str]:
    """Write one frame through the session, or report that it was not sent.

    The frame is still previewed by the caller when there is no link. Safety
    is enforced by ``Session.write_frame`` and checked here first so a screen
    never implies a blocked frame could be sent.
    """
    frame = njy.parse(packet)
    if frame is None:
        return False, "not a valid NJY frame"
    safety.assert_safe_command(frame.command)
    session = getattr(app, "session", None)
    if session is None or session.state is not SessionState.READY:
        return False, f"{label or frame.name}: not sent (no link)"
    await session.write_frame(packet)
    return True, f"{label or frame.name}: sent {packet.hex()}"


def short(text: str, limit: int = 200) -> str:
    return text if len(text) <= limit else text[:limit - 1] + "…"


def bars(values: list[float], width: int = 48) -> str:
    """One-line ASCII bars; always returns exactly ``width`` glyphs."""
    if not values:
        return " " * width
    values = list(values)[-width:]
    values += [0] * (width - len(values))
    peak = max(values) or 1
    chars = " .:-=+*#%@"
    return "".join(chars[min(len(chars) - 1, int(v / peak * (len(chars) - 1)))]
                   for v in values)