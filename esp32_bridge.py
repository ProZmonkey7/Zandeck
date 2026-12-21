"""
esp32_bridge.py - Zandeck ESP32 Hardware Sync, SVG/Artwork JPEG Renderer & Firmware Flasher

Supports:
  - ESP32-WROOM-32, ESP32-S2, ESP32-S3 with 3.5" 480x320 SPI ILI9488 + XPT2046 touch
  - Live USB Serial sync (460800 baud) mirroring pad.html themes, brightness, icons & widgets
  - 4x supersampled SVG and raster Pillow JPEG encoder
  - One-click PlatformIO / esptool firmware compiler & flasher with live streaming progress
"""

import base64
from collections import OrderedDict
import glob
import hashlib
import importlib.util
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import xml.etree.ElementTree as ET

try:
    from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps
except ImportError:
    Image = None
    ImageChops = None
    ImageDraw = None
    ImageFilter = None
    ImageFont = None
    ImageOps = None


# Exact theme definitions matching static/pad.html
ZANDECK_THEMES = {
    "espresso":  {"bg": "#120c09", "panel": "#1b120d", "surface": "#251a13", "accent": "#d92020", "text": "#f3e5d8", "muted": "#8c7362", "border": "#36251b"},
    "ocean":     {"bg": "#0f172a", "panel": "#1e293b", "surface": "#334155", "accent": "#38bdf8", "text": "#f8fafc", "muted": "#94a3b8", "border": "#475569"},
    "cyber":     {"bg": "#09090b", "panel": "#18181b", "surface": "#27272a", "accent": "#facc15", "text": "#f4f4f5", "muted": "#a1a1aa", "border": "#ec4899"},
    "forest":    {"bg": "#0b1410", "panel": "#122019", "surface": "#1b2f25", "accent": "#22c55e", "text": "#ecfdf5", "muted": "#7fa692", "border": "#254234"},
    "violet":    {"bg": "#0e0b16", "panel": "#171224", "surface": "#231c36", "accent": "#a855f7", "text": "#f3e8ff", "muted": "#9b8ab5", "border": "#342a4f"},
    "amber":     {"bg": "#14110e", "panel": "#1e1914", "surface": "#2b241c", "accent": "#f59e0b", "text": "#fef3c7", "muted": "#9e8d76", "border": "#3e3326"},
    "nord":      {"bg": "#161b22", "panel": "#1f2630", "surface": "#2b3543", "accent": "#67e8f9", "text": "#eef6ff", "muted": "#8c9eb5", "border": "#3a4759"},
    "crimson":   {"bg": "#0c0c0e", "panel": "#16161a", "surface": "#222228", "accent": "#ef4444", "text": "#f4f4f5", "muted": "#8e8e9e", "border": "#31313b"},
    "sakura":    {"bg": "#160e14", "panel": "#22161f", "surface": "#31202d", "accent": "#f472b6", "text": "#fdf2f8", "muted": "#ad89a2", "border": "#472f41"},
    "solarized": {"bg": "#002b36", "panel": "#073642", "surface": "#0f4756", "accent": "#cb4b16", "text": "#eee8d5", "muted": "#839496", "border": "#1c5a6a"},
    "mono":      {"bg": "#090909", "panel": "#141414", "surface": "#212121", "accent": "#e5e5e5", "text": "#fafafa", "muted": "#8a8a8a", "border": "#333333"},
    "light":     {"bg": "#f4f1ec", "panel": "#ffffff", "surface": "#ece7df", "accent": "#d92020", "text": "#1c1613", "muted": "#6e6056", "border": "#d6cec3"},
}

ESP32_SERIAL_BAUD = 460800

BOARD_DEFS = {
    "esp32-s3": {
        "id": "esp32-s3",
        "name": "ESP32-S3",
        "subtitle": "3.5\" SPI ILI9488 (480x320) + XPT2046 Touch",
        "chip": "esp32s3",
        "pio_env": "esp32-s3",
        "pio_env_uart": "esp32-s3-uart",
        "supports_usb_mode": True,
        "spi_bus": "FSPI (SPI2)",
        "pins": [
            {"lcd": "VCC",       "gpio": "3V3 (or 5V*)", "note": "5V if onboard LDO U1 is installed, else 3V3"},
            {"lcd": "GND",       "gpio": "GND",          "note": "Common ground"},
            {"lcd": "CS",        "gpio": "GPIO 10",      "note": "LCD Chip Select"},
            {"lcd": "RESET",     "gpio": "GPIO 8",       "note": "LCD Reset"},
            {"lcd": "DC/RS",     "gpio": "GPIO 9",       "note": "Data / Command"},
            {"lcd": "SDI(MOSI)", "gpio": "GPIO 11",      "note": "Shared with T_DIN"},
            {"lcd": "SCK",       "gpio": "GPIO 12",      "note": "Shared with T_CLK"},
            {"lcd": "LED",       "gpio": "GPIO 7",       "note": "PWM backlight (Zandeck Brightness slider)"},
            {"lcd": "SDO(MISO)", "gpio": "Leave Open",   "note": "IMPORTANT: Do NOT wire (ILI9488 blocks touch MISO)"},
            {"lcd": "T_CLK",     "gpio": "GPIO 12",      "note": "Tie to SCK"},
            {"lcd": "T_CS",      "gpio": "GPIO 14",      "note": "Touch Chip Select"},
            {"lcd": "T_DIN",     "gpio": "GPIO 11",      "note": "Tie to SDI(MOSI)"},
            {"lcd": "T_DO",      "gpio": "GPIO 13",      "note": "Touch MISO (only MISO wire connected)"},
            {"lcd": "T_IRQ",     "gpio": "Not Needed",   "note": "Optional (polled at 60 Hz)"},
        ],
    },
    "esp32-s2": {
        "id": "esp32-s2",
        "name": "ESP32-S2",
        "subtitle": "3.5\" SPI ILI9488 (480x320) + XPT2046 Touch",
        "chip": "esp32s2",
        "pio_env": "esp32-s2",
        "pio_env_uart": "esp32-s2-uart",
        "supports_usb_mode": True,
        "spi_bus": "FSPI (SPI2)",
        "pins": [
            {"lcd": "VCC",       "gpio": "3V3 (or 5V*)", "note": "5V if onboard LDO U1 is installed, else 3V3"},
            {"lcd": "GND",       "gpio": "GND",          "note": "Common ground"},
            {"lcd": "CS",        "gpio": "GPIO 10",      "note": "LCD Chip Select"},
            {"lcd": "RESET",     "gpio": "GPIO 8",       "note": "LCD Reset"},
            {"lcd": "DC/RS",     "gpio": "GPIO 9",       "note": "Data / Command"},
            {"lcd": "SDI(MOSI)", "gpio": "GPIO 11",      "note": "Shared with T_DIN"},
            {"lcd": "SCK",       "gpio": "GPIO 12",      "note": "Shared with T_CLK"},
            {"lcd": "LED",       "gpio": "GPIO 7",       "note": "PWM backlight (Zandeck Brightness slider)"},
            {"lcd": "SDO(MISO)", "gpio": "Leave Open",   "note": "IMPORTANT: Do NOT wire (ILI9488 blocks touch MISO)"},
            {"lcd": "T_CLK",     "gpio": "GPIO 12",      "note": "Tie to SCK"},
            {"lcd": "T_CS",      "gpio": "GPIO 14",      "note": "Touch Chip Select"},
            {"lcd": "T_DIN",     "gpio": "GPIO 11",      "note": "Tie to SDI(MOSI)"},
            {"lcd": "T_DO",      "gpio": "GPIO 13",      "note": "Touch MISO (only MISO wire connected)"},
            {"lcd": "T_IRQ",     "gpio": "Not Needed",   "note": "Optional (polled at 60 Hz)"},
        ],
    },
    "esp32-wroom": {
        "id": "esp32-wroom",
        "name": "ESP32-WROOM-32",
        "subtitle": "3.5\" SPI ILI9488 (480x320) + XPT2046 Touch",
        "chip": "esp32",
        "pio_env": "esp32-wroom",
        "pio_env_uart": "esp32-wroom",
        "supports_usb_mode": False,
        "spi_bus": "VSPI (LCD) + HSPI (Touch) · No Y-Wires",
        "pins": [
            {"lcd": "VCC",       "gpio": "VIN (5V*) / 3V3", "note": "VIN (5V) if onboard LDO U1 is installed, else 3V3"},
            {"lcd": "GND",       "gpio": "GND",             "note": "Common ground"},
            {"lcd": "CS",        "gpio": "GPIO 5 (D5)",     "note": "LCD Chip Select"},
            {"lcd": "RESET",     "gpio": "GPIO 22 (D22)",   "note": "LCD Reset"},
            {"lcd": "DC/RS",     "gpio": "GPIO 21 (D21)",   "note": "Data / Command"},
            {"lcd": "SDI(MOSI)", "gpio": "GPIO 23 (D23)",   "note": "LCD SPI MOSI (straight F-F wire)"},
            {"lcd": "SCK",       "gpio": "GPIO 18 (D18)",   "note": "LCD SPI Clock (straight F-F wire)"},
            {"lcd": "LED",       "gpio": "GPIO 4 (D4)",     "note": "PWM backlight (Zandeck Brightness slider)"},
            {"lcd": "SDO(MISO)", "gpio": "Leave Open",      "note": "Leave disconnected (not used)"},
            {"lcd": "T_CLK",     "gpio": "GPIO 25 (D25)",   "note": "Dedicated HSPI Touch Clock (straight F-F wire)"},
            {"lcd": "T_CS",      "gpio": "GPIO 27 (D27)",   "note": "Touch Chip Select (straight F-F wire)"},
            {"lcd": "T_DIN",     "gpio": "GPIO 26 (D26)",   "note": "Dedicated HSPI Touch MOSI (straight F-F wire)"},
            {"lcd": "T_DO",      "gpio": "GPIO 33 (D33)",   "note": "Dedicated HSPI Touch MISO (straight F-F wire)"},
            {"lcd": "T_IRQ",     "gpio": "Not Needed",      "note": "Optional (polled at 60 Hz)"},
        ],
    },
    "rp2040-zero": {
        "id": "rp2040-zero",
        "name": "RP2040-Zero",
        "subtitle": "3.5\" SPI ILI9488 (480x320) + XPT2046 Touch",
        "chip": "rp2040",
        "pio_env": "rp2040-zero",
        "pio_env_uart": "rp2040-zero",
        "supports_usb_mode": False,
        "spi_bus": "SPI0 (LCD) + SPI1 (Touch) · No Y-Wires",
        "pins": [
            {"lcd": "VCC",       "gpio": "5V (or 3V3*)", "note": "5V (VBUS) if onboard LDO U1 is installed, else 3V3"},
            {"lcd": "GND",       "gpio": "GND",          "note": "Common ground (left side header)"},
            {"lcd": "CS",        "gpio": "GP5",          "note": "LCD Chip Select (right side header)"},
            {"lcd": "RESET",     "gpio": "GP1",          "note": "LCD Reset (right side header)"},
            {"lcd": "DC/RS",     "gpio": "GP28",         "note": "Data / Command (left side header)"},
            {"lcd": "SDI(MOSI)", "gpio": "GP3",          "note": "LCD SPI0 TX / MOSI (right side header)"},
            {"lcd": "SCK",       "gpio": "GP2",          "note": "LCD SPI0 SCK (right side header)"},
            {"lcd": "LED",       "gpio": "GP4",          "note": "PWM backlight (Zandeck Brightness slider)"},
            {"lcd": "SDO(MISO)", "gpio": "Leave Open",   "note": "Leave disconnected (not used)"},
            {"lcd": "T_CLK",     "gpio": "GP14",         "note": "Dedicated SPI1 Touch Clock (left side header)"},
            {"lcd": "T_CS",      "gpio": "GP26",         "note": "Touch Chip Select (left side header)"},
            {"lcd": "T_DIN",     "gpio": "GP15",         "note": "Dedicated SPI1 Touch MOSI (left side header)"},
            {"lcd": "T_DO",      "gpio": "GP8",          "note": "Dedicated SPI1 Touch MISO (right side header)"},
            {"lcd": "T_IRQ",     "gpio": "Not Needed",   "note": "Optional (polled at 60 Hz)"},
        ],
    },
    "guition-43": {
        "id": "guition-43",
        "name": "Guition 4.3\" IPS (ESP32-S3)",
        "subtitle": "4.3\" 480x272 IPS NV3041A + GT911 Capacitive Touch (All-in-One)",
        "chip": "esp32s3",
        "pio_env": "guition-43",
        "pio_env_uart": "guition-43",
        "supports_usb_mode": False,
        "spi_bus": "Integrated QSPI LCD + I2C GT911 Touch · Zero Wiring",
        "pins": [
            {"lcd": "All-in-One", "gpio": "Integrated PCB", "note": "Guition JC4827W543 requires no external display or touch wiring"},
            {"lcd": "LCD QSPI",   "gpio": "CS=45 SCK=47 D0=21 D1=48", "note": "Onboard NV3041A 480x272 IPS panel"},
            {"lcd": "Backlight",  "gpio": "GPIO 1",         "note": "PWM backlight control"},
            {"lcd": "Touch I2C",  "gpio": "SDA=8 SCL=4 INT=3 RST=38", "note": "Onboard GT911 capacitive touch"},
        ],
    },
    "esp32-cyd-28": {
        "id": "esp32-cyd-28",
        "name": "ESP32 2.8\" CYD",
        "subtitle": "2.8\" 320x240 ILI9341/ST7789 + XPT2046 Touch (All-in-One)",
        "chip": "esp32",
        "pio_env": "esp32-cyd-28",
        "pio_env_uart": "esp32-cyd-28",
        "supports_usb_mode": False,
        "spi_bus": "Integrated HSPI LCD + VSPI Touch · Zero Wiring",
        "pins": [
            {"lcd": "All-in-One", "gpio": "Integrated PCB", "note": "ESP32-2432S028R requires no external display or touch wiring"},
            {"lcd": "LCD HSPI",   "gpio": "SCK=14 MOSI=13 CS=15 DC=2", "note": "Onboard 2.8\" 320x240 display"},
            {"lcd": "Backlight",  "gpio": "GPIO 21",        "note": "PWM backlight control"},
            {"lcd": "Touch VSPI", "gpio": "CLK=25 MOSI=32 MISO=39 CS=33", "note": "Onboard XPT2046 resistive touch"},
        ],
    },
}

_SAFE_PORT_RE = re.compile(r"^(COM\d{1,3}|/dev/(tty|cu)[A-Za-z0-9._-]+)$", re.IGNORECASE)
_NAMED_COLORS = {
    "white": (255, 255, 255, 255),
    "black": (0, 0, 0, 255),
    "red": (239, 68, 68, 255),
    "green": (34, 197, 94, 255),
    "blue": (59, 130, 246, 255),
    "yellow": (250, 204, 21, 255),
    "orange": (249, 115, 22, 255),
    "purple": (168, 85, 247, 255),
    "gray": (156, 163, 175, 255),
    "grey": (156, 163, 175, 255),
    "transparent": (0, 0, 0, 0),
}


# SVG and raster to JPEG tile renderer
_JPEG_CACHE: OrderedDict[str, bytes] = OrderedDict()
_B64_CACHE: OrderedDict[str, str] = OrderedDict()
_JPEG_CACHE_LOCK = threading.Lock()
_MAX_JPEG_CACHE = 512


def _parse_color(raw: str | None, fallback_rgb=(243, 229, 216), opacity: float = 1.0):
    if raw is None:
        return None
    s = str(raw).strip()
    if not s or s.lower() == "none":
        return None
    if s.lower() == "currentcolor":
        return (fallback_rgb[0], fallback_rgb[1], fallback_rgb[2], int(max(0, min(255, round(255 * opacity)))))
    low = s.lower()
    if low in _NAMED_COLORS:
        r, g, b, a = _NAMED_COLORS[low]
        return (r, g, b, int(round(a * opacity)))
    if s.startswith("#"):
        h = s[1:]
        if len(h) == 3:
            r, g, b = int(h[0] * 2, 16), int(h[1] * 2, 16), int(h[2] * 2, 16)
            return (r, g, b, int(round(255 * opacity)))
        if len(h) == 6:
            r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
            return (r, g, b, int(round(255 * opacity)))
        if len(h) == 8:
            r, g, b, a = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), int(h[6:8], 16)
            return (r, g, b, int(round(a * opacity)))
    m = re.match(r"rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)(?:\s*,\s*([\d.]+))?\s*\)", low)
    if m:
        r = max(0, min(255, int(float(m.group(1)))))
        g = max(0, min(255, int(float(m.group(2)))))
        b = max(0, min(255, int(float(m.group(3)))))
        a = float(m.group(4)) if m.group(4) is not None else 1.0
        return (r, g, b, int(max(0, min(255, round(255 * a * opacity)))))
    return None


def _hex_to_rgb(hex_str: str, default=(37, 26, 19)):
    c = _parse_color(hex_str)
    return (c[0], c[1], c[2]) if c else default


def _svg_arc_points(x1, y1, rx, ry, phi_deg, large_arc, sweep, x2, y2, steps=16):
    if rx == 0 or ry == 0 or (abs(x1 - x2) < 1e-6 and abs(y1 - y2) < 1e-6):
        return [(x2, y2)]
    rx, ry = abs(rx), abs(ry)
    phi = math.radians(phi_deg % 360.0)
    cos_p, sin_p = math.cos(phi), math.sin(phi)
    dx2, dy2 = (x1 - x2) / 2.0, (y1 - y2) / 2.0
    x1p = cos_p * dx2 + sin_p * dy2
    y1p = -sin_p * dx2 + cos_p * dy2
    lam = (x1p * x1p) / (rx * rx) + (y1p * y1p) / (ry * ry)
    if lam > 1.0:
        s = math.sqrt(lam)
        rx *= s
        ry *= s
    num = max(0.0, rx * rx * ry * ry - rx * rx * y1p * y1p - ry * ry * x1p * x1p)
    den = rx * rx * y1p * y1p + ry * ry * x1p * x1p
    coef = math.sqrt(num / den) if den > 1e-12 else 0.0
    if large_arc == sweep:
        coef = -coef
    cxp = coef * (rx * y1p / ry)
    cyp = coef * (-ry * x1p / rx)
    cx = cos_p * cxp - sin_p * cyp + (x1 + x2) / 2.0
    cy = sin_p * cxp + cos_p * cyp + (y1 + y2) / 2.0

    def _angle(ux, uy, vx, vy):
        dot = ux * vx + uy * vy
        mag = math.hypot(ux, uy) * math.hypot(vx, vy)
        ang = math.acos(max(-1.0, min(1.0, dot / mag))) if mag > 1e-12 else 0.0
        if ux * vy - uy * vx < 0:
            ang = -ang
        return ang

    t1 = _angle(1.0, 0.0, (x1p - cxp) / rx, (y1p - cyp) / ry)
    dt = _angle((x1p - cxp) / rx, (y1p - cyp) / ry, (-x1p - cxp) / rx, (-y1p - cyp) / ry)
    if not sweep and dt > 0:
        dt -= 2.0 * math.pi
    elif sweep and dt < 0:
        dt += 2.0 * math.pi

    pts = []
    for k in range(1, steps + 1):
        ang = t1 + dt * (k / steps)
        ex, ey = rx * math.cos(ang), ry * math.sin(ang)
        pts.append((cos_p * ex - sin_p * ey + cx, sin_p * ex + cos_p * ey + cy))
    return pts


def _mat_mul(m1, m2):
    a1, b1, c1, d1, e1, f1 = m1
    a2, b2, c2, d2, e2, f2 = m2
    return (
        a1 * a2 + c1 * b2,
        b1 * a2 + d1 * b2,
        a1 * c2 + c1 * d2,
        b1 * c2 + d1 * d2,
        a1 * e2 + c1 * f2 + e1,
        b1 * e2 + d1 * f2 + f1,
    )


def _mat_apply(m, x: float, y: float) -> tuple[float, float]:
    a, b, c, d, e, f = m
    return (a * x + c * y + e, b * x + d * y + f)


def _mat_scale(m) -> float:
    a, b, c, d, _e, _f = m
    det = abs(a * d - b * c)
    if det > 1e-12:
        return math.sqrt(det)
    return max(math.hypot(a, b), math.hypot(c, d), 1e-6)


_TRANSFORM_OP_RE = re.compile(r"([a-zA-Z]+)\s*\(([^)]*)\)")
_NUM_LIST_RE = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")


def _parse_svg_transform(transform_str: str | None):
    m = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
    if not transform_str:
        return m
    for match in _TRANSFORM_OP_RE.finditer(transform_str):
        op = match.group(1).strip().lower()
        nums = [float(n) for n in _NUM_LIST_RE.findall(match.group(2))]
        if op == "translate" and len(nums) >= 1:
            tx = nums[0]
            ty = nums[1] if len(nums) >= 2 else 0.0
            m = _mat_mul(m, (1.0, 0.0, 0.0, 1.0, tx, ty))
        elif op == "scale" and len(nums) >= 1:
            sx = nums[0]
            sy = nums[1] if len(nums) >= 2 else sx
            m = _mat_mul(m, (sx, 0.0, 0.0, sy, 0.0, 0.0))
        elif op == "rotate" and len(nums) >= 1:
            rad = math.radians(nums[0])
            cs, sn = math.cos(rad), math.sin(rad)
            rot = (cs, sn, -sn, cs, 0.0, 0.0)
            if len(nums) >= 3:
                cx, cy = nums[1], nums[2]
                rot = _mat_mul(_mat_mul((1.0, 0.0, 0.0, 1.0, cx, cy), rot), (1.0, 0.0, 0.0, 1.0, -cx, -cy))
            m = _mat_mul(m, rot)
        elif op == "skewx" and len(nums) >= 1:
            m = _mat_mul(m, (1.0, 0.0, math.tan(math.radians(nums[0])), 1.0, 0.0, 0.0))
        elif op == "skewy" and len(nums) >= 1:
            m = _mat_mul(m, (1.0, math.tan(math.radians(nums[0])), 0.0, 1.0, 0.0, 0.0))
        elif op == "matrix" and len(nums) >= 6:
            m = _mat_mul(m, (nums[0], nums[1], nums[2], nums[3], nums[4], nums[5]))
    return m


_SVG_NUM_PREFIX_RE = re.compile(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?")


def _parse_svg_path_subpaths(d_str: str) -> list[tuple[list[tuple[float, float]], bool]]:
    """Spec-compliant SVG path parser supporting compact arc flags (e.g. a5 5 0 015 5) and jammed numbers."""
    s = d_str or ""
    n = len(s)
    pos = 0
    subpaths: list[tuple[list[tuple[float, float]], bool]] = []
    cur: list[tuple[float, float]] = []
    closed = False
    cx, cy = 0.0, 0.0
    sx, sy = 0.0, 0.0
    last_ctrl = None
    last_cmd = ""
    cmd = ""

    def skip_sep():
        nonlocal pos
        while pos < n and s[pos] in " \t\r\n,":
            pos += 1

    def peek_is_num() -> bool:
        skip_sep()
        if pos >= n:
            return False
        ch = s[pos]
        return ch.isdigit() or ch in "+-."

    def read_num() -> float | None:
        nonlocal pos
        skip_sep()
        if pos >= n:
            return None
        m = _SVG_NUM_PREFIX_RE.match(s, pos)
        if not m:
            return None
        pos = m.end()
        return float(m.group(0))

    def read_flag() -> int | None:
        nonlocal pos
        skip_sep()
        if pos >= n or s[pos] not in ("0", "1"):
            return None
        val = 1 if s[pos] == "1" else 0
        pos += 1
        return val

    while pos < n:
        skip_sep()
        if pos >= n:
            break
        if s[pos].isalpha():
            cmd = s[pos]
            pos += 1
        elif cmd == "M":
            cmd = "L"
        elif cmd == "m":
            cmd = "l"
        elif not cmd:
            break

        if cmd in ("Z", "z"):
            if cur:
                if math.hypot(cur[-1][0] - sx, cur[-1][1] - sy) > 1e-4:
                    cur.append((sx, sy))
                subpaths.append((cur, True))
                cur = []
                closed = True
            cx, cy = sx, sy
            last_ctrl = None
            last_cmd = cmd
            continue

        if cmd in ("M", "m"):
            if cur:
                subpaths.append((cur, False))
                cur = []
            x, y = read_num(), read_num()
            if x is None or y is None:
                break
            if cmd == "m":
                x, y = cx + x, cy + y
            cx, cy = x, y
            sx, sy = x, y
            cur = [(cx, cy)]
            closed = False
            last_ctrl = None
            last_cmd = cmd
            cmd = "L" if cmd == "M" else "l"
            continue

        if cmd in ("L", "l"):
            x, y = read_num(), read_num()
            if x is None or y is None:
                break
            if cmd == "l":
                x, y = cx + x, cy + y
            cx, cy = x, y
            cur.append((cx, cy))
            last_ctrl = None
        elif cmd in ("H", "h"):
            x = read_num()
            if x is None:
                break
            cx = (cx + x) if cmd == "h" else x
            cur.append((cx, cy))
            last_ctrl = None
        elif cmd in ("V", "v"):
            y = read_num()
            if y is None:
                break
            cy = (cy + y) if cmd == "v" else y
            cur.append((cx, cy))
            last_ctrl = None
        elif cmd in ("C", "c"):
            vals = [read_num() for _ in range(6)]
            if any(v is None for v in vals):
                break
            x1, y1, x2, y2, x, y = vals  # type: ignore[misc]
            if cmd == "c":
                x1, y1 = cx + x1, cy + y1
                x2, y2 = cx + x2, cy + y2
                x, y = cx + x, cy + y
            for k in range(1, 17):
                t = k / 16.0
                mt = 1.0 - t
                px = mt**3 * cx + 3 * mt**2 * t * x1 + 3 * mt * t**2 * x2 + t**3 * x
                py = mt**3 * cy + 3 * mt**2 * t * y1 + 3 * mt * t**2 * y2 + t**3 * y
                cur.append((px, py))
            last_ctrl = (x2, y2)
            cx, cy = x, y
        elif cmd in ("S", "s"):
            vals = [read_num() for _ in range(4)]
            if any(v is None for v in vals):
                break
            x2, y2, x, y = vals  # type: ignore[misc]
            if cmd == "s":
                x2, y2, x, y = cx + x2, cy + y2, cx + x, cy + y
            if last_cmd in ("C", "c", "S", "s") and last_ctrl:
                x1, y1 = 2 * cx - last_ctrl[0], 2 * cy - last_ctrl[1]
            else:
                x1, y1 = cx, cy
            for k in range(1, 17):
                t = k / 16.0
                mt = 1.0 - t
                px = mt**3 * cx + 3 * mt**2 * t * x1 + 3 * mt * t**2 * x2 + t**3 * x
                py = mt**3 * cy + 3 * mt**2 * t * y1 + 3 * mt * t**2 * y2 + t**3 * y
                cur.append((px, py))
            last_ctrl = (x2, y2)
            cx, cy = x, y
        elif cmd in ("Q", "q"):
            vals = [read_num() for _ in range(4)]
            if any(v is None for v in vals):
                break
            x1, y1, x, y = vals  # type: ignore[misc]
            if cmd == "q":
                x1, y1, x, y = cx + x1, cy + y1, cx + x, cy + y
            for k in range(1, 13):
                t = k / 12.0
                mt = 1.0 - t
                cur.append((mt * mt * cx + 2 * mt * t * x1 + t * t * x, mt * mt * cy + 2 * mt * t * y1 + t * t * y))
            last_ctrl = (x1, y1)
            cx, cy = x, y
        elif cmd in ("T", "t"):
            x, y = read_num(), read_num()
            if x is None or y is None:
                break
            if cmd == "t":
                x, y = cx + x, cy + y
            if last_cmd in ("Q", "q", "T", "t") and last_ctrl:
                x1, y1 = 2 * cx - last_ctrl[0], 2 * cy - last_ctrl[1]
            else:
                x1, y1 = cx, cy
            for k in range(1, 13):
                t = k / 12.0
                mt = 1.0 - t
                cur.append((mt * mt * cx + 2 * mt * t * x1 + t * t * x, mt * mt * cy + 2 * mt * t * y1 + t * t * y))
            last_ctrl = (x1, y1)
            cx, cy = x, y
        elif cmd in ("A", "a"):
            rx, ry, rot = read_num(), read_num(), read_num()
            la, sw = read_flag(), read_flag()
            x, y = read_num(), read_num()
            if None in (rx, ry, rot, la, sw, x, y):
                break
            if cmd == "a":
                x, y = cx + x, cy + y  # type: ignore[operator]
            cur.extend(_svg_arc_points(cx, cy, rx, ry, rot, bool(la), bool(sw), x, y, steps=20))
            cx, cy = x, y  # type: ignore[assignment]
            last_ctrl = None
        else:
            break
        last_cmd = cmd
        if not peek_is_num():
            continue

    if cur:
        subpaths.append((cur, closed))
    return subpaths


def _signed_poly_area(pts: list[tuple[float, float]]) -> float:
    area = 0.0
    n = len(pts)
    for idx in range(n):
        x1, y1 = pts[idx]
        x2, y2 = pts[(idx + 1) % n]
        area += (x1 * y2 - x2 * y1)
    return 0.5 * area


_FONT_CACHE: dict[tuple[int, bool], object] = {}


def _get_pil_font(px_size: int, bold: bool = False):
    if ImageFont is None:
        return None
    sz = max(8, min(160, int(px_size)))
    key = (sz, bool(bold))
    cached = _FONT_CACHE.get(key)
    if cached is not None:
        return cached
    candidates = (
        ["segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"]
        if bold
        else ["segoeui.ttf", "arial.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf"]
    )
    font = None
    win_fonts = os.path.join(os.environ.get("WINDIR", "C:\\Windows"), "Fonts")
    for name in candidates:
        for path in (name, os.path.join(win_fonts, name)):
            try:
                font = ImageFont.truetype(path, sz)
                break
            except Exception:
                continue
        if font is not None:
            break
    if font is None:
        try:
            font = ImageFont.load_default(size=sz)
        except Exception:
            font = ImageFont.load_default()
    _FONT_CACHE[key] = font
    return font


def _render_svg_to_pil(
    svg_text: str,
    out_size: int,
    bg_rgb: tuple[int, int, int] | None,
    cover: bool = False,
    out_wh: tuple[int, int] | None = None,
) -> "Image.Image | None":
    if Image is None or ImageDraw is None:
        return None
    try:
        root = ET.fromstring(svg_text.strip())
    except Exception:
        return None

    vb = root.attrib.get("viewBox") or root.attrib.get("viewbox")
    if vb:
        vb_parts = [float(x) for x in _NUM_LIST_RE.findall(vb)]
    else:
        w_m = _NUM_LIST_RE.search(root.attrib.get("width", "32"))
        h_m = _NUM_LIST_RE.search(root.attrib.get("height", "32"))
        vb_parts = [0.0, 0.0, float(w_m.group(0)) if w_m else 32.0, float(h_m.group(0)) if h_m else 32.0]
    if len(vb_parts) != 4 or vb_parts[2] <= 0 or vb_parts[3] <= 0:
        vb_parts = [0.0, 0.0, 32.0, 32.0]
    vx, vy, vw, vh = vb_parts

    if out_wh is not None:
        out_w, out_h = int(out_wh[0]), int(out_wh[1])
        ss = 2 if max(out_w, out_h) >= 240 else 4
        pad_factor = 1.0
    else:
        ss = 4  # 4x supersampling for anti-aliased strokes & curves
        out_w = 86 if cover else out_size
        out_h = 94 if cover else out_size
        pad_factor = 1.0 if cover else 0.92
    canvas_w = out_w * ss
    canvas_h = out_h * ss
    par = (root.attrib.get("preserveAspectRatio") or "").strip().lower()
    if par == "none":
        sx_scale = (canvas_w / vw) * pad_factor
        sy_scale = (canvas_h / vh) * pad_factor
        ox = (canvas_w - vw * sx_scale) / 2.0 - vx * sx_scale
        oy = (canvas_h - vh * sy_scale) / 2.0 - vy * sy_scale
        root_mat = (sx_scale, 0.0, 0.0, sy_scale, ox, oy)
    else:
        scale = min(canvas_w / vw, canvas_h / vh) * pad_factor
        ox = (canvas_w - vw * scale) / 2.0 - vx * scale
        oy = (canvas_h - vh * scale) / 2.0 - vy * scale
        root_mat = (scale, 0.0, 0.0, scale, ox, oy)

    bg_rgba = (0, 0, 0, 0) if bg_rgb is None else (bg_rgb[0], bg_rgb[1], bg_rgb[2], 255)
    img = Image.new("RGBA", (canvas_w, canvas_h), bg_rgba)

    def _draw_thick_polyline(draw, pts, col, sw_px, closed=False):
        if len(pts) < 2:
            return
        draw.line(pts, fill=col, width=sw_px, joint="curve")
        r = max(1, sw_px // 2)
        if not closed:
            for px, py in (pts[0], pts[-1]):
                draw.ellipse((px - r, py - r, px + r, py + r), fill=col)

    def _fill_compound_polygons(layer, poly_list, fill_col, fill_rule: str):
        if not poly_list or not fill_col:
            return
        if len(poly_list) == 1 or ImageChops is None:
            d_tmp = ImageDraw.Draw(layer)
            for pts in poly_list:
                d_tmp.polygon(pts, fill=fill_col)
            return

        if fill_rule == "evenodd":
            mask = Image.new("L", (canvas_w, canvas_h), 0)
            for pts in poly_list:
                sub = Image.new("L", (canvas_w, canvas_h), 0)
                ImageDraw.Draw(sub).polygon(pts, fill=255)
                mask = ImageChops.difference(mask, sub)
        else:
            # True SVG nonzero winding rule: accumulate +1 for CW, -1 for CCW around 128
            winding = Image.new("L", (canvas_w, canvas_h), 128)
            for pts in poly_list:
                sub = Image.new("L", (canvas_w, canvas_h), 0)
                ImageDraw.Draw(sub).polygon(pts, fill=1)
                if _signed_poly_area(pts) >= 0:
                    winding = ImageChops.add(winding, sub)
                else:
                    winding = ImageChops.subtract(winding, sub)
            mask = winding.point(lambda v: 255 if v != 128 else 0)

        if fill_col[3] < 255:
            a_scale = fill_col[3] / 255.0
            eff_mask = mask.point(lambda v: int(v * a_scale))
            solid = Image.new("RGBA", (canvas_w, canvas_h), (fill_col[0], fill_col[1], fill_col[2], 255))
            layer.paste(solid, (0, 0), eff_mask)
        else:
            solid = Image.new("RGBA", (canvas_w, canvas_h), fill_col)
            layer.paste(solid, (0, 0), mask)

    def _rect_to_poly(x: float, y: float, w: float, h: float, rx: float, ry: float, mat) -> list[tuple[float, float]]:
        rx = min(max(0.0, rx), w / 2.0)
        ry = min(max(0.0, ry), h / 2.0)
        if rx <= 1e-4 or ry <= 1e-4:
            raw = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
        else:
            raw = []
            corners = [
                (x + w - rx, y + ry, -math.pi / 2, 0.0),
                (x + w - rx, y + h - ry, 0.0, math.pi / 2),
                (x + rx, y + h - ry, math.pi / 2, math.pi),
                (x + rx, y + ry, math.pi, 1.5 * math.pi),
            ]
            for cx0, cy0, a0, a1 in corners:
                for k in range(7):
                    ang = a0 + (a1 - a0) * (k / 6.0)
                    raw.append((cx0 + rx * math.cos(ang), cy0 + ry * math.sin(ang)))
        return [_mat_apply(mat, px, py) for px, py in raw]

    def _ellipse_to_poly(cx0: float, cy0: float, rx: float, ry: float, mat, steps: int = 40) -> list[tuple[float, float]]:
        pts = []
        for k in range(steps):
            ang = 2.0 * math.pi * (k / steps)
            pts.append(_mat_apply(mat, cx0 + rx * math.cos(ang), cy0 + ry * math.sin(ang)))
        return pts

    def walk(elem, inherited, parent_mat):
        tag = elem.tag.split("}")[-1].lower()
        if tag in ("defs", "filter", "clippath", "mask", "title", "desc", "metadata", "style", "lineargradient", "radialgradient"):
            return

        cur_attr = dict(inherited)
        parent_op = float(cur_attr.get("opacity", 1.0) or 1.0)
        for k in ("fill", "stroke", "stroke-width", "fill-opacity", "stroke-opacity", "color", "fill-rule"):
            if k in elem.attrib:
                cur_attr[k] = elem.attrib[k]
        if "opacity" in elem.attrib:
            try:
                cur_attr["opacity"] = str(parent_op * float(elem.attrib["opacity"]))
            except ValueError:
                pass

        style_str = elem.attrib.get("style", "")
        if style_str:
            for item in style_str.split(";"):
                if ":" in item:
                    sk, sv = item.split(":", 1)
                    sk_l = sk.strip().lower()
                    sv_s = sv.strip()
                    if sk_l == "opacity":
                        try:
                            cur_attr["opacity"] = str(parent_op * float(sv_s))
                        except ValueError:
                            pass
                    else:
                        cur_attr[sk_l] = sv_s

        elem_mat = _mat_mul(parent_mat, _parse_svg_transform(elem.attrib.get("transform")))

        if tag in ("svg", "g"):
            for child in elem:
                walk(child, cur_attr, elem_mat)
            return

        op = float(cur_attr.get("opacity", 1.0) or 1.0)
        f_op = float(cur_attr.get("fill-opacity", 1.0) or 1.0) * op
        s_op = float(cur_attr.get("stroke-opacity", 1.0) or 1.0) * op
        color_rgb = _hex_to_rgb(str(cur_attr.get("color") or "#f3e5d8"), (243, 229, 216))

        raw_fill = cur_attr.get("fill")
        raw_stroke = cur_attr.get("stroke")
        stroke_col = _parse_color(raw_stroke, fallback_rgb=color_rgb, opacity=s_op)
        if raw_fill is None:
            if stroke_col is None:
                fill_col = (color_rgb[0], color_rgb[1], color_rgb[2], int(max(0, min(255, round(255 * f_op)))))
            else:
                fill_col = None
        else:
            fill_col = _parse_color(raw_fill, fallback_rgb=color_rgb, opacity=f_op)

        try:
            sw = float(re.sub(r"[a-zA-Z%]+$", "", str(cur_attr.get("stroke-width", "2") or "2")))
        except ValueError:
            sw = 2.0
        eff_scale = _mat_scale(elem_mat)
        min_sw = max(4, int(round(ss * 1.25))) if not cover else max(2, int(round(ss * 0.9)))
        sw_px = max(min_sw, int(round(sw * eff_scale)))
        fill_rule = str(cur_attr.get("fill-rule") or "nonzero").strip().lower()
        axis_aligned = abs(elem_mat[1]) < 1e-5 and abs(elem_mat[2]) < 1e-5

        layer = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        drew = False

        try:
            if tag == "circle":
                cx0, cy0, r = float(elem.attrib.get("cx", 0)), float(elem.attrib.get("cy", 0)), float(elem.attrib.get("r", 0))
                if r > 0:
                    if axis_aligned:
                        cx_p, cy_p = _mat_apply(elem_mat, cx0, cy0)
                        rx_p = max(ss * 1.15, abs(r * elem_mat[0]))
                        ry_p = max(ss * 1.15, abs(r * elem_mat[3]))
                        box = (cx_p - rx_p, cy_p - ry_p, cx_p + rx_p, cy_p + ry_p)
                        d.ellipse(box, fill=fill_col, outline=stroke_col, width=sw_px if stroke_col else 0)
                    else:
                        pts = _ellipse_to_poly(cx0, cy0, r, r, elem_mat)
                        if fill_col:
                            d.polygon(pts, fill=fill_col)
                        if stroke_col:
                            _draw_thick_polyline(d, pts + [pts[0]], stroke_col, sw_px, closed=True)
                    drew = True
            elif tag == "ellipse":
                cx0, cy0 = float(elem.attrib.get("cx", 0)), float(elem.attrib.get("cy", 0))
                rx, ry = float(elem.attrib.get("rx", 0)), float(elem.attrib.get("ry", 0))
                if rx > 0 and ry > 0:
                    if axis_aligned:
                        cx_p, cy_p = _mat_apply(elem_mat, cx0, cy0)
                        rx_p = max(ss * 1.15, abs(rx * elem_mat[0]))
                        ry_p = max(ss * 1.15, abs(ry * elem_mat[3]))
                        box = (cx_p - rx_p, cy_p - ry_p, cx_p + rx_p, cy_p + ry_p)
                        d.ellipse(box, fill=fill_col, outline=stroke_col, width=sw_px if stroke_col else 0)
                    else:
                        pts = _ellipse_to_poly(cx0, cy0, rx, ry, elem_mat)
                        if fill_col:
                            d.polygon(pts, fill=fill_col)
                        if stroke_col:
                            _draw_thick_polyline(d, pts + [pts[0]], stroke_col, sw_px, closed=True)
                    drew = True
            elif tag == "rect":
                x, y = float(elem.attrib.get("x", 0)), float(elem.attrib.get("y", 0))
                w, h = float(elem.attrib.get("width", 0)), float(elem.attrib.get("height", 0))
                rx = float(elem.attrib.get("rx", elem.attrib.get("ry", 0)) or 0)
                ry = float(elem.attrib.get("ry", rx) or rx)
                if w > 0 and h > 0:
                    if axis_aligned:
                        x0, y0 = _mat_apply(elem_mat, x, y)
                        x1, y1 = _mat_apply(elem_mat, x + w, y + h)
                        box = (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
                        r_px = rx * abs(elem_mat[0])
                        if r_px > 0 and hasattr(d, "rounded_rectangle"):
                            d.rounded_rectangle(box, radius=r_px, fill=fill_col, outline=stroke_col, width=sw_px if stroke_col else 0)
                        else:
                            d.rectangle(box, fill=fill_col, outline=stroke_col, width=sw_px if stroke_col else 0)
                    else:
                        pts = _rect_to_poly(x, y, w, h, rx, ry, elem_mat)
                        if fill_col:
                            d.polygon(pts, fill=fill_col)
                        if stroke_col:
                            _draw_thick_polyline(d, pts + [pts[0]], stroke_col, sw_px, closed=True)
                    drew = True
            elif tag == "line":
                x1, y1 = float(elem.attrib.get("x1", 0)), float(elem.attrib.get("y1", 0))
                x2, y2 = float(elem.attrib.get("x2", 0)), float(elem.attrib.get("y2", 0))
                if stroke_col:
                    p1 = _mat_apply(elem_mat, x1, y1)
                    p2 = _mat_apply(elem_mat, x2, y2)
                    _draw_thick_polyline(d, [p1, p2], stroke_col, sw_px, closed=False)
                    drew = True
            elif tag in ("polygon", "polyline"):
                nums = [float(n) for n in _NUM_LIST_RE.findall(elem.attrib.get("points", ""))]
                pts = [_mat_apply(elem_mat, nums[k], nums[k + 1]) for k in range(0, len(nums) - 1, 2)]
                if len(pts) >= 2:
                    if tag == "polygon" and fill_col and len(pts) >= 3:
                        d.polygon(pts, fill=fill_col)
                        drew = True
                    if stroke_col:
                        p_draw = pts + [pts[0]] if tag == "polygon" else pts
                        _draw_thick_polyline(d, p_draw, stroke_col, sw_px, closed=(tag == "polygon"))
                        drew = True
            elif tag == "path":
                subpaths = _parse_svg_path_subpaths(elem.attrib.get("d", ""))
                transformed = [([_mat_apply(elem_mat, px, py) for px, py in raw_pts], is_closed) for raw_pts, is_closed in subpaths]
                if fill_col:
                    fillable = [pts for pts, _is_c in transformed if len(pts) >= 3]
                    if fillable:
                        _fill_compound_polygons(layer, fillable, fill_col, fill_rule)
                        drew = True
                if stroke_col:
                    d_stroke = ImageDraw.Draw(layer)
                    for pts, is_closed in transformed:
                        if len(pts) >= 2:
                            _draw_thick_polyline(d_stroke, pts, stroke_col, sw_px, closed=is_closed)
                            drew = True
            elif tag == "text":
                txt = "".join(elem.itertext()).strip()
                if txt:
                    tx = float(elem.attrib.get("x", 0))
                    ty = float(elem.attrib.get("y", 0))
                    px, py = _mat_apply(elem_mat, tx, ty)
                    fs_m = _NUM_LIST_RE.search(str(elem.attrib.get("font-size", "12")))
                    fs_val = float(fs_m.group(0)) if fs_m else 12.0
                    avg_sc = (math.hypot(elem_mat[0], elem_mat[1]) + math.hypot(elem_mat[2], elem_mat[3])) / 2.0
                    fw_raw = str(elem.attrib.get("font-weight", "")).strip().lower()
                    is_bold = fw_raw in ("bold", "600", "700", "800", "900")
                    font = _get_pil_font(int(round(fs_val * avg_sc)), bold=is_bold)
                    anchor_raw = str(elem.attrib.get("text-anchor", "start")).strip().lower()
                    pil_anchor = "ms" if anchor_raw == "middle" else ("rs" if anchor_raw == "end" else "ls")
                    t_col = fill_col if fill_col else (248, 250, 252, 255)
                    try:
                        d.text((px, py), txt, fill=t_col, font=font, anchor=pil_anchor)
                    except Exception:
                        d.text((px, py), txt, fill=t_col, font=font)
                    drew = True
        except Exception:
            drew = False

        if drew:
            img.alpha_composite(layer)

    walk(
        root,
        {
            "fill": None,
            "stroke": "none",
            "stroke-width": "2",
            "color": "#f3e5d8",
            "opacity": "1",
            "fill-opacity": "1",
            "stroke-opacity": "1",
            "fill-rule": "nonzero",
        },
        root_mat,
    )
    if bg_rgb is None:
        return img.resize((out_w, out_h), Image.Resampling.LANCZOS)
    return img.convert("RGB").resize((out_w, out_h), Image.Resampling.LANCZOS)


def _resolve_local_image_path(image_src: str, base_dir: str = "", data_dir: str = "") -> str:
    if not image_src or not (base_dir or data_dir):
        return ""
    clean = image_src.split("?", 1)[0].split("#", 1)[0]
    m = re.match(r"^https?://(?:127\.0\.0\.1|localhost)(?::\d+)?(/(?:uploads|static)/.+)$", clean, re.I)
    if m:
        clean = m.group(1)
    if clean.startswith("/uploads/") and (data_dir or base_dir):
        rel = urllib.parse.unquote(clean[len("/uploads/"):].lstrip("/"))
        up_root = os.path.realpath(os.path.join(data_dir or base_dir, "uploads"))
        cand = os.path.realpath(os.path.join(up_root, rel))
        if cand.startswith(up_root + os.sep) and os.path.isfile(cand):
            return cand
    elif clean.startswith("/static/"):
        rel = urllib.parse.unquote(clean[len("/static/"):].lstrip("/"))
        for root_base in (data_dir, base_dir):
            if not root_base:
                continue
            static_root = os.path.realpath(os.path.join(root_base, "static"))
            cand = os.path.realpath(os.path.join(static_root, rel))
            if cand.startswith(static_root + os.sep) and os.path.isfile(cand):
                return cand
    return ""


def _compose_raster_tile(src_im, bg_rgb: tuple[int, int, int], size: int, cover: bool, has_label: bool):
    if cover:
        tw, th = 82, 90
        sw, sh = src_im.size
        scale = max(tw / max(1, sw), th / max(1, sh))
        nw, nh = int(round(sw * scale)), int(round(sh * scale))
        resized = src_im.resize((nw, nh), Image.Resampling.LANCZOS)
        left = (nw - tw) // 2
        top = (nh - th) // 2
        cropped = resized.crop((left, top, left + tw, top + th))
        base = Image.new("RGBA", (tw, th), (bg_rgb[0], bg_rgb[1], bg_rgb[2], 255))
        base.alpha_composite(cropped)
        if has_label:
            grad = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
            gd = ImageDraw.Draw(grad)
            for y in range(th):
                frac = y / max(1, th - 1)
                if frac < 0.45:
                    alpha = int(round(20 + (frac / 0.45) * 52))
                else:
                    alpha = int(round(72 + ((frac - 0.45) / 0.55) * 148))
                gd.line([(0, y), (tw, y)], fill=(0, 0, 0, min(225, alpha)))
            base.alpha_composite(grad)
        return base.convert("RGB")
    src_im.thumbnail((size, size), Image.Resampling.LANCZOS)
    base = Image.new("RGBA", (size, size), (bg_rgb[0], bg_rgb[1], bg_rgb[2], 255))
    base.alpha_composite(src_im, ((size - src_im.width) // 2, (size - src_im.height) // 2))
    return base.convert("RGB")


def render_slot_image_jpeg(
    image_src: str,
    tile_bg_hex: str,
    size: int = 46,
    cover: bool = False,
    has_label: bool = True,
    base_dir: str = "",
    data_dir: str = "",
) -> bytes | None:
    """Convert any Zandeck slot image (SVG data URI, raster data URI, or /uploads|/static file) to compact JPEG bytes."""
    if Image is None or not image_src:
        return None

    local_path = _resolve_local_image_path(image_src, base_dir=base_dir, data_dir=data_dir)
    mtime_sig = ""
    if local_path:
        try:
            st = os.stat(local_path)
            mtime_sig = f"|{st.st_mtime_ns}:{st.st_size}"
        except OSError:
            pass

    key_raw = f"v5|{image_src}{mtime_sig}|{tile_bg_hex}|{size}|{int(cover)}|{int(has_label)}"
    cache_key = hashlib.sha1(key_raw.encode("utf-8", errors="ignore")).hexdigest()
    with _JPEG_CACHE_LOCK:
        cached = _JPEG_CACHE.get(cache_key)
        if cached is not None:
            _JPEG_CACHE.move_to_end(cache_key)
            return cached

    # Check persistent disk cache before rasterizing SVG/image
    cache_root = os.path.join(data_dir or base_dir, "icon_cache") if (data_dir or base_dir) else ""
    disk_path = os.path.join(cache_root, f"{cache_key}.jpg") if cache_root else ""
    if disk_path and os.path.isfile(disk_path):
        try:
            with open(disk_path, "rb") as f:
                disk_data = f.read()
            if disk_data and len(disk_data) <= 6144:
                with _JPEG_CACHE_LOCK:
                    _JPEG_CACHE[cache_key] = disk_data
                    _JPEG_CACHE.move_to_end(cache_key)
                    while len(_JPEG_CACHE) > _MAX_JPEG_CACHE:
                        _JPEG_CACHE.popitem(last=False)
                return disk_data
        except OSError:
            pass

    bg_rgb = _hex_to_rgb(tile_bg_hex)
    pil_img = None

    try:
        if image_src.startswith("data:image/svg+xml"):
            if ";base64," in image_src:
                b64 = image_src.split(";base64,", 1)[1]
                svg_text = base64.b64decode(b64).decode("utf-8", errors="replace")
            elif "," in image_src:
                svg_text = urllib.parse.unquote(image_src.split(",", 1)[1])
            else:
                svg_text = ""
            pil_img = _render_svg_to_pil(svg_text, size, bg_rgb, cover=cover)
        elif image_src.startswith("data:image/") and ";base64," in image_src:
            raw = base64.b64decode(image_src.split(";base64,", 1)[1])
            src_im = Image.open(io.BytesIO(raw))
            if ImageOps is not None:
                try:
                    src_im = ImageOps.exif_transpose(src_im)
                except Exception:
                    pass
            pil_img = _compose_raster_tile(src_im.convert("RGBA"), bg_rgb, size, cover, has_label)
        elif local_path:
            if local_path.lower().endswith(".svg"):
                with open(local_path, "r", encoding="utf-8", errors="replace") as f:
                    pil_img = _render_svg_to_pil(f.read(), size, bg_rgb)
            else:
                src_im = Image.open(local_path)
                if ImageOps is not None:
                    try:
                        src_im = ImageOps.exif_transpose(src_im)
                    except Exception:
                        pass
                pil_img = _compose_raster_tile(src_im.convert("RGBA"), bg_rgb, size, cover, has_label)
    except Exception:
        pil_img = None

    if pil_img is None:
        return None

    out = io.BytesIO()
    quality = 76 if cover else 78
    pil_img.save(out, format="JPEG", quality=quality)
    data = out.getvalue()
    if len(data) > 5400:
        out = io.BytesIO()
        pil_img.save(out, format="JPEG", quality=60)
        data = out.getvalue()

    with _JPEG_CACHE_LOCK:
        _JPEG_CACHE[cache_key] = data
        _JPEG_CACHE.move_to_end(cache_key)
        while len(_JPEG_CACHE) > _MAX_JPEG_CACHE:
            _JPEG_CACHE.popitem(last=False)

    if disk_path:
        try:
            os.makedirs(cache_root, exist_ok=True)
            tmp_path = disk_path + ".tmp"
            with open(tmp_path, "wb") as f:
                f.write(data)
            os.replace(tmp_path, disk_path)
        except OSError:
            pass
    return data


_WALLPAPER_CACHE: dict[str, "Image.Image"] = {}

_KNOWN_SCREEN_GEOMS = {
    (480, 320): {"pad_x": 9, "pad_y": 11, "gap_x": 8, "gap_y": 8, "tile_w": 86, "tile_h": 94, "strip_h": 40},
    (480, 272): {"pad_x": 9, "pad_y": 10, "gap_x": 8, "gap_y": 6, "tile_w": 86, "tile_h": 80, "strip_h": 34},
    (320, 240): {"pad_x": 5, "pad_y": 7, "gap_x": 5, "gap_y": 5, "tile_w": 58, "tile_h": 72, "strip_h": 40},
    (800, 480): {"pad_x": 16, "pad_y": 12, "gap_x": 12, "gap_y": 12, "tile_w": 144, "tile_h": 144, "strip_h": 32},
}


def get_screen_geometry(board_info: dict | None = None, cols: int = 5, rows: int = 3) -> dict:
    try:
        sw = int((board_info or {}).get("w") or 480)
        sh = int((board_info or {}).get("h") or 320)
    except (TypeError, ValueError):
        sw, sh = 480, 320
    if sw < 160 or sh < 120 or sw > 2048 or sh > 2048:
        sw, sh = 480, 320
    try:
        cols = max(2, min(6, int(cols or 5)))
    except (TypeError, ValueError):
        cols = 5
    try:
        rows = max(2, min(4, int(rows or 3)))
    except (TypeError, ValueError):
        rows = 3
    preset = _KNOWN_SCREEN_GEOMS.get((sw, sh)) if (cols == 5 and rows == 3) else None
    if preset:
        g = dict(preset)
    else:
        gx = max(4, round(sw * 0.016))
        gy = max(4, round(sh * 0.024))
        px = max(4, round(sw * 0.018))
        py = max(4, round(sh * 0.032))
        tw = max(24, (sw - 2 * px - (cols - 1) * gx) // cols)
        th = max(24, (sh - 2 * py - (rows - 1) * gy) // rows)
        px = max(2, (sw - (cols * tw + (cols - 1) * gx)) // 2)
        py = max(2, (sh - (rows * th + (rows - 1) * gy)) // 2)
        sh_est = max(16, min(40, (19200 // max(1, sw)) // 8 * 8 or 24))
        g = {"pad_x": px, "pad_y": py, "gap_x": gx, "gap_y": gy, "tile_w": tw, "tile_h": th, "strip_h": sh_est}
    tw, th = g["tile_w"], g["tile_h"]
    sc = min(tw / 86.0, th / 94.0)
    g["cols"] = cols
    g["rows"] = rows
    g["slot_count"] = cols * rows
    g["screen_w"] = sw
    g["screen_h"] = sh
    g["step_x"] = tw + g["gap_x"]
    g["step_y"] = th + g["gap_y"]
    g["icon_cover"] = max(24, min(tw, th) - 4)
    g["icon_no_label"] = max(24, int(round(62 * sc)))
    g["icon_multiline"] = max(18, int(round(44 * sc)))
    g["icon_widget"] = max(22, int(round(52 * sc)))
    g["icon_normal"] = max(24, int(round(54 * sc)))
    return g


def _decode_source_to_pil(src: str, size_wh: tuple[int, int], bg_rgb: tuple[int, int, int], base_dir: str = "", data_dir: str = "", transparent: bool = False) -> "Image.Image | None":
    if Image is None or not src:
        return None
    w, h = size_wh
    try:
        if src.startswith("data:image/svg+xml"):
            if ";base64," in src:
                svg_text = base64.b64decode(src.split(";base64,", 1)[1]).decode("utf-8", errors="replace")
            elif "," in src:
                svg_text = urllib.parse.unquote(src.split(",", 1)[1])
            else:
                svg_text = ""
            im = _render_svg_to_pil(svg_text, max(w, h), bg_rgb, cover=True, out_wh=(w, h))
            if im is None:
                return None
            if im.size != (w, h):
                im = im.resize((w, h), Image.Resampling.LANCZOS)
            return im.convert("RGBA") if transparent else im.convert("RGB")
        if src.startswith("data:image/") and ";base64," in src:
            raw = base64.b64decode(src.split(";base64,", 1)[1])
            im = Image.open(io.BytesIO(raw))
        else:
            lp = _resolve_local_image_path(src, base_dir=base_dir, data_dir=data_dir)
            if not lp:
                return None
            im = Image.open(lp)
        if ImageOps is not None:
            try:
                im = ImageOps.exif_transpose(im)
            except Exception:
                pass
        im = im.convert("RGBA")
        # Cover-fit to (w, h)
        scale = max(w / max(1, im.width), h / max(1, im.height))
        nw, nh = max(1, int(round(im.width * scale))), max(1, int(round(im.height * scale)))
        im = im.resize((nw, nh), Image.Resampling.LANCZOS)
        left, top = (nw - w) // 2, (nh - h) // 2
        im = im.crop((left, top, left + w, top + h))
        if transparent:
            return im
        base = Image.new("RGBA", (w, h), (bg_rgb[0], bg_rgb[1], bg_rgb[2], 255))
        base.alpha_composite(im)
        return base.convert("RGB")
    except Exception:
        return None


def _load_wallpaper_canvas(wallpaper_src: str, bg_rgb: tuple[int, int, int], base_dir: str = "", data_dir: str = "", screen_wh: tuple[int, int] = (480, 320)) -> "Image.Image | None":
    if not wallpaper_src or Image is None:
        return None
    sw, sh = screen_wh
    key = hashlib.sha1(f"{wallpaper_src}|{sw}x{sh}".encode("utf-8", errors="ignore")).hexdigest()[:16]
    cached = _WALLPAPER_CACHE.get(key)
    if cached is not None:
        return cached
    im = _decode_source_to_pil(wallpaper_src, (sw, sh), bg_rgb, base_dir=base_dir, data_dir=data_dir, transparent=False)
    if im is not None:
        if len(_WALLPAPER_CACHE) > 6:
            _WALLPAPER_CACHE.clear()
        _WALLPAPER_CACHE[key] = im
    return im


def render_glass_slot_b64(
    slot_num: int,
    image_src: str,
    bg_image_src: str,
    wallpaper_src: str,
    tile_bg_hex: str,
    opacity: int,
    blur_px: int,
    icon_sz: int,
    has_label: bool,
    is_multiline: bool,
    is_widget: bool,
    base_dir: str = "",
    data_dir: str = "",
    span_count: int = 1,
    span_seg: int = 0,
    geom: dict | None = None,
) -> str | None:
    if Image is None:
        return None
    g = geom or get_screen_geometry(None)
    base_tw = g["tile_w"]
    base_th = g["tile_h"]
    gap_x = g["gap_x"]
    step_x = g["step_x"]
    step_y = g["step_y"]
    bg_rgb = _hex_to_rgb(tile_bg_hex)
    join_right = (span_count > 1 and span_seg < span_count - 1)
    tile_w = step_x if join_right else base_tw
    tile = None

    if bg_image_src:
        if span_count > 1:
            full_w = span_count * base_tw + (span_count - 1) * gap_x
            full_bg = _decode_source_to_pil(bg_image_src, (full_w, base_th), bg_rgb, base_dir=base_dir, data_dir=data_dir, transparent=False)
            if full_bg is not None:
                x0 = max(0, min(full_w - tile_w, span_seg * step_x))
                tile = full_bg.crop((x0, 0, x0 + tile_w, base_th))
        else:
            tile = _decode_source_to_pil(bg_image_src, (tile_w, base_th), bg_rgb, base_dir=base_dir, data_dir=data_dir, transparent=False)
    blur_r = (
        min(6.0, blur_px / 2.2)
        if (blur_px > 0 and opacity < 100 and not bg_image_src and ImageFilter is not None)
        else 0.0
    )
    if wallpaper_src and tile is None:
        wp = _load_wallpaper_canvas(wallpaper_src, bg_rgb, base_dir=base_dir, data_dir=data_dir, screen_wh=(g["screen_w"], g["screen_h"]))
        if wp is not None:
            g_cols = int(g.get("cols") or 5)
            g_slots = int(g.get("slot_count") or 15)
            idx0 = max(0, min(g_slots - 1, int(slot_num) - 1))
            col = idx0 % g_cols
            row = idx0 // g_cols
            x0 = g["pad_x"] + col * step_x
            y0 = g["pad_y"] + row * step_y
            pad = int(math.ceil(blur_r * 2.0)) if blur_r > 0 else 0
            cx0 = max(0, x0 - pad)
            cy0 = max(0, y0 - pad)
            cx1 = min(wp.width, x0 + tile_w + pad)
            cy1 = min(wp.height, y0 + base_th + pad)
            tile = wp.crop((cx0, cy0, cx1, cy1))
            if blur_r > 0:
                tile = tile.filter(ImageFilter.GaussianBlur(radius=blur_r))
                tile = tile.crop((x0 - cx0, y0 - cy0, x0 - cx0 + tile_w, y0 - cy0 + base_th))

    if tile is None:
        tile = Image.new("RGB", (tile_w, base_th), bg_rgb)

    tile_rgba = tile.convert("RGBA")
    if opacity > 0 and not bg_image_src:
        alpha = max(0, min(255, int(round(255 * (opacity / 100.0)))))
        tint = Image.new("RGBA", (tile_w, base_th), (bg_rgb[0], bg_rgb[1], bg_rgb[2], alpha))
        tile_rgba.alpha_composite(tint)

    if image_src:
        if image_src.startswith("data:image/svg+xml"):
            svg_text = (
                base64.b64decode(image_src.split(";base64,", 1)[1]).decode("utf-8", errors="replace")
                if ";base64," in image_src
                else urllib.parse.unquote(image_src.split(",", 1)[1]) if "," in image_src else ""
            )
            is_strip_cover = (icon_sz >= g["icon_cover"] - 2)
            if is_strip_cover and span_count > 1:
                full_w = span_count * base_tw + (span_count - 1) * gap_x
                full_svg = _render_svg_to_pil(svg_text, icon_sz, None, cover=True, out_wh=(full_w, base_th))
                if full_svg is not None:
                    x0 = max(0, min(full_w - tile_w, span_seg * step_x))
                    icon_pil = full_svg.crop((x0, 0, x0 + tile_w, base_th))
                else:
                    icon_pil = None
            else:
                icon_pil = _render_svg_to_pil(
                    svg_text,
                    icon_sz,
                    None,
                    cover=is_strip_cover,
                    out_wh=(tile_w, base_th) if is_strip_cover else None,
                )
            if icon_pil is not None:
                if is_strip_cover:
                    tile_rgba.alpha_composite(icon_pil.convert("RGBA"), (0, 0))
                else:
                    ix = (base_tw - icon_sz) // 2
                    iy = (base_th - icon_sz) // 2 if not has_label else (4 if is_multiline else (5 if is_widget else 6))
                    tile_rgba.alpha_composite(icon_pil.convert("RGBA"), (ix, iy))
        else:
            fg = _decode_source_to_pil(image_src, (icon_sz, icon_sz), bg_rgb, base_dir=base_dir, data_dir=data_dir, transparent=True)
            if fg is not None:
                ix = (base_tw - icon_sz) // 2
                iy = (base_th - icon_sz) // 2 if not has_label else (4 if is_multiline else (5 if is_widget else 6))
                tile_rgba.alpha_composite(fg, (ix, iy))
    elif not has_label and not bg_image_src and wallpaper_src:
        draw_d = ImageDraw.Draw(tile_rgba)
        dash_col = (200, 200, 210, 90)
        x_end = max(12, base_tw - 10)
        y_end = max(12, base_th - 10)
        for dx in range(10, x_end, 8):
            draw_d.line([(dx, 2), (min(x_end, dx + 4), 2)], fill=dash_col, width=1)
            draw_d.line([(dx, base_th - 3), (min(x_end, dx + 4), base_th - 3)], fill=dash_col, width=1)
        for dy in range(10, y_end, 8):
            draw_d.line([(2, dy), (2, min(y_end, dy + 4))], fill=dash_col, width=1)
            draw_d.line([(base_tw - 3, dy), (base_tw - 3, min(y_end, dy + 4))], fill=dash_col, width=1)

    out_rgb = tile_rgba.convert("RGB")
    if join_right and (out_rgb.width % 8 != 0):
        pad_w = ((out_rgb.width + 7) // 8) * 8
        padded = Image.new("RGB", (pad_w, out_rgb.height), bg_rgb)
        padded.paste(out_rgb, (0, 0))
        out_rgb = padded
    for quality in (82, 72, 60, 48):
        buf = io.BytesIO()
        out_rgb.save(buf, format="JPEG", quality=quality, optimize=True, progressive=False)
        data = buf.getvalue()
        if len(data) <= 6144:
            return base64.b64encode(data).decode("ascii")
    return None


def render_slot_image_b64(
    image_src: str,
    tile_bg_hex: str,
    size: int = 46,
    cover: bool = False,
    has_label: bool = True,
    base_dir: str = "",
    data_dir: str = "",
    cache_id: str = "",
) -> str | None:
    """Return cached base64 JPEG string ready for wire transmission."""
    if cache_id:
        with _JPEG_CACHE_LOCK:
            hit = _B64_CACHE.get(cache_id)
            if hit is not None:
                _B64_CACHE.move_to_end(cache_id)
                return hit
    jpg_bytes = render_slot_image_jpeg(
        image_src,
        tile_bg_hex,
        size=size,
        cover=cover,
        has_label=has_label,
        base_dir=base_dir,
        data_dir=data_dir,
    )
    if jpg_bytes is None:
        return None
    b64 = base64.b64encode(jpg_bytes).decode("ascii")
    if cache_id:
        with _JPEG_CACHE_LOCK:
            _B64_CACHE[cache_id] = b64
            _B64_CACHE.move_to_end(cache_id)
            while len(_B64_CACHE) > _MAX_JPEG_CACHE:
                _B64_CACHE.popitem(last=False)
    return b64


# Live ESP32 USB serial sync controller
class Esp32DeckSync:
    """Incrementally mirrors Zandeck themes, brightness, slots, and icons to the ESP32 over USB Serial."""

    def __init__(self, base_dir: str, data_dir: str | None = None):
        self.base_dir = base_dir
        self.data_dir = data_dir or base_dir
        self._lock = threading.Lock()
        self._last_theme_sig = ""
        self._last_wp_sig = ""
        self._last_grid: tuple[int, int] | None = None
        self._last_slots: dict[int, tuple[str, str]] = {}  # slot_num -> (meta_sig, img_hash)
        self._device_img_hashes: OrderedDict[str, None] = OrderedDict()  # LRU of hashes known in pad RAM
        self.connected_board_info: dict = {}

    def reset_cache(self):
        with self._lock:
            self._last_theme_sig = ""
            self._last_wp_sig = ""
            self._last_grid = None
            self._last_slots.clear()
            self._device_img_hashes.clear()

    def _device_cache_limit(self) -> int:
        try:
            cap = int((self.connected_board_info or {}).get("cache") or 0)
        except (TypeError, ValueError):
            cap = 0
        # Leave conservative headroom under firmware LRU cap so evictions never desync
        return max(0, cap - 10) if cap > 12 else (max(0, cap - 2) if cap >= 4 else 0)

    def _remember_device_hash(self, img_hash: str, jpg_bytes: int = 2048):
        limit = self._device_cache_limit()
        if not img_hash or limit <= 0:
            return
        max_bytes = 44 * 1024  # Conservative headroom below firmware's 72 KB ICON_CACHE_MAX_BYTES
        self._device_img_hashes[img_hash] = max(256, int(jpg_bytes))
        self._device_img_hashes.move_to_end(img_hash)
        while len(self._device_img_hashes) > limit or sum(self._device_img_hashes.values()) > max_bytes:
            if len(self._device_img_hashes) <= 1:
                break
            self._device_img_hashes.popitem(last=False)

    def _write_json(self, ser, obj: dict) -> bool:
        if ser is None or not getattr(ser, "is_open", False):
            return False
        line = (json.dumps(obj, separators=(",", ":")) + "\n").encode("utf-8")
        try:
            ser.write(line)
            return True
        except Exception:
            return False

    def _write_batch(self, ser, objs: list[dict]) -> bool:
        if not objs:
            return True
        if ser is None or not getattr(ser, "is_open", False):
            return False
        buf = bytearray()
        for obj in objs:
            buf.extend(json.dumps(obj, separators=(",", ":")).encode("utf-8"))
            buf.append(10)  # '\n'

        board_name = str((self.connected_board_info or {}).get("board") or "").upper()
        is_usb_cdc = ("RP2040" in board_name) or ("S2" in board_name) or ("S3" in board_name)
        chunk_size = 4096
        total_len = len(buf)
        written = 0
        try:
            mv = memoryview(buf)
            while written < total_len:
                end = min(total_len, written + chunk_size)
                ser.write(mv[written:end])
                written = end
                # Only add minimal pacing on non-CDC UART boards for very large bursts (>16KB)
                if not is_usb_cdc and total_len > 16384 and written < total_len and (written % 16384) == 0:
                    time.sleep(0.002)
            ser.flush()
            return True
        except Exception:
            return False

    def send_command(self, ser, obj: dict) -> bool:
        with self._lock:
            return self._write_json(ser, obj)

    def send_raw_line(self, ser, text: str) -> bool:
        if ser is None or not getattr(ser, "is_open", False):
            return False
        data = (str(text).strip() + "\n").encode("utf-8")
        with self._lock:
            try:
                ser.write(data)
                ser.flush()
                return True
            except Exception:
                return False

    def sync_theme(self, ser, settings: dict, force: bool = False):
        if ser is None or not getattr(ser, "is_open", False):
            return
        theme_key = str((settings or {}).get("theme") or "espresso")
        t = ZANDECK_THEMES.get(theme_key, ZANDECK_THEMES["espresso"])
        br = max(35, min(100, int((settings or {}).get("brightness", 100))))
        if (settings or {}).get("bridge_dnd_active"):
            br = min(br, 45)
        accent_hex = t["accent"]
        override_hex = str((settings or {}).get("bridge_led_hex") or "").strip()
        if re.match(r"^#[0-9a-fA-F]{6}$", override_hex):
            accent_hex = override_hex
        rot = 3 if int((settings or {}).get("esp32_rotation", 1)) == 3 else 1
        pkt = {
            "t": "theme",
            "bg": t["bg"],
            "panel": t["panel"],
            "surface": t["surface"],
            "accent": accent_hex,
            "text": t["text"],
            "muted": t["muted"],
            "border": t["border"],
            "br": br,
            "rot": rot,
        }
        sig = json.dumps(pkt, sort_keys=True)
        with self._lock:
            if not force and sig == self._last_theme_sig:
                return
            if self._write_json(ser, pkt):
                self._last_theme_sig = sig
                if force:
                    self._last_slots.clear()

    @staticmethod
    def _is_raster_image(img_src: str) -> bool:
        if not img_src:
            return False
        if re.match(r"^data:image/(jpeg|jpg|png|webp);base64,", img_src, re.I):
            return True
        if img_src.startswith("/uploads/") and re.search(r"\.(png|jpe?g|webp)(?:$|\?)", img_src, re.I):
            return True
        return False

    def prewarm_profiles(self, profiles_map: dict, settings: dict):
        """Background-cache JPEG & base64 payloads for all configured profiles so page switching is instant."""
        theme_key = str((settings or {}).get("theme") or "espresso")
        theme_def = ZANDECK_THEMES.get(theme_key, ZANDECK_THEMES["espresso"])
        surface_hex = theme_def["surface"]
        deck_wallpaper = str((settings or {}).get("deck_wallpaper") or "").strip()
        try:
            global_opacity = max(0, min(100, int((settings or {}).get("button_opacity", 100))))
        except (TypeError, ValueError):
            global_opacity = 100
        try:
            global_blur = max(0, min(20, int((settings or {}).get("button_blur", 0))))
        except (TypeError, ValueError):
            global_blur = 0
        for slots_map in (profiles_map or {}).values():
            if not isinstance(slots_map, dict):
                continue
            for i in range(1, 25):
                cfg = slots_map.get(str(i))
                if not isinstance(cfg, dict) or not cfg.get("action"):
                    continue
                img_src = str(cfg.get("image") or "")
                if not img_src:
                    continue
                label = str(cfg.get("label") or "")[:60]
                color = str(cfg.get("color") or "")
                if not re.match(r"^#[0-9a-fA-F]{6}$", color):
                    color = ""
                tile_bg = color or surface_hex
                is_widget = 1 if cfg.get("action") == "widget" else 0
                is_raster = self._is_raster_image(img_src)
                is_cover = 1 if is_raster else 0
                has_label = bool(label.strip())
                is_multiline = "\n" in label
                if is_cover:
                    icon_sz = 82
                elif not has_label:
                    icon_sz = 50
                elif is_multiline:
                    icon_sz = 36
                elif is_widget:
                    icon_sz = 42
                else:
                    icon_sz = 44
                mtime_sig = ""
                lp = _resolve_local_image_path(img_src, base_dir=self.base_dir, data_dir=self.data_dir)
                if lp:
                    try:
                        st = os.stat(lp)
                        mtime_sig = f"|{st.st_mtime_ns}:{st.st_size}"
                    except OSError:
                        pass
                raw_key = f"v3|{img_src}{mtime_sig}|{tile_bg}|{icon_sz}|{is_cover}|{int(has_label)}"
                img_hash = hashlib.sha1(raw_key.encode("utf-8", errors="ignore")).hexdigest()[:10]
                render_slot_image_b64(
                    img_src,
                    tile_bg,
                    size=icon_sz,
                    cover=bool(is_cover),
                    has_label=has_label,
                    base_dir=self.base_dir,
                    data_dir=self.data_dir,
                    cache_id=img_hash,
                )

    @staticmethod
    def _slice_wide_svg_uri(img_src: str, span: int, seg_idx: int) -> str:
        """Slice a panoramic data:image/svg+xml;utf8,... URI into segment `seg_idx` of `span`."""
        if not img_src.startswith("data:image/svg+xml;utf8,") or span <= 1:
            return img_src
        raw_svg = urllib.parse.unquote(img_src[len("data:image/svg+xml;utf8,"):])
        m = re.search(r'viewBox\s*=\s*"([^"]+)"', raw_svg)
        if not m:
            return img_src
        parts = m.group(1).replace(",", " ").split()
        if len(parts) != 4:
            return img_src
        try:
            vx, vy, vw, vh = [float(p) for p in parts]
        except ValueError:
            return img_src
        full_w = float(span * 86 + (span - 1) * 8)
        seg_px = 94.0 if seg_idx < (span - 1) else 86.0
        sx = vx + vw * (seg_idx * 94.0) / full_w
        slice_w = vw * seg_px / full_w
        new_vb = f'viewBox="{sx:.2f} {vy:.2f} {slice_w:.2f} {vh:.2f}" preserveAspectRatio="none"'
        sliced = re.sub(r'viewBox\s*=\s*"[^"]+"(?:\s+preserveAspectRatio\s*=\s*"[^"]+")?', new_vb, raw_svg, count=1)
        return "data:image/svg+xml;utf8," + urllib.parse.quote(sliced, safe="")

    @classmethod
    def _expand_spanning_slots(cls, slots_map: dict, cols: int = 5, rows: int = 3) -> dict:
        """Expand any multi-column slot (col_span > 1) into sliced adjacent physical slots for the 3.5" pad."""
        expanded = dict(slots_map or {})
        total = max(1, int(cols) * int(rows))
        for i in range(1, total + 1):
            cfg = (slots_map or {}).get(str(i))
            if not isinstance(cfg, dict) or not cfg.get("action"):
                continue
            try:
                span = int(cfg.get("col_span") or 1)
            except (TypeError, ValueError):
                span = 1
            if span <= 1:
                continue
            max_span = cols - ((i - 1) % cols)
            span = min(span, max_span)
            img_src = str(cfg.get("image") or "")
            if not img_src.startswith("data:image/svg+xml;utf8,"):
                continue
            for seg in range(span):
                target_id = str(i + seg)
                sliced_cfg = dict(cfg)
                sliced_cfg["label"] = ""
                sliced_cfg["image"] = img_src
                sliced_cfg["_force_cover"] = True
                sliced_cfg["_span_role"] = 1 if seg == 0 else (3 if seg == span - 1 else 2)
                sliced_cfg["_span_count"] = span
                sliced_cfg["_span_seg"] = seg
                expanded[target_id] = sliced_cfg
        return expanded

    def _screen_geom(self, cols: int = 5, rows: int = 3) -> dict:
        return get_screen_geometry(self.connected_board_info, cols=cols, rows=rows)

    def sync_wallpaper(self, ser, settings: dict, force: bool = False, only_rows: set[int] | None = None) -> bool:
        if ser is None or not getattr(ser, "is_open", False):
            return False
        geom = self._screen_geom()
        sw, sh = geom["screen_w"], geom["screen_h"]
        deck_wp = str((settings or {}).get("deck_wallpaper") or "").strip()
        try:
            op_val = max(0, min(100, int((settings or {}).get("button_opacity", 100))))
        except (TypeError, ValueError):
            op_val = 100
        wp_sig = hashlib.sha1(f"{deck_wp}|{op_val}|{sw}x{sh}".encode("utf-8", errors="ignore")).hexdigest()[:16] if deck_wp else ""
        with self._lock:
            if not force and not only_rows and wp_sig == self._last_wp_sig:
                return False

        if not deck_wp:
            with self._lock:
                ok = self._write_json(ser, {"t": "bg", "clear": 1})
                if ok:
                    self._last_wp_sig = ""
            return ok

        theme_key = str((settings or {}).get("theme") or "espresso")
        theme_def = ZANDECK_THEMES.get(theme_key, ZANDECK_THEMES["espresso"])
        wp_im = _load_wallpaper_canvas(deck_wp, _hex_to_rgb(theme_def["panel"]), base_dir=self.base_dir, data_dir=self.data_dir, screen_wh=(sw, sh))
        if wp_im is None:
            return False

        partial_rows = only_rows if (only_rows and not force and wp_sig == self._last_wp_sig) else None
        row_ranges = [(geom["pad_y"] + r * geom["step_y"], geom["pad_y"] + r * geom["step_y"] + geom["tile_h"]) for r in partial_rows] if partial_rows else None

        pkts: list[dict] = []
        strip_h = geom["strip_h"]
        for y0 in range(0, sh, strip_h):
            y1 = min(sh, y0 + strip_h)
            if row_ranges and not any(y0 < ry1 and y1 > ry0 for ry0, ry1 in row_ranges):
                continue
            crop = wp_im.crop((0, y0, sw, y1))
            b64 = None
            raw_last = b""
            for q in (82, 72, 60, 48, 36, 26, 18):
                buf = io.BytesIO()
                crop.save(buf, format="JPEG", quality=q, optimize=True, progressive=False)
                raw_last = buf.getvalue()
                if len(raw_last) <= 5800:
                    b64 = base64.b64encode(raw_last).decode("ascii")
                    break
            if b64 is None and raw_last and len(raw_last) <= 6000:
                b64 = base64.b64encode(raw_last).decode("ascii")
            if b64:
                pkts.append({"t": "bg", "y": y0, "op": op_val, "d": b64})
        if not pkts:
            return False

        with self._lock:
            if self._write_batch(ser, pkts):
                self._last_wp_sig = wp_sig
                return True
        return False

    def sync_layout(self, ser, slots_map: dict, settings: dict, force: bool = False):
        if ser is None or not getattr(ser, "is_open", False):
            return
        try:
            g_cols = max(2, min(6, int((settings or {}).get("grid_cols") or 5)))
        except (TypeError, ValueError):
            g_cols = 5
        try:
            g_rows = max(2, min(4, int((settings or {}).get("grid_rows") or 3)))
        except (TypeError, ValueError):
            g_rows = 3
        slot_count = g_cols * g_rows
        if self._last_grid != (g_cols, g_rows):
            if (g_cols, g_rows) != (5, 3) or self._last_grid is not None:
                self.send_command(ser, {"t": "grid", "c": g_cols, "r": g_rows})
                with self._lock:
                    self._last_slots.clear()
                    self._last_wp_sig = ""
                force = True
            self._last_grid = (g_cols, g_rows)
        slots_map = self._expand_spanning_slots(slots_map, cols=g_cols, rows=g_rows)
        theme_key = str((settings or {}).get("theme") or "espresso")
        theme_def = ZANDECK_THEMES.get(theme_key, ZANDECK_THEMES["espresso"])
        surface_hex = theme_def["surface"]
        deck_wallpaper = str((settings or {}).get("deck_wallpaper") or "").strip()
        try:
            global_opacity = max(0, min(100, int((settings or {}).get("button_opacity", 100))))
        except (TypeError, ValueError):
            global_opacity = 100
        try:
            global_blur = max(0, min(20, int((settings or {}).get("button_blur", 0))))
        except (TypeError, ValueError):
            global_blur = 0

        # Ensure theme is always sent first if changed or forced
        self.sync_theme(ser, settings, force=force)

        # Only repaint wallpaper strips on rows where a multi-slot Touch Bar bridge was covering an 8px gap
        # that is now exposed; normal active->empty slots clear immediately via cached 86x94 tiles.
        dirty_wp_rows: set[int] = set()
        if deck_wallpaper and not force:
            with self._lock:
                for i in range(1, slot_count + 1):
                    prev = self._last_slots.get(i)
                    if not prev:
                        continue
                    prev_sig = prev[0]
                    cfg_now = (slots_map or {}).get(str(i))
                    now_active = isinstance(cfg_now, dict) and bool(cfg_now.get("action"))
                    prev_sr = '"sr": 0' not in prev_sig and '"sr":0' not in prev_sig and '"sr"' in prev_sig
                    now_sr = int((cfg_now or {}).get("_span_role") or 0) > 0 if now_active else False
                    if prev_sr and not now_sr:
                        dirty_wp_rows.add((i - 1) // g_cols)

        geom = self._screen_geom(cols=g_cols, rows=g_rows)
        wp_sig_before = self._last_wp_sig
        if self.sync_wallpaper(ser, settings, force=force, only_rows=dirty_wp_rows if dirty_wp_rows else None):
            if force or wp_sig_before != self._last_wp_sig or not dirty_wp_rows:
                force = True
            else:
                strip_ranges = []
                for y0 in range(0, geom["screen_h"], geom["strip_h"]):
                    y1 = min(geom["screen_h"], y0 + geom["strip_h"])
                    if any(y0 < (geom["pad_y"] + r * geom["step_y"] + geom["tile_h"]) and y1 > (geom["pad_y"] + r * geom["step_y"]) for r in dirty_wp_rows):
                        strip_ranges.append((y0, y1))
                with self._lock:
                    for i in range(1, slot_count + 1):
                        r = (i - 1) // g_cols
                        ry0 = geom["pad_y"] + r * geom["step_y"]
                        ry1 = ry0 + geom["tile_h"]
                        if any(sy0 < ry1 and sy1 > ry0 for sy0, sy1 in strip_ranges):
                            self._last_slots.pop(i, None)

        dev_cache_enabled = self._device_cache_limit() > 0

        pending: list[tuple[int, str, str, bool, dict, dict | None]] = []

        wp_hash = hashlib.sha1(deck_wallpaper.encode("utf-8", errors="ignore")).hexdigest()[:10] if deck_wallpaper else ""
        res_tag = f"{geom['screen_w']}x{geom['screen_h']}x{g_cols}x{g_rows}"

        for i in range(1, slot_count + 1):
            cfg = (slots_map or {}).get(str(i))
            if not isinstance(cfg, dict) or not cfg.get("action"):
                if deck_wallpaper:
                    empty_hash = hashlib.sha1(f"v9|empty|{res_tag}|{wp_hash}|{i}".encode()).hexdigest()[:10]
                    pkt = {"t": "slot", "i": i, "a": 1, "l": "", "c": "", "w": 0, "cov": 1, "sr": 0, "h": empty_hash}
                    meta_sig = json.dumps(pkt, sort_keys=True)
                    with self._lock:
                        prev = self._last_slots.get(i)
                        need_meta = force or not prev or prev[0] != meta_sig
                        if dev_cache_enabled and not force and empty_hash in self._device_img_hashes:
                            if need_meta:
                                self._device_img_hashes.move_to_end(empty_hash)
                            need_img = False
                        else:
                            need_img = True
                    if not need_meta and not need_img:
                        continue
                    img_pkt = None
                    if need_img:
                        b64 = render_glass_slot_b64(
                            slot_num=i,
                            image_src="",
                            bg_image_src="",
                            wallpaper_src=deck_wallpaper,
                            tile_bg_hex=surface_hex,
                            opacity=0,
                            blur_px=0,
                            icon_sz=geom["icon_widget"],
                            has_label=False,
                            is_multiline=False,
                            is_widget=False,
                            base_dir=self.base_dir,
                            data_dir=self.data_dir,
                            geom=geom,
                        )
                        if b64:
                            img_pkt = {"t": "img", "i": i, "h": empty_hash, "cov": 1, "sz": geom["icon_cover"], "d": b64}
                    pending.append((i, meta_sig, empty_hash, need_meta, pkt, img_pkt))
                    continue

                pkt = {"t": "slot", "i": i, "a": 0, "l": "", "c": "", "w": 0, "cov": 0, "sr": 0, "h": ""}
                meta_sig = json.dumps(pkt, sort_keys=True)
                with self._lock:
                    prev = self._last_slots.get(i)
                    if not force and prev and prev[0] == meta_sig:
                        continue
                pending.append((i, meta_sig, "", True, pkt, None))
                continue

            label = str(cfg.get("label") or "")[:60]
            color = str(cfg.get("color") or "")
            if not re.match(r"^#[0-9a-fA-F]{6}$", color):
                color = ""
            tile_bg = color or surface_hex
            is_widget = 1 if cfg.get("action") == "widget" else 0
            img_src = str(cfg.get("image") or "")
            bg_img_src = str(cfg.get("bg_image") or "").strip()
            try:
                slot_opacity = max(0, min(100, int(cfg["bg_opacity"]))) if cfg.get("bg_opacity") is not None else global_opacity
            except (TypeError, ValueError):
                slot_opacity = global_opacity
            is_raster = self._is_raster_image(img_src)
            is_strip_slot = bool(cfg.get("_force_cover"))
            use_glass_compose = bool(bg_img_src) or is_strip_slot or (bool(deck_wallpaper) and slot_opacity < 100)
            is_cover = 1 if (is_raster or is_strip_slot or use_glass_compose) else 0
            has_label = bool(label.strip())
            is_multiline = "\n" in label

            if is_strip_slot:
                fg_icon_sz = geom["icon_cover"]
            elif not has_label:
                fg_icon_sz = geom["icon_no_label"]
            elif is_multiline:
                fg_icon_sz = geom["icon_multiline"]
            elif is_widget:
                fg_icon_sz = geom["icon_widget"]
            else:
                fg_icon_sz = geom["icon_normal"]
            icon_sz = geom["icon_cover"] if is_cover else fg_icon_sz

            img_hash = ""
            if img_src or use_glass_compose:
                mtime_sig = ""
                lp = _resolve_local_image_path(img_src, base_dir=self.base_dir, data_dir=self.data_dir) if img_src else ""
                if lp:
                    try:
                        st = os.stat(lp)
                        mtime_sig = f"|{st.st_mtime_ns}:{st.st_size}"
                    except OSError:
                        pass
                bg_h = hashlib.sha1(bg_img_src.encode("utf-8", errors="ignore")).hexdigest()[:10] if bg_img_src else ""
                sc = int(cfg.get("_span_count") or 1)
                ss_idx = int(cfg.get("_span_seg") or 0)
                glass_sig = f"|g:{bg_h}|{wp_hash}|{slot_opacity}|{global_blur}|{i}|{sc}:{ss_idx}" if use_glass_compose else ""
                raw_key = f"v10|{res_tag}|{img_src}{mtime_sig}|{tile_bg}|{icon_sz}|{is_cover}|{int(has_label)}{glass_sig}"
                img_hash = hashlib.sha1(raw_key.encode("utf-8", errors="ignore")).hexdigest()[:10]

            pkt = {
                "t": "slot",
                "i": i,
                "a": 1,
                "l": label,
                "c": color,
                "w": is_widget,
                "cov": is_cover,
                "sr": int(cfg.get("_span_role") or 0),
                "h": img_hash,
            }
            meta_sig = json.dumps(pkt, sort_keys=True)

            with self._lock:
                prev = self._last_slots.get(i)
                need_meta = force or not prev or prev[0] != meta_sig
                if not img_hash:
                    need_img = False
                elif dev_cache_enabled:
                    if not force and img_hash in self._device_img_hashes:
                        # Only bump LRU when a slot packet is actually being sent to the pad
                        if need_meta:
                            self._device_img_hashes.move_to_end(img_hash)
                        need_img = False
                    else:
                        # Re-send whenever evicted from LRU cache (even if prev[1] == img_hash)
                        need_img = True
                else:
                    need_img = force or not prev or prev[1] != img_hash

            if not need_meta and not need_img:
                continue

            img_pkt = None
            if need_img:
                if use_glass_compose:
                    b64 = render_glass_slot_b64(
                        slot_num=i,
                        image_src=img_src,
                        bg_image_src=bg_img_src,
                        wallpaper_src=deck_wallpaper,
                        tile_bg_hex=tile_bg,
                        opacity=slot_opacity,
                        blur_px=global_blur,
                        icon_sz=fg_icon_sz,
                        has_label=has_label,
                        is_multiline=is_multiline,
                        is_widget=bool(is_widget),
                        base_dir=self.base_dir,
                        data_dir=self.data_dir,
                        span_count=int(cfg.get("_span_count") or 1),
                        span_seg=int(cfg.get("_span_seg") or 0),
                        geom=geom,
                    )
                else:
                    b64 = render_slot_image_b64(
                        img_src,
                        tile_bg,
                        size=icon_sz,
                        cover=bool(is_cover),
                        has_label=has_label,
                        base_dir=self.base_dir,
                        data_dir=self.data_dir,
                        cache_id=img_hash,
                    )
                if b64 is None:
                    pkt["h"] = ""
                    img_hash = ""
                    meta_sig = json.dumps(pkt, sort_keys=True)
                else:
                    img_pkt = {
                        "t": "img",
                        "i": i,
                        "h": img_hash,
                        "cov": is_cover,
                        "sz": icon_sz,
                        "d": b64,
                    }

            pending.append((i, meta_sig, img_hash, need_meta, pkt, img_pkt))

        if not pending:
            return

        # Pass 2: pack all dirty slot/image packets into one batched serial write burst
        wire_pkts: list[dict] = []
        if len(pending) > 1 or force:
            wire_pkts.append({"t": "sync_start"})
        for _i, _meta_sig, _img_hash, need_meta, pkt, img_pkt in pending:
            if need_meta:
                wire_pkts.append(pkt)
            if img_pkt is not None:
                wire_pkts.append(img_pkt)
        wire_pkts.append({"t": "sync_end"})

        with self._lock:
            if self._write_batch(ser, wire_pkts):
                for i, meta_sig, img_hash, _need_meta, _pkt, img_pkt in pending:
                    self._last_slots[i] = (meta_sig, img_hash)
                    if img_pkt is not None and img_hash:
                        approx_bytes = (len(img_pkt.get("d", "")) * 3) // 4
                        self._remember_device_hash(img_hash, approx_bytes)


# Real one-click ESP32 firmware flasher (platformio + esptool)
class FlasherManager:
    def __init__(self, base_dir: str, data_dir: str | None = None):
        self.base_dir = base_dir
        self.data_dir = data_dir or base_dir
        self.firmware_dir = os.path.join(base_dir, "firmware")
        self.prebuilt_dir = os.path.join(self.firmware_dir, "prebuilt")
        self.upload_bin_dir = os.path.join(self.data_dir, "firmware_uploads")
        self._lock = threading.Lock()
        self.busy = False
        self.stage = "idle"
        self.progress = 0
        self.last_message = "Ready to flash"
        self._cached_py_cmds: list[list[str]] | None = None
        self._cached_pio_cmd: list[str] | None = None
        self._cached_esptool_cmd: list[str] | None = None

    def _is_frozen(self) -> bool:
        return bool(getattr(sys, "frozen", False))

    def _subprocess_flags(self) -> int:
        return getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0

    def _clear_tool_cache(self):
        self._cached_py_cmds = None
        self._cached_pio_cmd = None
        self._cached_esptool_cmd = None

    def _iter_system_pythons(self) -> list[list[str]]:
        if not self._is_frozen():
            return [[sys.executable]]
        if self._cached_py_cmds is not None:
            return list(self._cached_py_cmds)

        raw_candidates: list[list[str]] = []
        for exe in ("python", "python3"):
            found = shutil.which(exe)
            if found:
                raw_candidates.append([found])
        py_launcher = shutil.which("py")
        if py_launcher:
            raw_candidates.append([py_launcher, "-3"])

        if sys.platform == "win32":
            local_app = os.environ.get("LOCALAPPDATA", "")
            if local_app:
                for p in sorted(
                    glob.glob(os.path.join(local_app, "Programs", "Python", "Python3*", "python.exe")),
                    reverse=True,
                ):
                    raw_candidates.append([p])
                for name in ("python3.exe", "python.exe"):
                    winapps_py = os.path.join(local_app, "Microsoft", "WindowsApps", name)
                    if os.path.isfile(winapps_py):
                        raw_candidates.append([winapps_py])

        seen: set[tuple[str, ...]] = set()
        valid: list[list[str]] = []
        flags = self._subprocess_flags()
        for cmd in raw_candidates:
            norm = tuple(os.path.normcase(os.path.abspath(c)) if idx == 0 else c for idx, c in enumerate(cmd))
            if norm in seen:
                continue
            seen.add(norm)
            try:
                r = subprocess.run(
                    cmd + ["--version"],
                    capture_output=True,
                    text=True,
                    timeout=5,
                    creationflags=flags,
                )
                out = f"{r.stdout or ''} {r.stderr or ''}".strip()
                if r.returncode == 0 and "Python 3" in out:
                    valid.append(cmd)
            except Exception:
                continue

        if valid:
            self._cached_py_cmds = valid
        return valid

    def _find_system_python(self) -> list[str] | None:
        pythons = self._iter_system_pythons()
        return pythons[0] if pythons else None

    def _find_pio_cmd(self) -> list[str] | None:
        if self._cached_pio_cmd is not None:
            if len(self._cached_pio_cmd) > 1 or os.path.isfile(self._cached_pio_cmd[0]):
                return list(self._cached_pio_cmd)
            self._cached_pio_cmd = None

        which_pio = shutil.which("pio") or shutil.which("platformio")
        if which_pio:
            self._cached_pio_cmd = [which_pio]
            return [which_pio]

        home = os.path.expanduser("~")
        candidates = [
            os.path.join(home, ".platformio", "penv", "Scripts", "pio.exe"),
            os.path.join(home, ".platformio", "penv", "bin", "pio"),
        ]
        if not self._is_frozen():
            candidates.extend([
                os.path.join(os.path.dirname(sys.executable), "pio.exe"),
                os.path.join(os.path.dirname(sys.executable), "Scripts", "pio.exe"),
                os.path.join(os.path.dirname(sys.executable), "pio"),
            ])
        for p in candidates:
            if os.path.isfile(p):
                self._cached_pio_cmd = [p]
                return [p]

        flags = self._subprocess_flags()
        for py_cmd in self._iter_system_pythons():
            try:
                r = subprocess.run(
                    py_cmd + ["-m", "platformio", "--version"],
                    capture_output=True,
                    text=True,
                    timeout=8,
                    creationflags=flags,
                )
                if r.returncode == 0:
                    cmd = py_cmd + ["-m", "platformio"]
                    self._cached_pio_cmd = cmd
                    return list(cmd)
            except Exception:
                continue

        if sys.platform == "win32":
            local_app = os.environ.get("LOCALAPPDATA", "")
            roaming_app = os.environ.get("APPDATA", "")
            win_globs = []
            if local_app:
                win_globs.append(os.path.join(local_app, "Packages", "PythonSoftwareFoundation.Python.*", "LocalCache", "local-packages", "Python*", "Scripts", "pio.exe"))
                win_globs.append(os.path.join(local_app, "Programs", "Python", "Python3*", "Scripts", "pio.exe"))
            if roaming_app:
                win_globs.append(os.path.join(roaming_app, "Python", "Python*", "Scripts", "pio.exe"))
            for pattern in win_globs:
                for p in sorted(glob.glob(pattern), reverse=True):
                    if os.path.isfile(p):
                        self._cached_pio_cmd = [p]
                        return [p]
        return None

    def _find_esptool_cmd(self) -> list[str] | None:
        if self._cached_esptool_cmd is not None:
            if len(self._cached_esptool_cmd) > 1 or os.path.isfile(self._cached_esptool_cmd[0]):
                return list(self._cached_esptool_cmd)
            self._cached_esptool_cmd = None

        if self._is_frozen() and importlib.util.find_spec("esptool") is not None:
            self._cached_esptool_cmd = [sys.executable, "--esptool"]
            return [sys.executable, "--esptool"]

        for exe in ("esptool", "esptool.py"):
            w = shutil.which(exe)
            if w:
                self._cached_esptool_cmd = [w]
                return [w]

        flags = self._subprocess_flags()
        for py_cmd in self._iter_system_pythons():
            try:
                r = subprocess.run(
                    py_cmd + ["-m", "esptool", "version"],
                    capture_output=True,
                    text=True,
                    timeout=8,
                    creationflags=flags,
                )
                if r.returncode == 0:
                    cmd = py_cmd + ["-m", "esptool"]
                    self._cached_esptool_cmd = cmd
                    return list(cmd)
            except Exception:
                continue
        return None

    def _find_prebuilt_bin(self, board_id: str, usb_mode: str = "cdc") -> str | None:
        board = BOARD_DEFS.get(board_id)
        if not board:
            return None
        env_name = board["pio_env_uart"] if (board["supports_usb_mode"] and usb_mode == "uart") else board["pio_env"]
        candidates = [
            os.path.join(self.prebuilt_dir, f"{env_name}.bin"),
            os.path.join(self.prebuilt_dir, f"{board_id}.bin"),
            os.path.join(self.upload_bin_dir, f"{env_name}.bin"),
            os.path.join(self.upload_bin_dir, f"{board_id}.bin"),
        ]
        for p in candidates:
            if os.path.isfile(p):
                return p
        return None

    @staticmethod
    def find_rpi_rp2_mount() -> str | None:
        if sys.platform == "win32":
            for letter in "DEFGHIJKLMNOPQRSTUVWXYZ":
                root = f"{letter}:\\"
                try:
                    if os.path.isfile(os.path.join(root, "INFO_UF2.TXT")):
                        return root
                except OSError:
                    continue
        else:
            for base in ("/Volumes/RPI-RP2", "/media", "/run/media", "/mnt"):
                if os.path.isfile(os.path.join(base, "INFO_UF2.TXT")):
                    return base
                if os.path.isdir(base):
                    for root_dir, _dirs, files in os.walk(base):
                        if "INFO_UF2.TXT" in files:
                            return root_dir
        return None

    @staticmethod
    def is_legacy_com1(port_name: str, hwid: str = "", desc: str = "") -> bool:
        if str(port_name or "").strip().upper() != "COM1":
            return False
        meta = f"{hwid} {desc}".upper()
        if any(k in meta for k in ("USB", "2E8A", "303A", "CP210", "CH340", "CH910", "FTDI", "PICO", "RP2040")):
            return False
        return True

    @classmethod
    def list_sorted_com_ports(cls) -> list[str]:
        try:
            import serial.tools.list_ports
            raw = list(serial.tools.list_ports.comports())
        except Exception:
            return []

        def _score(p) -> tuple[int, str]:
            dev = str(getattr(p, "device", "") or "")
            meta = f"{getattr(p, 'description', '') or ''} {getattr(p, 'hwid', '') or ''}".upper()
            if cls.is_legacy_com1(dev, getattr(p, "hwid", "") or "", getattr(p, "description", "") or ""):
                return (99, dev)
            if any(k in meta for k in ("2E8A", "PICO", "RP2040", "303A", "ESP32", "JTAG")):
                return (0, dev)
            if any(k in meta for k in ("USB", "CP210", "CH340", "CH910", "FTDI", "SILICON LABS", "ACM")):
                return (1, dev)
            return (10, dev)

        raw.sort(key=_score)
        return [p.device for p in raw if getattr(p, "device", None)]

    @classmethod
    def detect_serial_port(cls, board_id: str = "") -> str | None:
        try:
            import serial.tools.list_ports
            raw = list(serial.tools.list_ports.comports())
        except Exception:
            return None
        is_rp2040 = BOARD_DEFS.get(board_id, {}).get("chip") == "rp2040"
        preferred: list[str] = []
        usb_fallback: list[str] = []
        other_fallback: list[str] = []
        for p in raw:
            dev = str(getattr(p, "device", "") or "")
            if not dev:
                continue
            desc = str(getattr(p, "description", "") or "")
            hwid = str(getattr(p, "hwid", "") or "")
            if cls.is_legacy_com1(dev, hwid, desc):
                continue
            meta = f"{desc} {hwid}".upper()
            if is_rp2040 and any(k in meta for k in ("2E8A", "PICO", "RP2040")):
                preferred.append(dev)
            elif (not is_rp2040) and any(k in meta for k in ("303A", "ESP32", "CP210", "CH340", "CH910", "FTDI", "SILICON LABS")):
                preferred.append(dev)
            elif "USB" in meta or "ACM" in meta or "SERIAL" in meta:
                usb_fallback.append(dev)
            else:
                other_fallback.append(dev)
        if preferred:
            return preferred[0]
        if usb_fallback:
            return usb_fallback[0]
        if other_fallback:
            return other_fallback[0]
        return None

    def get_status(self) -> dict:
        pio = self._find_pio_cmd()
        esp = self._find_esptool_cmd()
        prebuilt = {}
        for bid in BOARD_DEFS:
            prebuilt[bid] = self._find_prebuilt_bin(bid, "cdc") is not None
        return {
            "busy": self.busy,
            "stage": self.stage,
            "progress": self.progress,
            "message": self.last_message,
            "has_platformio": pio is not None,
            "has_esptool": esp is not None,
            "has_firmware_src": os.path.isfile(os.path.join(self.firmware_dir, "platformio.ini")),
            "prebuilt_bins": prebuilt,
            "frozen": self._is_frozen(),
            "rp2040_mount": self.find_rpi_rp2_mount(),
            "boards": list(BOARD_DEFS.values()),
        }

    def _set_state(self, stage: str, progress: int, message: str, status_cb):
        self.stage = stage
        self.progress = max(0, min(100, int(progress)))
        self.last_message = message
        if status_cb:
            status_cb({
                "busy": self.busy,
                "stage": self.stage,
                "progress": self.progress,
                "message": self.last_message,
            })

    def _run_stream(self, cmd: list[str], cwd: str | None, env: dict | None, log_cb, on_line=None, timeout: float = 600.0) -> int:
        creationflags = self._subprocess_flags()
        proc = subprocess.Popen(
            cmd,
            cwd=cwd,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            creationflags=creationflags,
        )
        with self._lock:
            self._active_proc = proc
        timed_out = [False]

        def _on_timeout():
            timed_out[0] = True
            try:
                proc.kill()
            except Exception:
                pass

        timer = threading.Timer(timeout, _on_timeout)
        timer.daemon = True
        timer.start()
        try:
            assert proc.stdout is not None
            for raw_line in proc.stdout:
                line = raw_line.rstrip("\r\n")
                if line:
                    if log_cb:
                        log_cb(line)
                    if on_line:
                        on_line(line)
            rc = proc.wait()
            if timed_out[0]:
                if log_cb:
                    log_cb(f">>> ERROR: Flasher command timed out after {int(timeout)}s.")
                return -1
            return rc
        finally:
            timer.cancel()
            with self._lock:
                if getattr(self, "_active_proc", None) is proc:
                    self._active_proc = None

    def cancel(self) -> bool:
        with self._lock:
            proc = getattr(self, "_active_proc", None)
        if proc and proc.poll() is None:
            try:
                proc.terminate()
                return True
            except Exception:
                pass
        return False

    def start_install_tools(self, log_cb, status_cb) -> tuple[bool, str]:
        with self._lock:
            if self.busy:
                return False, "A flasher job is already running."
            self.busy = True

        def worker():
            try:
                self._clear_tool_cache()
                py_cmd = self._find_system_python()

                if not py_cmd:
                    msg = (
                        "Built-in esptool is already ready for prebuilt .bin files. "
                        "Install Python 3 or PlatformIO only if you want to compile custom C++ firmware from source."
                    )
                    if log_cb:
                        log_cb(f">>> {msg}")
                    self._set_state("error", 0, msg, status_cb)
                    return

                self._set_state("installing", 10, "Installing PlatformIO & esptool via pip...", status_cb)
                if log_cb:
                    log_cb(f">>> Installing platformio & esptool using {' '.join(py_cmd)}...")
                cmd = py_cmd + ["-m", "pip", "install", "--upgrade", "platformio", "esptool"]
                pct = [12]

                def on_line(line: str):
                    if "Collecting" in line:
                        pct[0] = min(65, pct[0] + 6)
                        self._set_state("installing", pct[0], "Downloading ESP32 flasher tools...", status_cb)
                    elif "Installing collected" in line:
                        self._set_state("installing", 80, "Installing packages...", status_cb)

                rc = self._run_stream(cmd, cwd=self.data_dir, env=None, log_cb=log_cb, on_line=on_line)
                self._clear_tool_cache()
                if rc == 0:
                    pio_cmd = self._find_pio_cmd()
                    esp_cmd = self._find_esptool_cmd()
                    if pio_cmd and esp_cmd:
                        if log_cb:
                            log_cb(f">>> Verified PlatformIO: {' '.join(pio_cmd)}")
                            log_cb(f">>> Verified esptool: {' '.join(esp_cmd)}")
                        self._set_state("done", 100, "Flasher tools installed! You can now flash your ESP32.", status_cb)
                    else:
                        missing = []
                        if not pio_cmd:
                            missing.append("PlatformIO")
                        if not esp_cmd:
                            missing.append("esptool")
                        msg = f"pip succeeded, but Zandeck could not verify {' & '.join(missing)}."
                        if log_cb:
                            log_cb(f">>> WARNING: {msg}")
                        self._set_state("error", 0, msg, status_cb)
                else:
                    self._set_state("error", 0, f"Tool installation failed (exit code {rc}).", status_cb)
            except Exception as e:
                if log_cb:
                    log_cb(f"ERROR: {e}")
                self._set_state("error", 0, f"Install error: {e}", status_cb)
            finally:
                with self._lock:
                    self.busy = False
                if status_cb:
                    status_cb(self.get_status())

        threading.Thread(target=worker, daemon=True).start()
        return True, "Installing flasher tools..."

    def start_flash(
        self,
        board_id: str,
        port: str,
        baud: str = "921600",
        usb_mode: str = "cdc",
        bin_path: str | None = None,
        disconnect_cb=None,
        reconnect_cb=None,
        log_cb=None,
        status_cb=None,
    ) -> tuple[bool, str]:
        if board_id not in BOARD_DEFS:
            return False, f"Unknown board target: {board_id}"
        board = BOARD_DEFS[board_id]
        is_rp2040 = board.get("chip") == "rp2040"
        port = str(port or "").strip()
        port_upper = port.upper()
        if port_upper in ("", "LOADING...", "NO DEVICES FOUND", "BOOTSEL", "AUTO") or port_upper.startswith("RPI-RP2"):
            port = ""

        # Check if selected COM1 is actually just the legacy motherboard serial header
        ignored_com1 = False
        if port.upper() == "COM1":
            try:
                import serial.tools.list_ports
                com1_info = next((p for p in serial.tools.list_ports.comports() if p.device.upper() == "COM1"), None)
                if com1_info is None or self.is_legacy_com1(com1_info.device, com1_info.hwid or "", com1_info.description or ""):
                    port = ""
                    ignored_com1 = True
            except Exception:
                if is_rp2040:
                    port = ""
                    ignored_com1 = True

        if not port and not is_rp2040:
            detected = self.detect_serial_port(board_id)
            if detected:
                port = detected
            else:
                return False, "No USB COM port detected for your ESP32. Plug it in with a data USB cable and click Refresh."

        if port and not _SAFE_PORT_RE.match(port):
            return False, "Select Auto-Detect or a valid USB COM port (e.g. COM3 or /dev/ttyUSB0)."
        if str(baud) not in ("921600", "460800", "115200"):
            baud = "921600"

        esp_cmd = None if is_rp2040 else self._find_esptool_cmd()
        use_bin = bin_path if (bin_path and os.path.isfile(bin_path)) else None
        if not use_bin and esp_cmd and not is_rp2040:
            use_bin = self._find_prebuilt_bin(board_id, usb_mode)

        pio_cmd = self._find_pio_cmd() if not use_bin else None

        if use_bin and is_rp2040 and not use_bin.lower().endswith(".uf2"):
            return False, "RP2040-Zero uses .uf2 files (not ESP32 .bin files). Click 'Build & Flash' to compile & upload automatically."
        if use_bin and not is_rp2040 and not esp_cmd:
            return False, "esptool is not installed yet. Click 'Install Flasher Tools' once to enable flashing."
        if not use_bin:
            if not os.path.isfile(os.path.join(self.firmware_dir, "platformio.ini")):
                return False, "Firmware source folder (firmware/platformio.ini) was not found."
            if not pio_cmd:
                return False, "PlatformIO is not installed yet. Click 'Install Flasher Tools' once, or flash a prebuilt firmware file."

        with self._lock:
            if self.busy:
                return False, "A flasher job is already running."
            self.busy = True

        def _list_serial_devices() -> list[tuple[str, str]]:
            try:
                import serial.tools.list_ports
                return [
                    (p.device, f"{p.description or ''} {p.hwid or ''}")
                    for p in serial.tools.list_ports.comports()
                    if not self.is_legacy_com1(p.device, p.hwid or "", p.description or "")
                ]
            except Exception:
                return []

        def _ensure_rpi_rp2_mount(com_port: str) -> str | None:
            mount = self.find_rpi_rp2_mount()
            if mount:
                if log_cb:
                    log_cb(f">>> Detected RP2040-Zero BOOTSEL drive at {mount}!")
                return mount

            reset_port = com_port or self.detect_serial_port("rp2040-zero") or ""
            if reset_port:
                try:
                    import serial
                    if log_cb:
                        log_cb(f">>> Sending 1200-baud BOOTSEL reset to RP2040-Zero on {reset_port}...")
                    s = serial.Serial(reset_port, 1200, timeout=0.5)
                    s.dtr = False
                    time.sleep(0.12)
                    s.close()
                except Exception as e:
                    if log_cb:
                        log_cb(f">>> Note: 1200-baud reset on {reset_port} returned: {e}")
                for _ in range(24):
                    time.sleep(0.25)
                    mount = self.find_rpi_rp2_mount()
                    if mount:
                        return mount

            if log_cb:
                log_cb(">>> Waiting up to 12s for RPI-RP2 drive... Hold BOOT + tap RESET on your RP2040-Zero now (or unplug, hold BOOT, and plug USB back in)!")
            self._set_state("flashing", 82, "Waiting for RPI-RP2 drive (hold BOOT + tap RESET)...", status_cb)
            for _ in range(48):
                time.sleep(0.25)
                mount = self.find_rpi_rp2_mount()
                if mount:
                    if log_cb:
                        log_cb(f">>> Detected RPI-RP2 drive at {mount}!")
                    return mount
            return None

        def worker():
            try:
                before_ports = {dev for dev, _ in _list_serial_devices()}
                if ignored_com1 and log_cb:
                    log_cb(">>> Skipped legacy motherboard COM1 - using Auto-Detect instead.")
                detected_mount = self.find_rpi_rp2_mount() if is_rp2040 else None
                target_label = port or (f"BOOTSEL ({detected_mount})" if detected_mount else "Auto-Detect (BOOTSEL / RPI-RP2)")
                self._set_state("preparing", 5, f"Preparing {board['name']} ({target_label}) for flashing...", status_cb)
                if disconnect_cb:
                    disconnect_cb()
                time.sleep(0.35)

                if use_bin and is_rp2040:
                    mount = _ensure_rpi_rp2_mount(port)
                    if not mount:
                        self._set_state(
                            "error", 0,
                            "RPI-RP2 drive not found. Hold BOOT on your RP2040-Zero while plugging in USB, then try again.",
                            status_cb,
                        )
                        return
                    self._set_state("flashing", 45, f"Copying {os.path.basename(use_bin)} to {mount}...", status_cb)
                    if log_cb:
                        log_cb(f">>> Copying {os.path.basename(use_bin)} to RP2040-Zero drive {mount}...")
                    shutil.copyfile(use_bin, os.path.join(mount, "zandeck.uf2"))
                    rc = 0
                elif use_bin:
                    self._set_state("flashing", 20, f"Flashing {os.path.basename(use_bin)} to {board['name']} on {port}...", status_cb)
                    cmd = esp_cmd + [
                        "--chip", board["chip"],
                        "--port", port,
                        "--baud", str(baud),
                        "--before", "default_reset",
                        "--after", "hard_reset",
                        "write_flash", "-z",
                        "0x0", use_bin,
                    ]
                    if log_cb:
                        log_cb(f">>> Flashing prebuilt firmware ({board['name']}) on {port} @ {baud} bps...")

                    def on_esp_line(line: str):
                        m = re.search(r"\((\d{1,3})\s*%\)", line)
                        if m:
                            p = 20 + int(int(m.group(1)) * 0.78)
                            self._set_state("flashing", p, f"Writing firmware... {m.group(1)}%", status_cb)

                    rc = self._run_stream(cmd, cwd=self.firmware_dir, env=None, log_cb=log_cb, on_line=on_esp_line)
                else:
                    env_name = board["pio_env_uart"] if (board["supports_usb_mode"] and usb_mode == "uart") else board["pio_env"]
                    self._set_state("compiling", 12, f"Compiling Zandeck firmware for {board['name']}...", status_cb)
                    if log_cb:
                        log_cb(f">>> Building & flashing {board['name']} ({env_name}) via {target_label}...")
                        if is_rp2040:
                            log_cb(">>> Building RP2040-Zero UF2 image (zero Zadig drivers required)...")
                        else:
                            log_cb(">>> First build downloads ESP32 SDK + LovyanGFX (~1-2 min). Subsequent flashes take ~15s.")

                    pio_ws = os.path.join(self.data_dir, "pio_workspace")
                    os.makedirs(pio_ws, exist_ok=True)
                    env = os.environ.copy()
                    if not is_rp2040:
                        env["PLATFORMIO_UPLOAD_SPEED"] = str(baud)
                    env["PLATFORMIO_WORKSPACE_DIR"] = pio_ws
                    env["PLATFORMIO_BUILD_DIR"] = os.path.join(pio_ws, "build")
                    env["PLATFORMIO_LIBDEPS_DIR"] = os.path.join(pio_ws, "libdeps")
                    cmd = pio_cmd + [
                        "run", "-d", self.firmware_dir,
                        "-e", env_name,
                    ]
                    if not is_rp2040:
                        cmd.extend(["-t", "upload"])
                        if port:
                            cmd.extend(["--upload-port", port])

                    def on_pio_line(line: str):
                        low = line.lower()
                        if "library manager" in low or "installing" in low:
                            self._set_state("compiling", 20, "Installing SDK, LovyanGFX & ArduinoJson...", status_cb)
                        elif "compiling" in low:
                            self._set_state("compiling", min(65, max(30, self.progress + 1)), f"Compiling {board['name']} firmware...", status_cb)
                        elif "linking" in low:
                            self._set_state("compiling", 68, "Linking firmware binary...", status_cb)
                        elif "connecting" in low or "uploading" in low or "deploying" in low or "rpi-rp2" in low:
                            self._set_state("flashing", 78, f"Uploading to {board['name']}...", status_cb)
                        m = re.search(r"Writing at 0x[0-9a-fA-F]+\.\.\.\s*\((\d{1,3})\s*%\)", line)
                        if m:
                            p = 75 + int(int(m.group(1)) * 0.22)
                            self._set_state("flashing", p, f"Flashing {board['name']}... {m.group(1)}%", status_cb)

                    rc = self._run_stream(cmd, cwd=self.data_dir, env=env, log_cb=log_cb, on_line=on_pio_line)

                    if rc == 0 and is_rp2040:
                        uf2_path = os.path.join(pio_ws, "build", env_name, "firmware.uf2")
                        if not os.path.isfile(uf2_path):
                            if log_cb:
                                log_cb(f">>> ERROR: Built UF2 not found at {uf2_path}")
                            rc = 1
                        else:
                            self._set_state("flashing", 80, "Locating RPI-RP2 drive...", status_cb)
                            mount = _ensure_rpi_rp2_mount(port)
                            if not mount:
                                if log_cb:
                                    log_cb(f">>> UF2 is built and ready at: {uf2_path}")
                                    log_cb(">>> Hold BOOT while plugging in your RP2040-Zero so RPI-RP2 mounts, then click Build & Flash again.")
                                rc = 1
                            else:
                                self._set_state("flashing", 88, f"Copying firmware.uf2 to {mount}...", status_cb)
                                if log_cb:
                                    log_cb(f">>> Copying firmware.uf2 directly to RP2040-Zero drive {mount}...")
                                shutil.copyfile(uf2_path, os.path.join(mount, "zandeck.uf2"))
                                rc = 0

                if rc == 0:
                    self._set_state("connecting", 98, f"Flash complete! Rebooting {board['name']} & syncing deck...", status_cb)
                    if log_cb:
                        log_cb(f">>> Flash succeeded! Waiting for {board['name']} to boot & auto-connect USB...")
                    time.sleep(2.4)
                    reconnect_port = port
                    is_usb_cdc_board = is_rp2040 or (board.get("chip") in ("esp32s2", "esp32s3") and usb_mode != "uart")
                    if is_usb_cdc_board:
                        reconnect_port = ""
                        for _ in range(16):
                            after_list = _list_serial_devices()
                            new_devs = [dev for dev, _ in after_list if dev not in before_ports]
                            if new_devs:
                                reconnect_port = new_devs[0]
                                break
                            if is_rp2040:
                                for dev, desc in after_list:
                                    if "2E8A" in desc.upper() or "PICO" in desc.upper() or "RP2040" in desc.upper():
                                        reconnect_port = dev
                                        break
                            else:
                                for dev, desc in after_list:
                                    if "303A" in desc.upper() or "ESP32" in desc.upper():
                                        reconnect_port = dev
                                        break
                            if reconnect_port:
                                break
                            if port and any(dev == port for dev, _ in after_list):
                                reconnect_port = port
                                break
                            time.sleep(0.35)
                    if reconnect_cb and reconnect_port:
                        reconnect_cb(reconnect_port)
                        self._set_state("done", 100, f"{board['name']} flashed & synced on {reconnect_port}!", status_cb)
                    else:
                        self._set_state("done", 100, f"{board['name']} flashed! Click Connect USB to sync your deck.", status_cb)
                else:
                    if is_rp2040:
                        hint = "Hold the BOOT button on your RP2040-Zero while plugging in USB (so RPI-RP2 appears), then click Build & Flash again."
                    else:
                        hint = f"Hold BOOT while tapping RESET on your {board['name']} and try again."
                    self._set_state("error", 0, f"Flash failed (exit {rc}). {hint}", status_cb)
            except Exception as e:
                if log_cb:
                    log_cb(f"ERROR: {e}")
                self._set_state("error", 0, f"Flash error: {e}", status_cb)
            finally:
                with self._lock:
                    self.busy = False
                if status_cb:
                    status_cb(self.get_status())

        threading.Thread(target=worker, daemon=True).start()
        return True, f"Started flashing {board['name']} ({port or 'BOOTSEL'})"
