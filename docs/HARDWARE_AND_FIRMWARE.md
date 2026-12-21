# Hardware & Firmware Guide

Zandeck's firmware (`firmware/`) drives SPI and RGB touchscreens over USB serial at **460800 baud** (`ESP32_SERIAL_BAUD` in `esp32_bridge.py`). Both the desktop bridge and firmware support **dynamic resolution scaling** and **runtime custom grid sizes** (`3x2`, `4x3`, `5x3`, `6x4`).

---

## Supported Boards

Defined in [`firmware/platformio.ini`](../firmware/platformio.ini) and `BOARD_DEFS` in [`esp32_bridge.py`](../esp32_bridge.py):

| Board | PlatformIO Env(s) | Screen Size | Status | Notes |
| --- | --- | --- | --- | --- |
| **RP2040-Zero** | `rp2040-zero` | 480x320 (3.5" ILI9488) | Hardware-tested | Flashes via UF2 (`earlephilhower` core). Zero Zadig drivers needed. |
| **ESP32-WROOM-32** | `esp32-wroom` | 480x320 (3.5" ILI9488) | Hardware-tested | Dual SPI (VSPI LCD + HSPI Touch), no Y-wires needed. |
| **ESP32-S3** | `esp32-s3`, `esp32-s3-uart` | 480x320 (3.5" ILI9488) | Compiles in CI (untested on desk) | Use `-uart` if connecting via a CH340/CP2102 UART port instead of native USB. |
| **ESP32-S2** | `esp32-s2`, `esp32-s2-uart` | 480x320 (3.5" ILI9488) | Compiles in CI (untested on desk) | Same pinout as ESP32-S3. |
| **ESP32 CYD 2.8"** | `esp32-cyd-28` | 320x240 (2.8" ILI9341) | Compiles in CI (untested on desk) | All-in-one Cheap Yellow Display (`ESP32-2432S028R`). |
| **Guition 4.3" IPS** | `guition-43` | 480x272 (4.3" IPS) | Compiles in CI (untested on desk) | All-in-one ESP32-S3 4.3" IPS touchscreen module. |

Every single one of these 6 targets is compiled automatically in GitHub Actions (`.github/workflows/firmware-ci.yml`) whenever anything in `firmware/` changes.

---

## Display & Touch Wiring (`ILI9488` + `XPT2046`)

> **Important (all wired boards):** Leave **`SDO(MISO)`** on the LCD **disconnected**. Most ILI9488 boards don't tri-state MISO properly and will break XPT2046 touch readings if you wire it up. Only connect `T_DO` (touch MISO).  
> **Power (`VCC`):** Use `5V` (`VIN` / `VBUS`) if your display has an onboard 3.3V regulator (`U1`), otherwise use `3V3`.

### RP2040-Zero (Dual SPI - No Y-Wires)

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

### ESP32-WROOM-32 (Dual SPI - No Y-Wires)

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
| `LED` | `GPIO 7` | PWM backlight |
| `SDO(MISO)` | *Leave Open* | Do not wire |
| `T_CLK` | `GPIO 12` | Tie to `SCK` |
| `T_CS` | `GPIO 14` | Touch Chip Select |
| `T_DIN` | `GPIO 11` | Tie to `SDI(MOSI)` |
| `T_DO` | `GPIO 13` | Touch MISO |
| `T_IRQ` | *Not Needed* | Polled at 60 Hz |

---

## Flashing Firmware

### Option 1: In-App Firmware Updater (Easiest)
1. Plug your board into USB and open **Devices -> Firmware** (on your device card).
2. Zandeck automatically checks your connected board's firmware version and shows whether it's **Up to date** or has an **Update available**.
3. Click **Install / Update Firmware** and keep your pad plugged in until it reboots.
   - For **RP2040-Zero**, Zandeck triggers the 1200-baud bootloader reset (or you can hold **BOOT** while plugging in), builds the `.uf2`, and copies it straight onto `RPI-RP2`.
   - For **ESP32** boards, if your board doesn't auto-reset into flash mode, hold **BOOT** while clicking Update until flashing begins.
   - Need COM port selection, custom `.bin` files, or live build logs? Toggle **Show Advanced Details**.

### Option 2: PlatformIO CLI
```powershell
pio run -d firmware -e rp2040-zero -t upload
pio run -d firmware -e esp32-wroom -t upload
pio run -d firmware -e esp32-s3 -t upload
pio run -d firmware -e esp32-cyd-28 -t upload
pio run -d firmware -e guition-43 -t upload
```

---

## USB Serial JSON Protocol

The desktop bridge (`esp32_bridge.py`) and firmware (`firmware/src/main.cpp`) talk over newline-delimited JSON at `460800` baud (`RX_BUF_SIZE = 12288`).

### Host -> Pad Packets

| `t` | Fields | What It Does |
| --- | --- | --- |
| `"grid"` | `c` (cols 2-6), `r` (rows 2-4) | Resizes the on-screen key matrix and touch hit-testing live (`3x2`, `4x3`, `5x3`, `6x4`, up to 24 keys). |
| `"theme"` | `bg`, `p`, `s`, `a`, `tx`, `m`, `b`, `br` (0-100), `op` (0-100) | Applies the active theme colors, PWM backlight brightness, and Glass opacity. |
| `"bg"` | `y` (row px), `op`, `d` (base64 JPEG), or `clear: 1` | Streams the deck wallpaper in horizontal JPEG strips sized to the pad's screen width, or clears wallpaper mode. |
| `"img"` | `i` (slot 1-24), `h` (10-char hash), `cov` (0/1), `sz` (px), `d` (base64 JPEG) | Uploads a pre-rendered icon or glass-composited tile JPEG into the pad's LRU RAM cache. |
| `"slot"` | `i` (1-24), `a` (0/1), `l` (label), `c` (hex), `w` (0/1), `cov` (0/1), `sr` (0-3), `h` (hash) | Draws or clears a key. When `sr > 0`, `pad_ui.h` bridges the horizontal gap for Touch Bars. |
| `"rot"` / `"cal"` | `v` (1 or 3) | Flips display rotation 180 degrees or starts 4-corner touch calibration (saved to flash/EEPROM). |

### Pad -> Host Packets
- **Ready handshake:** Reports board name, driver, firmware version, screen `w`/`h`, rotation, and image cache size. `esp32_bridge.py` reads `w` and `h` to scale tile/wallpaper geometry dynamically for any screen.
- **Touch events (`down` / `up`):** Reports slot press and release so the host can handle single taps, double-taps, long-presses, hold-to-repeat, and Touch Bar segment taps.
