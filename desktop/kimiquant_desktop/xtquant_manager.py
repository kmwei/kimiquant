from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

from .paths import resource_root


MARKER = ".kimiquant-compat.json"
BACKUP_DIR = ".kimiquant_xtquant_backup"


class XtquantError(RuntimeError):
    pass


def _normal(path: str | Path) -> str:
    try:
        return os.path.normcase(str(Path(path).resolve()))
    except OSError:
        return os.path.normcase(os.path.abspath(str(path)))


def environment_id(python_executable: str) -> str:
    return hashlib.sha256(_normal(python_executable).encode("utf-8")).hexdigest()[:16]


def compat_source() -> Path:
    path = resource_root() / "compat_xtquant" / "xtquant"
    if not (path / MARKER).is_file():
        raise XtquantError("安装资源中缺少 xtquant 兼容包")
    return path


_PROBE = r"""
import json, os, site, sys
paths=[]
try: paths.extend(site.getsitepackages())
except Exception: pass
try: paths.append(site.getusersitepackages())
except Exception: pass
preferred=[p for p in paths if p and os.path.basename(os.path.normpath(p)).lower()=="site-packages" and os.path.normcase(os.path.abspath(p)).startswith(os.path.normcase(os.path.abspath(sys.prefix)))]
fallback=[p for p in paths if p and os.path.basename(os.path.normpath(p)).lower()=="site-packages"]
data={"ok":False,"path":"","mode":"missing","version":"","site_packages":next(iter(preferred or fallback),"")}
try:
 import xtquant
 data.update(ok=True,path=str(getattr(xtquant,"__file__","") or ""),mode="kimiquant" if bool(getattr(xtquant,"KIMIQUANT_COMPAT",False)) else "original",version=str(getattr(xtquant,"__version__","") or ""))
except Exception as exc: data["error"]=str(exc)
print(json.dumps(data,ensure_ascii=False))
"""


def probe_xtquant(python_executable: str, cwd: str | Path | None = None, timeout: float = 20) -> dict:
    temporary = None
    if cwd is None:
        temporary = tempfile.TemporaryDirectory(prefix="kq-xt-probe-")
        cwd = temporary.name
    try:
        environment = {key: value for key, value in os.environ.items() if key.upper() != "PYTHONPATH"}
        environment["PYTHONIOENCODING"] = "utf-8"
        environment["PYTHONUTF8"] = "1"
        result = subprocess.run(
            [python_executable, "-c", _PROBE],
            cwd=str(cwd),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=environment,
        )
        if result.returncode != 0 or not result.stdout.strip():
            raise XtquantError(result.stderr.strip() or "无法检测 xtquant")
        return json.loads(result.stdout.strip().splitlines()[-1])
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        if isinstance(exc, XtquantError):
            raise
        raise XtquantError(str(exc)) from exc
    finally:
        if temporary:
            temporary.cleanup()


def _hashes(root: Path) -> dict[str, str]:
    output = {}
    if not root.is_dir():
        return output
    for path in sorted(item for item in root.rglob("*") if item.is_file()):
        output[str(path.relative_to(root)).replace("\\", "/")] = hashlib.sha256(path.read_bytes()).hexdigest()
    return output


def _write_json_atomic(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp-" + uuid.uuid4().hex)
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, path)


def _copy_stage(source: Path, destination: Path) -> None:
    if destination.exists():
        shutil.rmtree(destination)
    shutil.copytree(source, destination)


def _safe_remove_managed(path: Path) -> None:
    if not path.exists():
        return
    if not (path / MARKER).is_file():
        raise XtquantError("拒绝删除无法确认归属的 xtquant：%s" % path)
    shutil.rmtree(path)


class XtquantManager:
    def __init__(self, source: Path | None = None):
        self.source = source or compat_source()

    def _paths(self, python_executable: str, probe: dict) -> dict[str, Path]:
        site = Path(str(probe.get("site_packages") or ""))
        if not site.is_dir():
            raise XtquantError("目标 Python 没有可用的 site-packages")
        env_root = site / BACKUP_DIR / environment_id(python_executable)
        return {
            "site": site,
            "target": site / "xtquant",
            "backup_root": env_root,
            "original": env_root / "original" / "xtquant",
            "metadata": env_root / "metadata.json",
        }

    @staticmethod
    def _load_metadata(path: Path) -> dict:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _ensure_backup(self, python_executable: str, probe: dict, paths: dict[str, Path]) -> dict:
        metadata = self._load_metadata(paths["metadata"])
        if metadata:
            # A broker/QMT upgrade may replace the restored original package.
            # Refresh the backup only while metadata and the live import both
            # agree that the environment is currently in original mode.
            target = paths["target"]
            if (
                metadata.get("current_mode") == "original"
                and probe.get("mode") == "original"
                and target.is_dir()
                and not target.is_symlink()
            ):
                current_hashes = _hashes(target)
                if current_hashes and current_hashes != (metadata.get("backup_sha256") or {}):
                    refreshed = paths["original"].with_name("xtquant-refresh-" + uuid.uuid4().hex)
                    _copy_stage(target, refreshed)
                    if paths["original"].exists():
                        shutil.rmtree(paths["original"])
                    os.replace(refreshed, paths["original"])
                    metadata.update({
                        "original_import_path": str(probe.get("path") or ""),
                        "original_version": str(probe.get("version") or ""),
                        "backup_sha256": current_hashes,
                        "backup_refreshed_at": int(time.time()),
                    })
                    _write_json_atomic(paths["metadata"], metadata)
            return metadata
        target = paths["target"]
        original_present = target.is_dir()
        if target.exists() and not target.is_dir():
            raise XtquantError("xtquant 不是普通目录，无法安全备份：%s" % target)
        if target.is_symlink():
            raise XtquantError("xtquant 是符号链接，需手动确认后处理：%s" % target)
        if original_present:
            paths["original"].parent.mkdir(parents=True, exist_ok=True)
            _copy_stage(target, paths["original"])
        metadata = {
            "schema": 1,
            "python_executable": str(Path(python_executable).resolve()),
            "site_packages": str(paths["site"]),
            "original_import_path": str(probe.get("path") or ""),
            "original_mode": str(probe.get("mode") or "missing"),
            "original_version": str(probe.get("version") or ""),
            "original_present_in_site_packages": original_present,
            "backup_path": str(paths["original"]) if original_present else "",
            "backup_sha256": _hashes(paths["original"]),
            "created_at": int(time.time()),
            "current_mode": str(probe.get("mode") or "missing"),
        }
        _write_json_atomic(paths["metadata"], metadata)
        return metadata

    @staticmethod
    def _verify_backup(metadata: dict, original: Path) -> None:
        if not metadata.get("original_present_in_site_packages"):
            return
        expected = metadata.get("backup_sha256") or {}
        if not original.is_dir() or not expected or _hashes(original) != expected:
            raise XtquantError("原 miniQMT 备份缺失或已损坏，已禁止恢复")

    def deploy(self, python_executable: str) -> dict:
        before = probe_xtquant(python_executable)
        paths = self._paths(python_executable, before)
        metadata = self._ensure_backup(python_executable, before, paths)
        target = paths["target"]
        stage = paths["site"] / (".xtquant-kimiquant-stage-" + uuid.uuid4().hex)
        old = paths["site"] / (".xtquant-kimiquant-old-" + uuid.uuid4().hex)
        _copy_stage(self.source, stage)
        moved_old = False
        try:
            if target.exists():
                os.replace(target, old)
                moved_old = True
            os.replace(stage, target)
            after = probe_xtquant(python_executable)
            expected_root = _normal(target)
            loaded = _normal(Path(after.get("path") or "").parent) if after.get("path") else ""
            if after.get("mode") != "kimiquant" or loaded != expected_root:
                raise XtquantError("部署后实际加载位置异常：%s" % (after.get("path") or "未加载"))
            if moved_old and old.exists():
                shutil.rmtree(old)
            metadata.update({"current_mode": "kimiquant", "deployed_at": int(time.time()), "compat_path": str(target)})
            _write_json_atomic(paths["metadata"], metadata)
            return {"ok": True, "before": before, "after": after, "backup": metadata.get("backup_path", ""), "metadata": str(paths["metadata"])}
        except Exception as exc:
            if target.exists() and (target / MARKER).is_file():
                shutil.rmtree(target)
            if moved_old and old.exists():
                os.replace(old, target)
            if stage.exists():
                shutil.rmtree(stage)
            raise XtquantError("部署失败，已回滚：%s" % exc) from exc

    def restore(self, python_executable: str) -> dict:
        before = probe_xtquant(python_executable)
        paths = self._paths(python_executable, before)
        metadata = self._load_metadata(paths["metadata"])
        if not metadata:
            raise XtquantError("没有找到这个 Python 环境的原版备份记录")
        self._verify_backup(metadata, paths["original"])
        target = paths["target"]
        if not target.is_dir() or not (target / MARKER).is_file():
            raise XtquantError("当前 xtquant 不是 KimiQuant 部署版本，拒绝覆盖")
        old = paths["site"] / (".xtquant-kimiquant-old-" + uuid.uuid4().hex)
        stage = paths["site"] / (".xtquant-original-stage-" + uuid.uuid4().hex)
        original_present = bool(metadata.get("original_present_in_site_packages"))
        if original_present:
            _copy_stage(paths["original"], stage)
        os.replace(target, old)
        try:
            if original_present:
                os.replace(stage, target)
            after = probe_xtquant(python_executable)
            expected_path = str(metadata.get("original_import_path") or "")
            if original_present:
                loaded_root = _normal(Path(after.get("path") or "").parent) if after.get("path") else ""
                if not after.get("ok") or loaded_root != _normal(target) or after.get("mode") == "kimiquant":
                    raise XtquantError("恢复后未加载原版 xtquant：%s" % (after.get("path") or "未加载"))
            elif expected_path:
                if _normal(after.get("path") or "") != _normal(expected_path):
                    raise XtquantError("恢复后实际加载位置与安装前不同")
            elif after.get("ok"):
                raise XtquantError("安装前没有 xtquant，但恢复后检测到未知版本")
            shutil.rmtree(old)
            metadata.update({"current_mode": "original", "restored_at": int(time.time())})
            _write_json_atomic(paths["metadata"], metadata)
            return {"ok": True, "before": before, "after": after, "backup": metadata.get("backup_path", "")}
        except Exception as exc:
            if target.exists():
                if target.is_dir():
                    shutil.rmtree(target)
                else:
                    target.unlink()
            os.replace(old, target)
            if stage.exists():
                shutil.rmtree(stage)
            raise XtquantError("恢复失败，已切回 KimiQuant：%s" % exc) from exc

    def diagnose_strategy(self, python_executable: str, strategy_path: str | Path) -> dict:
        path = Path(strategy_path)
        cwd = path.parent if path.is_file() else path
        if not cwd.is_dir():
            raise XtquantError("策略目录不存在")
        normal_probe = probe_xtquant(python_executable)
        strategy_probe = probe_xtquant(python_executable, cwd=cwd)
        shadowed = bool(
            strategy_probe.get("ok")
            and _normal(strategy_probe.get("path") or "") != _normal(normal_probe.get("path") or "")
        )
        local_package = cwd / "xtquant"
        return {
            "ok": True,
            "strategy_dir": str(cwd),
            "normal": normal_probe,
            "strategy": strategy_probe,
            "shadowed": shadowed,
            "local_package": str(local_package) if local_package.is_dir() else "",
        }

    def disable_local_package(self, strategy_path: str | Path) -> dict:
        path = Path(strategy_path)
        cwd = path.parent if path.is_file() else path
        local = cwd / "xtquant"
        if not local.is_dir():
            raise XtquantError("策略目录没有本地 xtquant")
        stamp = time.strftime("%Y%m%d-%H%M%S")
        backup = cwd / ("xtquant.kimiquant-disabled-" + stamp)
        counter = 1
        while backup.exists():
            backup = cwd / ("xtquant.kimiquant-disabled-%s-%d" % (stamp, counter))
            counter += 1
        os.replace(local, backup)
        return {"ok": True, "backup": str(backup)}
