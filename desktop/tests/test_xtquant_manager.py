import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from desktop.kimiquant_desktop import xtquant_manager as module
from desktop.kimiquant_desktop.xtquant_manager import MARKER, XtquantError, XtquantManager


def fake_probe_for(site):
    target = site / "xtquant"

    def probe(_python, cwd=None, timeout=20):
        local = Path(cwd) / "xtquant" if cwd else None
        if local and local.is_dir():
            return {"ok": True, "path": str(local / "__init__.py"), "mode": "original", "version": "local", "site_packages": str(site)}
        if (target / MARKER).is_file():
            return {"ok": True, "path": str(target / "__init__.py"), "mode": "kimiquant", "version": "compat", "site_packages": str(site)}
        if target.is_dir():
            return {"ok": True, "path": str(target / "__init__.py"), "mode": "original", "version": "1.0", "site_packages": str(site)}
        return {"ok": False, "path": "", "mode": "missing", "version": "", "site_packages": str(site)}

    return probe


@pytest.fixture
def compat_source():
    return Path(__file__).resolve().parents[1] / "compat_xtquant" / "xtquant"


def original_package(site, content="ORIGINAL = True\n"):
    package = site / "xtquant"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text(content, encoding="utf-8")
    (package / "native.dat").write_bytes(b"native")
    return package


def test_original_xtquant_is_backed_up_deployed_and_restored(monkeypatch, tmp_path, compat_source):
    site = tmp_path / "中文Python" / "Lib" / "site-packages"
    original_package(site)
    monkeypatch.setattr(module, "probe_xtquant", fake_probe_for(site))
    manager = XtquantManager(compat_source)

    deployed = manager.deploy(str(tmp_path / "python.exe"))
    assert deployed["after"]["mode"] == "kimiquant"
    assert (site / "xtquant" / MARKER).is_file()
    backup = Path(deployed["backup"])
    assert (backup / "__init__.py").read_text(encoding="utf-8") == "ORIGINAL = True\n"

    restored = manager.restore(str(tmp_path / "python.exe"))
    assert restored["after"]["mode"] == "original"
    assert (site / "xtquant" / "native.dat").read_bytes() == b"native"
    assert not (site / "xtquant" / MARKER).exists()


def test_redeploy_reuses_original_backup(monkeypatch, tmp_path, compat_source):
    site = tmp_path / "site-packages"
    original_package(site, "VALUE = 'first'\n")
    monkeypatch.setattr(module, "probe_xtquant", fake_probe_for(site))
    manager = XtquantManager(compat_source)
    first = manager.deploy(str(tmp_path / "python.exe"))
    second = manager.deploy(str(tmp_path / "python.exe"))
    assert first["backup"] == second["backup"]
    assert Path(first["backup"], "__init__.py").read_text(encoding="utf-8") == "VALUE = 'first'\n"


def test_qmt_upgrade_refreshes_backup_after_original_was_restored(monkeypatch, tmp_path, compat_source):
    site = tmp_path / "site-packages"
    original_package(site, "VERSION = 'old'\n")
    monkeypatch.setattr(module, "probe_xtquant", fake_probe_for(site))
    manager = XtquantManager(compat_source)
    first = manager.deploy(str(tmp_path / "python.exe"))
    manager.restore(str(tmp_path / "python.exe"))
    (site / "xtquant" / "__init__.py").write_text("VERSION = 'broker-upgrade'\n", encoding="utf-8")
    second = manager.deploy(str(tmp_path / "python.exe"))
    assert first["backup"] == second["backup"]
    assert Path(second["backup"], "__init__.py").read_text(encoding="utf-8") == "VERSION = 'broker-upgrade'\n"
    manager.restore(str(tmp_path / "python.exe"))
    assert (site / "xtquant" / "__init__.py").read_text(encoding="utf-8") == "VERSION = 'broker-upgrade'\n"


def test_deployment_verification_failure_rolls_back(monkeypatch, tmp_path, compat_source):
    site = tmp_path / "site-packages"
    original_package(site)
    calls = {"count": 0}

    def failing_probe(_python, cwd=None, timeout=20):
        calls["count"] += 1
        if calls["count"] == 1:
            return {"ok": True, "path": str(site / "xtquant" / "__init__.py"), "mode": "original", "version": "1", "site_packages": str(site)}
        return {"ok": True, "path": str(site / "wrong" / "__init__.py"), "mode": "original", "version": "1", "site_packages": str(site)}

    monkeypatch.setattr(module, "probe_xtquant", failing_probe)
    with pytest.raises(XtquantError, match="已回滚"):
        XtquantManager(compat_source).deploy(str(tmp_path / "python.exe"))
    assert (site / "xtquant" / "native.dat").read_bytes() == b"native"
    assert not (site / "xtquant" / MARKER).exists()


def test_corrupt_backup_blocks_restore_without_touching_managed_package(monkeypatch, tmp_path, compat_source):
    site = tmp_path / "site-packages"
    original_package(site)
    monkeypatch.setattr(module, "probe_xtquant", fake_probe_for(site))
    manager = XtquantManager(compat_source)
    deployed = manager.deploy(str(tmp_path / "python.exe"))
    Path(deployed["backup"], "native.dat").write_bytes(b"changed")
    with pytest.raises(XtquantError, match="备份缺失或已损坏"):
        manager.restore(str(tmp_path / "python.exe"))
    assert (site / "xtquant" / MARKER).is_file()


def test_environment_without_original_xtquant_returns_to_missing(monkeypatch, tmp_path, compat_source):
    site = tmp_path / "site-packages"
    site.mkdir(parents=True)
    monkeypatch.setattr(module, "probe_xtquant", fake_probe_for(site))
    manager = XtquantManager(compat_source)
    deployed = manager.deploy(str(tmp_path / "python.exe"))
    assert not deployed["backup"]
    restored = manager.restore(str(tmp_path / "python.exe"))
    assert restored["after"]["mode"] == "missing"
    assert not (site / "xtquant").exists()


def test_multiple_python_environments_use_independent_backups(monkeypatch, tmp_path, compat_source):
    sites = [tmp_path / "py1" / "site-packages", tmp_path / "py2" / "site-packages"]
    for index, site in enumerate(sites):
        original_package(site, "ENV = %d\n" % index)
    manager = XtquantManager(compat_source)
    results = []
    for index, site in enumerate(sites):
        monkeypatch.setattr(module, "probe_xtquant", fake_probe_for(site))
        results.append(manager.deploy(str(tmp_path / ("python%d.exe" % index))))
    assert results[0]["backup"] != results[1]["backup"]
    assert Path(results[0]["backup"], "__init__.py").read_text(encoding="utf-8") == "ENV = 0\n"
    assert Path(results[1]["backup"], "__init__.py").read_text(encoding="utf-8") == "ENV = 1\n"


def test_strategy_directory_shadowing_is_reported(monkeypatch, tmp_path, compat_source):
    site = tmp_path / "site-packages"
    shutil.copytree(compat_source, site / "xtquant")
    strategy = tmp_path / "中文策略"
    original_package(strategy)
    monkeypatch.setattr(module, "probe_xtquant", fake_probe_for(site))
    result = XtquantManager(compat_source).diagnose_strategy("python", strategy)
    assert result["shadowed"]
    assert result["local_package"] == str(strategy / "xtquant")


def test_local_strategy_xtquant_is_renamed_not_deleted(tmp_path, compat_source):
    strategy = tmp_path / "策略"
    original_package(strategy)
    result = XtquantManager(compat_source).disable_local_package(strategy)
    backup = Path(result["backup"])
    assert backup.is_dir()
    assert (backup / "native.dat").is_file()
    assert not (strategy / "xtquant").exists()


def test_compat_package_supports_unchanged_xtquant_imports(tmp_path, compat_source):
    shutil.copytree(compat_source, tmp_path / "xtquant")
    code = """
from xtquant import xtdata, xtconstant
from xtquant.xttrader import XtQuantTrader
from xtquant.xttype import StockAccount
import xtquant
print(xtquant.KIMIQUANT_COMPAT)
print(xtdata.__name__, XtQuantTrader.__name__, StockAccount.__name__)
"""
    env = dict(module.os.environ)
    env["PYTHONPATH"] = str(tmp_path) + os.pathsep + str(Path(__file__).resolve().parents[2])
    result = subprocess.run([sys.executable, "-c", code], cwd=tmp_path, env=env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    assert "True" in result.stdout
    assert "XtQuantTrader StockAccount" in result.stdout
