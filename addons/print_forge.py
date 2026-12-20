"""
Zandeck Add-On: Print Forge (Klipper / Moonraker 3D Printer Control)
Drop this file into your Zandeck `addons/` folder and click "Reload Folder".

Connects directly to Klipper 3D printers over your local network via Moonraker
(default port 7125, Mainsail / Fluidd). Includes circular SVG print progress
rings with ETR, live extruder & bed temperature gauges, Moonraker webcam
snapshots (single or 2x2 split tile), Klipper macro runner, preheat presets,
and double-press safety guards for Cancel Print & Emergency Stop (M112).

Uses only stdlib/bundled packages - uses Python stdlib + `requests` (optional
`PIL` enables 2x2 multi-key webcam splitting and downscaling).
"""

import base64
import io
import ipaddress
import json
import math
import os
import re
import socket
import threading
import time
import urllib.parse
from xml.sax.saxutils import escape as _xml_escape

try:
    import requests
except ImportError:
    requests = None

try:
    from PIL import Image as _PILImage
except ImportError:
    _PILImage = None


# CUSTOM PRINT FORGE SVGs (32x32, Klipper forge-orange aesthetic)
_SVG_PRINTER = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<rect x="5" y="6" width="22" height="20" rx="3" fill="rgba(249,115,22,0.16)" stroke="#f3e5d8" stroke-width="2"/>'
    '<path d="M9 12h14M16 12v5l-2 2h4l-2-2" fill="none" stroke="#f97316" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>'
    '<path d="M9 22h14" stroke="#f3e5d8" stroke-width="2.2" stroke-linecap="round"/>'
    '</svg>'
)

_SVG_TEMP = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<path d="M16 6a3 3 0 0 0-3 3v8.2a5.2 5.2 0 1 0 6 0V9a3 3 0 0 0-3-3Z" '
    'fill="rgba(249,115,22,0.18)" stroke="#f3e5d8" stroke-width="2"/>'
    '<circle cx="16" cy="21" r="2.6" fill="#f97316"/>'
    '<path d="M16 13v7" stroke="#f97316" stroke-width="2.2" stroke-linecap="round"/>'
    '</svg>'
)

_SVG_CAM = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<rect x="4" y="8" width="24" height="16" rx="3.5" fill="rgba(249,115,22,0.16)" stroke="#f3e5d8" stroke-width="2"/>'
    '<circle cx="16" cy="16" r="4.5" fill="none" stroke="#f97316" stroke-width="2.2"/>'
    '<circle cx="16" cy="16" r="1.6" fill="#f3e5d8"/>'
    '</svg>'
)

_SVG_MACRO = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<rect x="5" y="6" width="22" height="20" rx="4" fill="rgba(249,115,22,0.16)" stroke="#f3e5d8" stroke-width="2"/>'
    '<path d="M10 13l4 3-4 3M16 19h6" fill="none" stroke="#f97316" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>'
    '</svg>'
)

_SVG_STOP = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<polygon points="11,5 21,5 27,11 27,21 21,27 11,27 5,21 5,11" fill="rgba(239,68,68,0.22)" stroke="#ef4444" stroke-width="2"/>'
    '<path d="M12 12l8 8M20 12l-8 8" stroke="#f3e5d8" stroke-width="2.4" stroke-linecap="round"/>'
    '</svg>'
)

_SVG_PLAY = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<circle cx="16" cy="16" r="11" fill="rgba(249,115,22,0.16)" stroke="#f3e5d8" stroke-width="2"/>'
    '<path d="M13 11l8.5 5-8.5 5V11Z" fill="#f97316"/>'
    '</svg>'
)


# Add-on manifest
ADDON = {
    "id": "print_forge",
    "name": "Print Forge",
    "version": "1.0.0",
    "author": "Zandeck",
    "description": (
        "Control and monitor Klipper 3D printers via Moonraker: live circular progress rings "
        "with ETR, nozzle/bed temps, webcam tiles, Klipper macros, preheats, and guarded stops."
    ),
    "color": "#f97316",
    "icons": {
        "printer": _SVG_PRINTER,
        "temp": _SVG_TEMP,
        "cam": _SVG_CAM,
        "macro": _SVG_MACRO,
        "stop": _SVG_STOP,
        "play": _SVG_PLAY,
    },
    "setup": [
        {
            "id": "add_printer",
            "title": "1. Connect Klipper Printer (Moonraker)",
            "description": (
                "Enter your printer's Moonraker URL (usually http://printer-ip:7125 or Mainsail/Fluidd URL). "
                "Automatically syncs your Klipper macros and webcam URL."
            ),
            "fields": [
                {
                    "name": "printer_name",
                    "label": "Printer Name",
                    "type": "text",
                    "default": "Voron 2.4",
                    "placeholder": "e.g. Voron 2.4 or Ender 3 Klipper",
                },
                {
                    "name": "base_url",
                    "label": "Moonraker URL",
                    "type": "text",
                    "default": "",
                    "placeholder": "http://192.168.1.80:7125",
                },
                {
                    "name": "api_key",
                    "label": "Moonraker API Key (Optional)",
                    "type": "text",
                    "default": "",
                    "placeholder": "Leave blank if trusted LAN IP",
                },
                {
                    "name": "webcam_url",
                    "label": "Webcam Snapshot URL (Optional Override)",
                    "type": "text",
                    "default": "",
                    "placeholder": "Auto-detected from Moonraker if blank",
                },
            ],
            "buttons": [
                {"id": "connect_printer", "label": "Connect & Sync Macros", "variant": "primary"},
            ],
        },
        {
            "id": "manage_printers",
            "title": "2. Manage Saved Printers",
            "description": "Re-sync macros/webcams or remove a printer.",
            "fields": [
                {
                    "name": "printer_id",
                    "label": "Saved Printer",
                    "type": "dynamic_select",
                    "source": "printers",
                    "default": "",
                }
            ],
            "buttons": [
                {"id": "sync_printer", "label": "Re-Sync Macros", "variant": "primary"},
                {"id": "remove_printer", "label": "Remove Printer", "variant": "secondary"},
            ],
        },
    ],
    "actions": [
        {
            "id": "print_job",
            "label": "Print Control",
            "description": "Pause, Resume, Toggle Pause/Resume, or Cancel (double-press guarded) active print.",
            "icon": "play",
            "fields": [
                {
                    "name": "printer_id",
                    "label": "Printer",
                    "type": "dynamic_select",
                    "source": "printers",
                    "default": "",
                },
                {
                    "name": "operation",
                    "label": "Print Action",
                    "type": "select",
                    "default": "toggle_pause",
                    "options": [
                        {"value": "toggle_pause", "label": "Toggle Pause / Resume"},
                        {"value": "pause", "label": "Pause Print"},
                        {"value": "resume", "label": "Resume Print"},
                        {"value": "cancel", "label": "Cancel Print (Guarded)"},
                    ],
                },
                {
                    "name": "safety_guard",
                    "label": "Safety Guard (Double-press within 5s for Cancel)",
                    "type": "checkbox",
                    "default": True,
                },
            ],
        },
        {
            "id": "run_macro",
            "label": "Klipper Macro",
            "description": "Run a synced Klipper G-code macro or quick printer command (e.g. G28, BED_MESH_CALIBRATE).",
            "icon": "macro",
            "fields": [
                {
                    "name": "printer_id",
                    "label": "Printer",
                    "type": "dynamic_select",
                    "source": "printers",
                    "default": "",
                },
                {
                    "name": "macro_name",
                    "label": "Synced Macro",
                    "type": "dynamic_select",
                    "source": "macros",
                    "default": "G28",
                },
                {
                    "name": "custom_gcode",
                    "label": "Or Custom Single-Line G-Code",
                    "type": "text",
                    "default": "",
                    "placeholder": "Overrides dropdown if set (e.g. G28)",
                },
            ],
        },
        {
            "id": "set_temps",
            "label": "Preheat / Cool",
            "description": "Set nozzle & bed temperatures with one-tap material presets or exact values.",
            "icon": "temp",
            "fields": [
                {
                    "name": "printer_id",
                    "label": "Printer",
                    "type": "dynamic_select",
                    "source": "printers",
                    "default": "",
                },
                {
                    "name": "preset",
                    "label": "Material Preset",
                    "type": "select",
                    "default": "pla",
                    "options": [
                        {"value": "pla", "label": "PLA (210°C / 60°C)"},
                        {"value": "petg", "label": "PETG (240°C / 80°C)"},
                        {"value": "abs", "label": "ABS / ASA (255°C / 105°C)"},
                        {"value": "cooldown", "label": "Cooldown (0°C / 0°C)"},
                        {"value": "custom", "label": "Custom Temps Below"},
                    ],
                },
                {
                    "name": "nozzle_c",
                    "label": "Custom Nozzle (°C)",
                    "type": "number",
                    "default": 210,
                    "min": 0,
                    "max": 320,
                },
                {
                    "name": "bed_c",
                    "label": "Custom Bed (°C)",
                    "type": "number",
                    "default": 60,
                    "min": 0,
                    "max": 130,
                },
            ],
        },
        {
            "id": "emergency_stop",
            "label": "E-Stop (M112)",
            "description": "Trigger Klipper Emergency Stop immediately (double-press guarded by default).",
            "icon": "stop",
            "fields": [
                {
                    "name": "printer_id",
                    "label": "Printer",
                    "type": "dynamic_select",
                    "source": "printers",
                    "default": "",
                },
                {
                    "name": "safety_guard",
                    "label": "Require double-press within 5s",
                    "type": "checkbox",
                    "default": True,
                },
            ],
        },
    ],
    "widgets": [
        {
            "id": "progress_ring",
            "label": "Print Progress",
            "description": "Live circular SVG progress ring with completion %, ETR, and state-colored ring.",
            "icon": "printer",
            "interval": 5,
            "fields": [
                {
                    "name": "printer_id",
                    "label": "Printer",
                    "type": "dynamic_select",
                    "source": "printers",
                    "default": "",
                }
            ],
        },
        {
            "id": "temps_tile",
            "label": "Printer Temps",
            "description": "Live nozzle & heated bed temperature bars with current/target °C.",
            "icon": "temp",
            "interval": 5,
            "fields": [
                {
                    "name": "printer_id",
                    "label": "Printer",
                    "type": "dynamic_select",
                    "source": "printers",
                    "default": "",
                }
            ],
        },
        {
            "id": "webcam_tile",
            "label": "Printer Webcam",
            "description": "Live Moonraker camera snapshot on 1 key or cropped into a 2x2 multi-key grid.",
            "icon": "cam",
            "interval": 4,
            "fields": [
                {
                    "name": "printer_id",
                    "label": "Printer",
                    "type": "dynamic_select",
                    "source": "printers",
                    "default": "",
                },
                {
                    "name": "crop_quadrant",
                    "label": "Tile Crop Mode",
                    "type": "select",
                    "default": "full",
                    "options": [
                        {"value": "full", "label": "Full Camera Frame (1x1)"},
                        {"value": "tl", "label": "2x2 Grid - Top Left"},
                        {"value": "tr", "label": "2x2 Grid - Top Right"},
                        {"value": "bl", "label": "2x2 Grid - Bottom Left"},
                        {"value": "br", "label": "2x2 Grid - Bottom Right"},
                    ],
                },
            ],
        },
        {
            "id": "print_strip",
            "label": "Print Telemetry Strip",
            "description": "Wide multi-slot bar showing Print Progress + ETR, Extruder Temp, and Bed Temp side-by-side. Tap to Pause/Resume!",
            "icon": "printer",
            "interval": 5,
            "fields": [
                {
                    "name": "printer_id",
                    "label": "Printer",
                    "type": "dynamic_select",
                    "source": "printers",
                    "default": "",
                },
                {
                    "name": "span",
                    "label": "Strip Width",
                    "type": "select",
                    "default": "3",
                    "options": [
                        {"value": "2", "label": "2 Keys Wide"},
                        {"value": "3", "label": "3 Keys Wide"},
                        {"value": "4", "label": "4 Keys Wide"},
                    ],
                },
            ],
        },
    ],
    "example_boards": [
        {
            "id": "print_forge_klipper",
            "name": "Print Forge Klipper Deck",
            "description": "Live progress ring, nozzle/bed temps, webcam preview, filament preheat presets, E-Stop, and 4-key Print Strip.",
            "slots": {
                "1": {"label": "Progress", "type": "addon_widget", "color": "", "data": {"addon_id": "print_forge", "widget_id": "progress_ring", "params": {"printer_id": ""}}},
                "2": {"label": "Temps", "type": "addon_widget", "color": "", "data": {"addon_id": "print_forge", "widget_id": "temps_tile", "params": {"printer_id": ""}}},
                "3": {"label": "Webcam", "type": "addon_widget", "color": "", "data": {"addon_id": "print_forge", "widget_id": "webcam_tile", "params": {"printer_id": "", "crop_quadrant": "full"}}},
                "4": {"label": "Pause/Play", "type": "addon", "color": "", "icon": "media", "data": {"addon_id": "print_forge", "action_id": "print_job", "params": {"printer_id": "", "operation": "toggle_pause", "safety_guard": True}}},
                "5": {"label": "E-STOP", "type": "addon", "color": "#991b1b", "icon": "power", "data": {"addon_id": "print_forge", "action_id": "emergency_stop", "params": {"printer_id": "", "safety_guard": True}}},
                "6": {"label": "PLA Heat", "type": "addon", "color": "", "icon": "gpu", "data": {"addon_id": "print_forge", "action_id": "set_temps", "params": {"printer_id": "", "preset": "pla", "nozzle_c": 210, "bed_c": 60}}},
                "7": {"label": "PETG Heat", "type": "addon", "color": "", "icon": "gpu", "data": {"addon_id": "print_forge", "action_id": "set_temps", "params": {"printer_id": "", "preset": "petg", "nozzle_c": 240, "bed_c": 80}}},
                "8": {"label": "Cooldown", "type": "addon", "color": "", "icon": "power", "data": {"addon_id": "print_forge", "action_id": "set_temps", "params": {"printer_id": "", "preset": "cooldown", "nozzle_c": 0, "bed_c": 0}}},
                "9": {"label": "Home G28", "type": "addon", "color": "", "icon": "window", "data": {"addon_id": "print_forge", "action_id": "run_macro", "params": {"printer_id": "", "macro_name": "G28", "custom_gcode": ""}}},
                "11": {"label": "Print Strip", "type": "addon_widget", "color": "", "col_span": 4, "data": {"addon_id": "print_forge", "widget_id": "print_strip", "params": {"printer_id": "", "span": "4"}}},
                "15": {"label": "Next Deck", "type": "switch_profile", "color": "", "icon": "swap", "data": {"profile_id": "_next"}},
            },
        },
    ],
}


# State, validation & moonraker client
_STATE_LOCK = threading.RLock()
_UNLOADED = False
_DATA_DIR = ""
_PRINTERS: dict = {}
_GUARD_ARMED: dict = {}
_GUARD_TIMERS: dict = {}
_SAFE_ID_RE = re.compile(r"^[a-z0-9_]{1,48}$")
_SAFE_GCODE_RE = re.compile(r"^[A-Za-z0-9_ =.,:+-]{1,120}$")

_DEFAULT_MACROS = [
    {"value": "G28", "label": "G28 (Home All Axes)"},
    {"value": "BED_MESH_CALIBRATE", "label": "BED_MESH_CALIBRATE"},
    {"value": "QUAD_GANTRY_LEVEL", "label": "QUAD_GANTRY_LEVEL"},
    {"value": "LOAD_FILAMENT", "label": "LOAD_FILAMENT"},
    {"value": "UNLOAD_FILAMENT", "label": "UNLOAD_FILAMENT"},
    {"value": "CLEAN_NOZZLE", "label": "CLEAN_NOZZLE"},
    {"value": "M84", "label": "M84 (Disable Steppers)"},
]


def _ensure_data_dir(ctx: dict | None = None) -> str:
    global _DATA_DIR
    if ctx and ctx.get("data_dir"):
        _DATA_DIR = str(ctx["data_dir"])
    elif not _DATA_DIR:
        _DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".data", "print_forge")
    os.makedirs(_DATA_DIR, exist_ok=True)
    return _DATA_DIR


def _printers_file() -> str:
    return os.path.join(_ensure_data_dir(), "printers.json")


def _slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")[:36]
    return s or f"printer_{int(time.time()) % 100000}"


def _validate_url(raw_url: str, default_port: int | None = None) -> tuple[str, str]:
    s = str(raw_url or "").strip().rstrip("/")
    if not s:
        return "", "Enter a Moonraker URL (e.g. http://192.168.1.80:7125)."
    if "://" not in s:
        if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:(?!\d)", s):
            return "", "Only http:// and https:// URLs are allowed."
        s = "http://" + s
    try:
        parsed = urllib.parse.urlparse(s)
        _ = parsed.port
    except Exception:
        return "", "Invalid URL format."
    if parsed.scheme not in ("http", "https"):
        return "", "Only http:// and https:// URLs are allowed."
    if parsed.username or parsed.password:
        return "", "Do not put credentials inside the URL."
    host = (parsed.hostname or "").strip()
    if not host or any(c in host for c in ("/", "\\", " ", "@", "(", ")")):
        return "", "Invalid printer hostname or IP."
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_link_local or ip.is_multicast or ip.is_unspecified:
            return "", "Link-local and multicast addresses are not allowed."
    except ValueError:
        try:
            rip = ipaddress.ip_address(socket.gethostbyname(host))
            if rip.is_link_local or rip.is_multicast:
                return "", "Hostname resolves to a blocked link-local address."
        except Exception:
            pass
    netloc = parsed.netloc
    if default_port and parsed.port is None and ":" not in host:
        netloc = f"{host}:{default_port}"
    return f"{parsed.scheme}://{netloc}{parsed.path}".rstrip("/"), ""


def _load_printers():
    path = _printers_file()
    if not os.path.isfile(path):
        return
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        if not isinstance(raw, dict):
            return
        loaded = {}
        for pid, rec in raw.items():
            if not isinstance(rec, dict) or not _SAFE_ID_RE.match(str(pid)):
                continue
            url, err = _validate_url(rec.get("base_url", ""))
            if err:
                continue
            loaded[str(pid)] = {
                "id": str(pid),
                "name": str(rec.get("name") or pid)[:40],
                "base_url": url,
                "api_key": str(rec.get("api_key") or "")[:200],
                "webcam_url": str(rec.get("webcam_url") or "")[:300],
                "macros": rec.get("macros") if isinstance(rec.get("macros"), list) else [],
            }
        with _STATE_LOCK:
            _PRINTERS.clear()
            _PRINTERS.update(loaded)
    except Exception:
        pass


def _save_printers():
    path = _printers_file()
    with _STATE_LOCK:
        payload = dict(_PRINTERS)
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, path)
    except Exception:
        pass


def _mr_headers(printer: dict) -> dict:
    h = {"Accept": "application/json"}
    if printer.get("api_key"):
        h["X-Api-Key"] = printer["api_key"]
    return h


def _mr_get(printer: dict, path: str, timeout: float = 3.5) -> tuple[dict | None, str]:
    if requests is None:
        return None, "Python 'requests' package is required."
    try:
        r = requests.get(f"{printer['base_url']}/{path.lstrip('/')}", headers=_mr_headers(printer), timeout=timeout)
        if r.status_code >= 400:
            return None, f"HTTP {r.status_code}"
        return r.json(), ""
    except Exception as exc:
        return None, str(exc)[:120]


def _mr_post(printer: dict, path: str, json_body: dict | None = None, timeout: float = 4.0) -> tuple[dict | None, str]:
    if requests is None:
        return None, "Python 'requests' package is required."
    try:
        r = requests.post(
            f"{printer['base_url']}/{path.lstrip('/')}",
            headers=_mr_headers(printer),
            json=json_body,
            timeout=timeout,
        )
        if r.status_code >= 400:
            return None, f"HTTP {r.status_code}"
        try:
            return r.json(), ""
        except Exception:
            return {"ok": True}, ""
    except Exception as exc:
        return None, str(exc)[:120]


def _sync_printer(printer: dict) -> tuple[bool, str]:
    data, err = _mr_get(printer, "printer/objects/list")
    if err or not isinstance(data, dict):
        return False, f"Could not reach Moonraker at {printer['base_url']}: {err}"
    objs = (data.get("result") or {}).get("objects") or []
    macros = []
    for o in objs:
        s = str(o)
        if s.startswith("gcode_macro "):
            mname = s.split(" ", 1)[1].strip()
            if mname and not mname.startswith("_") and _SAFE_GCODE_RE.match(mname):
                macros.append(mname)
    printer["macros"] = sorted(set(macros))[:80]

    # Auto-detect webcam snapshot URL if not manually overridden
    if not printer.get("webcam_url"):
        cams, cam_err = _mr_get(printer, "server/webcams/list")
        if not cam_err and isinstance(cams, dict):
            clist = (cams.get("result") or {}).get("webcams") or []
            if clist and isinstance(clist[0], dict):
                snap = str(clist[0].get("snapshot_url") or "").strip()
                if snap.startswith("/"):
                    parsed = urllib.parse.urlparse(printer["base_url"])
                    host = parsed.hostname or ""
                    host_fmt = f"[{host}]" if ":" in host else host
                    netloc = parsed.netloc if (parsed.port and parsed.port != 7125) else host_fmt
                    snap = f"{parsed.scheme}://{netloc}{snap}"
                if snap:
                    clean_cam, c_err = _validate_url(snap)
                    if not c_err:
                        printer["webcam_url"] = clean_cam

    return True, f"Connected to {printer['name']} - synced {len(printer['macros'])} Klipper macro(s)."


def _resolve_printer(printer_id: str) -> dict | None:
    with _STATE_LOCK:
        if not _PRINTERS:
            _load_printers()
        if printer_id and printer_id in _PRINTERS:
            return dict(_PRINTERS[printer_id])
        if _PRINTERS:
            return dict(next(iter(_PRINTERS.values())))
    return None


def _fmt_etr(seconds: float) -> str:
    sec = max(0, int(seconds))
    h, rem = divmod(sec, 3600)
    m, _ = divmod(rem, 60)
    if h > 0:
        return f"{h}h{m:02d}m"
    return f"{m}m"


def _render_progress_ring_svg(pct: float, state: str, etr: str, theme: dict | None = None) -> str:
    clamped = max(0.0, min(100.0, float(pct)))
    st = (state or "standby").lower()
    t = theme if isinstance(theme, dict) else {}
    default_bg = t.get("panel") or "#141118"
    border_col = t.get("border") or "rgba(255,255,255,0.12)"
    txt_col = t.get("text") or "#f8fafc"
    sub_col = t.get("muted") or "#cbd5e1"
    ring_colors = {
        "printing": ("#22c55e", "#052e16"),
        "paused": ("#f59e0b", "#451a03"),
        "complete": ("#38bdf8", "#082f49"),
        "error": ("#ef4444", "#450a0a"),
    }
    ring_col, bg_col = ring_colors.get(st, (t.get("accent") or "#64748b", default_bg))
    if st in ring_colors:
        txt_col, sub_col = "#f8fafc", "#cbd5e1"
    r = 26.0
    if clamped >= 99.5:
        arc_el = f'<circle cx="36" cy="36" r="{r}" fill="none" stroke="{ring_col}" stroke-width="5.5"/>'
    elif clamped > 0.5:
        steps = max(3, int(round(40 * clamped / 100.0)))
        sweep = 2.0 * math.pi * (clamped / 100.0)
        pts = []
        for idx in range(steps + 1):
            ang = -math.pi / 2.0 + sweep * (idx / steps)
            pts.append(f"{36.0 + r * math.cos(ang):.2f},{36.0 + r * math.sin(ang):.2f}")
        arc_el = (
            f'<polyline points="{" ".join(pts)}" fill="none" stroke="{ring_col}" '
            'stroke-width="5.5" stroke-linecap="round" stroke-linejoin="round"/>'
        )
    else:
        arc_el = ""
    center_top = f"{int(round(clamped))}%" if st in ("printing", "paused", "complete") else st[:7].title()
    sub = etr if (st == "printing" and etr) else st[:9].title()
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 72 72">'
        f'<rect x="2" y="2" width="68" height="68" rx="12" fill="{bg_col}" stroke="{border_col}" stroke-width="2"/>'
        f'<circle cx="36" cy="36" r="{r}" fill="none" stroke="{border_col}" stroke-width="5.5"/>'
        f'{arc_el}'
        f'<text x="36" y="35" text-anchor="middle" fill="{txt_col}" font-family="sans-serif" font-size="14" font-weight="800">{_xml_escape(center_top)}</text>'
        f'<text x="36" y="48" text-anchor="middle" fill="{sub_col}" font-family="sans-serif" font-size="8.5" font-weight="600">{_xml_escape(sub)}</text>'
        '</svg>'
    )
    return "data:image/svg+xml;utf8," + urllib.parse.quote(svg, safe="")


def _render_temps_svg(nozzle: float, nozzle_t: float, bed: float, bed_t: float, theme: dict | None = None) -> str:
    t = theme if isinstance(theme, dict) else {}
    bg = t.get("panel") or "#141118"
    border = t.get("border") or "rgba(255,255,255,0.12)"
    n_pct = min(100.0, (nozzle / max(260.0, nozzle_t or 260.0)) * 100.0)
    b_pct = min(100.0, (bed / max(110.0, bed_t or 110.0)) * 100.0)
    n_w = round((n_pct / 100.0) * 54.0, 1)
    b_w = round((b_pct / 100.0) * 54.0, 1)
    n_lbl = f"E {int(round(nozzle))}/{int(round(nozzle_t))}C"
    b_lbl = f"B {int(round(bed))}/{int(round(bed_t))}C"
    n_bar = f'<rect x="9" y="24" width="{n_w}" height="7" rx="3.5" fill="#f97316"/>' if n_w > 0.5 else ""
    b_bar = f'<rect x="9" y="52" width="{b_w}" height="7" rx="3.5" fill="#38bdf8"/>' if b_w > 0.5 else ""
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 72 72">'
        f'<rect x="2" y="2" width="68" height="68" rx="12" fill="{bg}" stroke="{border}" stroke-width="2"/>'
        f'<text x="36" y="19" text-anchor="middle" fill="#f97316" font-family="sans-serif" font-size="10.5" font-weight="700">{_xml_escape(n_lbl)}</text>'
        f'<rect x="9" y="24" width="54" height="7" rx="3.5" fill="{border}"/>'
        f'{n_bar}'
        f'<text x="36" y="47" text-anchor="middle" fill="#38bdf8" font-family="sans-serif" font-size="10.5" font-weight="700">{_xml_escape(b_lbl)}</text>'
        f'<rect x="9" y="52" width="54" height="7" rx="3.5" fill="{border}"/>'
        f'{b_bar}'
        '</svg>'
    )
    return "data:image/svg+xml;utf8," + urllib.parse.quote(svg, safe="")


def _render_print_strip_svg(name: str, state: str, pct: float, etr: str, nozzle: float, nozzle_t: float, bed: float, bed_t: float, span: int, theme: dict | None = None) -> str:
    t = theme if isinstance(theme, dict) else {}
    border = t.get("border") or "rgba(255,255,255,0.16)"
    txt = t.get("text") or "#f8fafc"
    sub = t.get("muted") or "#cbd5e1"
    accent = t.get("accent") or "#22c55e"
    seg_w = 86.0
    total_w = seg_w * span
    h = 94.0
    st = (state or "standby").lower()
    st_col = "#22c55e" if st == "printing" else ("#f59e0b" if st == "paused" else ("#ef4444" if st == "error" else accent))
    items = [
        (f"{name[:10]}", f"{int(round(pct))}%", pct, st_col),
        ("Extruder", f"{int(round(nozzle))}/{int(round(nozzle_t))}C", min(100.0, (nozzle / max(260.0, nozzle_t or 260.0)) * 100.0), "#f97316"),
        ("Bed Temp", f"{int(round(bed))}/{int(round(bed_t))}C", min(100.0, (bed / max(110.0, bed_t or 110.0)) * 100.0), "#38bdf8"),
        ("Remaining", etr or st.title()[:7], pct, accent),
    ][:span]
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total_w:.0f} {h:.0f}" preserveAspectRatio="none">',
    ]
    for i, (lbl, val, bar_pct, col) in enumerate(items):
        x0 = i * seg_w
        if i > 0:
            parts.append(f'<line x1="{x0:.1f}" y1="12" x2="{x0:.1f}" y2="{h - 12:.1f}" stroke="{border}" stroke-width="1"/>')
        bw = seg_w - 14.0
        fw = round((max(0.0, min(100.0, bar_pct)) / 100.0) * bw, 1)
        val_sz = "15" if len(val) >= 6 else ("17" if len(val) >= 5 else "19.5")
        parts.append(f'<text x="{x0 + 7:.1f}" y="22" fill="{sub}" font-family="Segoe UI, sans-serif" font-size="12" font-weight="700">{_xml_escape(lbl[:11])}</text>')
        parts.append(f'<text x="{x0 + seg_w - 7:.1f}" y="53" text-anchor="end" fill="{txt}" font-family="Segoe UI, sans-serif" font-size="{val_sz}" font-weight="800">{_xml_escape(val)}</text>')
        parts.append(f'<rect x="{x0 + 7:.1f}" y="72" width="{bw:.1f}" height="10" rx="5" fill="{border}"/>')
        if fw > 0.5:
            parts.append(f'<rect x="{x0 + 7:.1f}" y="72" width="{fw:.1f}" height="10" rx="5" fill="{col}"/>')
    parts.append("</svg>")
    return "data:image/svg+xml;utf8," + urllib.parse.quote("".join(parts), safe="")


# Lifecycle, dynamic options & setup commands
def on_load(ctx: dict):
    global _UNLOADED
    _UNLOADED = False
    _ensure_data_dir(ctx)
    _load_printers()


_CAM_CACHE: dict = {}      # (printer_id, quad) -> {"uri": str, "ts": float}
_CAM_INFLIGHT: set = set()


def on_unload():
    global _UNLOADED
    _UNLOADED = True
    with _STATE_LOCK:
        timers = list(_GUARD_TIMERS.values())
        _GUARD_TIMERS.clear()
        _GUARD_ARMED.clear()
        _CAM_CACHE.clear()
        _CAM_INFLIGHT.clear()
    for t in timers:
        try:
            t.cancel()
        except Exception:
            pass


def get_options(source: str) -> list:
    with _STATE_LOCK:
        if not _PRINTERS:
            _load_printers()
        printers = list(_PRINTERS.values())

    if source == "printers":
        if not printers:
            return [{"value": "", "label": "No Klipper printers saved - add one in Setup"}]
        return [{"value": p["id"], "label": f"{p['name']} ({p['base_url']})"} for p in printers]

    if source == "macros":
        multi = len(printers) > 1
        seen = set()
        opts = []
        for p in printers:
            for m in p.get("macros") or []:
                scoped_val = f"{p['id']}::{m}" if multi else m
                scoped_lbl = f"[{p['name']}] {m}" if multi else m
                if scoped_val not in seen:
                    seen.add(scoped_val)
                    opts.append({"value": scoped_val, "label": scoped_lbl})
        for d in _DEFAULT_MACROS:
            if d["value"] not in seen:
                opts.append(d)
        return opts

    return []


def handle_command(command_id: str, payload: dict, ctx: dict) -> dict:
    _ensure_data_dir(ctx)
    _load_printers()
    log = ctx.get("log", print)

    if command_id == "connect_printer":
        name = str(payload.get("printer_name") or "Klipper Printer").strip()[:40]
        url, err = _validate_url(payload.get("base_url", ""), default_port=7125)
        if err:
            return {"ok": False, "message": err, "refresh_options": False}
        cam_raw = str(payload.get("webcam_url") or "").strip()
        cam_url = ""
        if cam_raw:
            cam_url, c_err = _validate_url(cam_raw)
            if c_err:
                return {"ok": False, "message": f"Webcam URL invalid: {c_err}", "refresh_options": False}

        pid = _slugify(name)
        printer = {
            "id": pid,
            "name": name,
            "base_url": url,
            "api_key": str(payload.get("api_key") or "").strip()[:200],
            "webcam_url": cam_url,
            "macros": [],
        }
        ok, msg = _sync_printer(printer)
        if not ok:
            return {"ok": False, "message": msg, "refresh_options": False}
        with _STATE_LOCK:
            _PRINTERS[pid] = printer
        _save_printers()
        log(f"[Print Forge] {msg}")
        return {"ok": True, "message": msg, "refresh_options": True}

    if command_id == "sync_printer":
        p = _resolve_printer(str(payload.get("printer_id") or ""))
        if not p:
            return {"ok": False, "message": "Select a saved printer first.", "refresh_options": False}
        ok, msg = _sync_printer(p)
        if ok:
            with _STATE_LOCK:
                _PRINTERS[p["id"]] = p
            _save_printers()
        return {"ok": ok, "message": msg, "refresh_options": ok}

    if command_id == "remove_printer":
        pid = str(payload.get("printer_id") or "").strip()
        with _STATE_LOCK:
            removed = _PRINTERS.pop(pid, None)
            for k in [ck for ck in _CAM_CACHE if ck[0] == pid]:
                _CAM_CACHE.pop(k, None)
        _save_printers()
        if not removed:
            return {"ok": False, "message": "Printer not found.", "refresh_options": False}
        return {"ok": True, "message": f"Removed {removed['name']}.", "refresh_options": True}

    return {"ok": False, "message": f"Unknown command '{command_id}'", "refresh_options": False}


# Actions & live widgets
def _check_guard(key: str, label: str, ctx: dict, reset_label: str = "") -> bool:
    now = time.time()
    sid = ctx.get("slot_id")
    set_lbl = ctx.get("set_slot_label")
    with _STATE_LOCK:
        exp = _GUARD_ARMED.get(key, 0.0)
        if now <= exp:
            _GUARD_ARMED.pop(key, None)
            old_t = _GUARD_TIMERS.pop(key, None)
            if old_t is not None:
                try:
                    old_t.cancel()
                except Exception:
                    pass
            if sid and callable(set_lbl) and reset_label:
                set_lbl(sid, reset_label)
            return True
        arm_exp = now + 5.0
        _GUARD_ARMED[key] = arm_exp
    if sid and callable(set_lbl):
        set_lbl(sid, label)
        if reset_label:
            def _clear_arm(k=key, expected=arm_exp, s_id=sid, fn=set_lbl, r_lbl=reset_label):
                with _STATE_LOCK:
                    if _GUARD_ARMED.get(k) != expected:
                        return
                    _GUARD_ARMED.pop(k, None)
                    _GUARD_TIMERS.pop(k, None)
                try:
                    fn(s_id, r_lbl)
                except Exception:
                    pass
            tmr = threading.Timer(5.1, _clear_arm)
            tmr.daemon = True
            with _STATE_LOCK:
                old_t = _GUARD_TIMERS.pop(key, None)
                _GUARD_TIMERS[key] = tmr
            if old_t is not None:
                try:
                    old_t.cancel()
                except Exception:
                    pass
            tmr.start()
    return False


def execute(action_id: str, params: dict, ctx: dict):
    _ensure_data_dir(ctx)
    log = ctx.get("log", print)
    printer = _resolve_printer(str(params.get("printer_id") or ""))
    if not printer:
        log("[Print Forge] No Klipper printer configured yet. Open Print Forge Setup.")
        return

    if action_id == "emergency_stop":
        if bool(params.get("safety_guard", True)):
            gkey = f"estop::{printer['id']}::{ctx.get('slot_id', '')}"
            if not _check_guard(gkey, "Confirm\nE-STOP?!", ctx, reset_label="E-Stop"):
                log(f"[Print Forge] E-Stop armed for {printer['name']} - press again within 5s.")
                return
        _, err = _mr_post(printer, "printer/emergency_stop")
        log(f"[Print Forge] E-Stop {'sent' if not err else 'failed: ' + err} -> {printer['name']}")
        return

    if action_id == "print_job":
        op = str(params.get("operation") or "toggle_pause")
        if op == "cancel" and bool(params.get("safety_guard", True)):
            gkey = f"cancel::{printer['id']}::{ctx.get('slot_id', '')}"
            if not _check_guard(gkey, "Confirm\nCancel?", ctx, reset_label="Cancel"):
                log(f"[Print Forge] Cancel armed for {printer['name']} - press again within 5s.")
                return
        if op == "toggle_pause":
            st, st_err = _mr_get(printer, "printer/objects/query?print_stats")
            if st_err or not isinstance(st, dict):
                log(f"[Print Forge] Cannot toggle pause (printer unreachable: {st_err})")
                return
            cur = str((((st or {}).get("result") or {}).get("status") or {}).get("print_stats", {}).get("state", "")).lower()
            if cur == "paused":
                op = "resume"
            elif cur == "printing":
                op = "pause"
            else:
                log(f"[Print Forge] Printer '{printer['name']}' is '{cur or 'unknown'}' - nothing to pause/resume.")
                return
        ep_map = {
            "pause": "printer/print/pause",
            "resume": "printer/print/resume",
            "cancel": "printer/print/cancel",
        }
        ep = ep_map.get(op)
        if ep:
            _, err = _mr_post(printer, ep)
            log(f"[Print Forge] Print {op} {'OK' if not err else 'failed: ' + err} -> {printer['name']}")
        return

    if action_id == "run_macro":
        raw_macro = str(params.get("custom_gcode") or "").strip() or str(params.get("macro_name") or "").strip()
        target_printer = printer
        if "::" in raw_macro and not str(params.get("custom_gcode") or "").strip():
            scoped_pid, raw_macro = raw_macro.split("::", 1)
            if not str(params.get("printer_id") or "").strip():
                resolved_scoped = _resolve_printer(scoped_pid)
                if resolved_scoped:
                    target_printer = resolved_scoped
        script = raw_macro.strip()
        if not script or "\n" in script or "\r" in script or not _SAFE_GCODE_RE.match(script):
            log("[Print Forge] Invalid single-line macro/G-code command.")
            return
        _, err = _mr_post(target_printer, "printer/gcode/script", {"script": script})
        log(f"[Print Forge] G-code '{script}' {'sent' if not err else 'failed: ' + err}")
        return

    if action_id == "set_temps":
        preset = str(params.get("preset") or "pla")
        presets = {
            "pla": (210, 60),
            "petg": (240, 80),
            "abs": (255, 105),
            "cooldown": (0, 0),
        }
        if preset in presets:
            nozzle_c, bed_c = presets[preset]
        else:
            try:
                nozzle_c = max(0, min(320, int(float(params.get("nozzle_c") or 0))))
                bed_c = max(0, min(130, int(float(params.get("bed_c") or 0))))
            except (TypeError, ValueError):
                log("[Print Forge] Invalid nozzle or bed temperature value.")
                return
        _, err1 = _mr_post(printer, "printer/gcode/script", {"script": f"M104 S{nozzle_c}"})
        _, err2 = _mr_post(printer, "printer/gcode/script", {"script": f"M140 S{bed_c}"})
        err = err1 or err2
        log(f"[Print Forge] Temps -> Nozzle {nozzle_c}°C / Bed {bed_c}°C ({'OK' if not err else err})")


def _fetch_webcam_uri(printer: dict, quadrant: str = "full") -> str:
    cam_url = printer.get("webcam_url", "")
    if not cam_url or requests is None:
        return ""
    try:
        with requests.get(cam_url, timeout=2.5, stream=True, allow_redirects=False) as r:
            if r.status_code != 200:
                return ""
            chunks = []
            total = 0
            for chunk in r.iter_content(chunk_size=16384):
                if not chunk:
                    continue
                total += len(chunk)
                if total > 1_500_000:
                    return ""
                chunks.append(chunk)
            raw = b"".join(chunks)
            ctype = (r.headers.get("Content-Type") or "image/jpeg").split(";")[0].strip().lower()
        if not raw:
            return ""
        if _PILImage is not None:
            im = _PILImage.open(io.BytesIO(raw)).convert("RGB")
            w, h = im.size
            if quadrant == "tl":
                im = im.crop((0, 0, w // 2, h // 2))
            elif quadrant == "tr":
                im = im.crop((w // 2, 0, w, h // 2))
            elif quadrant == "bl":
                im = im.crop((0, h // 2, w // 2, h))
            elif quadrant == "br":
                im = im.crop((w // 2, h // 2, w, h))
            im.thumbnail((128, 128))
            buf = io.BytesIO()
            im.save(buf, format="JPEG", quality=78)
            return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
        if ctype in ("image/jpeg", "image/png", "image/webp") and len(raw) <= 350_000:
            return f"data:{ctype};base64," + base64.b64encode(raw).decode("ascii")
    except Exception:
        pass
    return ""


def _refresh_webcam_async(printer: dict, quad: str):
    key = (printer["id"], quad)
    try:
        uri = _fetch_webcam_uri(printer, quadrant=quad)
        if not _UNLOADED:
            with _STATE_LOCK:
                if printer["id"] in _PRINTERS:
                    _CAM_CACHE[key] = {"uri": uri, "ts": time.time()}
    finally:
        with _STATE_LOCK:
            _CAM_INFLIGHT.discard(key)


def poll_widget(widget_id: str, params: dict, ctx: dict):
    _ensure_data_dir(ctx)
    theme = ctx.get("theme") if isinstance(ctx, dict) else None
    printer = _resolve_printer(str(params.get("printer_id") or ""))
    if not printer:
        if widget_id == "print_strip":
            try:
                span = max(2, min(4, int(params.get("span") or 3)))
            except (TypeError, ValueError):
                span = 3
            uri = _render_print_strip_svg("Add Printer", "standby", 0.0, "Setup", 0.0, 0.0, 0.0, 0.0, span, theme=theme)
            return {"label": "", "image": uri, "color": "", "col_span": span}
        return {"label": "Add Printer\nin Setup", "color": ""}

    if widget_id == "webcam_tile":
        if not printer.get("webcam_url"):
            return {"label": f"No Cam\n{printer['name'][:11]}", "color": ""}
        quad = str(params.get("crop_quadrant") or "full")
        key = (printer["id"], quad)
        now = time.time()
        with _STATE_LOCK:
            cached = _CAM_CACHE.get(key)
            needs_refresh = (not cached or (now - cached["ts"]) >= 2.0) and key not in _CAM_INFLIGHT
            if needs_refresh:
                _CAM_INFLIGHT.add(key)
        if needs_refresh:
            threading.Thread(
                target=_refresh_webcam_async,
                args=(dict(printer), quad),
                name="zandeck-pf-cam",
                daemon=True,
            ).start()
        if cached and cached.get("uri"):
            return {"label": "", "image": cached["uri"], "color": ""}
        return {"label": f"Cam Live\n{printer['name'][:11]}", "color": ""}

    data, err = _mr_get(printer, "printer/objects/query?print_stats&display_status&extruder&heater_bed")
    if err or not isinstance(data, dict):
        if widget_id == "print_strip":
            try:
                span = max(2, min(4, int(params.get("span") or 3)))
            except (TypeError, ValueError):
                span = 3
            uri = _render_print_strip_svg(printer["name"], "error", 0.0, "Offline", 0.0, 0.0, 0.0, 0.0, span, theme=theme)
            return {"label": "", "image": uri, "color": "", "col_span": span}
        return {"label": f"Offline\n{printer['name'][:11]}", "color": "#334155"}

    status = (data.get("result") or {}).get("status") or {}
    pstats = status.get("print_stats") or {}
    dstat = status.get("display_status") or {}
    ext = status.get("extruder") or {}
    bed = status.get("heater_bed") or {}

    theme = ctx.get("theme") if isinstance(ctx, dict) else None

    if widget_id == "print_strip":
        try:
            span = max(2, min(4, int(params.get("span") or 3)))
        except (TypeError, ValueError):
            span = 3
        state = str(pstats.get("state") or "standby")
        prog = float(dstat.get("progress") or 0.0)
        dur = float(pstats.get("print_duration") or 0.0)
        etr = _fmt_etr((dur / prog) - dur) if prog > 0.01 and dur > 0 else ""
        uri = _render_print_strip_svg(
            printer["name"],
            state,
            prog * 100.0,
            etr,
            float(ext.get("temperature") or 0.0),
            float(ext.get("target") or 0.0),
            float(bed.get("temperature") or 0.0),
            float(bed.get("target") or 0.0),
            span,
            theme=theme,
        )
        return {"label": "", "image": uri, "color": "", "col_span": span}

    if widget_id == "progress_ring":
        state = str(pstats.get("state") or "standby")
        prog = float(dstat.get("progress") or 0.0)
        dur = float(pstats.get("print_duration") or 0.0)
        etr = _fmt_etr((dur / prog) - dur) if prog > 0.01 and dur > 0 else ""
        uri = _render_progress_ring_svg(prog * 100.0, state, etr, theme=theme)
        return {"label": "", "image": uri, "color": ""}

    if widget_id == "temps_tile":
        uri = _render_temps_svg(
            float(ext.get("temperature") or 0.0),
            float(ext.get("target") or 0.0),
            float(bed.get("temperature") or 0.0),
            float(bed.get("target") or 0.0),
            theme=theme,
        )
        return {"label": "", "image": uri, "color": ""}

    return {"label": printer["name"][:12]}


def on_widget_press(widget_id: str, params: dict, ctx: dict):
    if widget_id in ("progress_ring", "print_strip"):
        execute("print_job", {"printer_id": params.get("printer_id", ""), "operation": "toggle_pause"}, ctx)
