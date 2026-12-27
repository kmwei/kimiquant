import ast
import json
from pathlib import Path
import time

from desktop.kimiquant_desktop.extreme import ExtremeBridge, PIPE_NAME, qmt_entry


def test_manual_entry_gbk_no_legacy_deployment():
    source = qmt_entry()
    assert source.startswith("# -*- coding: gbk -*-")
    assert "极致" not in source and r"\u6781\u81f4" not in source
    compile(source.encode("gbk"), "entry", "exec")
    tree = ast.parse(source)
    assignments = {node.targets[0].id: node.value for node in tree.body if isinstance(node, ast.Assign)
                   and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)}
    assert ast.literal_eval(assignments["PIPE_NAME"]) == PIPE_NAME
    assert ast.literal_eval(assignments["BRIDGE_ID"]) == "default"
    assert ast.literal_eval(assignments["DEFAULT_ACCOUNT_ID"]) == ""
    assert not any(isinstance(node, ast.Expr) and isinstance(node.value, ast.Call)
        and isinstance(node.value.func, ast.Name) and node.value.func.id == "_apply_runtime_config" for node in tree.body)
    assert not any(isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("kimiquant") for node in ast.walk(tree))


def test_stale_status_cannot_show_qmt_online(tmp_path):
    bridge = ExtremeBridge(tmp_path)
    bridge.run_id = "test-owned-run"
    (tmp_path / "status.json").write_text(json.dumps({"pid": 999, "run_id": "test-owned-run", "qmt_connected": True, "updated_at": time.time()}))
    assert not bridge.snapshot()["ready"]
    class Process:
        pid = 1
        def poll(self): return None
    bridge.process = Process()
    assert bridge.snapshot()["ready"]
    (tmp_path / "status.json").write_text(json.dumps({"pid": 999, "run_id": "test-owned-run", "qmt_connected": True, "updated_at": time.time()-20}))
    assert not bridge.snapshot()["ready"]


def test_installed_shim_forces_desktop_pipe():
    path = Path(__file__).resolve().parents[1] / "compat_xtquant/xtquant/__init__.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    call = next(node.value for node in tree.body if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call)
                and isinstance(node.value.func, ast.Name) and node.value.func.id == "configure")
    values = {arg.arg: ast.literal_eval(arg.value) for arg in call.keywords}
    assert values == {"transport": "ctypes", "pipe_name": PIPE_NAME, "bridge_id": "default"}
