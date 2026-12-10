"""Watchinese theme palettes and the generated Textual stylesheet.

The stylesheet contains the neon base plus one class-scoped override per
theme (``.theme-watchinese-light`` etc.). Screens add their theme class on
mount, so switching themes does not depend on Textual's theme registry.
"""

from __future__ import annotations

THEMES: dict[str, dict[str, str]] = {
    "watchinese-neon": {
        "background": "#0b0f14",
        "surface": "#111820",
        "border": "#1f2937",
        "primary": "#22d3ee",
        "accent": "#f59e0b",
        "success": "#22c55e",
        "error": "#ef4444",
        "text": "#e5e7eb",
        "muted": "#64748b",
    },
    "watchinese-dark": {
        "background": "#141414",
        "surface": "#1d1d1d",
        "border": "#333333",
        "primary": "#7dd3fc",
        "accent": "#fbbf24",
        "success": "#4ade80",
        "error": "#f87171",
        "text": "#e5e5e5",
        "muted": "#8a8a8a",
    },
    "watchinese-light": {
        "background": "#f6f7f9",
        "surface": "#ffffff",
        "border": "#d1d5db",
        "primary": "#0369a1",
        "accent": "#b45309",
        "success": "#15803d",
        "error": "#b91c1c",
        "text": "#111827",
        "muted": "#6b7280",
    },
    "mono": {
        "background": "#000000",
        "surface": "#000000",
        "border": "#808080",
        "primary": "#ffffff",
        "accent": "#ffffff",
        "success": "#ffffff",
        "error": "#ffffff",
        "text": "#ffffff",
        "muted": "#a0a0a0",
    },
}

ALIASES = {
    "neon": "watchinese-neon",
    "watchinese": "watchinese-neon",
    "dark": "watchinese-dark",
    "light": "watchinese-light",
}


def normalize_theme(name: str | None) -> str:
    if not name:
        return "watchinese-neon"
    key = ALIASES.get(name.strip().lower(), name.strip().lower())
    if key not in THEMES:
        raise ValueError(f"unknown theme {name!r}; choose "
                         + ", ".join(sorted(THEMES)))
    return key


def theme_class(name: str | None) -> str:
    return "theme-" + normalize_theme(name)


def _rules(selector: str, c: dict[str, str]) -> str:
    border = "solid" if c["muted"] == c["text"] else "round"
    return f"""
{selector} {{
    background: {c['background']};
    color: {c['text']};
}}
{selector} #status {{
    background: {c['surface']};
    color: {c['primary']};
}}
{selector} #keybar {{
    background: {c['surface']};
    color: {c['muted']};
}}
{selector} .panel {{
    border: {border} {c['border']};
}}
{selector} .panel-title {{
    color: {c['accent']};
}}
{selector} .panel-ok {{
    color: {c['success']};
}}
{selector} .panel-alert {{
    color: {c['error']};
}}
{selector} .muted {{
    color: {c['muted']};
}}
"""


def build_css() -> str:
    base = """
Screen {
    padding: 0;
}
#status {
    dock: top;
    height: 1;
    padding: 0 1;
}
#keybar {
    dock: bottom;
    height: 1;
    padding: 0 1;
}
#body {
    padding: 1 2;
}
#help-scroll {
    height: 1fr;
    padding: 0 2;
}
#help-body {
    width: 1fr;
}
.panel {
    padding: 1 2;
    margin: 0 1 1 0;
    height: auto;
}
.panel-title {
    text-style: bold;
}
#help-body {
    padding: 1 2;
}
#boot {
    width: 1fr;
    height: 1fr;
    padding: 2 4;
    text-align: center;
    color: #22d3ee;
}
Input {
    width: 18;
}
#note-title, #note-body, #insp-filter {
    width: 1fr;
}
#replay-path {
    width: 40;
}
.tiny {
    width: 8;
}
"""
    base += _rules("Screen", THEMES["watchinese-neon"])
    for name, colors in THEMES.items():
        base += _rules("." + theme_class(name), colors)
    return base