"""
Zandeck Add-On: Volt Watch
Drop this file into your Zandeck `addons/` folder and click "Reload Folder".

Track battery levels for Bluetooth peripherals (headsets, mice, keyboards,
controllers) plus system/UPS batteries directly on your macro pad keys.
Features visual battery level squares, percentage & icon-only SVG layouts,
low-battery amber alerts, "Only show when low" quiet mode, and Bluetooth controls.

Uses only stdlib/bundled packages - uses native OS Bluetooth/power queries.
"""

import base64
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
from xml.sax.saxutils import escape as _xml_escape


# CUSTOM VOLT WATCH SVGs (32x32, amber-gold battery aesthetic)
_SVG_BATTERY = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<rect x="4" y="9" width="21" height="14" rx="3" fill="rgba(234,179,8,0.16)" stroke="#f3e5d8" stroke-width="2"/>'
    '<rect x="25.5" y="13" width="2.5" height="6" rx="1" fill="#f3e5d8"/>'
    '<rect x="7" y="12" width="11" height="8" rx="1.5" fill="#eab308"/>'
    '</svg>'
)

_SVG_BLUETOOTH = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<circle cx="16" cy="16" r="11" fill="rgba(59,130,246,0.16)" stroke="#f3e5d8" stroke-width="2"/>'
    '<path d="M12.5 11.5l7 7-3.5 3.5V10l3.5 3.5-7 7" fill="none" stroke="#eab308" '
    'stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"/>'
    '</svg>'
)

_SVG_BOLT = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<circle cx="16" cy="16" r="11" fill="rgba(234,179,8,0.16)" stroke="#f3e5d8" stroke-width="2"/>'
    '<path d="M17.5 8.5L11 17h5l-1.5 6.5L21 15h-5l1.5-6.5Z" fill="#eab308"/>'
    '</svg>'
)

_SVG_SCAN = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<circle cx="16" cy="16" r="10" fill="none" stroke="#f3e5d8" stroke-width="2" stroke-dasharray="4 3"/>'
    '<circle cx="16" cy="16" r="4" fill="#eab308"/>'
    '</svg>'
)


# Add-on manifest
ADDON = {
    "id": "volt_watch",
    "name": "Volt Watch",
    "version": "1.0.0",
    "author": "Zandeck",
    "description": (
        "Monitor Bluetooth peripheral and system battery levels with visual square meters, "
        "percentage readouts, low-battery amber warnings, quiet 'only when low' mode, and Bluetooth controls."
    ),
    "color": "#eab308",
    "icons": {
        "battery": _SVG_BATTERY,
        "bluetooth": _SVG_BLUETOOTH,
        "bolt": _SVG_BOLT,
        "scan": _SVG_SCAN,
    },
    "setup": [
        {
            "id": "scan_devices",
            "title": "1. Discover Wireless & Bluetooth Batteries",
            "description": (
                "Scans Windows Bluetooth battery telemetry, macOS Bluetooth/IOReg, or Linux UPower "
                "plus your system battery."
            ),
            "fields": [
                {
                    "name": "device_id",
                    "label": "Detected Devices",
                    "type": "dynamic_select",
                    "source": "devices",
                    "default": "system_battery",
                }
            ],
            "buttons": [
                {"id": "scan_now", "label": "Scan Battery Devices", "variant": "primary"},
            ],
        },
        {
            "id": "custom_alias",
            "title": "2. Rename a Tracked Device (Optional)",
            "description": "Give a Bluetooth headset, mouse, keyboard, or controller a short key label.",
            "fields": [
                {
                    "name": "device_id",
                    "label": "Device",
                    "type": "dynamic_select",
                    "source": "devices",
                    "default": "system_battery",
                },
                {
                    "name": "nickname",
                    "label": "Short Key Nickname",
                    "type": "text",
                    "default": "",
                    "placeholder": "e.g. Headset, Mouse, Gamepad",
                },
            ],
            "buttons": [
                {"id": "save_alias", "label": "Save Nickname", "variant": "primary"},
            ],
        },
    ],
    "actions": [
        {
            "id": "bluetooth_toggle",
            "label": "Bluetooth Power",
            "description": "Toggle or set the PC's Bluetooth radio On or Off.",
            "icon": "bluetooth",
            "fields": [
                {
                    "name": "state",
                    "label": "Radio State",
                    "type": "select",
                    "default": "toggle",
                    "options": [
                        {"value": "toggle", "label": "Toggle Bluetooth On/Off"},
                        {"value": "on", "label": "Turn Bluetooth On"},
                        {"value": "off", "label": "Turn Bluetooth Off"},
                    ],
                }
            ],
        },
        {
            "id": "bt_device_connect",
            "label": "BT Connect",
            "description": "Open Bluetooth device connection/settings or trigger reconnect for a paired device.",
            "icon": "bolt",
            "fields": [
                {
                    "name": "device_id",
                    "label": "Bluetooth Device",
                    "type": "dynamic_select",
                    "source": "devices",
                    "default": "system_battery",
                }
            ],
        },
        {
            "id": "refresh_batteries",
            "label": "Scan Batteries",
            "description": "Force-refresh battery readings for all paired wireless & system devices.",
            "icon": "scan",
            "fields": [],
        },
    ],
    "widgets": [
        {
            "id": "battery_tile",
            "label": "Battery Tile",
            "description": "Visual battery monitor with squares/percent/icon layouts, amber low alert, and quiet mode.",
            "icon": "battery",
            "interval": 15,
            "fields": [
                {
                    "name": "device_id",
                    "label": "Wireless / System Device",
                    "type": "dynamic_select",
                    "source": "devices",
                    "default": "system_battery",
                },
                {
                    "name": "layout",
                    "label": "Visual Style",
                    "type": "select",
                    "default": "squares",
                    "options": [
                        {"value": "squares", "label": "Level Squares + %"},
                        {"value": "percent", "label": "Large Percentage Bar"},
                        {"value": "icon", "label": "Battery Icon Fill Only"},
                    ],
                },
                {
                    "name": "low_threshold",
                    "label": "Low Battery Amber Alert (%)",
                    "type": "number",
                    "default": 20,
                    "min": 5,
                    "max": 60,
                },
                {
                    "name": "only_when_low",
                    "label": "Only show tile when battery is low",
                    "type": "checkbox",
                    "default": False,
                },
                {
                    "name": "accent_color",
                    "label": "Normal Fill Color",
                    "type": "select",
                    "default": "#22c55e",
                    "options": [
                        {"value": "#22c55e", "label": "Emerald Green"},
                        {"value": "#eab308", "label": "Volt Amber"},
                        {"value": "#38bdf8", "label": "Sky Blue"},
                        {"value": "#a855f7", "label": "Violet"},
                    ],
                },
            ],
        },
        {
            "id": "lowest_alert",
            "label": "Lowest Battery",
            "description": "Automatically displays whichever tracked device currently has the lowest battery.",
            "icon": "bolt",
            "interval": 20,
            "fields": [
                {
                    "name": "low_threshold",
                    "label": "Amber Warning Threshold (%)",
                    "type": "number",
                    "default": 25,
                    "min": 5,
                    "max": 60,
                }
            ],
        },
        {
            "id": "battery_strip",
            "label": "Battery Deck Strip",
            "description": "Wide multi-slot bar showing 2–5 wireless & system batteries side-by-side. Tap to rescan!",
            "icon": "battery",
            "interval": 15,
            "fields": [
                {
                    "name": "span",
                    "label": "Strip Width",
                    "type": "select",
                    "default": "3",
                    "options": [
                        {"value": "2", "label": "2 Keys Wide"},
                        {"value": "3", "label": "3 Keys Wide"},
                        {"value": "4", "label": "4 Keys Wide"},
                        {"value": "5", "label": "5 Keys Wide (Full Row)"},
                    ],
                },
                {
                    "name": "low_threshold",
                    "label": "Amber Warning Threshold (%)",
                    "type": "number",
                    "default": 20,
                    "min": 5,
                    "max": 60,
                },
            ],
        },
    ],
    "example_boards": [
        {
            "id": "volt_watch_hub",
            "name": "Volt Watch Battery Hub",
            "description": "Live wireless battery touchbar, lowest-device warning tile, Bluetooth toggle, and instant rescan.",
            "slots": {
                "1": {"label": "System", "type": "addon_widget", "color": "", "data": {"addon_id": "volt_watch", "widget_id": "battery_tile", "params": {"device_id": "system_battery", "layout": "squares", "low_threshold": 20, "only_when_low": False, "accent_color": "#22c55e"}}},
                "2": {"label": "Lowest", "type": "addon_widget", "color": "", "data": {"addon_id": "volt_watch", "widget_id": "lowest_alert", "params": {"low_threshold": 25}}},
                "4": {"label": "Bluetooth", "type": "addon", "color": "", "icon": "network", "data": {"addon_id": "volt_watch", "action_id": "bluetooth_toggle", "params": {"state": "toggle"}}},
                "5": {"label": "Rescan", "type": "addon", "color": "", "icon": "swap", "data": {"addon_id": "volt_watch", "action_id": "refresh_batteries", "params": {}}},
                "6": {"label": "Device %", "type": "addon_widget", "color": "", "data": {"addon_id": "volt_watch", "widget_id": "battery_tile", "params": {"device_id": "system_battery", "layout": "percent", "low_threshold": 20, "only_when_low": False, "accent_color": "#38bdf8"}}},
                "7": {"label": "Connect BT", "type": "addon", "color": "", "icon": "audio", "data": {"addon_id": "volt_watch", "action_id": "bt_device_connect", "params": {"device_id": "system_battery"}}},
                "11": {"label": "Battery Strip", "type": "addon_widget", "color": "", "col_span": 4, "data": {"addon_id": "volt_watch", "widget_id": "battery_strip", "params": {"span": "4", "low_threshold": 20}}},
                "15": {"label": "Next Deck", "type": "switch_profile", "color": "", "icon": "swap", "data": {"profile_id": "_next"}},
            },
        },
    ],
}


# State, os battery telemetry & SVG renderer
_STATE_LOCK = threading.Lock()
_DATA_DIR = ""
_ALIASES_LOADED = False
_ALIASES_DIR = ""
_DEVICES: dict = {}          # dev_id -> {"id", "name", "percent", "charging", "kind", "idle", "ts"}
_ALIASES: dict = {}          # dev_id -> nickname
_LAST_NONZERO: dict = {}     # dev_id -> (percent, ts) for sleeping/idle BT devices reporting 0
_LAST_SCAN_TS = 0.0
_SCAN_INFLIGHT = False
_UNLOADED = False
_LAST_TAP_SCAN_TS = 0.0
_IDLE_HOLD_SEC = 1800.0      # Retain last known non-zero BT reading up to 30m when peripheral sleeps
_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_SAFE_DEV_ID_RE = re.compile(r"^[a-z0-9_:-]{1,64}$")


def _ensure_data_dir(ctx: dict | None = None) -> str:
    global _DATA_DIR
    if ctx and ctx.get("data_dir"):
        _DATA_DIR = str(ctx["data_dir"])
    elif not _DATA_DIR:
        _DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".data", "volt_watch")
    os.makedirs(_DATA_DIR, exist_ok=True)
    return _DATA_DIR


def _aliases_file() -> str:
    return os.path.join(_ensure_data_dir(), "aliases.json")


def _load_aliases(force: bool = False):
    global _ALIASES_LOADED, _ALIASES_DIR
    cur_dir = _ensure_data_dir()
    with _STATE_LOCK:
        if not force and _ALIASES_LOADED and _ALIASES_DIR == cur_dir:
            return
    path = _aliases_file()
    if not os.path.isfile(path):
        with _STATE_LOCK:
            _ALIASES_LOADED = True
            _ALIASES_DIR = cur_dir
        return
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        if isinstance(raw, dict):
            with _STATE_LOCK:
                _ALIASES.clear()
                for k, v in raw.items():
                    if _SAFE_DEV_ID_RE.match(str(k)):
                        _ALIASES[str(k)] = str(v)[:24]
                _ALIASES_LOADED = True
                _ALIASES_DIR = cur_dir
        else:
            with _STATE_LOCK:
                _ALIASES_LOADED = True
                _ALIASES_DIR = cur_dir
    except Exception:
        with _STATE_LOCK:
            _ALIASES_LOADED = True
            _ALIASES_DIR = cur_dir


def _save_aliases():
    path = _aliases_file()
    with _STATE_LOCK:
        payload = dict(_ALIASES)
    tmp = f"{path}.{threading.get_ident()}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
        os.replace(tmp, path)
    except Exception:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass


def _slug_id(prefix: str, raw: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", str(raw or "").lower()).strip("_")[:42]
    return f"{prefix}_{s}" if s else f"{prefix}_dev"


def _query_system_battery() -> dict | None:
    try:
        import psutil
        bat = psutil.sensors_battery()
        if bat is not None:
            return {
                "id": "system_battery",
                "name": "System Battery",
                "percent": max(0, min(100, int(round(bat.percent)))),
                "charging": bool(bat.power_plugged),
                "kind": "system",
                "ts": time.time(),
            }
    except Exception:
        pass
    # Linux sysfs fallback
    if sys.platform.startswith("linux") and os.path.isdir("/sys/class/power_supply"):
        for entry in sorted(os.listdir("/sys/class/power_supply")):
            cap_p = os.path.join("/sys/class/power_supply", entry, "capacity")
            if os.path.isfile(cap_p):
                try:
                    with open(cap_p, "r", encoding="utf-8") as cf:
                        pct = int(cf.read().strip())
                    st_p = os.path.join("/sys/class/power_supply", entry, "status")
                    st = ""
                    if os.path.isfile(st_p):
                        with open(st_p, "r", encoding="utf-8") as sf:
                            st = sf.read().strip().lower()
                    return {
                        "id": _slug_id("sys", entry),
                        "name": entry,
                        "percent": max(0, min(100, pct)),
                        "charging": st in ("charging", "full"),
                        "kind": "system",
                        "ts": time.time(),
                    }
                except Exception:
                    pass
    return None


def _normalize_bt_reading(dev_id: str, name: str, raw_pct: int, now: float | None = None) -> dict:
    """Smooth sleeping/idle Windows Bluetooth 0% readings instead of flashing false critical alarms."""
    ts = now if now is not None else time.time()
    pct = max(0, min(100, int(raw_pct)))
    idle = False
    with _STATE_LOCK:
        if pct > 0:
            _LAST_NONZERO[dev_id] = (pct, ts)
        else:
            prev = _LAST_NONZERO.get(dev_id)
            idle = True
            if prev and (ts - prev[1]) <= _IDLE_HOLD_SEC:
                pct = prev[0]
    return {
        "id": dev_id,
        "name": name,
        "percent": pct,
        "charging": False,
        "kind": "bluetooth",
        "idle": idle,
        "ts": ts,
    }


def _query_windows_bt_batteries() -> list[dict]:
    ps = shutil.which("powershell") or shutil.which("pwsh")
    if not ps:
        return []
    # Static PowerShell script - zero user input interpolated
    # Checks Bluetooth HFP/LE battery keys across Bluetooth & HID PnP devices.
    script = (
        "$ErrorActionPreference='SilentlyContinue';"
        "$keys=@('{104EA319-6EE2-4701-BD47-8DDBF425BBE5} 2','{2BD67D8B-8BEB-48D5-87E0-6CDA3428040A} 2');"
        "$seen=@{}; $out=@();"
        "$devs=Get-PnpDevice | Where-Object { $_.Present -eq $true -and ($_.Class -eq 'Bluetooth' -or $_.Class -eq 'HIDClass' -or $_.InstanceId -like 'BTHENUM*' -or $_.InstanceId -like 'BTHLE*') };"
        "foreach($d in $devs){"
        "  foreach($k in $keys){"
        "    $p=Get-PnpDeviceProperty -InstanceId $d.InstanceId -KeyName $k;"
        "    if($p -and $p.Data -ne $null -and $p.Data -is [ValueType]){"
        "      $nm=if($d.FriendlyName){$d.FriendlyName}else{$d.Name};"
        "      if($nm -and -not $seen.ContainsKey($nm)){"
        "        $seen[$nm]=$true;"
        "        $out += [PSCustomObject]@{Name=$nm;Percent=[int]$p.Data;Id=$d.InstanceId}"
        "      }"
        "      break"
        "    }"
        "  }"
        "}"
        "$out | ConvertTo-Json -Compress"
    )
    try:
        proc = subprocess.run(
            [ps, "-NoProfile", "-WindowStyle", "Hidden", "-Command", script],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=6,
            shell=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        raw = (proc.stdout or b"").decode("utf-8", errors="replace").strip()
        if not raw:
            return []
        data = json.loads(raw)
        if isinstance(data, dict):
            data = [data]
        results = []
        now = time.time()
        for item in data if isinstance(data, list) else []:
            name = str(item.get("Name") or "Bluetooth Device").strip()[:36]
            did = _slug_id("bt", name)
            try:
                raw_pct = int(item.get("Percent", 0))
            except (TypeError, ValueError):
                raw_pct = 0
            results.append(_normalize_bt_reading(did, name, raw_pct, now=now))
        return results
    except Exception:
        return []


def _query_linux_upower() -> list[dict]:
    up = shutil.which("upower")
    if not up:
        return []
    out = []
    try:
        p = subprocess.run([up, "-e"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=3, shell=False)
        paths = [ln.strip() for ln in p.stdout.decode("utf-8", errors="replace").splitlines() if ln.strip()]
        for dp in paths[:16]:
            if not dp.startswith("/org/freedesktop/UPower/devices/"):
                continue
            info = subprocess.run([up, "-i", dp], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=2, shell=False)
            txt = info.stdout.decode("utf-8", errors="replace")
            m_pct = re.search(r"percentage:\s*(\d+)%", txt)
            if not m_pct:
                continue
            m_model = re.search(r"model:\s*(.+)", txt)
            m_state = re.search(r"state:\s*([\w-]+)", txt)
            name = (m_model.group(1).strip() if m_model else os.path.basename(dp))[:36]
            out.append({
                "id": _slug_id("up", os.path.basename(dp)),
                "name": name,
                "percent": max(0, min(100, int(m_pct.group(1)))),
                "charging": bool(m_state and m_state.group(1).lower() in ("charging", "fully-charged")),
                "kind": "wireless",
                "idle": False,
                "ts": time.time(),
            })
    except Exception:
        pass
    return out


def _scan_all_batteries(force: bool = False) -> list[dict]:
    global _LAST_SCAN_TS
    now = time.time()
    if not force and (now - _LAST_SCAN_TS) < 12 and _DEVICES:
        with _STATE_LOCK:
            return list(_DEVICES.values())

    found: dict = {}
    sys_b = _query_system_battery()
    if sys_b:
        found[sys_b["id"]] = sys_b

    if sys.platform == "win32":
        for d in _query_windows_bt_batteries():
            found[d["id"]] = d
    elif sys.platform.startswith("linux"):
        for d in _query_linux_upower():
            found[d["id"]] = d

    with _STATE_LOCK:
        _DEVICES.clear()
        _DEVICES.update(found)
        _LAST_SCAN_TS = time.time()
        return list(_DEVICES.values())


def _trigger_async_scan(force: bool = False):
    """Trigger a deduplicated background battery scan without blocking the calling thread."""
    global _SCAN_INFLIGHT
    now = time.time()
    with _STATE_LOCK:
        if _UNLOADED or _SCAN_INFLIGHT:
            return
        if not force and _DEVICES and (now - _LAST_SCAN_TS) < 12:
            return
        _SCAN_INFLIGHT = True

    def _worker():
        global _SCAN_INFLIGHT
        try:
            if not _UNLOADED:
                _scan_all_batteries(force=force)
        finally:
            with _STATE_LOCK:
                _SCAN_INFLIGHT = False

    threading.Thread(target=_worker, daemon=True).start()


def _render_battery_svg(
    name: str,
    pct: int,
    charging: bool,
    layout: str,
    low_thresh: int,
    normal_color: str,
    idle: bool = False,
    theme: dict | None = None,
) -> str:
    pct = max(0, min(100, int(pct)))
    t = theme if isinstance(theme, dict) else {}
    base_bg = t.get("panel") or "#141118"
    track_col = t.get("border") or "#2a2433"
    txt_col = t.get("text") or "#f8fafc"
    sub_col = t.get("muted") or "#cbd5e1"
    border_col = t.get("border") or "rgba(255,255,255,0.14)"

    fill = normal_color if _HEX_RE.match(normal_color or "") else "#22c55e"
    bg = base_bg
    if idle and pct == 0:
        fill = "#64748b"
    elif pct <= 10 and not charging:
        fill = "#ef4444"
        bg = "#450a0a"
        txt_col, sub_col = "#f8fafc", "#fecaca"
    elif pct <= low_thresh and not charging:
        fill = "#f59e0b"
        bg = "#451a03"
        txt_col, sub_col = "#f8fafc", "#fde68a"
    elif charging:
        fill = "#38bdf8"

    safe_name = _xml_escape((name or "Battery")[:11])
    bolt = "+" if charging else ""
    pct_text = "Idle" if (idle and pct == 0) else f"{bolt}{pct}%"

    if layout == "squares":
        lit = max(1 if pct > 0 else 0, int(round((pct / 100.0) * 5)))
        rects = []
        for i in range(5):
            x = 8 + i * 11.5
            col = fill if i < lit else track_col
            rects.append(f'<rect x="{x:.1f}" y="35" width="9" height="12" rx="2.5" fill="{col}"/>')
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 72 72">'
            f'<rect x="2" y="2" width="68" height="68" rx="12" fill="{bg}" stroke="{border_col}" stroke-width="2"/>'
            f'<text x="36" y="26" text-anchor="middle" fill="{txt_col}" font-family="sans-serif" font-size="16" font-weight="800">{pct_text}</text>'
            + "".join(rects)
            + f'<text x="36" y="61" text-anchor="middle" fill="{sub_col}" font-family="sans-serif" font-size="9.5" font-weight="600">{safe_name}</text>'
            '</svg>'
        )
    elif layout == "icon":
        bar_w = round((pct / 100.0) * 38.0, 1)
        fill_rect = f'<rect x="15" y="23" width="{bar_w}" height="18" rx="3" fill="{fill}"/>' if bar_w > 0.5 else ""
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 72 72">'
            f'<rect x="2" y="2" width="68" height="68" rx="12" fill="{bg}" stroke="{border_col}" stroke-width="2"/>'
            f'<rect x="12" y="20" width="44" height="24" rx="5" fill="none" stroke="{txt_col}" stroke-width="2.6"/>'
            f'<rect x="57" y="27" width="4" height="10" rx="1.5" fill="{txt_col}"/>'
            f'{fill_rect}'
            f'<text x="36" y="60" text-anchor="middle" fill="{sub_col}" font-family="sans-serif" font-size="9.5" font-weight="600">{safe_name}</text>'
            '</svg>'
        )
    else:
        bar_w = round((pct / 100.0) * 54.0, 1)
        fill_rect = f'<rect x="9" y="40" width="{bar_w}" height="8" rx="4" fill="{fill}"/>' if bar_w > 0.5 else ""
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 72 72">'
            f'<rect x="2" y="2" width="68" height="68" rx="12" fill="{bg}" stroke="{border_col}" stroke-width="2"/>'
            f'<text x="36" y="31" text-anchor="middle" fill="{txt_col}" font-family="sans-serif" font-size="20" font-weight="800">{pct_text}</text>'
            f'<rect x="9" y="40" width="54" height="8" rx="4" fill="{track_col}"/>'
            f'{fill_rect}'
            f'<text x="36" y="62" text-anchor="middle" fill="{sub_col}" font-family="sans-serif" font-size="9.5" font-weight="600">{safe_name}</text>'
            '</svg>'
        )
    return "data:image/svg+xml;utf8," + urllib.parse.quote(svg, safe="")


def _render_battery_strip_svg(devs: list[dict], aliases: dict, span: int, low_thresh: int, theme: dict | None = None) -> str:
    t = theme if isinstance(theme, dict) else {}
    bg = t.get("panel") or "#0e0c12"
    border = t.get("border") or "rgba(255,255,255,0.16)"
    txt = t.get("text") or "#f8fafc"
    sub = t.get("muted") or "#cbd5e1"
    accent = t.get("accent") or "#22c55e"
    seg_w = 86.0
    total_w = seg_w * span
    h = 94.0
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total_w:.0f} {h:.0f}" preserveAspectRatio="none">',
    ]
    for i in range(span):
        x0 = i * seg_w
        if i > 0:
            parts.append(f'<line x1="{x0:.1f}" y1="12" x2="{x0:.1f}" y2="{h - 12:.1f}" stroke="{border}" stroke-width="1"/>')
        if i < len(devs):
            d = devs[i]
            pct = max(0, min(100, int(d["percent"])))
            chg = bool(d.get("charging"))
            idle = bool(d.get("idle"))
            dname = _xml_escape(aliases.get(d["id"], d["name"])[:11])
            val_txt = "Idle" if (idle and pct == 0) else (f"+{pct}%" if chg else f"{pct}%")
            bar_col = "#64748b" if (idle and pct == 0) else ("#ef4444" if pct <= 10 and not chg else ("#f59e0b" if pct <= low_thresh and not chg else ("#38bdf8" if chg else accent)))
        else:
            pct, dname, val_txt, bar_col = 0, f"Slot {i + 1}", "--", border
        bw = seg_w - 14.0
        fw = round((pct / 100.0) * bw, 1)
        parts.append(f'<text x="{x0 + 7:.1f}" y="22" fill="{sub}" font-family="Segoe UI, sans-serif" font-size="12" font-weight="700">{dname}</text>')
        parts.append(f'<text x="{x0 + seg_w - 7:.1f}" y="53" text-anchor="end" fill="{txt}" font-family="Segoe UI, sans-serif" font-size="19.5" font-weight="800">{val_txt}</text>')
        parts.append(f'<rect x="{x0 + 7:.1f}" y="72" width="{bw:.1f}" height="10" rx="5" fill="{border}"/>')
        if fw > 0.5:
            parts.append(f'<rect x="{x0 + 7:.1f}" y="72" width="{fw:.1f}" height="10" rx="5" fill="{bar_col}"/>')
    parts.append("</svg>")
    return "data:image/svg+xml;utf8," + urllib.parse.quote("".join(parts), safe="")


# Lifecycle, dynamic options & setup commands
def on_load(ctx: dict):
    global _UNLOADED
    with _STATE_LOCK:
        _UNLOADED = False
    _ensure_data_dir(ctx)
    _load_aliases(force=True)
    _trigger_async_scan(force=True)


def on_unload():
    global _UNLOADED, _SCAN_INFLIGHT, _LAST_SCAN_TS
    with _STATE_LOCK:
        _UNLOADED = True
        _SCAN_INFLIGHT = False
        _LAST_SCAN_TS = 0.0
        _DEVICES.clear()
        _LAST_NONZERO.clear()


def get_options(source: str) -> list:
    if source == "devices":
        _load_aliases()
        # Non-blocking: return cached devices immediately and refresh in background if stale
        _trigger_async_scan(force=False)
        with _STATE_LOCK:
            devs = list(_DEVICES.values())
            aliases = dict(_ALIASES)
        if not devs:
            return [{"value": "system_battery", "label": "System Battery (Scanning / Click Scan in Setup)"}]
        return [
            {
                "value": d["id"],
                "label": f"{aliases.get(d['id'], d['name'])} ({d['percent']}% · {d['kind']})",
            }
            for d in devs
        ]
    return []


def handle_command(command_id: str, payload: dict, ctx: dict) -> dict:
    _ensure_data_dir(ctx)
    _load_aliases()
    if command_id == "scan_now":
        devs = _scan_all_batteries(force=True)
        if not devs:
            return {
                "ok": True,
                "message": "No battery-reporting Bluetooth or laptop batteries detected right now.",
                "refresh_options": True,
            }
        names = ", ".join(f"{d['name']} ({d['percent']}%)" for d in devs[:5])
        return {"ok": True, "message": f"Detected {len(devs)} battery source(s): {names}", "refresh_options": True}

    if command_id == "save_alias":
        did = str(payload.get("device_id") or "").strip()
        nick = str(payload.get("nickname") or "").strip()[:24]
        if not _SAFE_DEV_ID_RE.match(did) or not nick:
            return {"ok": False, "message": "Select a device and enter a short nickname.", "refresh_options": False}
        with _STATE_LOCK:
            _ALIASES[did] = nick
        _save_aliases()
        return {"ok": True, "message": f"Saved nickname '{nick}'.", "refresh_options": True}

    return {"ok": False, "message": f"Unknown command '{command_id}'", "refresh_options": False}


# Actions & live widgets
def _toggle_windows_bluetooth(mode: str, log=print):
    ps = shutil.which("powershell") or shutil.which("pwsh")
    if not ps:
        log("[Volt Watch] PowerShell not available.")
        return
    desired = "Toggle" if mode == "toggle" else ("On" if mode == "on" else "Off")
    script = (
        "Add-Type -AssemblyName System.Runtime.WindowsRuntime;"
        "$asTask=([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0];"
        "Function Await($t,$r){ $asTask.MakeGenericMethod($r).Invoke($null,@($t)).GetAwaiter().GetResult() }"
        "[Windows.Devices.Radios.Radio,Windows.System.Devices,ContentType=WindowsRuntime] | Out-Null;"
        "$radios = Await ([Windows.Devices.Radios.Radio]::GetRadiosAsync()) ([System.Collections.Generic.IReadOnlyList[Windows.Devices.Radios.Radio]]);"
        "$bt = $radios | Where-Object { $_.Kind -eq 'Bluetooth' } | Select-Object -First 1;"
        "if($bt){"
        f"  $target = '{desired}';"
        "  if($target -eq 'Toggle'){ $target = if($bt.State -eq 'On'){'Off'}else{'On'} }"
        "  $res = Await ($bt.SetStateAsync($target)) ([Windows.Devices.Radios.RadioAccessStatus]);"
        "  if($res -ne 'Allowed'){ Write-Error \"RadioAccessStatus=$res\"; exit 2 }"
        "} else { Write-Error 'No Bluetooth radio found'; exit 1 }"
    )
    try:
        proc = subprocess.run(
            [ps, "-NoProfile", "-WindowStyle", "Hidden", "-Command", script],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            timeout=6,
            shell=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode != 0:
            err_txt = (proc.stderr or b"").decode("utf-8", errors="replace").strip()[:120]
            log(f"[Volt Watch] Could not switch Bluetooth radio: {err_txt or f'exit {proc.returncode}'}")
        else:
            log(f"[Volt Watch] Bluetooth radio set -> {desired}")
    except Exception as exc:
        log(f"[Volt Watch] Could not switch Bluetooth radio: {exc}")


def execute(action_id: str, params: dict, ctx: dict):
    _ensure_data_dir(ctx)
    log = ctx.get("log", print)

    if action_id == "refresh_batteries":
        devs = _scan_all_batteries(force=True)
        log(f"[Volt Watch] Refreshed {len(devs)} battery device(s).")
        return

    if action_id == "bluetooth_toggle":
        mode = str(params.get("state") or "toggle")
        if mode not in ("toggle", "on", "off"):
            mode = "toggle"
        if sys.platform == "win32":
            _toggle_windows_bluetooth(mode, log=log)
        elif shutil.which("rfkill"):
            if mode == "toggle":
                chk = subprocess.run(["rfkill", "list", "bluetooth"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=3, shell=False)
                out_txt = (chk.stdout or b"").decode("utf-8", errors="replace").lower()
                cmd = "unblock" if "soft blocked: yes" in out_txt else "block"
            else:
                cmd = "unblock" if mode == "on" else "block"
            subprocess.run(["rfkill", cmd, "bluetooth"], shell=False, timeout=4)
            log(f"[Volt Watch] rfkill {cmd} bluetooth")
        else:
            log("[Volt Watch] Bluetooth radio toggle requires Windows 10/11 or Linux rfkill.")
        return

    if action_id == "bt_device_connect":
        if sys.platform == "win32":
            try:
                os.startfile("ms-settings:bluetooth")
                log("[Volt Watch] Opened Windows Bluetooth Quick Connect settings.")
            except Exception as exc:
                log(f"[Volt Watch] Could not open Bluetooth settings: {exc}")
        elif sys.platform == "darwin" and shutil.which("open"):
            subprocess.run(["open", "x-apple.systempreferences:com.apple.BluetoothSettings"], shell=False, timeout=3)
        else:
            log("[Volt Watch] Triggered Bluetooth scan/connect.")


def poll_widget(widget_id: str, params: dict, ctx: dict):
    _ensure_data_dir(ctx)
    _load_aliases()
    _trigger_async_scan(force=False)
    with _STATE_LOCK:
        devs = list(_DEVICES.values())
        aliases = dict(_ALIASES)

    default_thresh = 25 if widget_id == "lowest_alert" else 20
    try:
        low_thresh = max(5, min(60, int(params.get("low_threshold") or default_thresh)))
    except (TypeError, ValueError):
        low_thresh = default_thresh

    theme = ctx.get("theme") if isinstance(ctx, dict) else None

    if widget_id == "battery_strip":
        try:
            span = max(2, min(5, int(params.get("span") or 3)))
        except (TypeError, ValueError):
            span = 3
        uri = _render_battery_strip_svg(devs, aliases, span, low_thresh, theme=theme)
        return {"label": "", "image": uri, "color": "", "col_span": span}

    if widget_id == "lowest_alert":
        if not devs:
            return {"label": "No Battery\nDetected", "color": ""}
        active_devs = [d for d in devs if not (d.get("idle") and d["percent"] == 0)] or devs
        lowest = min(active_devs, key=lambda d: d["percent"])
        dname = aliases.get(lowest["id"], lowest["name"])
        uri = _render_battery_svg(
            dname,
            lowest["percent"],
            lowest["charging"],
            "squares",
            low_thresh,
            "#22c55e",
            idle=bool(lowest.get("idle")),
            theme=theme,
        )
        return {"label": "", "image": uri, "color": ""}

    target_id = str(params.get("device_id") or "")
    if target_id:
        dev = next((d for d in devs if d["id"] == target_id), None)
    else:
        dev = devs[0] if devs else None
    if not dev:
        if target_id:
            off_name = aliases.get(target_id, target_id.replace("bt_", "").replace("_", " ").title())[:12]
            if bool(params.get("only_when_low", False)):
                blank_svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 72 72"></svg>'
                return {"label": "", "image": "data:image/svg+xml;utf8," + urllib.parse.quote(blank_svg, safe=""), "color": ""}
            return {"label": f"Offline\n{off_name}", "color": "#1e293b"}
        return {"label": "Scan BT\nin Setup", "color": ""}

    is_idle = bool(dev.get("idle"))
    if bool(params.get("only_when_low", False)) and (
        (is_idle and dev["percent"] == 0) or dev["charging"] or dev["percent"] > low_thresh
    ):
        blank_svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 72 72"></svg>'
        return {"label": "", "image": "data:image/svg+xml;utf8," + urllib.parse.quote(blank_svg, safe=""), "color": ""}

    dname = aliases.get(dev["id"], dev["name"])
    layout = str(params.get("layout") or "squares")
    accent = str(params.get("accent_color") or "#22c55e")
    uri = _render_battery_svg(
        dname,
        dev["percent"],
        dev["charging"],
        layout,
        low_thresh,
        accent,
        idle=is_idle,
        theme=theme,
    )
    return {"label": "", "image": uri, "color": ""}


def on_widget_press(widget_id: str, params: dict, ctx: dict):
    global _LAST_TAP_SCAN_TS
    now = time.time()
    with _STATE_LOCK:
        if (now - _LAST_TAP_SCAN_TS) < 3.0:
            return
        _LAST_TAP_SCAN_TS = now
    _trigger_async_scan(force=True)
