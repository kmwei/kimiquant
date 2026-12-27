from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from dataclasses import dataclass


@dataclass
class PythonInfo:
    executable: str
    version: str
    has_pip: bool


@dataclass
class QmtInfo:
    root: str
    bin_dir: str


def inspect_python(executable):
    path = Path(executable).resolve()
    if getattr(sys, "frozen", False) and path == Path(sys.executable).resolve():
        return None
    try:
        result = subprocess.run([str(path), "-c",
            "import sys,json,importlib.util;print(json.dumps([sys.executable,sys.version.split()[0],importlib.util.find_spec('pip') is not None]))"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=12,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        executable, version, has_pip = json.loads(result.stdout.strip().splitlines()[-1])
        return PythonInfo(executable, version, has_pip) if result.returncode == 0 else None
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return None


def python_candidates():
    paths = []
    if not getattr(sys, "frozen", False):
        paths.append((Path(sys.executable), "当前环境"))
    for name in ("python.exe", "python3.exe"):
        found = shutil.which(name)
        if found and "WindowsApps" not in found:
            paths.append((Path(found), "系统环境"))
    try:
        result = subprocess.run(["py", "-0p"], capture_output=True, text=True, timeout=8,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        for line in result.stdout.splitlines():
            start = line.find(":\\")
            if start > 0:
                paths.append((Path(line[start-1:].strip()), "Python 启动器"))
    except (OSError, subprocess.SubprocessError):
        pass
    root = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Programs/Python"
    paths.extend((p, "本机安装") for p in root.glob("*/python.exe"))
    seen = set()
    for path, source in paths:
        key = os.path.normcase(str(path.resolve()))
        if key not in seen and path.is_file() and not (
            getattr(sys, "frozen", False) and path.resolve() == Path(sys.executable).resolve()
        ):
            seen.add(key)
            yield path, source


def detect_python_environments():
    return [info for path, _ in python_candidates() if (info := inspect_python(path))]


def inspect_qmt(path):
    root = Path(path).resolve()
    if root.name.lower() == "bin.x64":
        root = root.parent
    binary = root / "bin.x64/XtItClient.exe"
    return QmtInfo(str(root), str(binary.parent)) if binary.is_file() else None
