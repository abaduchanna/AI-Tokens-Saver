"""Settings and paths. Everything lives under the app's own data dir."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from .engine import Config

APP_NAME = "AI Token Saver"
VERSION = "1.0.4"
DEFAULT_PORT = 47821
HOST = "127.0.0.1"


def data_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    d = base / "AITokenSaver"
    d.mkdir(parents=True, exist_ok=True)
    return d


# keep_recent, quantum, budget, aged_budget
PRESETS = {
    "safe": (8, 4, 5000, 700),
    "balanced": (6, 3, 4000, 500),
    "max": (4, 2, 2500, 300),
}

DEFAULTS = {
    "port": DEFAULT_PORT,
    "enabled": True,
    "preset": "max",
    "upstream_anthropic": "https://api.anthropic.com",
    "upstream_openai": "https://api.openai.com",
    "price_per_mtok": 3.0,      # USD per million input tokens, for the $ estimate
    "autostart": True,
}


def settings_path() -> Path:
    return data_dir() / "settings.json"


def load_settings() -> dict:
    s = dict(DEFAULTS)
    try:
        s.update(json.loads(settings_path().read_text(encoding="utf-8")))
    except Exception:
        pass
    return s


def save_settings(s: dict) -> None:
    tmp = settings_path().with_suffix(".tmp")
    tmp.write_text(json.dumps(s, indent=1), encoding="utf-8")
    tmp.replace(settings_path())


def engine_config(s: dict) -> Config:
    kr, q, b, ab = PRESETS.get(s.get("preset"), PRESETS["max"])
    return Config(enabled=bool(s.get("enabled", True)), keep_recent=kr, quantum=q,
                  budget=b, aged_budget=ab)
