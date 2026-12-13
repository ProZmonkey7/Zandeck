# Zandeck Studio User Guide

Zandeck Studio is the desktop editor and runtime for your 5×3 macro pad. Every change you make syncs live to both the built-in Web Simulator and your USB-connected touchscreen pad.

---

## Decks & Profiles

- **Switching & creating decks:** Use the profile tabs along the top of the **Deck** view to switch pages, or click **+ Page** to add a blank deck.
- **Deleting or renaming:** Any profile (including the initial profile) can be renamed or deleted from the **Layouts** tab; Zandeck won't recreate deleted profiles as long as you have at least one board.
- **Example Layouts:** Click **+ Example Layout** in the **Layouts** tab to append a ready-made deck:
  - **Core Layouts:** Built-in starter decks (*Starter Deck*, *Streaming & OBS*, *Video Editing*, *Coding & Developer*, *Everyday Media*, *System Monitor*) that require no add-ons.
  - **Add-On Layouts:** One starter deck per enabled add-on, badged by its parent add-on. Adding an example layout always creates a new profile (auto-suffixed on duplicate names) and never overwrites your customized boards.
- **Navigating from the pad:** Bind any key to **Switch Profile** (`_next` cycles to the next deck, or pick a specific deck name).

---

## Themes, Icon Packs & Glass Mode

All appearance controls live in the top toolbar of the **Deck** view and mirror automatically to the physical pad:

- **Style (`Style ⌵`):** Switch between 12 built-in themes (`espresso`, `ocean`, `cyber`, `forest`, `violet`, `amber`, `nord`, `crimson`, `sakura`, `solarized`, `mono`, `light`). Keys with their color left on **Theme Default** (`""`) adapt automatically when you change themes.
- **Icons (`Icons ⌵`):** Switch icon packs across all keys using built-in icons without re-uploading images, or design custom vector icons in the **Icon Studio** tab.
- **Glass Mode (`Glass ⌵`):**
  - **Deck Wallpaper:** Choose a built-in gradient or upload a custom photo (`PNG`/`JPG`/`WEBP`, EXIF orientation corrected automatically). The wallpaper spans behind all keys and empty slots.
  - **Button Opacity (0–100%):** Lower opacity makes buttons translucent so the wallpaper shows through behind them.
  - **Blur (0–20 px):** Adds a frosted-glass blur behind translucent keys.
  - **Per-Button Background:** In the key inspector (**Key Appearance → Button Background**), set a custom background image on an individual key or across an entire multi-key Touch Bar.

---

## Discord IPC Setup

Zandeck connects directly to your local Discord desktop client via Discord RPC/IPC (for Mute, Deafen, Push-to-Talk, Voice Channel status, and Discord Volume controls) without embedding any credentials in the app build:

1. Create an application in the [Discord Developer Portal](https://discord.com/developers/applications) and add `http://127.0.0.1` as an OAuth2 Redirect URI.
2. Open the **Discord** tab in Zandeck Studio, paste your **Client ID** and **Client Secret**, and click **Connect**.
3. Approve the local authorization prompt in Discord. Your OAuth token is saved in your user config folder and reused automatically on future launches.

---

## Managing Add-Ons

Open the **Add-Ons** tab to manage drop-in Python add-ons:

- **Enable / Disable:** Toggle any add-on on or off. Disabled add-ons stop polling and their actions/example boards are hidden without losing saved setup data.
- **Setup Panels:** Expand an add-on's **Setup** panel to configure IP addresses, API tokens, devices, or custom scripts.
- **+ Install .py Add-On / Reload Folder:** Import a new or updated `.py` add-on directly into Zandeck and hot-reload it without restarting or rebuilding.
- **Download Template:** Saves [`_addon_template.py`](../addons/_addon_template.py) if you want to write your own.

### Bundled Add-Ons (14)

| Add-On | File | Highlights |
| --- | --- | --- |
| **Berry Ops** | `berry_ops.py` | Raspberry Pi SSH health & temp sparkline, Pi-hole v5/v6 blocking toggle & 5m pause, service restart, and multi-key `pi_dashboard_strip`. |
| **Google TV** | `google_tv.py` | LAN Android TV / Google TV remote (D-pad, volume, app launchers, power) plus live `now_playing` and multi-key `media_bar`. |
| **HypeBoard SFX** | `hypeboard_sfx.py` | 14 built-in synthesized reaction/EDM stingers, custom audio clip import, mood randomizers, volume/mute, and instant Stop All. |
| **Modrinth** | `modrinth.py` | Live running Minecraft instance & project download stats, quick Mods/Saves/Shaders/Logs folder keys, one-tap world backup, and log copy. |
| **Print Forge** | `print_forge.py` | Moonraker / Klipper 3D printer progress ring, nozzle/bed temps, webcam preview, PLA/PETG/Cooldown presets, G-code macros, E-Stop, and `print_strip`. |
| **Rack Pulse** | `rack_pulse.py` | Proxmox & Docker homelab cluster overview, CPU/RAM/Disk host tiles, VM & container power controls, and multi-key `node_strip`. |
| **Roku Pro** | `roku.py` | Roku ECP LAN remote (D-pad, playback, volume, TV inputs, text typing, app launchers) with live `active_app` and `power_status` tiles. |
| **Script Forge** | `script_forge.py` | Run local Python/PowerShell/CLI scripts on press, on a poll interval, or as live stdout streams into `live_text`, `status_led`, or `progress_bar` Touch Bars. |
| **Server Deck** | `server_deck.py` | CubeCoders AMP game server panel overview, instance status & metrics, start/stop/restart, quick backups, console commands, webhooks, and `server_strip`. |
| **Smart Hub** | `smart_hub.py` | Home Assistant REST controls for lights, switches, thermostats, brightness/temp steppers, live sensors, and one-tap scenes. |
| **Steam Hub** | `steam_hub.py` | Local Steam library discovery, paginated game launcher tiles with cover art, live playing status, achievement tracking, and quick Steam controls. |
| **Touch Strip Pro** | `touch_strip.py` | Multi-key (2–5 wide) Windows per-app Audio Mixer strip, Media Control bar, CPU/RAM/Disk/Net Telemetry strip, Clock Banner, and Custom Mix strip. |
| **Voice Relay** | `voice_relay.py` | Send natural-language commands, broadcasts, and routines to Home Assistant Assist (with auto-detected Gemini/LLM conversation agents), Assistant Relay, or webhooks, plus local TTS. |
| **Volt Watch** | `volt_watch.py` | Wireless headset, mouse, keyboard, and laptop battery tiles, lowest-battery alert, Bluetooth toggle/reconnect, and multi-key `battery_strip`. |
