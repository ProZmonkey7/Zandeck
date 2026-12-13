# Hardware & Firmware Guide

Zandeck's physical pad firmware (`firmware/`) drives a **3.5" 480×320 SPI ILI9488** display with an **XPT2046 resistive touchscreen**, synced live over USB serial at **460800 baud** (`ESP32_SERIAL_BAUD` in `esp32_bridge.py`).

---

## Supported Microcontrollers

Defined in [`firmware/platformio.ini`](../firmware/platformio.ini) and `BOARD_DEFS` in [`esp32_bridge.py`](../esp32_bridge.py):

| Board | PlatformIO Env(s) | SPI Architecture | Status | Notes |
| --- | --- | --- | --- | --- |
| **RP2040-Zero** | `rp2040-zero` | Dedicated SPI0 (LCD) + SPI1 (Touch) | Hardware-tested | Flashes via UF2 bootloader (`earlephilhower` core), zero Zadig drivers needed. |
| **ESP32-WROOM-32** | `esp32-wroom` | Dedicated VSPI (LCD) + HSPI (Touch) | Hardware-tested | No Y-wires required — separate SPI buses for display and touch. |
| **ESP32-S3** | `esp32-s3` (USB-CDC), `esp32-s3-uart` | Shared FSPI (SPI2) | Experimental (builds cleanly) | Default PlatformIO environment. Use `-uart` if connecting via the UART/CH340 port instead of native USB. |
| **ESP32-S2** | `esp32-s2` (USB-CDC), `esp32-s2-uart` | Shared FSPI (SPI2) | Experimental (builds cleanly) | Same pinout as ESP32-S3. |

---

## Display & Touch Wiring (`ILI9488` + `XPT2046`)

> **Important (all boards):** Leave **`SDO(MISO)`** on the LCD **disconnected**. Many ILI9488 modules do not tri-state MISO properly and will block XPT2046 touch readings if wired. Only connect `T_DO` (touch MISO).  
> **Power (`VCC`):** Use `5V` (`VIN` / `VBUS`) if your display module has an onboard 3.3V regulator (`U1`), otherwise use `3V3`.

### ESP32-S3 & ESP32-S2 (Shared FSPI)

| Display Pin | GPIO | Notes |
| --- | --- | --- |
| `VCC` | `3V3` (or `5V`*) | 5V if onboard LDO U1 is populated |
| `GND` | `GND` | Common ground |
| `CS` | `GPIO 10` | LCD Chip Select |
| `RESET` | `GPIO 8` | LCD Reset |
| `DC/RS` | `GPIO 9` | Data / Command |
| `SDI(MOSI)` | `GPIO 11` | Shared with `T_DIN` |
| `SCK` | `GPIO 12` | Shared with `T_CLK` |
| `LED` | `GPIO 7` | PWM backlight (controlled by Brightness slider) |
| `SDO(MISO)` | *Leave Open* | Do not wire |
| `T_CLK` | `GPIO 12` | Tie to `SCK` |
| `T_CS` | `GPIO 14` | Touch Chip Select |
| `T_DIN` | `GPIO 11` | Tie to `SDI(MOSI)` |
| `T_DO` | `GPIO 13` | Touch MISO |
| `T_IRQ` | *Not Needed* | Touch is polled at 60 Hz |

### ESP32-WROOM-32 (Dual SPI — No Y-Wires)

| Display Pin | GPIO | Notes |
| --- | --- | --- |
| `VCC` | `VIN (5V*)` / `3V3` | 5V if onboard LDO U1 is populated |
| `GND` | `GND` | Common ground |
| `CS` | `GPIO 5 (D5)` | LCD Chip Select |
| `RESET` | `GPIO 22 (D22)` | LCD Reset |
| `DC/RS` | `GPIO 21 (D21)` | Data / Command |
| `SDI(MOSI)` | `GPIO 23 (D23)` | VSPI MOSI |
| `SCK` | `GPIO 18 (D18)` | VSPI Clock |
| `LED` | `GPIO 4 (D4)` | PWM backlight |
| `SDO(MISO)` | *Leave Open* | Do not wire |
| `T_CLK` | `GPIO 25 (D25)` | HSPI Touch Clock |
| `T_CS` | `GPIO 27 (D27)` | Touch Chip Select |
| `T_DIN` | `GPIO 26 (D26)` | HSPI Touch MOSI |
| `T_DO` | `GPIO 33 (D33)` | HSPI Touch MISO |
| `T_IRQ` | *Not Needed* | Polled at 60 Hz |

### RP2040-Zero (Dual SPI — No Y-Wires)

| Display Pin | GPIO | Notes |
| --- | --- | --- |
| `VCC` | `5V` (or `3V3`*) | 5V (`VBUS`) if onboard LDO U1 is populated |
| `GND` | `GND` | Common ground (left header) |
| `CS` | `GP5` | LCD Chip Select (right header) |
| `RESET` | `GP1` | LCD Reset (right header) |
| `DC/RS` | `GP28` | Data / Command (left header) |
| `SDI(MOSI)` | `GP3` | SPI0 TX / MOSI (right header) |
| `SCK` | `GP2` | SPI0 SCK (right header) |
| `LED` | `GP4` | PWM backlight (right header) |
| `SDO(MISO)` | *Leave Open* | Do not wire |
| `T_CLK` | `GP14` | SPI1 Touch Clock (left header) |
| `T_CS` | `GP26` | Touch Chip Select (left header) |
| `T_DIN` | `GP15` | SPI1 Touch MOSI (left header) |
| `T_DO` | `GP8` | SPI1 Touch MISO (right header) |
| `T_IRQ` | *Not Needed* | Polled at 60 Hz |

---

## Flashing Firmware

### Option 1: Built-In Flasher Tab (Recommended)
1. Plug your board in via USB and open the **Flasher** tab in Zandeck Studio.
2. Select your board (`RP2040-Zero`, `ESP32-S3`, `ESP32-S2`, or `ESP32-WROOM-32`) and COM port.
   - For **RP2040-Zero**, hold **BOOT** while plugging in (or let Zandeck trigger the 1200-baud bootloader reset) so the `RPI-RP2` drive mounts, then the Flasher builds and copies the `.uf2` image automatically.
   - For **ESP32** boards, prebuilt merged binaries (if bundled via `build_installer.bat --with-firmware`) flash immediately with `esptool`; otherwise Zandeck compiles and uploads via PlatformIO.
3. Once flashed, Zandeck auto-detects the COM port and syncs your active deck.

### Option 2: PlatformIO CLI
```powershell
# Compile & upload directly from firmware/
pio run -d firmware -e esp32-s3 -t upload
pio run -d firmware -e esp32-s2 -t upload
pio run -d firmware -e esp32-wroom -t upload
pio run -d firmware -e rp2040-zero -t upload
```

---

## USB Serial JSON Protocol

Host (`esp32_bridge.py`) and pad (`firmware/src/main.cpp`) exchange newline-delimited JSON packets at `460800` baud (firmware receive buffer `RX_BUF_SIZE = 12288` bytes).

### Host → Pad Packets

| `t` | Fields | Purpose |
| --- | --- | --- |
| `"theme"` | `bg`, `p` (panel), `s` (surface), `a` (accent), `tx` (text), `m` (muted), `b` (border), `br` (brightness 0–100), `op` (button opacity 0–100) | Applies the active Studio theme palette, PWM backlight brightness, and glass opacity. |
| `"bg"` | `y` (top row px), `op` (opacity), `d` (base64 JPEG), or `clear: 1` | Streams the 480×320 deck wallpaper in `40px` horizontal JPEG strips (≤ 5.8 KB each), or clears wallpaper mode. |
| `"img"` | `i` (slot 1–15), `h` (10-char hash), `cov` (0/1), `sz` (px), `d` (base64 JPEG) | Uploads a pre-rendered icon, cover artwork, or glass-composited `86×94` tile JPEG into the device LRU cache. |
| `"slot"` | `i` (1–15), `a` (0/1 active), `l` (label), `c` (hex color), `w` (0/1 widget), `cov` (0/1 cover), `sr` (`0` single, `1` strip left, `2` strip mid, `3` strip right), `h` (image hash) | Draws or clears a key tile. When `sr > 0`, `pad_ui.h` squares interior edges and bridges the `8px` horizontal gap seamlessly. |

### Pad → Host Packets
- **Handshake / hello:** Pad announces firmware version, board name, and image cache capacity on connect so `esp32_bridge.py` knows whether to use device-side hash caching.
- **Touch events:** Pad reports key press/release events (`slot` 1–15), which `esp32_bridge.py` maps back to either a single key or the exact `segment` (`0..span-1`) of a multi-key Touch Bar.
- **Touch calibration:** Calibration commands allow recalibrating XPT2046 min/max bounds and persisting them to EEPROM.

### Screen Layout Constants (`pad_ui.h`)
- Display: `480 × 320` landscape (`5 × 3` grid)
- Tile size: `86 × 94 px`, corner radius `TILE_R = 12 px`
- Gaps: `GAP_X = 8 px` horizontal, `GAP_Y = 8 px` vertical
- Outer margins: `x0 = 9 px`, `y0 = 11 px`
