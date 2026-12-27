"""Manual-entry desktop workflow using the existing named-pipe core."""
from __future__ import annotations

import ast
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid

from .paths import resource_root, state_dir


PIPE_NAME = r"\\.\pipe\kimiquant_desktop_extreme"


def qmt_entry(source=None):
    path = Path(source) if source else resource_root() / "qmt_entry/KIMIQUANT_LITE.py"
    if not path.is_file() and source is None:
        path = Path(__file__).resolve().parents[2] / "qmt_scripts/KIMIQUANT_LITE.py"
    text = path.read_bytes().decode("gbk")
    tree = ast.parse(text)
    lines = text.splitlines(keepends=True)
    values = {"BRIDGE_ID": "default", "USER_BRIDGE_ID": "default", "PIPE_NAME": PIPE_NAME,
              "DEFAULT_ACCOUNT_ID": "", "DEFAULT_ACCOUNT_TYPE": "STOCK", "QMT_MARKET": ""}
    edits = []
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            key = node.targets[0].id
            if key in values:
                edits.append((node.lineno, node.end_lineno, key + " = " + repr(values[key]) + "\n"))
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Name):
            if node.value.func.id == "_apply_runtime_config":
                edits.append((node.lineno, node.end_lineno, "# Desktop manual entry: do not load legacy deployment files.\n"))
    for start, end, replacement in reversed(edits):
        lines[start-1:end] = [replacement]
    lines[0] = "# -*- coding: gbk -*-\n"
    result = "".join(lines).replace("极致", "穿透").replace(r"\u6781\u81f4", r"\u7a7f\u900f")
    compile(result.encode("gbk"), "KIMIQUANT_LITE.py", "exec")
    return result


class ExtremeBridge:
    def __init__(self, root=None, launcher=None):
        self.root = Path(root) if root else state_dir() / "extreme"
        self.root.mkdir(parents=True, exist_ok=True)
        self.process = None
        self.started_at = 0
        self.run_id = None
        self.launcher = launcher

    def snapshot(self):
        alive = self.process is not None and self.process.poll() is None
        try:
            data = json.loads((self.root / "status.json").read_text(encoding="utf-8"))
            fresh = alive and bool(self.run_id) and data.get("run_id") == self.run_id and time.time() - data.get("updated_at", 0) < 8
        except (OSError, ValueError, TypeError):
            data, fresh = {}, False
        return {"running": alive, "ready": bool(fresh and data.get("qmt_connected")),
                "clients": data.get("api_client_count", 0) if fresh else 0,
                "channels": data.get("qmt_ready_channels", []) if fresh else []}

    def start(self):
        if self.process is not None and self.process.poll() is None:
            return
        if os.name != "nt":
            raise RuntimeError("本机桥接仅支持 Windows")
        # Do not consume, terminate, or adopt a bridge owned by another process.
        import ctypes
        if ctypes.windll.kernel32.WaitNamedPipeW(PIPE_NAME, 1):
            raise RuntimeError("另一个精简版桥接正在运行，请先在原窗口停止它")
        self.run_id = uuid.uuid4().hex
        launcher = self.launcher or ([sys.executable] if getattr(sys, "frozen", False) else [
            sys.executable, "-m", "desktop.kimiquant_desktop"])
        command = launcher + ["--extreme-hub", str(self.root), self.run_id]
        with (self.root / "bridge.log").open("ab") as output:
            self.process = subprocess.Popen(command, cwd=str(Path(__file__).resolve().parents[2]) if not getattr(sys, "frozen", False) else str(self.root),
                stdin=subprocess.DEVNULL, stdout=output, stderr=output,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.started_at = time.time()
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                raise RuntimeError("桥接未启动，可能已有其他精简版窗口占用；请查看软件目录的运行日志")
            try:
                data = json.loads((self.root / "status.json").read_text(encoding="utf-8"))
                if data.get("run_id") == self.run_id:
                    return
            except (OSError, ValueError):
                pass
            time.sleep(.1)
        self.stop()
        raise RuntimeError("本机桥接启动超时，请检查软件运行日志")

    def stop(self):
        if self.process is not None and self.process.poll() is None:
            if os.name == "nt":
                result = subprocess.run(["taskkill", "/PID", str(self.process.pid), "/T", "/F"],
                    capture_output=True, timeout=10, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                if result.returncode and self.process.poll() is None:
                    raise RuntimeError("本机桥接未停止，请检查软件进程权限")
            else:
                self.process.terminate()
            self.process.wait(timeout=10)
        self.process = None


def run_hub(root, run_id=""):
    from kimiquant.pipe_hub import KimiquantPipeHub
    import threading
    import ctypes
    from ctypes import wintypes
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    kernel.CreateMutexW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    mutex = kernel.CreateMutexW(None, True, r"Local\KimiQuantDesktopExtremeHub")
    if not mutex:
        raise ctypes.WinError(ctypes.get_last_error())
    if ctypes.get_last_error() == 183:
        kernel.CloseHandle(mutex)
        raise RuntimeError("精简版桥接已运行，不能重复启动")
    # Only this child owns the fixed desktop pipe; an OS lock prevents duplicate hubs.
    import msvcrt
    with (root / "hub.lock").open("a+b") as lock:
        lock.seek(0, 2)
        if not lock.tell():
            lock.write(b"0"); lock.flush()
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        hub = KimiquantPipeHub(pipe_name=PIPE_NAME, show=False)
        hub.status_file = str(root / "core-status.json")
        def report():
            while hub.running:
                data = hub._status_snapshot()
                data["updated_at"] = time.time()
                data["run_id"] = run_id
                temporary = root / "status.pending"
                temporary.write_text(json.dumps(data), encoding="utf-8")
                temporary.replace(root / "status.json")
                time.sleep(1)
        # start() sets running before accepting clients; reporting must start after it.
        threading.Thread(target=hub.start, daemon=True).start()
        try:
            deadline = time.monotonic() + 5
            while not hub.running and time.monotonic() < deadline:
                time.sleep(.05)
            report()
        finally:
            hub.close()
            kernel.CloseHandle(mutex)
