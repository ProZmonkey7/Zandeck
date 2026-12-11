# Building from Source, Packaging & Troubleshooting

---

## Running from Source

Requires **Python 3.10+** on Windows.

```powershell
git clone https://github.com/ProZmonkey7/Zandeck.git
cd Zandeck
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements-desktop.txt
python desktop_app.py
```

- `desktop_app.py` starts the local FastAPI/WebSocket backend on a free port and opens the PyQt6 WebEngine desktop shell.
- You can also open the web UI or mobile/tablet simulator directly in a browser at the local address printed in the Console.

---

## Building the Windows Installer (`build_installer.bat`)

Packaging requires **Python 3.10+** (with `venv` set up) and **[Inno Setup 6 or 7](https://jrsoftware.org/isinfo.php)**.

```powershell
# Full build (runs PyInstaller on zandeck.spec + Inno Setup + custom themed wrapper)
.\build_installer.bat

# Quick build (reuses existing dist\Zandeck\Zandeck.exe; syncs static\, addons\, firmware\)
.\build_installer.bat --quick

# Full build + pre-compiled ESP32 firmware binaries bundled into the installer
.\build_installer.bat --with-firmware

# Non-interactive (CI / scripts)
.\build_installer.bat --no-pause
```

The single-file installer is written to `installer_out\Zandeck-Setup.exe`.

### When to Use Full vs. `--quick`
- **Use `--quick`** when you only edited files inside `static/`, `addons/`, or `firmware/src/`. It copies those assets into `dist\Zandeck\_internal\` and skips the slow PyInstaller re-bundle of `Zandeck.exe`.
- **Use a full build (`.\build_installer.bat`)** whenever you edit core Python files compiled into `Zandeck.exe` — specifically `main.py`, `desktop_app.py`, `esp32_bridge.py`, `audio_switch.py`, or `zandeck.spec`.

---

## User Data & Uninstall Preservation

Zandeck keeps user data **outside** the program install directory (in `%APPDATA%\Zandeck\`):
- `config.json` — all profiles/decks, themes, glass wallpaper/opacity/blur settings, Discord credentials/tokens, and disabled add-on list.
- `addons/` and `addons/.data/<addon_id>/` — user-installed add-ons and per-add-on saved state (device IPs, tokens, script tasks).
- `pio_workspace/` — cached PlatformIO build workspace used by the built-in Flasher.

When uninstalling via the custom uninstaller (`uninstaller_ui.py`), you can choose to **keep your pad layouts and Discord config**, so reinstalling or upgrading to a newer `Zandeck-Setup.exe` preserves all your decks and add-on settings automatically.

---

## Troubleshooting

### Pad Not Connecting / COM Port Busy
- Check the **Console** tab or the USB pill in the top-right corner of Studio.
- Close any other serial monitor (Arduino IDE, PlatformIO Serial Monitor, PuTTY) holding the COM port.
- On **ESP32-S2 / ESP32-S3** boards with two USB ports, make sure you flashed the right environment (`esp32-s3` for native USB-CDC vs `esp32-s3-uart` for the UART/CH340 port).
- On **RP2040-Zero**, if flashing fails to enter bootloader mode automatically, hold the **BOOT** button while plugging in USB until the `RPI-RP2` drive appears, then click Flash.

### Discord Controls Not Working
- Make sure the **Discord desktop app** is running (the browser version does not expose `\\.\pipe\discord-ipc-0`).
- Re-check that `http://127.0.0.1` is listed under **OAuth2 → Redirects** in your Discord Developer Portal app, then reconnect in Zandeck's **Discord** tab.

### Add-On Failed to Load or Missing Actions
- Check the **Add-Ons** tab for any load error banner (populated from `ADDON_ERRORS` in `main.py`) and check the **Console** tab for tracebacks.
- Remember that files starting with `_` (like `_addon_template.py`) are intentionally skipped by `load_addons()`.
- After editing an add-on in place, click **Reload Folder** in the **Add-Ons** tab (or re-import the `.py` file via **+ Install .py Add-On** if using the installed app).

### Home Assistant Voice Relay (`HTTP 405`, `401`, or `503`)
- **`405 Method Not Allowed`:** Use `https://` for public/reverse-proxied domains (or re-import the latest `voice_relay.py`, which defaults public domains to `https://` and uses `/api/services/conversation/process?return_response`).
- **`401 Unauthorized`:** Paste a Home Assistant **Long-Lived Access Token** (`eyJ...` from **Profile → Security → Long-lived access tokens**), not your HA login password.
- **`503 UNAVAILABLE`:** Google's Gemini API is congested on the model configured in Home Assistant (**Settings → Devices & Services → Google Generative AI → Configure**). Switch to a non-congested model (e.g. `gemini-3.5-flash-lite`) or pin a specific `conversation.*` agent in Voice Relay Setup.
