from __future__ import annotations

import ast
import difflib
import io
import os
import shutil
import tokenize
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path


@dataclass
class FileConversion:
    path: str
    changed: bool = False
    import_count: int = 0
    backup: str = ""
    encoding: str = ""
    error: str = ""
    preview: str = ""

    def to_dict(self):
        return asdict(self)


def _read_source(path: Path) -> tuple[bytes, str, str]:
    raw = path.read_bytes()
    encoding, _ = tokenize.detect_encoding(io.BytesIO(raw).readline)
    return raw, raw.decode(encoding), encoding


def _target_nodes(source: str) -> list[ast.AST]:
    tree = ast.parse(source)
    nodes = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import) and any(alias.name == "xtquant" or alias.name.startswith("xtquant.") for alias in node.names):
            nodes.append(node)
        elif isinstance(node, ast.ImportFrom) and node.module and (node.module == "xtquant" or node.module.startswith("xtquant.")):
            nodes.append(node)
    return nodes


def _in_node(token: tokenize.TokenInfo, node: ast.AST) -> bool:
    start_line = int(getattr(node, "lineno", 0))
    end_line = int(getattr(node, "end_lineno", start_line))
    return start_line <= token.start[0] <= end_line


def convert_source(source: str) -> tuple[str, int]:
    nodes = _target_nodes(source)
    if not nodes:
        return source, 0
    tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
    replacements = set()
    for node in nodes:
        node_tokens = [(index, tok) for index, tok in enumerate(tokens) if _in_node(tok, node)]
        if isinstance(node, ast.ImportFrom):
            seen_from = False
            for index, tok in node_tokens:
                if tok.type == tokenize.NAME and tok.string == "from":
                    seen_from = True
                elif seen_from and tok.type == tokenize.NAME and tok.string == "xtquant":
                    replacements.add(index)
                    break
        else:
            in_clause = False
            clause_target = False
            for index, tok in node_tokens:
                if tok.type == tokenize.NAME and tok.string == "import":
                    in_clause = True
                    clause_target = True
                    continue
                if not in_clause:
                    continue
                if tok.type == tokenize.OP and tok.string == ",":
                    clause_target = True
                    continue
                if clause_target and tok.type == tokenize.NAME:
                    if tok.string == "xtquant":
                        replacements.add(index)
                    clause_target = False
    converted = []
    for index, tok in enumerate(tokens):
        if index in replacements:
            tok = tokenize.TokenInfo(tok.type, "kimiquant", tok.start, tok.end, tok.line)
        converted.append(tok)
    return tokenize.untokenize(converted), len(replacements)


def backup_path(path: Path) -> Path:
    first = path.with_name(path.name + ".bak")
    if not first.exists():
        return first
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    candidate = path.with_name(path.name + "." + stamp + ".bak")
    counter = 1
    while candidate.exists():
        candidate = path.with_name(path.name + "." + stamp + ".%d.bak" % counter)
        counter += 1
    return candidate


def convert_file(path: str | Path, dry_run: bool = True, preview_lines: int = 300) -> FileConversion:
    target = Path(path)
    result = FileConversion(path=str(target))
    try:
        raw, source, encoding = _read_source(target)
        result.encoding = encoding
        converted, count = convert_source(source)
        result.import_count = count
        result.changed = count > 0 and converted != source
        if result.changed:
            diff = difflib.unified_diff(
                source.splitlines(), converted.splitlines(), fromfile=str(target), tofile=str(target), lineterm=""
            )
            result.preview = "\n".join(list(diff)[:preview_lines])
        if result.changed and not dry_run:
            backup = backup_path(target)
            shutil.copy2(target, backup)
            result.backup = str(backup)
            newline = "\r\n" if b"\r\n" in raw else "\n"
            if newline == "\r\n":
                converted = converted.replace("\r\n", "\n").replace("\n", "\r\n")
            temporary = target.with_name(".%s.kimiquant.tmp" % target.name)
            temporary.write_bytes(converted.encode(encoding))
            os.replace(temporary, target)
    except Exception as exc:
        result.error = str(exc)
    return result


def strategy_files(path: str | Path) -> list[Path]:
    target = Path(path)
    if target.is_file():
        return [target] if target.suffix.lower() == ".py" else []
    if target.is_dir():
        return sorted(item for item in target.rglob("*.py") if not item.name.endswith(".bak"))
    return []


def convert_path(path: str | Path, dry_run: bool = True) -> dict:
    files = strategy_files(path)
    results = [convert_file(item, dry_run=dry_run) for item in files]
    return {
        "dry_run": dry_run,
        "scanned_files": len(files),
        "changed_files": sum(item.changed for item in results),
        "import_count": sum(item.import_count for item in results),
        "skipped_files": sum(not item.changed and not item.error for item in results),
        "error_files": sum(bool(item.error) for item in results),
        "files": [item.to_dict() for item in results],
    }
