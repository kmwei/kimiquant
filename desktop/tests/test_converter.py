from pathlib import Path

from desktop.kimiquant_desktop.converter import convert_file, convert_path, convert_source


def test_only_import_modules_are_converted():
    source = '''# xtquant stays in comments
from xtquant import xtdata
from xtquant.xttrader import XtQuantTrader
import os, xtquant.xtdata as data
message = "xtquant stays in strings"
xtquant_name = 1
'''
    converted, count = convert_source(source)
    assert count == 3
    assert "from kimiquant import xtdata" in converted
    assert "from kimiquant.xttrader import XtQuantTrader" in converted
    assert "import os, kimiquant.xtdata as data" in converted
    assert "# xtquant stays in comments" in converted
    assert '"xtquant stays in strings"' in converted
    assert "xtquant_name = 1" in converted


def test_dry_run_does_not_write(tmp_path):
    path = tmp_path / "策略.py"
    original = "from xtquant import xtdata\n"
    path.write_text(original, encoding="utf-8")
    result = convert_file(path, dry_run=True)
    assert result.changed
    assert path.read_text(encoding="utf-8") == original
    assert not Path(str(path) + ".bak").exists()


def test_convert_creates_non_overwriting_backup(tmp_path):
    path = tmp_path / "策略.py"
    path.write_text("import xtquant\n", encoding="utf-8")
    first = convert_file(path, dry_run=False)
    assert first.changed
    assert Path(first.backup).read_text(encoding="utf-8") == "import xtquant\n"
    path.write_text("import xtquant.xtdata\n", encoding="utf-8")
    second = convert_file(path, dry_run=False)
    assert second.changed
    assert second.backup != first.backup
    assert Path(first.backup).exists() and Path(second.backup).exists()


def test_gbk_and_crlf_are_preserved(tmp_path):
    path = tmp_path / "中文策略.py"
    raw = "# -*- coding: gbk -*-\r\n# 中文\r\nimport xtquant\r\n".encode("gbk")
    path.write_bytes(raw)
    result = convert_file(path, dry_run=False)
    assert result.encoding.lower() in ("gbk", "cp936")
    output = path.read_bytes()
    assert b"\r\n" in output
    assert "import kimiquant" in output.decode("gbk")


def test_directory_summary(tmp_path):
    (tmp_path / "a.py").write_text("import xtquant\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("import os\n", encoding="utf-8")
    result = convert_path(tmp_path, dry_run=True)
    assert result["scanned_files"] == 2
    assert result["changed_files"] == 1
    assert result["skipped_files"] == 1
    assert result["import_count"] == 1
