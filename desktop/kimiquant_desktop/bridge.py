from __future__ import annotations

import json
import os
import signal
import subprocess
import time
import urllib.request
from pathlib import Path

from .paths import log_dir, state_dir


class BridgeManager:
    def __init__(self, port: int = 8765):
        self.port = int(port)
        self.pid_file = state_dir() / "bridge.json"

    @property
    def url(self) -> str:
        return "http://127.0.0.1:%d" % self.port

    def healthy(self, timeout: float = 0.8) -> bool:
        try:
            with urllib.request.urlopen(self.url + "/api/health", timeout=timeout) as response:
                data = json.loads(response.read().decode("utf-8"))
                return response.status == 200 and bool(data.get("ok"))
        except Exception:
            return False

    def _pid(self) -> int:
        try:
            return int(json.loads(self.pid_file.read_text(encoding="utf-8")).get("pid") or 0)
        except (OSError, ValueError):
            return 0

    def start(self, python_executable: str, timeout: float = 35) -> dict:
        if self.healthy():
            return {"ok": True, "already_running": True, "url": self.url}
        logs = log_dir()
        stdout_path = logs / "bridge.stdout.log"
        stderr_path = logs / "bridge.stderr.log"
        env = os.environ.copy()
        env["KIMIQUANT_HOME"] = str(state_dir())
        env["KIMIQUANT_RUNTIME_DIR"] = str(state_dir() / "runtime")
        env["KIMIQUANT_LOG_DIR"] = str(logs)
        command = [python_executable, "-m", "kimiquant", "run", "--host", "127.0.0.1", "--port", str(self.port)]
        flags = 0
        if os.name == "nt":
            flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS | subprocess.CREATE_NO_WINDOW
        try:
            with stdout_path.open("ab") as stdout, stderr_path.open("ab") as stderr:
                process = subprocess.Popen(
                    command,
                    cwd=str(state_dir()),
                    stdin=subprocess.DEVNULL,
                    stdout=stdout,
                    stderr=stderr,
                    env=env,
                    creationflags=flags,
                    close_fds=os.name != "nt",
                )
            self.pid_file.write_text(
                json.dumps({"pid": process.pid, "python": python_executable, "port": self.port}), encoding="utf-8"
            )
        except OSError as exc:
            return {"ok": False, "error": str(exc), "command": command}
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.healthy():
                return {"ok": True, "pid": process.pid, "url": self.url}
            if process.poll() is not None:
                return {"ok": False, "error": "Bridge 启动后立即退出，请查看日志", "pid": process.pid}
            time.sleep(0.3)
        return {"ok": False, "error": "Bridge 启动超时，请查看日志", "pid": process.pid}

    def stop(self, timeout: float = 12) -> dict:
        pid = self._pid()
        if not pid:
            return {"ok": not self.healthy(), "error": "没有找到由桌面版启动的 Bridge 进程" if self.healthy() else ""}
        try:
            if os.name == "nt":
                result = subprocess.run(
                    ["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, text=True, timeout=timeout
                )
                ok = result.returncode == 0
                output = result.stdout + result.stderr
            else:
                os.kill(pid, signal.SIGTERM)
                ok, output = True, ""
        except (OSError, subprocess.SubprocessError) as exc:
            ok, output = False, str(exc)
        if ok:
            try:
                self.pid_file.unlink()
            except OSError:
                pass
        return {"ok": ok, "output": output, "pid": pid}
