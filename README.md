<p align="center">
  <img src="static/logo.svg" alt="Zandeck" width="110">
</p>

<h1 align="center">Zandeck Studio</h1>

<p align="center">
  DIY touchscreen macro pad software and firmware for <strong>RP2040</strong> and <strong>ESP32</strong>.<br>
  Build your own Stream Deck alternative for ~$20 in parts, with live widgets, Touch Bars, 3D device cards, and drop-in Python add-ons.
</p>

<p align="center">
  <img src="docs/images/devices.png" alt="Zandeck Devices Tab with Live 3D Screen Mirroring" width="88%">
</p>

---

## What It Does

I built Zandeck because I wanted a real touchscreen macro pad that feels like actual consumer peripheral software without paying $150+ or being locked into a closed ecosystem. You can use it with physical DIY hardware over USB or just run it in Simulator mode on your PC.

- **Multi-Device Studio & Live 3D Cards:** Plug in multiple pads at once, switch between them in the **Devices** tab, and spin around real 3D WebGL renders of your hardware with your live deck mirrored right onto the screen.
- **Custom Key Grid Sizes (`3x2`, `4x3`, `5x3`, `6x4`):** Pick the matrix size that fits your screen, from compact 2.8" displays up to 5"/7" panels. Each device keeps its own layouts, grid size, rotation, brightness, and Glass settings.
- **Real Macro Pad Power:**
  - **Nested Folders** (`open_folder` / `folder_back`) with breadcrumbs so a 15-key pad can hold tons of actions without cluttering your pages.
  - **Double-Tap & Long-Press Actions** on any key, plus **2-State Toggle Keys** with separate On/Off icons, labels, and colors.
  - **Smart App-Aware Auto-Switching** that follows your focused Windows app (OBS, VS Code, Spotify, games, etc.) and automatically returns to your home deck when you switch away.
- **Touch Bars (`col_span` 2 to 5):** Span adjacent keys into one wide widget for per-app Windows volume mixing, system stats, Steam Now Playing & library browsing, media controls, 3D printer status, or server monitors.
- **Per-Device Glass Mode:** Set custom wallpapers behind your buttons with adjustable button opacity, blur, and per-button backgrounds.
- **One-Click `.zandeck` Deck Sharing:** Export any page (with its custom icons, backgrounds, toggle images, and nested folders bundled inside) into a single `.zandeck` file and import it on another PC.
- **In-App Add-On Marketplace & 14 Bundled Add-Ons:** Browse and install add-ons in one click from `registry.json`, or drop your own single `.py` file into `addons/` and hit reload.
- **Icon Studio:** Search vector icons and style them to match your active icon pack.
- **Built-In Firmware Updater & First-Run Setup Wizard:** No hunting through COM port settings or raw CLI flags unless you open Advanced details.

<p align="center">
  <img src="docs/images/deck.png" alt="Zandeck Deck Editor" width="88%">
</p>

> **Honest Hardware & WIP Note:** I physically own and actively test on **RP2040-Zero** and **ESP32-WROOM-32** (3.5" ILI9488 + XPT2046). Firmware targets for **ESP32-S3**, **ESP32-S2**, **ESP32-CYD 2.8"**, and **Guition 4.3"** all compile cleanly in CI, but they haven't been bench-tested on my desk yet so expect a few quirks. A handful of the bundled add-ons are also still WIP as I keep polishing them.

---

## Documentation

| Guide | What's Inside |
| --- | --- |
| **[User Guide](docs/USER_GUIDE.md)** | Walkthrough of Devices, Deck editor, Folders, Double-Tap/Long-Press, Layouts & `.zandeck` sharing, Glass Mode, Discord sync, Icon Studio, and the Add-On Marketplace. |
| **[Hardware & Firmware Guide](docs/HARDWARE_AND_FIRMWARE.md)** | Supported boards, ILI9488 + XPT2046 wiring tables, flashing in-app or with PlatformIO, dynamic resolution scaling, and the USB serial JSON protocol. |
| **[Add-On Development Guide](docs/ADDON_DEVELOPMENT.md)** | How to write your own `.py` add-on, `ADDON` manifest reference, Touch Bar SVG rules, example boards, and adding to `registry.json`. |
| **[Building & Troubleshooting](docs/BUILDING_AND_CONTRIBUTING.md)** | Running from source, project layout (`server/`, `static/js/`), running smoke tests, building `Zandeck-Setup.exe`, and fixing common issues. |

---

## Quick Start

### Windows Installer (Easiest)

1. Grab `Zandeck-Setup.exe` from the [Releases](https://github.com/ProZmonkey7/Zandeck/releases) page.
2. Run the installer and launch **Zandeck Studio**.
3. Follow the 3-step setup wizard to connect your pad (or try Simulator mode), pick a starter layout, and pick a theme.

### Running from Source

```powershell
git clone https://github.com/ProZmonkey7/Zandeck.git
cd Zandeck
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements-desktop.txt
python desktop_app.py
```

When running from source, Zandeck uses your real `%APPDATA%\Zandeck` folder so you can test changes 1:1 without rebuilding the installer every time.

### Running the Smoke Tests

```powershell
.\venv\Scripts\python.exe -m unittest discover -s tests -v
```

### Building the Windows Installer

Requires [Inno Setup 6 or 7](https://jrsoftware.org/isinfo.php) and Python 3.10+:

```powershell
# Full build (needed after changing Python code or zandeck.spec)
.\build_installer.bat

# Quick build (when only changing static/, addons/, or firmware/src/)
.\build_installer.bat --quick
```

The built installer lands in `installer_out\Zandeck-Setup.exe`.

---

## Share Your Own Add-On in the Marketplace

Want your add-on to show up inside Zandeck's **Add-Ons -> Marketplace** tab so other people can install it in one click?

1. Build your add-on as a single `.py` file using [`addons/_addon_template.py`](addons/_addon_template.py) (see the [Add-On Development Guide](docs/ADDON_DEVELOPMENT.md) for hooks, Touch Bars, and bundled libraries).
2. Host your `.py` file in your own public GitHub repo (or add it straight in your PR).
3. Fork this repo, add your entry to [`registry.json`](registry.json) with `download_url` pointing to your `https://raw.githubusercontent.com/...` file, and open a **Pull Request**.
4. Once merged, it automatically shows up in everyone's in-app Marketplace. Whenever you bump `version` in both your `.py` file and `registry.json`, users who already have it installed automatically get an **Update** button.

## License

MIT - see [`LICENSE`](LICENSE).
