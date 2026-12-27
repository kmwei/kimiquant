import sys
from pathlib import Path

from desktop.kimiquant_desktop import environment
from desktop.kimiquant_desktop.environment import inspect_python, inspect_qmt
from desktop.kimiquant_desktop.package_installer import verify_import


def test_current_python_is_detected():
    result = inspect_python(sys.executable)
    assert result is not None
    assert result.version
    assert Path(result.executable).is_file()


def test_qmt_root_and_bin_directory_detection(tmp_path):
    root = tmp_path / "中文券商QMT"
    binary = root / "bin.x64" / "XtItClient.exe"
    binary.parent.mkdir(parents=True)
    binary.write_bytes(b"")
    assert inspect_qmt(root).bin_dir == str(binary.parent)
    assert inspect_qmt(binary.parent).root == str(root)


def test_import_verification_uses_neutral_directory():
    result = verify_import(sys.executable)
    assert result["ok"]
    assert result["path"]


def test_frozen_desktop_executable_is_not_probed_as_python(monkeypatch, tmp_path):
    desktop_exe = tmp_path / "KimiQuant.exe"
    desktop_exe.write_bytes(b"")
    monkeypatch.setattr(environment.sys, "frozen", True, raising=False)
    monkeypatch.setattr(environment.sys, "executable", str(desktop_exe))
    monkeypatch.setattr(environment.shutil, "which", lambda _name: None)
    monkeypatch.setattr(environment.subprocess, "run", lambda *_args, **_kwargs: type("R", (), {"stdout": ""})())
    candidates = environment.python_candidates()
    assert all(path != desktop_exe for path, _source in candidates)
