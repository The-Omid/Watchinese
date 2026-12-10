"""Shared Textual helpers: themed screens, status refresh, safe sends."""

from __future__ import annotations

from textual.screen import Screen

from .. import njy, safety
from ..session import SessionState
from .text import bars, short  # noqa: F401 - re-exported for the screens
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
                multi=getattr(self.app, "multi", False),
                plain=getattr(self.app, "plain", False))
            self.query_one("#keybar", KeyBar).update_keys(
                plain=getattr(self.app, "plain", False),
                context=getattr(self, "KEYBAR_CONTEXT", None))
        except Exception:
            # Status widgets are optional while a screen is still composing.
            pass

    def refresh_panels(self) -> None:
        self.update_status()


async def send_packet(app, packet: bytes, label: str = "") -> tuple[bool, str]:
    """Write one frame to the selected watch or broadcast it.

    In multi-watch mode the frame goes to every ready watch and the result
    reports per-watch success. The frame is still previewed by the caller when
    there is no link. Safety is enforced by ``Session.write_frame`` and checked
    here first so a screen never implies a blocked frame could be sent.
    """
    frame = njy.parse(packet)
    if frame is None:
        return False, "not a valid NJY frame"
    safety.assert_safe_command(frame.command)
    name = label or frame.name
    group = getattr(app, "group", None)
    if group is not None and getattr(app, "multi", False):
        results = await group.broadcast(packet)
        if not results:
            return False, f"{name}: not sent (no link)"
        ok = [result for result in results if result.ok]
        failed = [result for result in results if not result.ok]
        if not failed:
            return True, f"{name}: sent to {len(ok)} watch(es)"
        details = "; ".join(f"{result.address}: {result.error}"
                            for result in failed)
        return bool(ok), (f"{name}: sent to {len(ok)}/{len(results)} "
                          f"watch(es); {details}")
    session = getattr(app, "session", None)
    if session is None or session.state is not SessionState.READY:
        return False, f"{name}: not sent (no link)"
    await session.write_frame(packet)
    return True, f"{name}: sent {packet.hex()}"


async def request_all(app, command: int, payload: bytes = b"\x00",
                      timeout: float = 3.0):
    """Read one command from the selected watch or every ready watch.

    Returns ``{address: Frame | Exception}``. In single-watch mode the key is
    the current address (or ``"watch"``). Failures are values, not exceptions,
    so one slow watch cannot hide the others.
    """
    group = getattr(app, "group", None)
    if group is not None and getattr(app, "multi", False):
        return await group.request_all(command, payload=payload,
                                       timeout=timeout)
    session = getattr(app, "session", None)
    if session is None or session.state is not SessionState.READY:
        return {}
    address = (getattr(app, "state", {}) or {}).get("address") or "watch"
    try:
        return {address: await session.request(command, payload=payload,
                                               timeout=timeout)}
    except Exception as exc:
        return {address: exc}


def first_frame(results):
    """Return the first successful ``njy.Frame`` from ``request_all``."""
    for value in (results or {}).values():
        if isinstance(value, njy.Frame):
            return value
    return None


def reply_counts(results) -> tuple[int, int]:
    """``(replied, total)`` for a ``request_all`` result map."""
    total = len(results or {})
    replied = sum(1 for value in (results or {}).values()
                  if isinstance(value, njy.Frame))
    return replied, total