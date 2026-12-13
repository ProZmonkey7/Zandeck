# Zandeck Studio

Desktop studio app and touchscreen firmware for DIY macro pads (**ESP32** & **RP2040**). Supports live widgets, multi-slot Touch Strips, Glass Mode wallpapers & translucency, per-app Windows audio mixing, Steam library integration, Discord/OBS/smart home controls, and drop-in Python add-ons.

## Documentation
| Guide | What It Covers |
| --- | --- |
| **[Add-On Development Guide](docs/ADDON_DEVELOPMENT.md)** | `ADDON` manifest reference, field types, lifecycle hooks, `86×94` Touch Bars, `example_boards`, storage & sanitization, and a complete working example. |
| **[Hardware & Firmware Guide](docs/HARDWARE_AND_FIRMWARE.md)** | Supported boards (`ESP32-S3`, `ESP32-S2`, `ESP32-WROOM-32`, `RP2040-Zero`), `ILI9488` + `XPT2046` wiring tables, flashing via Studio or PlatformIO, and the USB serial JSON protocol. |
| **[User Guide](docs/USER_GUIDE.md)** | Decks & example layouts, 12 themes, icon packs, Glass Mode (wallpapers, blur, opacity, per-button backgrounds), Discord IPC setup, and all 14 bundled add-ons. |
| **[Building & Troubleshooting](docs/BUILDING_AND_CONTRIBUTING.md)** | Running from source, full vs. `--quick` installer builds, uninstall data preservation, and troubleshooting COM ports, Discord IPC, and add-ons. |

## Features
- **Desktop Studio & Web Simulator**: 5×3 drag-and-drop macro pad editor with live preview, multiple profiles, 12 built-in themes, and icon packs.
- **Glass Mode & Custom Wallpapers**: Full-screen deck wallpapers with adjustable button translucency, frosted blur, and per-button backgrounds synced to both Studio and the physical pad.
- **Multi-Slot Touch Strips (`col_span` 2–5)**: Span adjacent keys into a seamless bar for per-app Windows volume mixing, system telemetry, Steam Now Playing & library browsing, media controls, battery levels, 3D printer status, or server monitors.
- **Firmware Included**: Source code for **RP2040-Zero**, **ESP32-S3**, **ESP32-S2**, and **ESP32-WROOM-32** touchscreen pads (`firmware/`), flashable directly from the app's **Flasher** tab.
- **14 Built-In Add-Ons** (each with its own starter Example Layout):
  - **Steam Hub**, **Touch Strip Pro**, **Volt Watch**, **Google TV**, **Roku Pro**, **Print Forge**, **Berry Ops**, **Rack Pulse**, **Server Deck**, **Script Forge**, **Smart Hub**, **HypeBoard SFX**, **Voice Relay**, and **Modrinth** — see the [User Guide](docs/USER_GUIDE.md) for details.
- **Python Add-On System**: Drop a `.py` file into `addons/` (or use **+ Install .py Add-On**) and click **Reload Folder**. See the [Add-On Development Guide](docs/ADDON_DEVELOPMENT.md) and [`addons/_addon_template.py`](addons/_addon_template.py).
- **Windows Installer**: Single-file installer (`Zandeck-Setup.exe`) and uninstaller with optional preservation of pad layouts and Discord settings.

## Installation

### Windows

1. Download `Zandeck-Setup.exe` from the [Releases](https://github.com/ProZmonkey7/Zandeck/releases) page.
2. Run the installer and open **Zandeck Studio**.

### Running from Source

```powershell
git clone https://github.com/ProZmonkey7/Zandeck.git
cd Zandeck
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements-desktop.txt
python desktop_app.py
```

### Building the Installer

Requires [Inno Setup 6 or 7](https://jrsoftware.org/isinfo.php) and Python 3.10+:

```powershell
# Full build (required after changing main.py, desktop_app.py, esp32_bridge.py, audio_switch.py, or zandeck.spec).
.\build_installer.bat

# Quick build (when only changing static/, addons/, or firmware/src/).
.\build_installer.bat --quick
```

Output is written to `installer_out\Zandeck-Setup.exe`.

## License

MIT — see [`LICENSE`](LICENSE).
