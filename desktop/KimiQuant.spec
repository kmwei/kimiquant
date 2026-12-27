# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path

root = Path(SPEC).resolve().parents[1]
desktop = root / "desktop"
wheels = desktop / "wheels"
compat = desktop / "compat_xtquant"
icon = desktop / "assets" / "kimiquant.ico"

a = Analysis(
    [str(desktop / "desktop_entry.py")],
    pathex=[str(root)],
    binaries=[],
    datas=[(str(wheels), "wheels"), (str(compat), "compat_xtquant"),
           (str(root / "qmt_scripts/KIMIQUANT_LITE.py"), "qmt_entry"),
           (str(desktop / "assets"), "assets")],
    hiddenimports=["pystray._win32"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pandas", "numpy", "matplotlib", "torch", "scipy", "tqsdk", "IPython", "jupyter", "notebook"],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="KimiQuant",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    icon=str(icon),
)
