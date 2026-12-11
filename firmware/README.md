# Zandeck Hardware Firmware (3.5" SPI ILI9488 480x320 + XPT2046 Touch)

Supports **ESP32-WROOM-32**, **ESP32-S2**, **ESP32-S3**, and **Waveshare RP2040-Zero** with identical 5x3 grid styling, themes, icons, artwork, widgets, hold-to-repeat, and backlight brightness synced live from Zandeck over USB Serial (`460800` baud).

## Wiring (3.5" Red SPI ILI9488 14-Pin Module)

> **CRITICAL:** Leave LCD `SDO(MISO)` **disconnected**! Connect **only `T_DO`** to the touch MISO pin. Both **ESP32-WROOM-32** and **RP2040-Zero** use two separate hardware SPI buses so **no Y-wires** are needed.

| Display Pin | RP2040-Zero *(No Y-Wires)* | ESP32-WROOM-32 *(No Y-Wires)* | ESP32-S2 | ESP32-S3 | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `VCC` | `5V` *(or `3V3`)* | `VIN` (5V*) / `3V3` | `3V3` (or `5V`*) | `3V3` (or `5V`*) | *Use `5V`/`VIN` if PCB regulator U1 is populated, else `3V3` |
| `GND` | `GND` | `GND` | `GND` | `GND` | Common ground |
| `CS` | `GP5` | `GPIO 5` (`D5`) | `GPIO 10` | `GPIO 10` | LCD Chip Select |
| `RESET` | `GP1` | `GPIO 22` (`D22`) | `GPIO 8` | `GPIO 8` | LCD Reset |
| `DC/RS` | `GP0` | `GPIO 21` (`D21`) | `GPIO 9` | `GPIO 9` | Data / Command |
| `SDI(MOSI)` | `GP3` | `GPIO 23` (`D23`) | `GPIO 11` | `GPIO 11` | LCD SPI MOSI *(shared with `T_DIN` on S2/S3 only)* |
| `SCK` | `GP2` | `GPIO 18` (`D18`) | `GPIO 12` | `GPIO 12` | LCD SPI Clock *(shared with `T_CLK` on S2/S3 only)* |
| `LED` | `GP4` | `GPIO 4` (`D4`) | `GPIO 7` | `GPIO 7` | PWM backlight (Zandeck Brightness slider) |
| `SDO(MISO)` | *(leave open)* | *(leave open)* | *(leave open)* | *(leave open)* | **Do NOT connect** |
| `T_CLK` | `GP14` | `GPIO 25` (`D25`) | `GPIO 12` | `GPIO 12` | Dedicated touch clock on RP2040/WROOM (tie to SCK on S2/S3) |
| `T_CS` | `GP26` | `GPIO 27` (`D27`) | `GPIO 14` | `GPIO 14` | Touch Chip Select |
| `T_DIN` | `GP15` | `GPIO 26` (`D26`) | `GPIO 11` | `GPIO 11` | Dedicated touch MOSI on RP2040/WROOM (tie to MOSI on S2/S3) |
| `T_DO` | `GP8` | `GPIO 33` (`D33`) | `GPIO 13` | `GPIO 13` | Dedicated touch MISO |
| `T_IRQ` | *(optional)* | *(optional)* | *(optional)* | *(optional)* | Not required (60 Hz polling) |

## Flashing

Open **Zandeck -> Flasher**, pick your board (**ESP32-WROOM-32**, **ESP32-S2**, **ESP32-S3**, or **RP2040-Zero**), select its COM port (or hold **BOOT** while plugging in a brand-new RP2040-Zero), and click **Build & Flash**. Zandeck handles compiling, flashing, and auto-connecting USB automatically.
