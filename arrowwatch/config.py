"""Configuration loading for the console.

``watchinese.toml`` is optional. Defaults are safe: no automatic find-watch,
no network, no animation dependence. ``tomllib`` exists on Python 3.11+; on
older interpreters the module reports a clear error only if a config file is
actually present.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any

try:  # Python 3.11+
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - 3.10 fallback
    tomllib = None  # type: ignore[assignment]

CONFIG_FILENAME = "watchinese.toml"


class ConfigError(ValueError):
    """Raised when ``watchinese.toml`` cannot be parsed or has a bad value."""


@dataclass
class WatchConfig:
    address: str | None = None
    name: str = "AR415"
    scan_timeout: float = 8.0
    scan_attempts: int = 3
    connect_retries: int = 3
    write_pace_ms: int = 30
    request_timeout: float = 5.0
    auto_find_watch: bool = False   # must stay false unless the user opts in
    multi: bool = False             # start in multi-watch mode
    scan_interval: float = 5.0      # seconds between auto-add scans
    max_watches: int = 0            # 0 = no cap


@dataclass
class UiConfig:
    theme: str = "watchinese-neon"
    animation: bool = True
    plain: bool = False
    fps: int = 30
    reduced_motion: bool = False
    # Lite console on a phone: connect to a PC bridge over the LAN.
    bridge: str | None = None
    bridge_token: str | None = None


@dataclass
class StoreConfig:
    path: str = "watchinese.db"
    capture_dir: str = "captures"
    retain_days: int = 30
    redact_content: bool = True


@dataclass
class NetworkConfig:
    allow_vendor_lookup: bool = False   # capabilities --fetch must opt in


@dataclass
class Config:
    watch: WatchConfig = field(default_factory=WatchConfig)
    ui: UiConfig = field(default_factory=UiConfig)
    store: StoreConfig = field(default_factory=StoreConfig)
    network: NetworkConfig = field(default_factory=NetworkConfig)
    source: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "watch": {f.name: getattr(self.watch, f.name) for f in fields(self.watch)},
            "ui": {f.name: getattr(self.ui, f.name) for f in fields(self.ui)},
            "store": {f.name: getattr(self.store, f.name) for f in fields(self.store)},
            "network": {f.name: getattr(self.network, f.name)
                        for f in fields(self.network)},
        }


def _apply(obj: Any, values: dict[str, Any], section: str) -> None:
    types = {f.name: f.type for f in fields(obj)}
    for key, value in values.items():
        if key not in types:
            raise ConfigError(f"unknown key {section}.{key!r} in {CONFIG_FILENAME}")
        setattr(obj, key, value)


def load_config(path: str | Path | None = None) -> Config:
    """Load ``watchinese.toml``; return defaults when the file is absent.

    ``path`` may be a file or a directory. An explicitly supplied path that
    does not exist raises ``ConfigError``; the implicit cwd file is optional.
    """
    explicit = path is not None
    candidate = Path(path) if path else Path.cwd() / CONFIG_FILENAME
    if candidate.is_dir():
        candidate = candidate / CONFIG_FILENAME

    config = Config()
    if not candidate.is_file():
        if explicit:
            raise ConfigError(f"config file not found: {candidate}")
        return config
    if tomllib is None:  # pragma: no cover - only on Python 3.10
        raise ConfigError("reading TOML needs Python 3.11+ (tomllib)")

    try:
        with candidate.open("rb") as fh:
            data = tomllib.load(fh)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ConfigError(f"cannot read {candidate}: {exc}") from exc

    config.source = str(candidate)
    for section, values in data.items():
        target = getattr(config, section, None)
        if not hasattr(target, "__dataclass_fields__"):
            raise ConfigError(f"unknown section {section!r} in {CONFIG_FILENAME}")
        if not isinstance(values, dict):
            raise ConfigError(f"section {section!r} must be a table")
        _apply(target, values, section)

    if config.watch.auto_find_watch:
        raise ConfigError(
            "watch.auto_find_watch must stay false: find-watch is an explicit "
            "action (press f or run `watchinese find`).")
    return config


def resolve_path(config: Config, value: str) -> Path:
    """Resolve a store/capture path relative to the config file's directory."""
    path = Path(value)
    if path.is_absolute() or not config.source:
        return path
    return Path(config.source).resolve().parent / path