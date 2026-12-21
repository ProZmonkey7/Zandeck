# Building, Testing & Troubleshooting

Everything you need if you want to run Zandeck from source, poke around the codebase, run tests, or build your own `Zandeck-Setup.exe`.

---

## Project Layout

```text
Macro-Pad/
├── desktop_app.py             # PyQt6 + QtWebEngine desktop shell & tray icon
├── main.py                    # FastAPI server, WebSocket hub, devices, macros, add-on host
├── esp32_bridge.py            # USB serial sync, dynamic screen geometry, image renderer, flasher
├── audio_switch.py            # Windows audio device & per-app volume control (pycaw)
├── server/
│   ├── bundles.py             # .zandeck export/import, diagnostics zip, update & marketplace helpers
│   ├── discord_ipc.py         # Discord named-pipe / socket IPC transport & voice parser
│   └── system_utils.py        # Windows active-window detection & running-apps picker
├── static/
│   ├── config.html            # Main Studio UI
│   ├── css/studio.css         # Studio stylesheet
│   ├── js/
│   │   ├── example_boards.js  # Built-in starter layout templates
│   │   ├── webgl_devices.js   # 3D STL parser, WebGL device cards, live screen mirror, firmware UI
│   │   └── onboarding_dev.js  # First-Run Onboarding Wizard & Add-On Marketplace browser
│   ├── models/*.stl           # 3D hardware enclosure models for the Devices tab
│   ├── logo.svg / icon.png / zandeck.ico
├── addons/                    # Drop-in Python add-ons + _addon_template.py
├── firmware/                  # PlatformIO firmware (RP2040-Zero, ESP32-WROOM, S2, S3, CYD, Guition)
├── tests/test_smoke.py        # Automated unittest smoke suite
├── registry.json              # Official Add-On Marketplace catalog
├── zandeck.spec               # PyInstaller spec
└── build_installer.bat        # Windows installer build script (Inno Setup)
```

---

## Running from Source

```powershell
git clone https://github.com/ProZmonkey7/Zandeck.git
cd Zandeck
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements-desktop.txt
python desktop_app.py
```

By default, running from source reads and writes your live `%APPDATA%\Zandeck` folder (`pad_config.json`, `uploads/`, `zandeck.log`) while loading `addons/` directly from the repo. That way you can test changes 1:1 without rebuilding the installer every time.

If you want a clean sandbox data folder for testing, set `ZANDECK_DATA_DIR` before launching:

```powershell
$env:ZANDECK_DATA_DIR = "C:\temp\zandeck_test"
.\venv\Scripts\python.exe desktop_app.py
```

---

## Running Automated Tests

Zandeck uses Python's built-in `unittest` (zero extra test dependencies needed, and it never touches your real `pad_config.json`):

```powershell
.\venv\Scripts\python.exe -m unittest discover -s tests -v
```

What the suite checks:
- Every core Python file (`main.py`, `server/*.py`, `esp32_bridge.py`, etc.) and every add-on in `addons/*.py` compiles cleanly and exposes a valid `ADDON` manifest
- Dynamic screen geometry bounds across `320x240`, `480x272`, `480x320`, `800x480`, `1024x600` and all 4 custom grid sizes (`3x2`, `4x3`, `5x3`, `6x4`)
- `.zandeck` bundle export/import round-trip (nested folders, assets, toggle images, corrupt archive rejection)
- Diagnostics zip secret redaction (`[REDACTED]`) and base64 stripping
- Double-tap vs single-tap dispatch timing
- Hardware-to-device connection matching
- Binary STL model integrity and Marketplace `registry.json` schema

GitHub Actions runs this suite automatically on every push (`.github/workflows/ci.yml`), and compiles all 6 PlatformIO firmware targets whenever `firmware/` changes (`.github/workflows/firmware-ci.yml`).

---

## Building the Windows Installer

Requires Python 3.10+ and [Inno Setup 6 or 7](https://jrsoftware.org/isinfo.php).

```powershell
# Full build (PyInstaller + Inno Setup)
# Use this after changing Python files, requirements, or zandeck.spec
.\build_installer.bat

# Quick build (reuses dist/Zandeck/ and refreshes static/, addons/, firmware/src/)
.\build_installer.bat --quick
```

Output is written to `installer_out\Zandeck-Setup.exe`.

### Data Preservation on Update / Uninstall
User layouts, uploaded images, Discord config, and logs live in `%APPDATA%\Zandeck`, completely separate from `Program Files\Zandeck`. Upgrading over an existing install keeps all your decks intact, and the custom uninstaller (`uninstaller_ui.py`) asks whether you want to keep or remove your user data.

---

## Troubleshooting

- **Pad not showing up on USB:**
  - Make sure you're using a **data** USB cable (lots of cheap USB-C cables are charge-only).
  - Close Arduino IDE, PlatformIO Serial Monitor, or PuTTY - Windows only lets one app hold a COM port at a time.
  - Open **Settings -> Advanced Tools -> Serial Console** to see if the pad is sending its `ready` handshake.
- **Custom Grid Size didn't resize on the physical pad:**
  - Older v1.0.0 firmware is fixed at 5x3. Reflash your pad from **Devices -> Firmware** so it has the dynamic `{"t": "grid"}` handler.
- **Discord keys not syncing:**
  - Make sure the Discord desktop app is open (not just the browser tab) and your OAuth2 Redirect URI is set to `http://127.0.0.1` in the Discord Developer Portal.
- **Add-on error or crash:**
  - Check the red error banner in the **Add-Ons** tab, or grab a log from **Settings -> Export Diagnostics (.zip)** (stored in `%APPDATA%\Zandeck\zandeck.log`).
