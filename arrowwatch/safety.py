"""Central safety gate. Every write path must call :func:`assert_safe_command`.

The OTA range (cmd 200/201/202) is absolute: the guard rejects it before any
transport can send a byte. A UI check is not enough; the TUI, CLI, simulator
and session queue all go through this module.
"""

from __future__ import annotations

from typing import Any

# Firmware / watchface / contact transfer. See docs/05-roadmap-and-risks.md.
BLOCKED_COMMANDS = frozenset({200, 201, 202})

BLOCKED_REASONS = {
    200: "OTA_START begins a firmware/dial/contact transfer; the format is not reversed.",
    201: "OTA_DATA writes transfer chunks; a malformed image can brick the watch.",
    202: "OTA_END commits a transfer; a failed commit can leave the watch unbootable.",
}

REDACTED = "[redacted]"
_CONTENT_KEYS = frozenset({"title", "content", "body", "message", "text",
                           "sender", "caller"})


class BlockedCommand(ValueError):
    """Raised when a caller tries to use a command that is refused by policy."""


def is_blocked(cmd: int) -> bool:
    return cmd in BLOCKED_COMMANDS


def assert_safe_command(cmd: int) -> int:
    """Return ``cmd`` if it may be written, else raise :class:`BlockedCommand`.

    Unknown ids are allowed through: the block list is a firmware-write policy,
    not an allowlist of every verified command (which lives in ``commands.py``).
    """
    if not isinstance(cmd, int) or not 0 <= cmd <= 255:
        raise ValueError(f"command id must be a byte, got {cmd!r}")
    if cmd in BLOCKED_COMMANDS:
        raise BlockedCommand(
            f"cmd {cmd} is blocked: {BLOCKED_REASONS[cmd]} "
            "See docs/05-roadmap-and-risks.md.")
    return cmd


def redact_text(value: str, *, include_content: bool = False) -> str:
    """Redact personal notification text unless the caller opts in."""
    if include_content or not value:
        return value
    return REDACTED


def redact_mapping(data: dict[str, Any], *,
                   include_content: bool = False) -> dict[str, Any]:
    """Return a copy of ``data`` with personal text fields redacted."""
    if include_content:
        return dict(data)
    out: dict[str, Any] = {}
    for key, value in data.items():
        if key in _CONTENT_KEYS and isinstance(value, str):
            out[key] = REDACTED if value else value
        elif isinstance(value, dict):
            out[key] = redact_mapping(value, include_content=include_content)
        else:
            out[key] = value
    return out