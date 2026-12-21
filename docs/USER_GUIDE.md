# User Guide

This guide walks through how everything in Zandeck Studio works day to day. You don't even need a physical pad plugged in to start setting up pages - everything works in the built-in Simulator too.

---

## 1. Devices & Live 3D Preview

The **Devices** tab is where you manage all of your macropads. You can plug in more than one pad at the same time and each device keeps its own:
- Pages and layouts
- Key grid size (`3x2`, `4x3`, `5x3`, or `6x4`)
- Glass Mode wallpaper, button opacity, and blur
- Screen brightness and 180-degree rotation

![Devices Tab](images/devices.png)

- **3D Hardware Preview:** Each card shows a WebGL 3D render of your board with your live deck projected right onto the screen. You can drag-rotate the 3D model to inspect it.
- **Configure:** Switches the Deck and Layouts tabs to that device. Your physically plugged-in pad stays locked to its own config even if you click Configure on a different offline device.
- **Firmware:** Opens the guided firmware updater so you can check versions and update in one click (raw COM ports and serial logs are tucked behind an Advanced toggle).
- **Settings:** Adjust brightness, flip screen rotation 180 degrees, change the board model, or switch your **Key Grid Size** (`3x2`, `4x3`, `5x3`, `6x4`).

---

## 2. Deck Editor, Folders & Multi-Triggers

The **Deck** tab is your main workspace. Click any slot to customize it in the bottom inspector, or drag actions straight from the right-hand Action Library onto any key.

![Deck Editor](images/deck.png)

### Key Features Worth Knowing
- **Nested Folders:** Assign the **Folder** action to any key to create a sub-deck. Double-click a folder key in Studio (or tap it on your pad) to open it. Slot 1 automatically gets a **Back** key, and a breadcrumb bar appears above the deck so you always know where you are.
- **2-State Toggle Keys:** Toggle keys let you configure completely separate State 1 and State 2 labels, icons, colors, hotkeys, text typing, or app launches.
- **Long-Press Actions:** Expand **Long-Press Action (Optional)** in the key inspector to bind a hold trigger (`0.4s` to `1.0s`) without double-firing the normal tap.
- **Double-Tap Actions:** Expand **Double-Tap Action (Optional)** right underneath to bind a quick double-tap trigger (`0.24s` to `0.52s`). Keys without double-tap still fire immediately on press with zero delay.
- **Multi-Slot Touch Bars:** Touch Bar widgets (like volume sliders, system bars, and Steam Library) can span 2 to 5 columns across a row into one continuous bar.

### Themes, Icon Packs & Glass Mode
Use the top-right toolbar pills (**Style**, **Icons**, **Glass**):
- **Style:** 12 built-in themes (`Espresso`, `Ocean`, `Cyber`, `Forest`, `Violet`, `Amber`, `Nord`, `Crimson`, `Sakura`, `Solarized`, `Mono`, `Light`).
- **Icons:** 6 icon packs (`Minimal Line`, `Solid Glyph`, `Duotone Studio`, `Neon Glow`, `Retro Pixel`, `CAD Blueprint`) plus any custom icons you save.
- **Glass Mode:** Pick a preset gradient or upload your own wallpaper to sit behind your buttons, then dial in **Button Opacity** (`0%` to `100%`) and **Blur** (`0px` to `20px`). You can also set a per-button background image in the key inspector. Glass settings are saved **per device**.

---

## 3. Layouts, Auto-Switching & `.zandeck` Sharing

The **Layouts** tab shows all pages for your active device, complete with a Touch Bar-aware mini-map of every page.

![Layouts Tab](images/layouts.png)

- **Switch Pages Automatically:** Flip the toggle on, then pick a program under **Opened by** on any page (you can pick from currently open Windows apps via **Open Apps** or browse for any `.exe`). Use the **Return** dropdown to choose whether Zandeck returns to your Last Active Deck or a specific Home Deck when you leave that app.
- **Export / Import `.zandeck` Bundles:**
  - Hit **Export** on any page card to download a portable `.zandeck` bundle. It packs the page, any nested folders inside it, and all custom uploaded icons/backgrounds into one file.
  - Hit **Import .zandeck** in the top right to load a deck someone shared with you (it auto-renames duplicates so it never overwrites your pages, and also accepts legacy `.json` backups).
- **Starter Layouts:** Click **+ Example Layout** to add ready-made pages for Streaming & OBS, Video Editing, Coding, Everyday Media, System Monitoring, or any enabled add-on.

---

## 4. Icon Studio

Open **Icon Studio** to search open-source vector icons by keyword, preview them at 1:1 keycap size, and restyle them automatically to match your active icon pack (or override the primary and accent colors yourself). You can save icons to your Custom pack, download the `.svg`, or apply them straight to a key.

![Icon Studio](images/icon_studio.png)

---

## 5. Add-Ons & Marketplace

Open the **Add-Ons** tab to toggle bundled add-ons, enter setup credentials (like Home Assistant URLs or Moonraker IPs), drop in your own `.py` add-on files, or switch to the **Marketplace** tab.

![Add-On Marketplace](images/marketplace.png)

- **Marketplace:** Pulls the catalog from `registry.json` on GitHub (with an offline fallback) so you can browse, install, and update add-ons in one click without waiting for a new Zandeck app release.
- **Note on Bundled Add-Ons:** Zandeck ships with 14 add-ons (`Berry Ops`, `Google TV`, `HypeBoard SFX`, `Modrinth`, `Print Forge`, `Rack Pulse`, `Roku Pro`, `Script Forge`, `Server Deck`, `Smart Hub`, `Steam Hub`, `Touch Strip Pro`, `Voice Relay`, and `Volt Watch`). Several of them are still WIP, so if you hit a weird bug, check the logs or open an issue!

---

## 6. Discord Voice Sync

In the **Discord** tab, link a personal Discord Developer Application (takes ~2 minutes with redirect URI `http://127.0.0.1`). Once authorized, your **Mic Mute**, **Deafen**, **Push-to-Talk**, **Noise Filter**, **Leave VC**, and **VC Members** keys stay synced live with the Discord desktop app.

---

## 7. Settings, Updates & Diagnostics

In the **Settings** tab you can:
- **Run Setup Wizard:** Re-run the 3-step First-Run Onboarding Wizard anytime.
- **Check for Updates:** Zandeck checks GitHub Releases automatically and shows an update pill in the header when a new version drops.
- **Export Diagnostics (`.zip`):** Bundles your rotating crash/debug log (`%APPDATA%\Zandeck\zandeck.log`), system info, and a **sanitized** copy of your config with all API tokens, passwords, secrets, and large base64 images automatically stripped out so it's safe to attach to a GitHub issue.
- **Home Assistant / External Bridge API:** Generate an `X-Bridge-Token` to let Home Assistant or local scripts switch decks (`/api/layer`) or push feedback (`/api/feedback`).
- **Advanced Tools:** Open the raw **Serial Console** or **Firmware Manager** when you want to inspect live serial traffic.
