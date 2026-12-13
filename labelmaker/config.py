"""Remember the user's last settings between runs.

Tape cassettes get changed rarely, so reopening the app on the wrong tape
width is a reliable way to waste tape.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

APP_NAME = "labelmaker"
DEFAULTS: dict[str, Any] = {
    "width_mm": 12,
    "auto_width": True,
    "font_family": "DejaVu Sans",
    "bold": True,
    "fit_to_tape": True,
    "font_size": 48,
    "copies": 1,
    "mirror": False,
    "auto_cut": True,
    "extra_margin_mm": 0,
}


def config_path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return Path(base) / APP_NAME / "settings.json"


def load() -> dict[str, Any]:
    settings = dict(DEFAULTS)
    try:
        stored = json.loads(config_path().read_text())
    except (OSError, ValueError):
        return settings
    if isinstance(stored, dict):
        # Only accept keys we know, with the type we expect.
        for key, default in DEFAULTS.items():
            value = stored.get(key)
            if isinstance(value, type(default)):
                settings[key] = value
    return settings


def save(settings: dict[str, Any]) -> None:
    path = config_path()
    keep = {k: settings[k] for k in DEFAULTS if k in settings}
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(keep, indent=2) + "\n")
        tmp.replace(path)
    except OSError:
        pass  # a settings file we cannot write is not worth crashing over
