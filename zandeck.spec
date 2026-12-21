# -*- mode: python ; coding: utf-8 -*-
"""
zandeck.spec - PyInstaller --onedir specification for Zandeck.exe

Builds dist/Zandeck/Zandeck.exe (desktop shell + embedded FastAPI server,
custom themed uninstaller via --uninstall, built-in esptool, static UI,
bundled add-ons, and firmware sources) which zandeck_installer.iss then
packages into the single custom installer_out/Zandeck-Setup.exe.
"""
import os
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT_DIR = os.path.abspath(SPECPATH)

datas = []

# Static UI assets
static_dir = os.path.join(ROOT_DIR, "static")
if os.path.isdir(static_dir):
    datas.append((static_dir, "static"))

registry_file = os.path.join(ROOT_DIR, "registry.json")
if os.path.isfile(registry_file):
    datas.append((registry_file, "."))

# Bundled add-ons (.py files only; exclude .data/ and __pycache__/)
addons_dir = os.path.join(ROOT_DIR, "addons")
if os.path.isdir(addons_dir):
    for fn in sorted(os.listdir(addons_dir)):
        if fn.endswith(".py"):
            full = os.path.join(addons_dir, fn)
            if os.path.isfile(full):
                datas.append((full, "addons"))

# Firmware source & prebuilt binaries (exclude large installer binaries if present)
firmware_dir = os.path.join(ROOT_DIR, "firmware")
if os.path.isdir(firmware_dir):
    for root, dirs, files in os.walk(firmware_dir):
        dirs[:] = [d for d in dirs if d not in (".pio", "__pycache__")]
        rel = os.path.relpath(root, ROOT_DIR)
        for fn in files:
            if fn.lower().endswith(".exe"):
                continue
            datas.append((os.path.join(root, fn), rel))

# Optional 3D case STL bundle
case_dir = os.path.join(ROOT_DIR, "case_3d")
if os.path.isdir(case_dir):
    datas.append((case_dir, "case_3d"))

# TLS CA certificates & esptool stub data
for pkg in ("certifi", "esptool"):
    try:
        datas.extend(collect_data_files(pkg))
    except Exception:
        pass

hiddenimports = [
    "main",
    "server",
    "server.bundles",
    "server.discord_ipc",
    "server.system_utils",
    "esp32_bridge",
    "audio_switch",
    "theme_shell",
    "uninstaller_ui",
    "certifi",
    # Stdlib modules dynamically imported by bundled/community add-ons in addons/*.py
    "wave",
    "sqlite3",
    "_sqlite3",
    "winsound",
    "shlex",
    "ipaddress",
    "pathlib",
    "zipfile",
    "webbrowser",
    "urllib.parse",
    "urllib.request",
    "urllib.error",
    "http.client",
    "xml.etree.ElementTree",
    "xml.sax.saxutils",
    "html",
    "csv",
    "configparser",
    "hmac",
    "hashlib",
    "uuid",
    "decimal",
    "statistics",
    "mimetypes",
    "struct",
    "random",
    "math",
    "collections",
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    "PyQt6.QtNetwork",
    "pycaw",
    "comtypes",
]

for opt_pkg in ("esptool", "paramiko", "zeroconf", "pychromecast", "androidtvremote2"):
    try:
        hiddenimports.extend(collect_submodules(opt_pkg))
    except Exception:
        pass

icon_file = os.path.join(ROOT_DIR, "static", "zandeck.ico")
if not os.path.isfile(icon_file):
    icon_file = None

a = Analysis(
    [os.path.join(ROOT_DIR, "desktop_app.py")],
    pathex=[ROOT_DIR],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter", "matplotlib", "numpy", "scipy", "pytest",
        # Unused Qt modules (QtWebEngine still keeps QtCore/Gui/Widgets/Network/Quick/Qml/WebChannel/OpenGL)
        "PyQt6.QtMultimedia", "PyQt6.QtMultimediaWidgets",
        "PyQt6.QtSql", "PyQt6.QtPdf", "PyQt6.QtPdfWidgets",
        "PyQt6.QtBluetooth", "PyQt6.QtNfc", "PyQt6.QtSensors",
        "PyQt6.QtSerialPort", "PyQt6.QtSvg", "PyQt6.QtSvgWidgets",
        "PyQt6.QtQuick3D", "PyQt6.QtDesigner", "PyQt6.QtHelp",
        "PyQt6.QtTest", "PyQt6.QtXml", "PyQt6.QtRemoteObjects",
        "PyQt6.QtSpatialAudio", "PyQt6.QtTextToSpeech",
        "PyQt6.QtCharts", "PyQt6.QtDataVisualization",
    ],
    noarchive=False,
)

# Prune heavy unused QtWebEngine DevTools bundles, non-English locales, and unused Qt DLLs (~150+ MB saved!)
_PRUNE_DATA_NAMES = {
    "qtwebengine_devtools_resources.debug.pak",
    "qtwebengine_devtools_resources.pak",
}
_PRUNE_BIN_PREFIXES = (
    "qt6quick3d", "qt6shadertools", "qt6pdf", "qt6multimedia",
    "qt6sql", "qt6designer", "qt6charts", "qt6bluetooth",
    "qt6sensors", "qt6nfc", "qt6spatialaudio", "qt6texttospeech",
    "qt6virtualkeyboard", "qt6remoteobjects", "qt6help",
)

def _keep_data(entry):
    norm = entry[0].replace("\\", "/").lower()
    base = os.path.basename(norm)
    if base in _PRUNE_DATA_NAMES:
        return False
    if "/qtwebengine_locales/" in norm and base.endswith(".pak") and not base.startswith("en-"):
        return False
    if "/translations/" in norm and base.endswith(".qm") and "_en" not in base:
        return False
    return True

def _keep_binary(entry):
    base = os.path.basename(entry[0].replace("\\", "/")).lower()
    return not any(base.startswith(p) for p in _PRUNE_BIN_PREFIXES)

a.datas = [d for d in a.datas if _keep_data(d)]
a.binaries = [b for b in a.binaries if _keep_binary(b)]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Zandeck",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=icon_file,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="Zandeck",
)
