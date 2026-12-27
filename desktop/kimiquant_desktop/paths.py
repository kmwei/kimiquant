from __future__ import annotations

import os
import sys
from pathlib import Path


APP_NAME = "KimiQuant"


def app_data_dir() -> Path:
    override = os.environ.get("KIMIQUANT_DESKTOP_DATA_DIR")
    if override:
        path = Path(override)
        path.mkdir(parents=True, exist_ok=True)
        return path
    root = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    path = Path(root) / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def state_dir() -> Path:
    path = app_data_dir() / "state"
    path.mkdir(parents=True, exist_ok=True)
    return path


def log_dir() -> Path:
    path = app_data_dir() / "logs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def settings_path() -> Path:
    return app_data_dir() / "desktop.json"


def resource_root() -> Path:
    frozen = getattr(sys, "_MEIPASS", None)
    if frozen:
        return Path(frozen)
    return Path(__file__).resolve().parents[1]


def wheels_dir() -> Path:
    candidates = [resource_root() / "wheels", Path(sys.executable).resolve().parent / "wheels"]
    for path in candidates:
        if path.is_dir():
            return path
    return candidates[0]
