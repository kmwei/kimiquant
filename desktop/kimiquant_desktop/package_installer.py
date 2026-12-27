from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path

from .environment import inspect_python
from .paths import wheels_dir


def bundled_wheel(directory: Path | None = None) -> Path:
    root = directory or wheels_dir()
    wheels = sorted(root.glob("kimiquant-*.whl"), key=lambda path: path.stat().st_mtime, reverse=True)
    if not wheels:
        raise FileNotFoundError("安装包中没有找到 kimiquant wheel")
    return wheels[0]


def install_wheel(python_executable: str, wheel: Path | None = None, timeout: float = 600) -> dict:
    wheel = wheel or bundled_wheel()
    python_info = inspect_python(python_executable)
    if not python_info:
        return {"ok": False, "error": "无法运行所选 Python"}
    if not python_info.has_pip:
        return {"ok": False, "error": "所选 Python 没有 pip，无法安装 wheel"}
    command = [
        python_executable,
        "-m",
        "pip",
        "install",
        "--upgrade",
        "--disable-pip-version-check",
        "--index-url",
        os.environ.get("KIMIQUANT_PIP_INDEX_URL", "https://pypi.tuna.tsinghua.edu.cn/simple"),
        str(wheel),
    ]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return {"ok": False, "error": str(exc), "command": command}
    verified = verify_import(python_executable)
    return {
        "ok": result.returncode == 0 and verified.get("ok", False),
        "returncode": result.returncode,
        "output": result.stdout + result.stderr,
        "command": command,
        "verify": verified,
    }


def verify_import(python_executable: str) -> dict:
    code = "import kimiquant; print(kimiquant.__version__); print(kimiquant.__file__)"
    try:
        with tempfile.TemporaryDirectory(prefix="kq-import-") as cwd:
            result = subprocess.run(
                [python_executable, "-c", code],
                cwd=cwd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
                env={key: value for key, value in os.environ.items() if key.upper() != "PYTHONPATH"},
            )
        lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
        return {
            "ok": result.returncode == 0 and len(lines) >= 2,
            "version": lines[0] if lines else "",
            "path": lines[1] if len(lines) > 1 else "",
            "output": result.stdout + result.stderr,
        }
    except (OSError, subprocess.SubprocessError) as exc:
        return {"ok": False, "error": str(exc)}
