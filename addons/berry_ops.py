"""
Zandeck Add-On: Berry Ops (Raspberry Pi Telemetry + Pi-hole v5/v6 Controller)
Drop this file into your Zandeck `addons/` folder and click "Reload Folder".

Combines BOTH Raspberry Pi / Linux agentless SSH telemetry AND Pi-hole v5/v6
network ad-blocker controls:
  - Raspberry Pi / Linux SSH: CPU, RAM, Disk, Uptime, 1-minute SVG Temperature
    Sparkline, Pi under-voltage & thermal throttling alerts, systemd service
    restarts, and double-press guarded reboot.
  - Pi-hole v5 & v6: 1-tap toggle DNS blocking, timed pause (30s/1m/5m/15m)
    with live countdown, % Blocked, Queries, Blocked count, and Active Clients.

Zero extra pip packages required — uses Python stdlib + `requests` + system `ssh`.
"""

import base64
from collections import deque
import ipaddress
import json
import os
import re
import shutil
import socket
import subprocess
import threading
import time
import urllib.parse
from xml.sax.saxutils import escape as _xml_escape

try:
    import requests
except ImportError:
    requests = None


# CUSTOM BERRY OPS SVGs (32x32, raspberry crimson aesthetic)
_SVG_BERRY = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<circle cx="16" cy="18" r="9.5" fill="rgba(225,29,72,0.2)" stroke="#e11d48" stroke-width="2"/>'
    '<path d="M12 8.5c1.5-2 6.5-2 8 0M16 5.5v3.5" fill="none" stroke="#22c55e" stroke-width="2" stroke-linecap="round"/>'
    '<circle cx="13" cy="16.5" r="1.5" fill="#f3e5d8"/>'
    '<circle cx="19" cy="16.5" r="1.5" fill="#f3e5d8"/>'
    '<circle cx="16" cy="21" r="1.5" fill="#f3e5d8"/>'
    '</svg>'
)

_SVG_SHIELD = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<path d="M16 5l9 3.5v7.5c0 5.5-3.8 9.2-9 11-5.2-1.8-9-5.5-9-11V8.5L16 5Z" '
    'fill="rgba(225,29,72,0.18)" stroke="#f3e5d8" stroke-width="2" stroke-linejoin="round"/>'
    '<path d="M12.5 16l2.5 2.5 5-5.5" fill="none" stroke="#e11d48" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"/>'
    '</svg>'
)

_SVG_SPARK = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<rect x="4" y="6" width="24" height="20" rx="4" fill="rgba(225,29,72,0.15)" stroke="#f3e5d8" stroke-width="2"/>'
    '<path d="M7.5 20l4-4 3.5 2.5 4.5-7 5 3" fill="none" stroke="#e11d48" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>'
    '</svg>'
)

_SVG_SERVICE = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<circle cx="16" cy="16" r="5" fill="none" stroke="#e11d48" stroke-width="2.2"/>'
    '<path d="M16 6v3M16 23v3M6 16h3M23 16h3M9 9l2.2 2.2M20.8 20.8L23 23M23 9l-2.2 2.2M11.2 20.8L9 23" '
    'stroke="#f3e5d8" stroke-width="2" stroke-linecap="round"/>'
    '</svg>'
)

_SVG_REBOOT = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<path d="M23.5 13a8.5 8.5 0 1 0 1 6.5" fill="none" stroke="#f3e5d8" stroke-width="2.2" stroke-linecap="round"/>'
    '<path d="M24 8v5h-5" fill="none" stroke="#e11d48" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>'
    '</svg>'
)


# Add-on manifest
ADDON = {
    "id": "berry_ops",
    "name": "Berry Ops",
    "version": "1.0.0",
    "author": "Zandeck",
    "description": (
        "Agentless Raspberry Pi & Linux SSH telemetry (SVG temp sparklines, under-voltage/throttle "
        "warnings, systemd services, guarded reboot) + Pi-hole v5/v6 DNS blocking & live stats."
    ),
    "color": "#e11d48",
    "icons": {
        "berry": _SVG_BERRY,
        "shield": _SVG_SHIELD,
        "spark": _SVG_SPARK,
        "service": _SVG_SERVICE,
        "reboot": _SVG_REBOOT,
    },
    "setup": [
        {
            "id": "add_pi_host",
            "title": "1. Add Raspberry Pi / Linux SSH Host",
            "description": (
                "Agentless monitoring using your existing ~/.ssh/config host alias (e.g. pi4 or user@192.168.1.30) "
                "with key-based SSH auth."
            ),
            "fields": [
                {
                    "name": "host_name",
                    "label": "Friendly Name",
                    "type": "text",
                    "default": "Raspberry Pi 5",
                    "placeholder": "e.g. Pi 5 or Home Server",
                },
                {
                    "name": "ssh_alias",
                    "label": "SSH Host Alias / user@ip",
                    "type": "text",
                    "default": "",
                    "placeholder": "e.g. pi5 or pi@192.168.1.30",
                },
            ],
            "buttons": [
                {"id": "save_ssh_host", "label": "Test & Save SSH Host", "variant": "primary"},
            ],
        },
        {
            "id": "add_pihole",
            "title": "2. Connect Pi-hole (v6 App Password or v5 API Key)",
            "description": (
                "Works natively with Pi-hole v6 (/api/auth + App Password) and automatically falls back to Pi-hole v5."
            ),
            "fields": [
                {
                    "name": "pihole_name",
                    "label": "Pi-hole Name",
                    "type": "text",
                    "default": "Main Pi-hole",
                    "placeholder": "e.g. Main Pi-hole",
                },
                {
                    "name": "pihole_url",
                    "label": "Pi-hole Web URL",
                    "type": "text",
                    "default": "",
                    "placeholder": "http://192.168.1.2",
                },
                {
                    "name": "app_password",
                    "label": "Pi-hole v6 App Password (or v5 API Token)",
                    "type": "text",
                    "default": "",
                    "placeholder": "Stored locally, never logged",
                },
            ],
            "buttons": [
                {"id": "save_pihole", "label": "Connect Pi-hole", "variant": "primary"},
            ],
        },
        {
            "id": "manage_targets",
            "title": "3. Remove Saved Host or Pi-hole",
            "description": "Remove an SSH host or Pi-hole instance.",
            "fields": [
                {
                    "name": "target_id",
                    "label": "Saved Host / Pi-hole",
                    "type": "dynamic_select",
                    "source": "all_targets",
                    "default": "",
                }
            ],
            "buttons": [
                {"id": "remove_target", "label": "Remove Selected", "variant": "secondary"},
            ],
        },
    ],
    "actions": [
        {
            "id": "pihole_blocking",
            "label": "Pi-hole Toggle",
            "description": "Enable, Disable, Toggle, or Pause Pi-hole DNS blocking for a set timer.",
            "icon": "shield",
            "fields": [
                {
                    "name": "pihole_id",
                    "label": "Pi-hole Instance",
                    "type": "dynamic_select",
                    "source": "piholes",
                    "default": "",
                },
                {
                    "name": "mode",
                    "label": "Blocking Action",
                    "type": "select",
                    "default": "toggle",
                    "options": [
                        {"value": "toggle", "label": "Toggle Blocking On / Off"},
                        {"value": "enable", "label": "Enable Blocking"},
                        {"value": "pause", "label": "Pause Blocking for Timer Below"},
                        {"value": "disable", "label": "Disable Indefinitely"},
                    ],
                },
                {
                    "name": "pause_seconds",
                    "label": "Pause Duration (Seconds)",
                    "type": "number",
                    "default": 300,
                    "min": 10,
                    "max": 86400,
                },
            ],
        },
        {
            "id": "pi_service",
            "label": "Pi Service",
            "description": "Restart, Start, or Stop a systemd service on a saved Raspberry Pi / Linux SSH host.",
            "icon": "service",
            "fields": [
                {
                    "name": "host_id",
                    "label": "Raspberry Pi / Linux Host",
                    "type": "dynamic_select",
                    "source": "ssh_hosts",
                    "default": "",
                },
                {
                    "name": "unit_name",
                    "label": "Systemd Service Name",
                    "type": "text",
                    "default": "pihole-FTL",
                    "placeholder": "e.g. docker, nginx, pihole-FTL",
                },
                {
                    "name": "action",
                    "label": "Service Action",
                    "type": "select",
                    "default": "restart",
                    "options": [
                        {"value": "restart", "label": "Restart Service"},
                        {"value": "start", "label": "Start Service"},
                        {"value": "stop", "label": "Stop Service"},
                    ],
                },
            ],
        },
        {
            "id": "pi_reboot",
            "label": "Pi Reboot",
            "description": "Reboot a Raspberry Pi / Linux host over SSH (double-press safety guard enabled).",
            "icon": "reboot",
            "fields": [
                {
                    "name": "host_id",
                    "label": "Raspberry Pi / Linux Host",
                    "type": "dynamic_select",
                    "source": "ssh_hosts",
                    "default": "",
                },
                {
                    "name": "safety_guard",
                    "label": "Safety Guard (Require double-press within 5s)",
                    "type": "checkbox",
                    "default": True,
                },
            ],
        },
    ],
    "widgets": [
        {
            "id": "pi_temp_spark",
            "label": "Pi Temp Spark",
            "description": "Live Raspberry Pi / Linux temperature with 1-minute SVG sparkline & throttle alert.",
            "icon": "spark",
            "interval": 6,
            "fields": [
                {
                    "name": "host_id",
                    "label": "Raspberry Pi / Linux Host",
                    "type": "dynamic_select",
                    "source": "ssh_hosts",
                    "default": "",
                }
            ],
        },
        {
            "id": "pi_health",
            "label": "Pi Health",
            "description": "Live CPU %, RAM %, Disk %, and Pi under-voltage / throttling status rail.",
            "icon": "berry",
            "interval": 10,
            "fields": [
                {
                    "name": "host_id",
                    "label": "Raspberry Pi / Linux Host",
                    "type": "dynamic_select",
                    "source": "ssh_hosts",
                    "default": "",
                }
            ],
        },
        {
            "id": "pihole_status",
            "label": "Pi-hole Live",
            "description": "Green when blocking, Red when paused (shows live countdown). Tap to toggle!",
            "icon": "shield",
            "interval": 5,
            "fields": [
                {
                    "name": "pihole_id",
                    "label": "Pi-hole Instance",
                    "type": "dynamic_select",
                    "source": "piholes",
                    "default": "",
                }
            ],
        },
        {
            "id": "pihole_stats",
            "label": "Pi-hole Stats",
            "description": "Live Pi-hole % Blocked, Total Queries, Blocked Queries, or Active Clients.",
            "icon": "spark",
            "interval": 10,
            "fields": [
                {
                    "name": "pihole_id",
                    "label": "Pi-hole Instance",
                    "type": "dynamic_select",
                    "source": "piholes",
                    "default": "",
                },
                {
                    "name": "metric",
                    "label": "Metric to Display",
                    "type": "select",
                    "default": "pct_blocked",
                    "options": [
                        {"value": "pct_blocked", "label": "% Blocked + Blocked Count"},
                        {"value": "queries", "label": "Total Queries + Clients"},
                        {"value": "domains", "label": "Domains on Blocklist"},
                    ],
                },
            ],
        },
        {
            "id": "pi_dashboard_strip",
            "label": "Pi & Pi-hole Strip",
            "description": "Wide multi-slot bar showing Pi Temp, RAM %, Disk %, and Pi-hole Blocked % side-by-side. Tap Pi-hole segment to toggle blocking!",
            "icon": "berry",
            "interval": 10,
            "fields": [
                {
                    "name": "host_id",
                    "label": "Raspberry Pi / Linux Host",
                    "type": "dynamic_select",
                    "source": "ssh_hosts",
                    "default": "",
                },
                {
                    "name": "pihole_id",
                    "label": "Pi-hole Instance (Optional)",
                    "type": "dynamic_select",
                    "source": "piholes",
                    "default": "",
                },
                {
                    "name": "span",
                    "label": "Strip Width",
                    "type": "select",
                    "default": "4",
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
            "id": "berry_ops_dashboard",
            "name": "Berry Ops Pi & Pi-hole",
            "description": "Raspberry Pi thermal sparkline, Pi-hole DNS blocking toggle & 5m pause, service restart, and 4-key Pi Dashboard Strip.",
            "slots": {
                "1": {"label": "Pi Temp", "type": "addon_widget", "color": "", "data": {"addon_id": "berry_ops", "widget_id": "pi_temp_spark", "params": {"host_id": ""}}},
                "2": {"label": "Pi Health", "type": "addon_widget", "color": "", "data": {"addon_id": "berry_ops", "widget_id": "pi_health", "params": {"host_id": ""}}},
                "3": {"label": "Pi-hole", "type": "addon_widget", "color": "", "data": {"addon_id": "berry_ops", "widget_id": "pihole_status", "params": {"pihole_id": ""}}},
                "4": {"label": "Blocked %", "type": "addon_widget", "color": "", "data": {"addon_id": "berry_ops", "widget_id": "pihole_stats", "params": {"pihole_id": "", "metric": "pct_blocked"}}},
                "5": {"label": "Queries", "type": "addon_widget", "color": "", "data": {"addon_id": "berry_ops", "widget_id": "pihole_stats", "params": {"pihole_id": "", "metric": "queries"}}},
                "6": {"label": "Toggle DNS", "type": "addon", "color": "", "icon": "toggle", "data": {"addon_id": "berry_ops", "action_id": "pihole_blocking", "params": {"pihole_id": "", "mode": "toggle", "pause_seconds": 300}}},
                "7": {"label": "Pause 5m", "type": "addon", "color": "", "icon": "timer", "data": {"addon_id": "berry_ops", "action_id": "pihole_blocking", "params": {"pihole_id": "", "mode": "pause", "pause_seconds": 300}}},
                "8": {"label": "Restart FTL", "type": "addon", "color": "", "icon": "service", "data": {"addon_id": "berry_ops", "action_id": "pi_service", "params": {"host_id": "", "unit_name": "pihole-FTL", "action": "restart"}}},
                "10": {"label": "Reboot Pi", "type": "addon", "color": "#991b1b", "icon": "power", "data": {"addon_id": "berry_ops", "action_id": "pi_reboot", "params": {"host_id": "", "safety_guard": True}}},
                "11": {"label": "Pi Strip", "type": "addon_widget", "color": "", "col_span": 4, "data": {"addon_id": "berry_ops", "widget_id": "pi_dashboard_strip", "params": {"host_id": "", "pihole_id": "", "span": "4"}}},
                "15": {"label": "Next Deck", "type": "switch_profile", "color": "", "icon": "swap", "data": {"profile_id": "_next"}},
            },
        },
    ],
}


# State, validation, SSH telemetry & pi-hole v5/v6 client
_STATE_LOCK = threading.Lock()
_DATA_DIR = ""
_LOADED = False
_SSH_HOSTS: dict = {}
_PIHOLES: dict = {}
_PIHOLE_SIDS: dict = {}      # pihole_id -> {"sid": str, "ts": float}
_PIHOLE_VERS: dict = {}      # pihole_id -> int (5 or 6)
_TEMP_HISTORY: dict = {}     # host_id -> deque of temps
_GUARD_ARMED: dict = {}
_GUARD_TIMERS: dict = {}

_SAFE_ID_RE = re.compile(r"^[a-z0-9_]{1,48}$")
_SAFE_SSH_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._@-]{0,63}$")
_SAFE_UNIT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9@._-]{0,63}$")
_TEMP_NUM_RE = re.compile(r"(-?\d+(?:\.\d+)?)")


def _ensure_data_dir(ctx: dict | None = None) -> str:
    global _DATA_DIR, _LOADED
    with _STATE_LOCK:
        if ctx and ctx.get("data_dir"):
            new_dir = str(ctx["data_dir"])
            if new_dir != _DATA_DIR:
                _DATA_DIR = new_dir
                _LOADED = False
        elif not _DATA_DIR:
            _DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".data", "berry_ops")
        target_dir = _DATA_DIR
    os.makedirs(target_dir, exist_ok=True)
    return target_dir


def _store_file() -> str:
    return os.path.join(_ensure_data_dir(), "targets.json")


def _slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")[:36]
    return s or f"pi_{int(time.time()) % 100000}"


def _validate_http_url(raw_url: str) -> tuple[str, str]:
    s = str(raw_url or "").strip().rstrip("/")
    if not s:
        return "", "Enter a Pi-hole URL (e.g. http://192.168.1.2)."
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
        return "", "Do not embed credentials inside the URL."
    host = (parsed.hostname or "").strip()
    if not host or any(c in host for c in ("/", "\\", " ", "@", "(", ")")):
        return "", "Invalid Pi-hole host."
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
    return f"{parsed.scheme}://{parsed.netloc}{parsed.path}".rstrip("/"), ""


def _load_store(force: bool = False):
    global _LOADED
    with _STATE_LOCK:
        if _LOADED and not force:
            return
    path = _store_file()
    if not os.path.isfile(path):
        with _STATE_LOCK:
            _SSH_HOSTS.clear()
            _PIHOLES.clear()
            _LOADED = True
        return
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        if not isinstance(raw, dict):
            with _STATE_LOCK:
                _LOADED = True
            return
        with _STATE_LOCK:
            _SSH_HOSTS.clear()
            _PIHOLES.clear()
            for k, v in (raw.get("ssh_hosts") or {}).items():
                if _SAFE_ID_RE.match(str(k)) and isinstance(v, dict):
                    _SSH_HOSTS[str(k)] = v
            for k, v in (raw.get("piholes") or {}).items():
                if _SAFE_ID_RE.match(str(k)) and isinstance(v, dict):
                    _PIHOLES[str(k)] = v
            _LOADED = True
    except Exception:
        with _STATE_LOCK:
            _LOADED = True


def _save_store(log=print) -> tuple[bool, str]:
    path = _store_file()
    with _STATE_LOCK:
        payload = {"ssh_hosts": dict(_SSH_HOSTS), "piholes": dict(_PIHOLES)}
        tmp = f"{path}.{threading.get_ident()}.tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2)
            try:
                os.chmod(tmp, 0o600)
            except OSError:
                pass
            os.replace(tmp, path)
            return True, ""
        except OSError as exc:
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)
            except OSError:
                pass
            err = f"Failed to save targets.json: {exc}"
            log(f"[Berry Ops] {err}")
            return False, err


def _parse_temp_celsius(raw_line: str) -> float:
    """Parse integer millidegrees, signed decimals, or strings like temp=48.2'C."""
    m = _TEMP_NUM_RE.search(str(raw_line or ""))
    if not m:
        return 0.0
    try:
        val = float(m.group(1))
    except ValueError:
        return 0.0
    if abs(val) > 200.0:
        return val / 1000.0
    return val


def _ssh_telemetry(alias: str) -> tuple[dict | None, str]:
    if not _SAFE_SSH_RE.match(alias):
        return None, "Invalid SSH host alias."
    ssh_bin = shutil.which("ssh")
    if not ssh_bin:
        return None, "System 'ssh' command not found."
    # Fixed read-only telemetry probe - zero user input interpolated
    probe = (
        "LC_ALL=C sh -c '"
        "cat /sys/class/thermal/thermal_zone0/temp 2>/dev/null || echo 0; "
        "awk \"{print \\$1}\" /proc/loadavg 2>/dev/null || echo 0; "
        "free -m 2>/dev/null | awk \"/Mem:/ && \\$2>0 {printf \\\"%.0f\\\\n\\\", (\\$3/\\$2)*100; seen=1} END {if (!seen) print 0}\"; "
        "df -P / 2>/dev/null | awk \"NR==2 {gsub(/%/,\\\"\\\",\\$5); print \\$5; seen=1} END {if (!seen) print 0}\"; "
        "vcgencmd get_throttled 2>/dev/null || echo throttled=0x0"
        "'"
    )
    run_kwargs = {}
    if os.name == "nt":
        run_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        p = subprocess.run(
            [ssh_bin, "-o", "BatchMode=yes", "-o", "ConnectTimeout=4", "--", alias, probe],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=6,
            shell=False,
            **run_kwargs,
        )
        if p.returncode != 0:
            return None, (p.stderr.decode("utf-8", errors="replace").strip() or f"SSH exit {p.returncode}")[:100]
        lines = [ln.strip() for ln in p.stdout.decode("utf-8", errors="replace").splitlines() if ln.strip()]
        temp_c = _parse_temp_celsius(lines[0]) if len(lines) > 0 else 0.0
        try:
            load1 = float(lines[1]) if len(lines) > 1 else 0.0
        except ValueError:
            load1 = 0.0
        try:
            ram = float(lines[2]) if len(lines) > 2 else 0.0
        except ValueError:
            ram = 0.0
        try:
            disk = float(lines[3]) if len(lines) > 3 else 0.0
        except ValueError:
            disk = 0.0
        thr_str = lines[4] if len(lines) > 4 else "throttled=0x0"
        m = re.search(r"0x([0-9a-fA-F]+)", thr_str)
        thr_bits = int(m.group(1), 16) if m else 0
        undervolt = bool(thr_bits & 0x1)
        throttled = bool(thr_bits & 0x4)
        return {
            "temp_c": temp_c,
            "load1": load1,
            "ram_pct": ram,
            "disk_pct": disk,
            "undervolt": undervolt,
            "throttled": throttled,
        }, ""
    except Exception as exc:
        return None, str(exc)[:100]


def _render_sparkline_svg(host_name: str, temps: list[float], alert: bool, theme: dict | None = None) -> str:
    cur = temps[-1] if temps else 0.0
    t = theme if isinstance(theme, dict) else {}
    border = t.get("border") or "rgba(255,255,255,0.14)"
    txt = t.get("text") or "#f8fafc"
    sub = t.get("muted") or "#cbd5e1"
    if alert or cur >= 78:
        line_col, bg, txt, sub = "#ef4444", "#450a0a", "#f8fafc", "#fecaca"
    elif cur >= 65:
        line_col, bg, txt, sub = "#f59e0b", "#451a03", "#f8fafc", "#fde68a"
    else:
        line_col, bg = t.get("accent") or "#22c55e", t.get("panel") or "#141118"

    pts = []
    arr = temps[-12:] if temps else [cur]
    lo = min(min(arr), 30.0)
    hi = max(max(arr), lo + 15.0)
    span = max(1.0, hi - lo)
    step = 54.0 / max(1, len(arr) - 1) if len(arr) > 1 else 0.0
    for idx, val in enumerate(arr):
        x = 9.0 + idx * step
        y = 50.0 - ((val - lo) / span) * 18.0
        pts.append(f"{x:.1f},{y:.1f}")
    poly = " ".join(pts) if len(pts) > 1 else "9,42 63,42"
    warn = "!" if alert else ""
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 72 72">'
        f'<rect x="2" y="2" width="68" height="68" rx="12" fill="{bg}" stroke="{border}" stroke-width="2"/>'
        f'<text x="36" y="24" text-anchor="middle" fill="{txt}" font-family="sans-serif" font-size="16" font-weight="800">{warn}{int(round(cur))}C</text>'
        f'<polyline points="{poly}" fill="none" stroke="{line_col}" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>'
        f'<text x="36" y="63" text-anchor="middle" fill="{sub}" font-family="sans-serif" font-size="9" font-weight="600">{_xml_escape(host_name[:11])}</text>'
        '</svg>'
    )
    return "data:image/svg+xml;utf8," + urllib.parse.quote(svg, safe="")


def _render_pi_strip_svg(items: list[tuple[str, str, float, str]], span: int, theme: dict | None = None) -> str:
    t = theme if isinstance(theme, dict) else {}
    bg = t.get("panel") or "#141118"
    border = t.get("border") or "rgba(255,255,255,0.16)"
    txt = t.get("text") or "#f8fafc"
    sub = t.get("muted") or "#cbd5e1"
    seg_w = 86.0
    total_w = seg_w * span
    h = 94.0
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total_w:.0f} {h:.0f}" preserveAspectRatio="none">',
    ]
    for i, (lbl, val, pct, col) in enumerate(items[:span]):
        x0 = i * seg_w
        if i > 0:
            parts.append(f'<line x1="{x0:.1f}" y1="12" x2="{x0:.1f}" y2="{h - 12:.1f}" stroke="{border}" stroke-width="1"/>')
        bw = seg_w - 14.0
        fw = round((max(0.0, min(100.0, pct)) / 100.0) * bw, 1)
        val_sz = "15" if len(val) >= 6 else ("17" if len(val) >= 5 else "19.5")
        parts.append(f'<text x="{x0 + 7:.1f}" y="22" fill="{sub}" font-family="Segoe UI, sans-serif" font-size="12" font-weight="700">{_xml_escape(lbl[:11])}</text>')
        parts.append(f'<text x="{x0 + seg_w - 7:.1f}" y="53" text-anchor="end" fill="{txt}" font-family="Segoe UI, sans-serif" font-size="{val_sz}" font-weight="800">{_xml_escape(val)}</text>')
        parts.append(f'<rect x="{x0 + 7:.1f}" y="72" width="{bw:.1f}" height="10" rx="5" fill="{border}"/>')
        if fw > 0.5:
            parts.append(f'<rect x="{x0 + 7:.1f}" y="72" width="{fw:.1f}" height="10" rx="5" fill="{col}"/>')
    parts.append("</svg>")
    return "data:image/svg+xml;utf8," + urllib.parse.quote("".join(parts), safe="")


# ---- Pi-hole v6 + v5 API Helpers ----
def _pihole_v6_sid(ph: dict, force_refresh: bool = False) -> str:
    if requests is None:
        return ""
    now = time.time()
    if not force_refresh:
        with _STATE_LOCK:
            cached = _PIHOLE_SIDS.get(ph["id"])
        if cached and (now - cached["ts"]) < 240:
            return cached["sid"]
    else:
        with _STATE_LOCK:
            _PIHOLE_SIDS.pop(ph["id"], None)
    try:
        r = requests.post(
            f"{ph['url']}/api/auth",
            json={"password": ph.get("password", "")},
            timeout=4.0,
        )
        if r.status_code == 200:
            sid = str(((r.json() or {}).get("session") or {}).get("sid") or "")
            if sid:
                with _STATE_LOCK:
                    _PIHOLE_SIDS[ph["id"]] = {"sid": sid, "ts": now}
                    _PIHOLE_VERS[ph["id"]] = 6
                return sid
    except Exception:
        pass
    return ""


def _pihole_v6_request(ph: dict, method: str, path: str, json_body: dict | None = None, timeout: float = 3.5):
    """Run a Pi-hole v6 request, retrying auth once if a cached SID expired (HTTP 401/403)."""
    sid = _pihole_v6_sid(ph, force_refresh=False)
    for attempt in range(2):
        headers = {"sid": sid} if sid else {}
        r = requests.request(method, f"{ph['url']}{path}", json=json_body, headers=headers, timeout=timeout)
        if r.status_code in (401, 403) and attempt == 0:
            sid = _pihole_v6_sid(ph, force_refresh=True)
            if sid:
                continue
        return r
    return None


def _pihole_get_summary(ph: dict) -> tuple[dict | None, str]:
    if requests is None:
        return None, "Python 'requests' required."
    with _STATE_LOCK:
        known_ver = _PIHOLE_VERS.get(ph["id"])

    # Try Pi-hole v6 first (unless known v5)
    if known_ver != 5:
        try:
            r = _pihole_v6_request(ph, "GET", "/api/stats/summary", timeout=3.5)
            if r is not None and r.status_code == 200:
                d = r.json() or {}
                q = d.get("queries") or {}
                g = d.get("gravity") or {}
                c = d.get("clients") or {}
                blk = _pihole_v6_request(ph, "GET", "/api/dns/blocking", timeout=3.0)
                bd = blk.json() if (blk is not None and blk.status_code == 200) else {}
                with _STATE_LOCK:
                    _PIHOLE_VERS[ph["id"]] = 6
                return {
                    "api_ver": 6,
                    "enabled": str(bd.get("blocking", "enabled")).lower() in ("enabled", "true"),
                    "timer": float(bd.get("timer") or 0),
                    "total": int(q.get("total") or 0),
                    "blocked": int(q.get("blocked") or 0),
                    "pct": float(q.get("percent_blocked") or 0.0),
                    "domains": int(g.get("domains_being_blocked") or 0),
                    "clients": int(c.get("active") or 0),
                }, ""
            if r is not None and r.status_code in (401, 403) and known_ver == 6:
                return None, "Pi-hole v6 authentication failed — check your app password."
        except Exception:
            if known_ver == 6:
                return None, "Could not reach Pi-hole v6 API."

    # Fallback: Pi-hole v5
    try:
        params = {"summaryRaw": ""}
        if ph.get("password"):
            params["auth"] = ph["password"]
        r = requests.get(f"{ph['url']}/admin/api.php", params=params, timeout=3.5)
        if r.status_code == 200:
            d = r.json() or {}
            if isinstance(d, dict) and ("dns_queries_today" in d or "status" in d):
                with _STATE_LOCK:
                    _PIHOLE_VERS[ph["id"]] = 5
                return {
                    "api_ver": 5,
                    "enabled": str(d.get("status", "enabled")).lower() == "enabled",
                    "timer": 0.0,
                    "total": int(d.get("dns_queries_today") or 0),
                    "blocked": int(d.get("ads_blocked_today") or 0),
                    "pct": float(d.get("ads_percentage_today") or 0.0),
                    "domains": int(d.get("domains_being_blocked") or 0),
                    "clients": int(d.get("unique_clients") or 0),
                }, ""
    except Exception as exc:
        return None, str(exc)[:110]
    return None, "Could not reach Pi-hole API."


def _pihole_set_blocking(ph: dict, enable: bool, timer_sec: int = 0) -> tuple[bool, str]:
    if requests is None:
        return False, "Python 'requests' required."
    with _STATE_LOCK:
        known_ver = _PIHOLE_VERS.get(ph["id"])

    if known_ver != 5:
        try:
            body = {"blocking": bool(enable)}
            if not enable and timer_sec > 0:
                body["timer"] = int(timer_sec)
            r = _pihole_v6_request(ph, "POST", "/api/dns/blocking", json_body=body, timeout=4.0)
            if r is not None and r.status_code < 300:
                with _STATE_LOCK:
                    _PIHOLE_VERS[ph["id"]] = 6
                return True, "Enabled" if enable else (f"Paused {timer_sec}s" if timer_sec else "Disabled")
            if r is not None and r.status_code in (401, 403) and known_ver == 6:
                return False, "Pi-hole v6 authentication failed."
        except Exception:
            if known_ver == 6:
                return False, "Pi-hole v6 request failed."

    # v5 fallback
    try:
        params = {}
        if enable:
            params["enable"] = ""
        else:
            params["disable"] = str(int(timer_sec)) if timer_sec > 0 else ""
        if ph.get("password"):
            params["auth"] = ph["password"]
        r = requests.get(f"{ph['url']}/admin/api.php", params=params, timeout=4.0)
        if r.status_code == 200:
            try:
                body = r.json()
            except ValueError:
                body = None
            if isinstance(body, dict) and "status" in body:
                with _STATE_LOCK:
                    _PIHOLE_VERS[ph["id"]] = 5
                return True, "Enabled" if enable else "Disabled"
            return False, "Pi-hole v5 auth failed — check API token."
    except Exception as exc:
        return False, str(exc)[:110]
    return False, "Pi-hole toggle failed."


# Lifecycle, dynamic options & setup commands
def on_load(ctx: dict):
    _ensure_data_dir(ctx)
    _load_store(force=True)


def on_unload():
    with _STATE_LOCK:
        timers = list(_GUARD_TIMERS.values())
        _GUARD_TIMERS.clear()
        _PIHOLE_SIDS.clear()
        _PIHOLE_VERS.clear()
        _TEMP_HISTORY.clear()
        _GUARD_ARMED.clear()
    for t in timers:
        try:
            t.cancel()
        except Exception:
            pass


def get_options(source: str) -> list:
    _load_store(force=False)
    with _STATE_LOCK:
        hosts = list(_SSH_HOSTS.values())
        phs = list(_PIHOLES.values())
    if source == "ssh_hosts":
        return [{"value": h["id"], "label": f"{h['name']} ({h['alias']})"} for h in hosts] or [
            {"value": "", "label": "No SSH hosts saved — add one in Setup"}
        ]
    if source == "piholes":
        return [{"value": p["id"], "label": f"{p['name']} ({p['url']})"} for p in phs] or [
            {"value": "", "label": "No Pi-holes saved — add one in Setup"}
        ]
    if source == "all_targets":
        out = [{"value": f"ssh::{h['id']}", "label": f"SSH: {h['name']}"} for h in hosts]
        out += [{"value": f"ph::{p['id']}", "label": f"Pi-hole: {p['name']}"} for p in phs]
        return out or [{"value": "", "label": "No saved hosts or Pi-holes"}]
    return []


def handle_command(command_id: str, payload: dict, ctx: dict) -> dict:
    _ensure_data_dir(ctx)
    _load_store(force=False)
    log = ctx.get("log", print)

    if command_id == "save_ssh_host":
        name = str(payload.get("host_name") or "Raspberry Pi").strip()[:40]
        alias = str(payload.get("ssh_alias") or "").strip()
        if not _SAFE_SSH_RE.match(alias):
            return {"ok": False, "message": "Enter a valid SSH host alias (e.g. pi5 or pi@192.168.1.30).", "refresh_options": False}
        res, err = _ssh_telemetry(alias)
        if err or not res:
            return {"ok": False, "message": f"SSH test failed: {err}", "refresh_options": False}
        hid = _slugify(name)
        with _STATE_LOCK:
            _SSH_HOSTS[hid] = {"id": hid, "name": name, "alias": alias}
        ok_save, save_err = _save_store(log=log)
        if not ok_save:
            return {"ok": False, "message": save_err, "refresh_options": False}
        return {"ok": True, "message": f"Connected to {name} ({int(round(res['temp_c']))}°C, RAM {int(res['ram_pct'])}%).", "refresh_options": True}

    if command_id == "save_pihole":
        name = str(payload.get("pihole_name") or "Pi-hole").strip()[:40]
        url, err = _validate_http_url(payload.get("pihole_url", ""))
        if err:
            return {"ok": False, "message": err, "refresh_options": False}
        pid = _slugify(name)
        rec = {"id": pid, "name": name, "url": url, "password": str(payload.get("app_password") or "").strip()[:256]}
        with _STATE_LOCK:
            _PIHOLE_VERS.pop(pid, None)
            _PIHOLE_SIDS.pop(pid, None)
        summ, perr = _pihole_get_summary(rec)
        if perr or not summ:
            return {"ok": False, "message": f"Could not connect to Pi-hole: {perr}", "refresh_options": False}
        with _STATE_LOCK:
            _PIHOLES[pid] = rec
        ok_save, save_err = _save_store(log=log)
        if not ok_save:
            return {"ok": False, "message": save_err, "refresh_options": False}
        return {"ok": True, "message": f"Connected to {name} (Pi-hole v{summ['api_ver']} · {summ['pct']:.1f}% blocked).", "refresh_options": True}

    if command_id == "remove_target":
        tid = str(payload.get("target_id") or "")
        if tid.startswith("ssh::"):
            with _STATE_LOCK:
                _SSH_HOSTS.pop(tid[5:], None)
        elif tid.startswith("ph::"):
            pid = tid[4:]
            with _STATE_LOCK:
                _PIHOLES.pop(pid, None)
                _PIHOLE_SIDS.pop(pid, None)
                _PIHOLE_VERS.pop(pid, None)
        else:
            return {"ok": False, "message": "Select a saved host or Pi-hole.", "refresh_options": False}
        ok_save, save_err = _save_store(log=log)
        if not ok_save:
            return {"ok": False, "message": save_err, "refresh_options": False}
        return {"ok": True, "message": "Removed target.", "refresh_options": True}

    return {"ok": False, "message": f"Unknown command '{command_id}'", "refresh_options": False}


# Actions & live widgets
def _fmt_compact(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}K"
    return str(n)


def execute(action_id: str, params: dict, ctx: dict):
    _ensure_data_dir(ctx)
    _load_store(force=False)
    log = ctx.get("log", print)

    if action_id == "pihole_blocking":
        pid = str(params.get("pihole_id") or "")
        with _STATE_LOCK:
            ph = _PIHOLES.get(pid) or (next(iter(_PIHOLES.values())) if _PIHOLES else None)
        if not ph:
            log("[Berry Ops] No Pi-hole configured yet.")
            return
        mode = str(params.get("mode") or "toggle")
        try:
            pause_sec = max(10, min(86400, int(params.get("pause_seconds") or 300)))
        except (TypeError, ValueError):
            pause_sec = 300
        if mode == "toggle":
            s, serr = _pihole_get_summary(ph)
            if not s:
                log(f"[Berry Ops] Pi-hole {ph['name']} unreachable: {serr}")
                return
            enable = not bool(s.get("enabled"))
            ok, msg = _pihole_set_blocking(ph, enable, 0 if enable else pause_sec)
        elif mode == "enable":
            ok, msg = _pihole_set_blocking(ph, True, 0)
        elif mode == "pause":
            ok, msg = _pihole_set_blocking(ph, False, pause_sec)
        else:
            ok, msg = _pihole_set_blocking(ph, False, 0)
        log(f"[Berry Ops] Pi-hole {ph['name']}: {msg} (ok={ok})")
        return

    hid = str(params.get("host_id") or "")
    with _STATE_LOCK:
        host = _SSH_HOSTS.get(hid) or (next(iter(_SSH_HOSTS.values())) if _SSH_HOSTS else None)
    if not host or not _SAFE_SSH_RE.match(host.get("alias", "")):
        log("[Berry Ops] No SSH host configured yet.")
        return
    if action_id == "pi_service":
        unit = str(params.get("unit_name") or "").strip()
        act = str(params.get("action") or "restart")
        if not _SAFE_UNIT_RE.match(unit) or act not in ("start", "stop", "restart"):
            log("[Berry Ops] Invalid systemd unit or action.")
            return
        ssh_bin = shutil.which("ssh")
        if not ssh_bin:
            log("[Berry Ops] System 'ssh' command not found on PATH.")
            return
        run_kwargs = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)} if os.name == "nt" else {}
        try:
            proc = subprocess.run(
                [ssh_bin, "-o", "BatchMode=yes", "-o", "ConnectTimeout=4", "--", host["alias"], f"sudo -n systemctl {act} {unit}"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                timeout=6,
                shell=False,
                **run_kwargs,
            )
            if proc.returncode != 0:
                err_txt = proc.stderr.decode("utf-8", errors="replace").strip()[:120]
                log(f"[Berry Ops] systemctl {act} {unit} failed on {host['name']}: {err_txt or f'exit {proc.returncode}'}")
            else:
                log(f"[Berry Ops] systemctl {act} {unit} on {host['name']}")
        except (subprocess.TimeoutExpired, OSError) as exc:
            log(f"[Berry Ops] systemctl {act} {unit} error on {host['name']}: {exc}")
        return

    if action_id == "pi_reboot":
        sid = ctx.get("slot_id")
        set_lbl = ctx.get("set_slot_label")
        if bool(params.get("safety_guard", True)):
            gkey = f"reboot::{host['id']}"
            now = time.time()
            with _STATE_LOCK:
                exp = _GUARD_ARMED.get(gkey, 0.0)
                if now > exp:
                    arm_exp = now + 5.0
                    _GUARD_ARMED[gkey] = arm_exp
                    if sid and callable(set_lbl):
                        set_lbl(sid, f"Confirm Reboot\n{host['name'][:12]}")

                        def _clear_arm(k=gkey, expected=arm_exp, s_id=sid, fn=set_lbl, hname=host["name"]):
                            with _STATE_LOCK:
                                if _GUARD_ARMED.get(k) != expected:
                                    return
                                _GUARD_ARMED.pop(k, None)
                                _GUARD_TIMERS.pop(k, None)
                            try:
                                fn(s_id, f"Reboot\n{hname[:12]}")
                            except Exception:
                                pass

                        old_t = _GUARD_TIMERS.pop(gkey, None)
                        if old_t is not None:
                            try:
                                old_t.cancel()
                            except Exception:
                                pass
                        tmr = threading.Timer(5.1, _clear_arm)
                        tmr.daemon = True
                        _GUARD_TIMERS[gkey] = tmr
                        tmr.start()
                    log(f"[Berry Ops] Reboot armed for {host['name']} — press again within 5s.")
                    return
                _GUARD_ARMED.pop(gkey, None)
                old_t = _GUARD_TIMERS.pop(gkey, None)
                if old_t is not None:
                    try:
                        old_t.cancel()
                    except Exception:
                        pass
        ssh_bin = shutil.which("ssh")
        if not ssh_bin:
            log("[Berry Ops] System 'ssh' command not found on PATH.")
            return
        run_kwargs = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)} if os.name == "nt" else {}
        try:
            proc = subprocess.run(
                [ssh_bin, "-o", "BatchMode=yes", "-o", "ConnectTimeout=4", "--", host["alias"], "sudo -n reboot"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                timeout=6,
                shell=False,
                **run_kwargs,
            )
            if proc.returncode != 0:
                err_txt = proc.stderr.decode("utf-8", errors="replace").strip()[:120]
                log(f"[Berry Ops] Reboot failed for {host['name']}: {err_txt or f'exit {proc.returncode}'}")
            else:
                log(f"[Berry Ops] Sent reboot to {host['name']}")
                if sid and callable(set_lbl):
                    set_lbl(sid, f"Reboot\n{host['name'][:12]}")
        except (subprocess.TimeoutExpired, OSError) as exc:
            log(f"[Berry Ops] Reboot error for {host['name']}: {exc}")


def poll_widget(widget_id: str, params: dict, ctx: dict):
    _ensure_data_dir(ctx)
    _load_store(force=False)
    theme = ctx.get("theme") if isinstance(ctx, dict) else None
    accent = (theme or {}).get("accent") or "#22c55e"

    if widget_id == "pi_dashboard_strip":
        try:
            span = max(2, min(4, int(params.get("span") or 4)))
        except (TypeError, ValueError):
            span = 4
        hid = str(params.get("host_id") or "")
        pid = str(params.get("pihole_id") or "")
        with _STATE_LOCK:
            host = _SSH_HOSTS.get(hid) or (next(iter(_SSH_HOSTS.values())) if _SSH_HOSTS else None)
            ph = _PIHOLES.get(pid) or (next(iter(_PIHOLES.values())) if _PIHOLES else None)
        if not host and not ph:
            items = [
                ("Pi Temp", "Setup", 0.0, accent),
                ("Pi RAM", "--", 0.0, "#64748b"),
                ("Pi Disk", "--", 0.0, "#64748b"),
                ("Pi-hole", "--", 0.0, "#64748b"),
            ]
            uri = _render_pi_strip_svg(items[:span], span, theme=theme)
            return {"label": "", "image": uri, "color": "", "col_span": span}
        items = []
        if host:
            res, err = _ssh_telemetry(host["alias"])
            if res and not err:
                tc = res["temp_c"]
                tcol = "#ef4444" if tc >= 78 else ("#f59e0b" if tc >= 65 else accent)
                items.append((f"{host['name'][:10]} Temp", f"{int(round(tc))}C", min(100.0, tc), tcol))
                items.append(("Pi RAM", f"{int(res['ram_pct'])}%", res["ram_pct"], "#a855f7"))
                items.append(("Pi Disk", f"{int(res['disk_pct'])}%", res["disk_pct"], "#38bdf8"))
            else:
                items.append((host["name"][:12], "Offline", 0.0, "#ef4444"))
                items.append(("Pi RAM", "--", 0.0, "#64748b"))
                items.append(("Pi Disk", "--", 0.0, "#64748b"))
        if ph:
            s, perr = _pihole_get_summary(ph)
            if s and not perr:
                col = "#22c55e" if s["enabled"] else "#ef4444"
                items.append(("Pi-hole" if s["enabled"] else "Pi-hole PAUSED", f"{s['pct']:.1f}%", s["pct"], col))
            else:
                items.append(("Pi-hole", "Offline", 0.0, "#ef4444"))
        while len(items) < span:
            items.append(("Berry Ops", "--", 0.0, "#64748b"))
        uri = _render_pi_strip_svg(items[:span], span, theme=theme)
        return {"label": "", "image": uri, "color": "", "col_span": span}

    if widget_id in ("pihole_status", "pihole_stats"):
        pid = str(params.get("pihole_id") or "")
        with _STATE_LOCK:
            ph = _PIHOLES.get(pid) or (next(iter(_PIHOLES.values())) if _PIHOLES else None)
        if not ph:
            return {"label": "Add Pi-hole\nin Setup", "color": ""}
        s, err = _pihole_get_summary(ph)
        if err or not s:
            return {"label": f"Unreachable\n{ph['name'][:11]}", "color": "#92400e"}
        if widget_id == "pihole_status":
            if s["enabled"]:
                return {"label": f"Protected\n{s['pct']:.1f}% Blk", "color": "#166534"}
            tmr = int(s["timer"])
            sub = f"{tmr // 60}m{tmr % 60:02d}s left" if tmr > 0 else "Disabled"
            return {"label": f"Paused\n{sub}", "color": "#991b1b"}
        metric = str(params.get("metric") or "pct_blocked")
        if metric == "queries":
            return {"label": f"{_fmt_compact(s['total'])} Qry\n{s['clients']} Clients", "color": "#1e293b"}
        if metric == "domains":
            return {"label": f"{_fmt_compact(s['domains'])}\nBlocklist", "color": "#1e293b"}
        return {"label": f"{s['pct']:.1f}% Blk\n{_fmt_compact(s['blocked'])} Ads", "color": "#166534" if s["enabled"] else "#991b1b"}

    hid = str(params.get("host_id") or "")
    with _STATE_LOCK:
        host = _SSH_HOSTS.get(hid) or (next(iter(_SSH_HOSTS.values())) if _SSH_HOSTS else None)
    if not host:
        return {"label": "Add Pi SSH\nin Setup", "color": ""}
    res, err = _ssh_telemetry(host["alias"])
    if err or not res:
        return {"label": f"Offline\n{host['name'][:11]}", "color": "#7f1d1d"}

    if widget_id == "pi_temp_spark":
        with _STATE_LOCK:
            hist = _TEMP_HISTORY.setdefault(host["id"], deque(maxlen=12))
            hist.append(res["temp_c"])
            pts = list(hist)
        uri = _render_sparkline_svg(host["name"], pts, res["undervolt"] or res["throttled"], theme=theme)
        return {"label": "", "image": uri, "color": ""}

    # pi_health
    alert = res["undervolt"] or res["throttled"]
    if alert:
        tag = "UNDERVOLT!" if res["undervolt"] else "THROTTLED!"
        return {"label": f"{tag}\n{host['name'][:11]}", "color": "#991b1b"}
    col = "#991b1b" if res["ram_pct"] >= 88 or res["disk_pct"] >= 90 else "#166534"
    return {"label": f"R{int(res['ram_pct'])}% D{int(res['disk_pct'])}%\n{host['name'][:11]}", "color": col}


def on_widget_press(widget_id: str, params: dict, ctx: dict):
    if widget_id in ("pihole_status", "pi_dashboard_strip"):
        execute("pihole_blocking", {"pihole_id": params.get("pihole_id", ""), "mode": "toggle", "pause_seconds": 300}, ctx)
