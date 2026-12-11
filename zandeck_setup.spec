# -*- mode: python ; coding: utf-8 -*-
"""
zandeck_setup.spec - PyInstaller --onefile specification for Zandeck-Setup.exe

Bundles the lightweight themed PyQt6 installer UI (installer_ui.py + theme_shell.py)
together with Inno Setup's compiled build/core_installer/Zandeck-Core-Setup.exe into a
single polished installer_out/Zandeck-Setup.exe executable (no QtWebEngine overhead).

Build with:
    pyinstaller --noconfirm --clean --distpath installer_out zandeck_setup.spec
"""
import os

ROOT_DIR = os.path.abspath(SPECPATH)

core_candidates = [
    os.path.join(ROOT_DIR, "build", "core_installer", "Zandeck-Core-Setup.exe"),
    os.path.join(ROOT_DIR, "installer_out", "Zandeck-Core-Setup.exe"),
]
core_setup = next((p for p in core_candidates if os.path.isfile(p)), "")
if not core_setup:
    raise FileNotFoundError(
        "Zandeck-Core-Setup.exe not found in build/core_installer/. "
        "Run Inno Setup on zandeck_installer.iss first (or run build_installer.bat)."
    )

datas = [(core_setup, ".")]

for rel_asset in ("static/icon.png", "static/zandeck.ico"):
    full = os.path.join(ROOT_DIR, rel_asset)
    if os.path.isfile(full):
        datas.append((full, "static"))

icon_file = os.path.join(ROOT_DIR, "static", "zandeck.ico")
if not os.path.isfile(icon_file):
    icon_file = None

a = Analysis(
    [os.path.join(ROOT_DIR, "installer_ui.py")],
    pathex=[ROOT_DIR],
    binaries=[],
    datas=datas,
    hiddenimports=["theme_shell", "psutil"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # Strip heavy modules not used by the lightweight PyQt6 Widgets installer
        "PyQt6.QtWebEngineCore",
        "PyQt6.QtWebEngineWidgets",
        "PyQt6.QtWebChannel",
        "PyQt6.QtQuick",
        "PyQt6.QtQml",
        "PyQt6.QtMultimedia",
        "PyQt6.QtNetwork",
        "PyQt6.QtSql",
        "PyQt6.QtSvg",
        "PyQt6.QtPrintSupport",
        "PyQt6.QtOpenGL",
        "fastapi",
        "uvicorn",
        "starlette",
        "websockets",
        "esptool",
        "PIL",
        "tkinter",
        "matplotlib",
        "numpy",
        "scipy",
        "pytest",
        "unittest",
    ],
    noarchive=False,
)

# Prune Qt non-English translations
a.datas = [
    d for d in a.datas
    if not ("/translations/" in d[0].replace("\\", "/").lower() and d[0].lower().endswith(".qm") and "_en" not in d[0].lower())
]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="Zandeck-Setup",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=icon_file,
)
