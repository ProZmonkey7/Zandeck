"""
Zandeck Add-On: Server Deck (CubeCoders AMP Control)
Drop this file into your Zandeck `addons/` folder and click "Reload Folder".

Monitor and control self-hosted CubeCoders AMP game server instances (both
centralized ADS controllers and standalone AMP instances) directly from your pad.
Includes real-time status & metrics tiles, double-press safety guards for
shutdowns/restarts, console commands, backups, and AMP webhook triggers.

Uses only stdlib/bundled packages - uses Python's standard library + `requests`.
Tip: Create a dedicated AMP user account for Zandeck instead of your main admin login.
"""

import ipaddress
import json
import os
import re
import socket
import threading
import time
import urllib.parse

try:
    import requests
except ImportError:
    requests = None


# CUSTOM SERVER DECK SVGs (32x32, emerald/slate server rack aesthetic)
_SVG_SERVER = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<rect x="5" y="5" width="22" height="9" rx="2.5" fill="rgba(16,185,129,0.16)" stroke="#f3e5d8" stroke-width="2"/>'
    '<rect x="5" y="18" width="22" height="9" rx="2.5" fill="rgba(16,185,129,0.16)" stroke="#f3e5d8" stroke-width="2"/>'
    '<circle cx="10" cy="9.5" r="1.6" fill="#10b981"/>'
    '<circle cx="10" cy="22.5" r="1.6" fill="#10b981"/>'
    '<path d="M15 9.5h8M15 22.5h8" stroke="#f3e5d8" stroke-width="2" stroke-linecap="round"/>'
    '</svg>'
)

_SVG_POWER = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<path d="M11.2 9.4a9 9 0 1 0 9.6 0" fill="none" stroke="#f3e5d8" stroke-width="2.2" stroke-linecap="round"/>'
    '<path d="M16 6v9" stroke="#10b981" stroke-width="2.5" stroke-linecap="round"/>'
    '</svg>'
)

_SVG_BACKUP = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<rect x="6" y="5" width="20" height="22" rx="3" fill="rgba(16,185,129,0.16)" stroke="#f3e5d8" stroke-width="2"/>'
    '<path d="M10 5v7h11V5" fill="none" stroke="#10b981" stroke-width="2"/>'
    '<rect x="10" y="17" width="12" height="6" rx="1.5" fill="#10b981"/>'
    '</svg>'
)

_SVG_CONSOLE = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<rect x="4" y="6" width="24" height="20" rx="3.5" fill="rgba(16,185,129,0.14)" stroke="#f3e5d8" stroke-width="2"/>'
    '<path d="M9.5 13l3.8 3-3.8 3M15.5 19h7" fill="none" stroke="#10b981" stroke-width="2.2" '
    'stroke-linecap="round" stroke-linejoin="round"/>'
    '</svg>'
)

_SVG_METRICS = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<rect x="4" y="6" width="24" height="20" rx="3.5" fill="rgba(16,185,129,0.14)" stroke="#f3e5d8" stroke-width="2"/>'
    '<path d="M8 21l4.5-6 4 3.5L23.5 11" fill="none" stroke="#10b981" stroke-width="2.3" '
    'stroke-linecap="round" stroke-linejoin="round"/>'
    '</svg>'
)

_SVG_WEBHOOK = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<circle cx="16" cy="9" r="3" fill="#10b981"/>'
    '<circle cx="9.5" cy="22" r="3" fill="#f3e5d8"/>'
    '<circle cx="22.5" cy="22" r="3" fill="#f3e5d8"/>'
    '<path d="M14.5 11.5L11 19M17.5 11.5L21 19M12.5 22h7" stroke="#10b981" stroke-width="2" stroke-linecap="round"/>'
    '</svg>'
)

_SVG_OVERVIEW = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<rect x="5" y="5" width="9" height="9" rx="2" fill="#10b981"/>'
    '<rect x="18" y="5" width="9" height="9" rx="2" fill="rgba(243,229,216,0.22)" stroke="#f3e5d8" stroke-width="1.8"/>'
    '<rect x="5" y="18" width="9" height="9" rx="2" fill="rgba(243,229,216,0.22)" stroke="#f3e5d8" stroke-width="1.8"/>'
    '<rect x="18" y="18" width="9" height="9" rx="2" fill="#10b981"/>'
    '</svg>'
)


# AMP state code map
_AMP_STATES = {
    0: ("Stopped", "#7f1d1d"),
    5: ("PreStart", "#92400e"),
    7: ("Config", "#92400e"),
    10: ("Starting", "#92400e"),
    20: ("Online", "#166534"),
    30: ("Restarting", "#92400e"),
    40: ("Stopping", "#92400e"),
    45: ("Stopping", "#92400e"),
    50: ("Updating", "#1d4ed8"),
    60: ("Migrating", "#1d4ed8"),
    70: ("Installing", "#1d4ed8"),
    75: ("Installing", "#1d4ed8"),
    80: ("Scheduled", "#475569"),
    100: ("Sleeping", "#334155"),
    200: ("Waiting", "#475569"),
    250: ("Failed", "#991b1b"),
    999: ("Indeterm", "#475569"),
}


# Add-on manifest
ADDON = {
    "id": "server_deck",
    "name": "Server Deck",
    "version": "1.0.0",
    "author": "Zandeck",
    "description": (
        "Monitor and control CubeCoders AMP game server panels (ADS & standalone). "
        "Live status/CPU/player tiles, double-press safety guards, backups, console commands, and webhooks."
    ),
    "color": "#10b981",
    "icons": {
        "server": _SVG_SERVER,
        "power": _SVG_POWER,
        "backup": _SVG_BACKUP,
        "console": _SVG_CONSOLE,
        "metrics": _SVG_METRICS,
        "webhook": _SVG_WEBHOOK,
        "overview": _SVG_OVERVIEW,
    },
    "setup": [
        {
            "id": "connect_panel",
            "title": "1. Connect CubeCoders AMP Panel",
            "description": (
                "Connect an ADS controller or standalone AMP instance. Use a dedicated AMP user "
                "account for your macro pad rather than your main admin login."
            ),
            "fields": [
                {
                    "name": "panel_name",
                    "label": "Panel Nickname",
                    "type": "text",
                    "default": "Home AMP",
                    "placeholder": "e.g. Home AMP or Game Box",
                },
                {
                    "name": "base_url",
                    "label": "AMP Web URL",
                    "type": "text",
                    "default": "",
                    "placeholder": "http://192.168.1.50:8080",
                },
                {
                    "name": "username",
                    "label": "AMP Username",
                    "type": "text",
                    "default": "",
                    "placeholder": "zandeck_bot",
                },
                {
                    "name": "password",
                    "label": "AMP Password / Token",
                    "type": "text",
                    "default": "",
                    "placeholder": "Stored locally, never logged",
                },
                {
                    "name": "verify_tls",
                    "label": "Verify HTTPS SSL Certificate",
                    "type": "checkbox",
                    "default": True,
                },
            ],
            "buttons": [
                {"id": "connect_sync", "label": "Connect & Sync Instances", "variant": "primary"},
            ],
        },
        {
            "id": "manage_panels",
            "title": "2. Manage Connected Panels",
            "description": "Re-sync game server instances after adding new servers, or remove a panel.",
            "fields": [
                {
                    "name": "panel_id",
                    "label": "Saved AMP Panel",
                    "type": "dynamic_select",
                    "source": "panels",
                    "default": "",
                }
            ],
            "buttons": [
                {"id": "sync_panel", "label": "Re-Sync Instances", "variant": "primary"},
                {"id": "remove_panel", "label": "Remove Panel", "variant": "secondary"},
            ],
        },
    ],
    "actions": [
        {
            "id": "power_control",
            "label": "Server Power",
            "description": "Start, Stop, Restart, Sleep, Kill, or Update a server with optional double-press safety guard.",
            "icon": "power",
            "fields": [
                {
                    "name": "instance_key",
                    "label": "Game Server Instance",
                    "type": "dynamic_select",
                    "source": "instances",
                    "default": "",
                },
                {
                    "name": "operation",
                    "label": "Power Action",
                    "type": "select",
                    "default": "start",
                    "options": [
                        {"value": "start", "label": "Start Server"},
                        {"value": "stop", "label": "Stop Server (Graceful)"},
                        {"value": "restart", "label": "Restart Server"},
                        {"value": "sleep", "label": "Sleep Server"},
                        {"value": "update", "label": "Update Application"},
                        {"value": "kill", "label": "Force Kill (Emergency)"},
                    ],
                },
                {
                    "name": "safety_guard",
                    "label": "Safety Guard (Double-press within 5s for Stop/Restart/Kill)",
                    "type": "checkbox",
                    "default": True,
                },
            ],
        },
        {
            "id": "take_backup",
            "label": "Take Backup",
            "description": "Trigger an immediate Local File Backup on a game server instance.",
            "icon": "backup",
            "fields": [
                {
                    "name": "instance_key",
                    "label": "Game Server Instance",
                    "type": "dynamic_select",
                    "source": "instances",
                    "default": "",
                },
                {
                    "name": "title",
                    "label": "Backup Title",
                    "type": "text",
                    "default": "Zandeck Quick Backup",
                    "placeholder": "Backup name...",
                },
                {
                    "name": "sticky",
                    "label": "Mark backup as Sticky (prevent auto-prune)",
                    "type": "checkbox",
                    "default": False,
                },
            ],
        },
        {
            "id": "console_cmd",
            "label": "Console Cmd",
            "description": "Send a command directly to the running server console.",
            "icon": "console",
            "fields": [
                {
                    "name": "instance_key",
                    "label": "Game Server Instance",
                    "type": "dynamic_select",
                    "source": "instances",
                    "default": "",
                },
                {
                    "name": "command",
                    "label": "Console Command",
                    "type": "text",
                    "default": "say Hello from Zandeck!",
                    "placeholder": "e.g. save-all or say Restarting in 5m",
                },
            ],
        },
        {
            "id": "trigger_webhook",
            "label": "AMP Webhook",
            "description": "Trigger an AMP Scheduler Webhook Event on an instance.",
            "icon": "webhook",
            "fields": [
                {
                    "name": "instance_key",
                    "label": "Game Server Instance",
                    "type": "dynamic_select",
                    "source": "instances",
                    "default": "",
                },
                {
                    "name": "event_name",
                    "label": "Webhook Event Trigger",
                    "type": "text",
                    "default": "zandeck_trigger",
                    "placeholder": "Event name configured in AMP",
                },
                {
                    "name": "args_text",
                    "label": "Optional Payload Text",
                    "type": "text",
                    "default": "",
                    "placeholder": "Optional message/argument",
                },
            ],
        },
    ],
    "widgets": [
        {
            "id": "instance_status",
            "label": "Server Tile",
            "description": "Live server state (Online/Stopped/Updating) + active player count & color indicator.",
            "icon": "server",
            "interval": 6,
            "fields": [
                {
                    "name": "instance_key",
                    "label": "Game Server Instance",
                    "type": "dynamic_select",
                    "source": "instances",
                    "default": "",
                },
                {
                    "name": "press_behavior",
                    "label": "On Key Press",
                    "type": "select",
                    "default": "toggle_guarded",
                    "options": [
                        {"value": "toggle_guarded", "label": "Start / Guarded Stop"},
                        {"value": "start_only", "label": "Start Only"},
                        {"value": "refresh", "label": "Refresh Status Only"},
                    ],
                },
            ],
        },
        {
            "id": "instance_metrics",
            "label": "Server Metrics",
            "description": "Live CPU % and RAM usage readout for a specific game server.",
            "icon": "metrics",
            "interval": 6,
            "fields": [
                {
                    "name": "instance_key",
                    "label": "Game Server Instance",
                    "type": "dynamic_select",
                    "source": "instances",
                    "default": "",
                }
            ],
        },
        {
            "id": "panel_overview",
            "label": "AMP Overview",
            "description": "Shows how many game servers are currently running on an AMP panel.",
            "icon": "overview",
            "interval": 10,
            "fields": [
                {
                    "name": "panel_id",
                    "label": "AMP Panel",
                    "type": "dynamic_select",
                    "source": "panels",
                    "default": "",
                }
            ],
        },
        {
            "id": "server_strip",
            "label": "Game Server Strip",
            "description": "Wide multi-slot bar showing Server State/Players, CPU %, and Memory usage side-by-side.",
            "icon": "metrics",
            "interval": 6,
            "fields": [
                {
                    "name": "instance_key",
                    "label": "Game Server Instance",
                    "type": "dynamic_select",
                    "source": "instances",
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
            "id": "server_deck_console",
            "name": "Server Deck AMP Console",
            "description": "Live AMP panel overview, instance status & metrics, start/stop/restart, quick backups, and 4-key Server Strip.",
            "slots": {
                "1": {"label": "Panel", "type": "addon_widget", "color": "", "data": {"addon_id": "server_deck", "widget_id": "panel_overview", "params": {"panel_id": ""}}},
                "2": {"label": "Instance", "type": "addon_widget", "color": "", "data": {"addon_id": "server_deck", "widget_id": "instance_status", "params": {"instance_key": "", "press_behavior": "toggle_guarded"}}},
                "3": {"label": "Metrics", "type": "addon_widget", "color": "", "data": {"addon_id": "server_deck", "widget_id": "instance_metrics", "params": {"instance_key": ""}}},
                "4": {"label": "Backup", "type": "addon", "color": "", "icon": "disk", "data": {"addon_id": "server_deck", "action_id": "take_backup", "params": {"instance_key": "", "title": "Zandeck Quick Backup", "sticky": False}}},
                "5": {"label": "Webhook", "type": "addon", "color": "", "icon": "webhook", "data": {"addon_id": "server_deck", "action_id": "trigger_webhook", "params": {"instance_key": "", "event_name": "zandeck_trigger", "args_text": ""}}},
                "6": {"label": "Start", "type": "addon", "color": "#166534", "icon": "power", "data": {"addon_id": "server_deck", "action_id": "power_control", "params": {"instance_key": "", "operation": "start", "safety_guard": True}}},
                "7": {"label": "Restart", "type": "addon", "color": "", "icon": "swap", "data": {"addon_id": "server_deck", "action_id": "power_control", "params": {"instance_key": "", "operation": "restart", "safety_guard": True}}},
                "8": {"label": "Stop", "type": "addon", "color": "#991b1b", "icon": "power", "data": {"addon_id": "server_deck", "action_id": "power_control", "params": {"instance_key": "", "operation": "stop", "safety_guard": True}}},
                "9": {"label": "Announce", "type": "addon", "color": "", "icon": "text", "data": {"addon_id": "server_deck", "action_id": "console_cmd", "params": {"instance_key": "", "command": "say Server maintenance in 5 minutes!"}}},
                "11": {"label": "Server Strip", "type": "addon_widget", "color": "", "col_span": 4, "data": {"addon_id": "server_deck", "widget_id": "server_strip", "params": {"instance_key": "", "span": "4"}}},
                "15": {"label": "Next Deck", "type": "switch_profile", "color": "", "icon": "swap", "data": {"profile_id": "_next"}},
            },
        },
    ],
}


# State, persistence & validation
_STATE_LOCK = threading.RLock()
_DATA_DIR = ""
_LOADED = False
_LOADED_DIR = ""
_PANELS: dict = {}          # panel_id -> {id, name, base_url, username, password, verify_tls, is_ads, instances:[...]}
_SESSIONS: dict = {}        # (panel_id, instance_id_or_root) -> {"sid": str, "ts": float}
_GUARD_ARMED: dict = {}     # guard_key -> expires_ts
_GUARD_TIMERS: dict = {}    # guard_key -> threading.Timer
_OVERVIEW_CACHE: dict = {}  # panel_id -> {"running": int, "total": int, "ok": bool, "ts": float}
_OVERVIEW_INFLIGHT: set = set()
_OVERVIEW_TTL = 45.0

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
_SAFE_PANEL_ID_RE = re.compile(r"^[a-z0-9_]{1,48}$")
_GUARD_OPS = {"stop", "restart", "kill", "sleep"}


def _ensure_data_dir(ctx: dict | None = None) -> str:
    global _DATA_DIR
    if ctx and ctx.get("data_dir"):
        _DATA_DIR = str(ctx["data_dir"])
    elif not _DATA_DIR:
        _DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".data", "server_deck")
    os.makedirs(_DATA_DIR, exist_ok=True)
    return _DATA_DIR


def _panels_file() -> str:
    return os.path.join(_ensure_data_dir(), "panels.json")


def _slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")[:36]
    return s or f"amp_{int(time.time()) % 100000}"


def _validate_amp_url(raw_url: str) -> tuple[str, str]:
    """Validate AMP panel URL (http/https only, blocks cloud metadata link-local IPs & userinfo)."""
    s = str(raw_url or "").strip().rstrip("/")
    if not s:
        return "", "Enter your AMP Web URL (e.g. http://192.168.1.50:8080)."
    if "://" not in s:
        if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:(?!\d)", s):
            return "", "Only http:// and https:// URLs are allowed."
        s = "http://" + s
    try:
        parsed = urllib.parse.urlparse(s)
        _ = parsed.port
    except Exception:
        return "", "Invalid AMP URL format."
    if parsed.scheme not in ("http", "https"):
        return "", "Only http:// and https:// URLs are allowed."
    if parsed.username or parsed.password:
        return "", "Do not embed credentials inside the URL; use the Username & Password fields."
    host = (parsed.hostname or "").strip()
    if not host or any(ch in host for ch in ("/", "\\", " ", "@", "(", ")")):
        return "", "AMP URL must include a valid hostname or IP address."

    # Block link-local / cloud metadata ranges (e.g., 169.254.169.254)
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_link_local or ip.is_multicast or ip.is_unspecified:
            return "", "Link-local and multicast addresses are not allowed."
    except ValueError:
        try:
            resolved = socket.gethostbyname(host)
            rip = ipaddress.ip_address(resolved)
            if rip.is_link_local or rip.is_multicast:
                return "", "Hostname resolves to a blocked link-local address."
        except Exception:
            pass

    clean = f"{parsed.scheme}://{parsed.netloc}{parsed.path}".rstrip("/")
    return clean, ""


def _load_panels(force: bool = False):
    global _LOADED, _LOADED_DIR
    cur_dir = _ensure_data_dir()
    with _STATE_LOCK:
        if not force and _LOADED and _LOADED_DIR == cur_dir:
            return
    path = _panels_file()
    if not os.path.isfile(path):
        with _STATE_LOCK:
            _LOADED = True
            _LOADED_DIR = cur_dir
        return
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        if not isinstance(raw, dict):
            with _STATE_LOCK:
                _LOADED = True
                _LOADED_DIR = cur_dir
            return
        loaded = {}
        for pid, rec in raw.items():
            if not isinstance(rec, dict) or not _SAFE_PANEL_ID_RE.match(str(pid)):
                continue
            url, err = _validate_amp_url(rec.get("base_url", ""))
            if err:
                continue
            loaded[str(pid)] = {
                "id": str(pid),
                "name": str(rec.get("name") or pid)[:48],
                "base_url": url,
                "username": str(rec.get("username") or "")[:96],
                "password": str(rec.get("password") or "")[:256],
                "verify_tls": bool(rec.get("verify_tls", True)),
                "is_ads": bool(rec.get("is_ads", True)),
                "instances": rec.get("instances") if isinstance(rec.get("instances"), list) else [],
            }
        with _STATE_LOCK:
            _PANELS.clear()
            _PANELS.update(loaded)
            _LOADED = True
            _LOADED_DIR = cur_dir
    except Exception:
        with _STATE_LOCK:
            _LOADED = True
            _LOADED_DIR = cur_dir


def _save_panels():
    path = _panels_file()
    with _STATE_LOCK:
        payload = dict(_PANELS)
        tmp = f"{path}.{threading.get_ident()}.tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2)
            try:
                os.chmod(tmp, 0o600)
            except OSError:
                pass
            os.replace(tmp, path)
        except Exception:
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)
            except OSError:
                pass


# Cubecoders AMP HTTP JSON API client
def _amp_post(panel: dict, endpoint: str, body: dict | None = None, session_id: str = "", timeout: float = 5.0) -> tuple[dict | list | None, str]:
    if requests is None:
        return None, "Python 'requests' package is required."
    base = panel["base_url"]
    url = f"{base}/{endpoint.lstrip('/')}"
    payload = dict(body or {})
    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
    }
    if session_id:
        headers["Authorization"] = f"Bearer {session_id}"
        payload["SESSIONID"] = session_id
    try:
        r = requests.post(
            url,
            json=payload,
            headers=headers,
            timeout=timeout,
            verify=bool(panel.get("verify_tls", True)),
        )
        if r.status_code >= 400:
            return None, f"HTTP {r.status_code} from AMP panel"
        if not r.content or not r.content.strip():
            return {}, ""
        data = r.json()
        if isinstance(data, dict) and data.get("Title") and data.get("Message"):
            return None, f"{data.get('Title')}: {data.get('Message')}"[:140]
        return data, ""
    except Exception as exc:
        return None, str(exc)[:140]


def _login(panel: dict, instance_id: str = "") -> tuple[str, str]:
    cache_key = (panel["id"], instance_id or "__root__")
    now = time.time()
    with _STATE_LOCK:
        cached = _SESSIONS.get(cache_key)
    if cached and (now - cached["ts"]) < 240:
        return cached["sid"], ""

    if instance_id and panel.get("is_ads", True):
        if not _SAFE_ID_RE.match(instance_id):
            return "", "Invalid AMP instance ID."
        endpoint = f"API/ADSModule/Servers/{urllib.parse.quote(instance_id, safe='')}/API/Core/Login"
    else:
        endpoint = "API/Core/Login"

    data, err = _amp_post(
        panel,
        endpoint,
        {
            "username": panel.get("username", ""),
            "password": panel.get("password", ""),
            "token": "",
            "rememberMe": False,
        },
        timeout=6.0,
    )
    if err or not isinstance(data, dict):
        return "", err or "AMP login failed."

    sid = str(data.get("sessionID") or data.get("SESSIONID") or "")
    if not sid or data.get("success") is False:
        reason = str(data.get("resultReason") or "Invalid AMP credentials or permissions.")
        return "", reason[:120]

    with _STATE_LOCK:
        _SESSIONS[cache_key] = {"sid": sid, "ts": now}
    return sid, ""


def _amp_call(panel: dict, endpoint: str, body: dict | None = None, instance_id: str = "") -> tuple[dict | list | None, str]:
    sid, err = _login(panel, instance_id=instance_id)
    if err:
        return None, err
    if instance_id and panel.get("is_ads", True):
        if not _SAFE_ID_RE.match(instance_id):
            return None, "Invalid AMP instance ID."
        full_ep = f"API/ADSModule/Servers/{urllib.parse.quote(instance_id, safe='')}/API/{endpoint.lstrip('/')}"
    else:
        full_ep = f"API/{endpoint.lstrip('/')}"
    data, call_err = _amp_post(panel, full_ep, body, session_id=sid)
    if call_err:
        err_low = call_err.lower()
        is_auth_err = ("unauthorized" in err_low) or ("http 401" in err_low) or ("http 403" in err_low)
        if not is_auth_err:
            return None, call_err
        # Clear cached session and retry once on expired/unauthorized session
        with _STATE_LOCK:
            _SESSIONS.pop((panel["id"], instance_id or "__root__"), None)
        sid, err2 = _login(panel, instance_id=instance_id)
        if err2:
            return None, err2
        return _amp_post(panel, full_ep, body, session_id=sid)
    return data, ""


def _sync_panel_instances(panel: dict) -> tuple[bool, str, list]:
    sid, err = _login(panel, instance_id="")
    if err:
        return False, f"Login failed: {err}", []

    data, ads_err = _amp_post(panel, "API/ADSModule/GetInstances", {}, session_id=sid)
    instances = []

    if not ads_err and isinstance(data, list):
        for target in data:
            if not isinstance(target, dict):
                continue
            target_name = str(target.get("FriendlyName") or target.get("TargetName") or "")
            avail = target.get("AvailableInstances")
            if isinstance(avail, list):
                for inst in avail:
                    if not isinstance(inst, dict):
                        continue
                    iid = str(inst.get("InstanceID") or "").strip()
                    iname = str(inst.get("InstanceName") or "").strip()
                    if not iid or not _SAFE_ID_RE.match(iid):
                        continue
                    if str(inst.get("Module") or "").upper() == "ADS":
                        continue
                    friendly = str(inst.get("FriendlyName") or iname or iid)[:48]
                    instances.append({
                        "id": iid,
                        "instance_name": iname or friendly,
                        "name": friendly,
                        "module": str(inst.get("ModuleDisplayName") or inst.get("Module") or "Server")[:32],
                        "target": target_name[:32],
                        "running": bool(inst.get("Running", False)),
                    })
        panel["is_ads"] = True
        panel["instances"] = instances
        return True, f"Connected to ADS '{panel['name']}' - synced {len(instances)} server instance(s).", instances

    # Fallback: Standalone single AMP instance (non-ADS)
    st, st_err = _amp_post(panel, "API/Core/GetStatus", {}, session_id=sid)
    if not st_err and isinstance(st, dict):
        panel["is_ads"] = False
        instances = [{
            "id": "standalone",
            "instance_name": panel["name"],
            "name": panel["name"],
            "module": "Standalone",
            "target": "Local",
            "running": int(st.get("State") or 0) == 20,
        }]
        panel["instances"] = instances
        return True, f"Connected to standalone AMP instance '{panel['name']}'.", instances

    return False, ads_err or st_err or "Could not query AMP instances.", []


def _resolve_instance(instance_key: str) -> tuple[dict | None, dict | None]:
    _load_panels()
    with _STATE_LOCK:
        if instance_key and "::" in instance_key:
            pid, iid = instance_key.split("::", 1)
            panel = _PANELS.get(pid)
            if panel:
                for inst in panel.get("instances") or []:
                    if inst.get("id") == iid:
                        return dict(panel), dict(inst)
        # Fallback to first available instance
        for panel in _PANELS.values():
            insts = panel.get("instances") or []
            if insts:
                return dict(panel), dict(insts[0])
    return None, None


def _resolve_panel(panel_id: str) -> dict | None:
    _load_panels()
    with _STATE_LOCK:
        if panel_id and panel_id in _PANELS:
            return dict(_PANELS[panel_id])
        if _PANELS:
            return dict(next(iter(_PANELS.values())))
    return None


# Lifecycle, dynamic options & setup commands
def on_load(ctx: dict):
    _ensure_data_dir(ctx)
    _load_panels(force=True)


def on_unload():
    with _STATE_LOCK:
        timers = list(_GUARD_TIMERS.values())
        _GUARD_TIMERS.clear()
        _SESSIONS.clear()
        _GUARD_ARMED.clear()
        _OVERVIEW_CACHE.clear()
        _OVERVIEW_INFLIGHT.clear()
    for t in timers:
        try:
            t.cancel()
        except Exception:
            pass


def get_options(source: str) -> list:
    _load_panels()
    with _STATE_LOCK:
        panels = list(_PANELS.values())

    if source == "panels":
        if not panels:
            return [{"value": "", "label": "No AMP panels connected - add one in Setup"}]
        return [
            {"value": p["id"], "label": f"{p['name']} ({len(p.get('instances') or [])} servers)"}
            for p in panels
        ]

    if source == "instances":
        opts = []
        for p in panels:
            for inst in p.get("instances") or []:
                opts.append({
                    "value": f"{p['id']}::{inst['id']}",
                    "label": f"{inst['name']} ({inst.get('module', 'Server')} · {p['name']})",
                })
        if not opts:
            return [{"value": "", "label": "No AMP servers synced - connect a panel below"}]
        return opts

    return []


def handle_command(command_id: str, payload: dict, ctx: dict) -> dict:
    _ensure_data_dir(ctx)
    _load_panels()
    log = ctx.get("log", print)

    if command_id == "connect_sync":
        name = str(payload.get("panel_name") or "Home AMP").strip()[:48]
        url, err = _validate_amp_url(payload.get("base_url", ""))
        if err:
            return {"ok": False, "message": err, "refresh_options": False}
        username = str(payload.get("username") or "").strip()[:96]
        password = str(payload.get("password") or "")[:256]
        verify_tls = bool(payload.get("verify_tls", True))
        if not username or not password:
            return {"ok": False, "message": "Enter both AMP Username and Password.", "refresh_options": False}

        pid = _slugify(name)
        panel = {
            "id": pid,
            "name": name,
            "base_url": url,
            "username": username,
            "password": password,
            "verify_tls": verify_tls,
            "is_ads": True,
            "instances": [],
        }
        ok, msg, _ = _sync_panel_instances(panel)
        if not ok:
            return {"ok": False, "message": msg, "refresh_options": False}

        with _STATE_LOCK:
            _PANELS[pid] = panel
        _save_panels()
        log(f"[Server Deck] {msg}")
        return {"ok": True, "message": msg, "refresh_options": True}

    if command_id == "sync_panel":
        pid = str(payload.get("panel_id") or "").strip()
        panel = _resolve_panel(pid)
        if not panel:
            return {"ok": False, "message": "Select a connected AMP panel first.", "refresh_options": False}
        ok, msg, _ = _sync_panel_instances(panel)
        if ok:
            with _STATE_LOCK:
                _PANELS[panel["id"]] = panel
                _OVERVIEW_CACHE[panel["id"]] = {
                    "running": sum(1 for i in panel.get("instances") or [] if i.get("running")),
                    "total": len(panel.get("instances") or []),
                    "ok": True,
                    "ts": time.time(),
                }
            _save_panels()
        return {"ok": ok, "message": msg, "refresh_options": ok}

    if command_id == "remove_panel":
        pid = str(payload.get("panel_id") or "").strip()
        with _STATE_LOCK:
            removed = _PANELS.pop(pid, None)
            _OVERVIEW_CACHE.pop(pid, None)
            for k in [k for k in _SESSIONS if k[0] == pid]:
                _SESSIONS.pop(k, None)
        _save_panels()
        if not removed:
            return {"ok": False, "message": "AMP panel not found.", "refresh_options": False}
        return {"ok": True, "message": f"Removed panel '{removed['name']}'.", "refresh_options": True}

    return {"ok": False, "message": f"Unknown command '{command_id}'", "refresh_options": False}


# Actions & live widgets
def _check_safety_guard(guard_key: str, op: str, ctx: dict, label_name: str) -> bool:
    """Returns True if allowed to execute now; False if newly armed (needs 2nd press)."""
    now = time.time()
    sid = ctx.get("slot_id")
    set_lbl = ctx.get("set_slot_label")
    with _STATE_LOCK:
        exp = _GUARD_ARMED.get(guard_key, 0.0)
        if now <= exp:
            _GUARD_ARMED.pop(guard_key, None)
            old_t = _GUARD_TIMERS.pop(guard_key, None)
            if old_t is not None:
                try:
                    old_t.cancel()
                except Exception:
                    pass
            if sid and callable(set_lbl):
                set_lbl(sid, f"{op.title()}...\n{label_name[:12]}")
            return True
        arm_exp = now + 5.0
        _GUARD_ARMED[guard_key] = arm_exp

    if sid and callable(set_lbl):
        set_lbl(sid, f"Confirm {op.title()}?\n{label_name[:12]}")

        def _clear_arm(k=guard_key, expected=arm_exp, s_id=sid, fn=set_lbl, lname=label_name, action=op):
            with _STATE_LOCK:
                if _GUARD_ARMED.get(k) != expected:
                    return
                _GUARD_ARMED.pop(k, None)
                _GUARD_TIMERS.pop(k, None)
            try:
                fn(s_id, f"{action.title()}\n{lname[:12]}")
            except Exception:
                pass

        tmr = threading.Timer(5.1, _clear_arm)
        tmr.daemon = True
        with _STATE_LOCK:
            old_t = _GUARD_TIMERS.pop(guard_key, None)
            _GUARD_TIMERS[guard_key] = tmr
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
    panel, inst = _resolve_instance(str(params.get("instance_key") or ""))
    if not panel or not inst:
        log("[Server Deck] No AMP server connected yet. Open Server Deck Setup.")
        return

    iid = "" if not panel.get("is_ads", True) else inst["id"]

    if action_id == "power_control":
        op = str(params.get("operation") or "start")
        guarded = bool(params.get("safety_guard", True))
        if guarded and op in _GUARD_OPS:
            gkey = f"{panel['id']}::{inst['id']}::{op}::{ctx.get('slot_id', '')}"
            if not _check_safety_guard(gkey, op, ctx, inst["name"]):
                log(f"[Server Deck] Safety Guard armed for {op.upper()} on {inst['name']} - press again within 5s to confirm.")
                return

        ep_map = {
            "start": "Core/Start",
            "stop": "Core/Stop",
            "restart": "Core/Restart",
            "sleep": "Core/Sleep",
            "kill": "Core/Kill",
            "update": "Core/UpdateApplication",
        }
        ep = ep_map.get(op)
        if not ep:
            return

        # For ADS-stopped instances, start the instance container first and abort on error
        if op == "start" and panel.get("is_ads", True):
            start_res, start_err = _amp_call(
                panel,
                "ADSModule/StartInstance",
                {"InstanceName": inst["instance_name"]},
                instance_id="",
            )
            if start_err:
                if "already running" not in start_err.lower():
                    log(f"[Server Deck] ADS StartInstance failed for {inst['name']}: {start_err}")
                    return
            elif isinstance(start_res, dict) and start_res.get("Status") is False:
                reason = str(start_res.get("Reason") or "ADS refused to start instance")
                if "already running" not in reason.lower():
                    log(f"[Server Deck] ADS StartInstance failed for {inst['name']}: {reason}")
                    return
        _, err = _amp_call(panel, ep, {}, instance_id=iid)
        if err:
            log(f"[Server Deck] {op.title()} failed on {inst['name']}: {err}")
        else:
            log(f"[Server Deck] Sent {op.upper()} to {inst['name']}")
        return

    if action_id == "take_backup":
        title = str(params.get("title") or "Zandeck Quick Backup").strip()[:80]
        sticky = bool(params.get("sticky", False))
        _, err = _amp_call(
            panel,
            "LocalFileBackupPlugin/TakeBackup",
            {"Title": title, "Description": "Triggered from Zandeck", "Sticky": sticky},
            instance_id=iid,
        )
        if err:
            log(f"[Server Deck] Backup failed on {inst['name']}: {err}")
        else:
            log(f"[Server Deck] Backup '{title}' started on {inst['name']}")
        return

    if action_id == "console_cmd":
        cmd = str(params.get("command") or "").strip()[:300]
        if not cmd:
            log("[Server Deck] Enter a console command first.")
            return
        _, err = _amp_call(panel, "Core/SendConsoleMessage", {"message": cmd}, instance_id=iid)
        if err:
            log(f"[Server Deck] Console command failed on {inst['name']}: {err}")
        else:
            log(f"[Server Deck] Sent console command to {inst['name']}: {cmd[:60]}")
        return

    if action_id == "trigger_webhook":
        event = str(params.get("event_name") or "").strip()[:80]
        args_text = str(params.get("args_text") or "").strip()[:240]
        if not event:
            log("[Server Deck] Enter a Webhook Event Trigger name.")
            return
        _, err = _amp_call(
            panel,
            "WebhookPlugin/TriggerWebhookEvent",
            {"Trigger": event, "Args": args_text},
            instance_id=iid,
        )
        if err:
            log(f"[Server Deck] Webhook '{event}' failed on {inst['name']}: {err}")
        else:
            log(f"[Server Deck] Triggered AMP webhook '{event}' on {inst['name']}")
        return


def _safe_int(val, default: int = 0) -> int:
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def _safe_float(val, default: float = 0.0) -> float:
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _extract_metric(metrics: dict, *keys) -> tuple[float, float, str]:
    for k in keys:
        m = metrics.get(k)
        if isinstance(m, dict):
            raw = _safe_float(m.get("RawValue"), 0.0)
            mx = _safe_float(m.get("MaxValue"), 0.0)
            units = str(m.get("Units") or "")
            return raw, mx, units
    return 0.0, 0.0, ""


def _query_ads_overview(panel: dict) -> tuple[bool, int, int]:
    """Lightweight ADS running/total server count without rewriting persisted panel config."""
    data, err = _amp_call(panel, "ADSModule/GetInstances", {}, instance_id="")
    if err or not isinstance(data, list):
        return False, 0, 0
    running = 0
    total = 0
    for target in data:
        if not isinstance(target, dict):
            continue
        avail = target.get("AvailableInstances")
        if not isinstance(avail, list):
            continue
        for inst in avail:
            if not isinstance(inst, dict):
                continue
            if str(inst.get("Module") or "").upper() == "ADS":
                continue
            total += 1
            if bool(inst.get("Running", False)):
                running += 1
    return True, running, total


def _refresh_overview_async(panel: dict):
    pid = panel["id"]
    with _STATE_LOCK:
        if pid in _OVERVIEW_INFLIGHT:
            return
        _OVERVIEW_INFLIGHT.add(pid)

    def _worker():
        try:
            ok, running, total = _query_ads_overview(panel)
            with _STATE_LOCK:
                _OVERVIEW_CACHE[pid] = {"running": running, "total": total, "ok": ok, "ts": time.time()}
        finally:
            with _STATE_LOCK:
                _OVERVIEW_INFLIGHT.discard(pid)

    threading.Thread(target=_worker, daemon=True).start()


def poll_widget(widget_id: str, params: dict, ctx: dict):
    _ensure_data_dir(ctx)

    if widget_id == "panel_overview":
        panel = _resolve_panel(str(params.get("panel_id") or ""))
        if not panel:
            return {"label": "Connect AMP\nin Setup", "color": ""}
        if panel.get("is_ads", True):
            pid = panel["id"]
            now = time.time()
            with _STATE_LOCK:
                cached = _OVERVIEW_CACHE.get(pid)
            if not cached or (now - cached["ts"]) >= _OVERVIEW_TTL:
                _refresh_overview_async(panel)
            if cached:
                if not cached["ok"]:
                    return {"label": f"AMP Offline\n{panel['name'][:11]}", "color": "#7f1d1d"}
                running, total = cached["running"], cached["total"]
            else:
                insts = panel.get("instances") or []
                running = sum(1 for i in insts if i.get("running"))
                total = len(insts)
            color = "#166534" if running > 0 else "#334155"
            return {"label": f"{running}/{total} Online\n{panel['name'][:12]}", "color": color}
        st, err = _amp_call(panel, "Core/GetStatus", {}, instance_id="")
        if err or not isinstance(st, dict):
            return {"label": f"AMP Offline\n{panel['name'][:11]}", "color": "#7f1d1d"}
        s_name, s_col = _AMP_STATES.get(_safe_int(st.get("State"), 0), ("Online", "#166534"))
        return {"label": f"{s_name}\n{panel['name'][:12]}", "color": s_col}

    panel, inst = _resolve_instance(str(params.get("instance_key") or ""))
    if not panel or not inst:
        if widget_id != "server_strip":
            return {"label": "Connect AMP\nin Setup", "color": ""}
        st, err = None, "unconfigured"
    else:
        iid = "" if not panel.get("is_ads", True) else inst["id"]
        st, err = _amp_call(panel, "Core/GetStatus", {}, instance_id=iid)
        if (err or not isinstance(st, dict)) and widget_id != "server_strip":
            return {"label": f"Offline\n{inst['name'][:12]}", "color": "#7f1d1d"}

    state_code = _safe_int(st.get("State"), 0) if isinstance(st, dict) else 0
    state_label, state_color = _AMP_STATES.get(state_code, ("Offline" if err else "Unknown", "#ef4444" if err else "#475569"))
    if err == "unconfigured":
        state_label, state_color = "Setup", "#64748b"
    metrics = st.get("Metrics") if isinstance(st, dict) and isinstance(st.get("Metrics"), dict) else {}

    if widget_id == "instance_status":
        users, max_users, _ = _extract_metric(metrics, "Active Users", "Players")
        if state_code == 20 and max_users > 0:
            line1 = f"{int(users)}/{int(max_users)} Plyrs"
        else:
            line1 = state_label
        return {"label": f"{line1[:13]}\n{inst['name'][:12]}", "color": state_color}

    if widget_id == "server_strip":
        from xml.sax.saxutils import escape as _xe
        try:
            span = max(2, min(4, int(params.get("span") or 3)))
        except (TypeError, ValueError):
            span = 3
        t = ctx.get("theme") if isinstance(ctx.get("theme"), dict) else {}
        bg = t.get("panel") or "#141118"
        border = t.get("border") or "rgba(255,255,255,0.16)"
        txt = t.get("text") or "#f8fafc"
        sub = t.get("muted") or "#cbd5e1"
        accent = t.get("accent") or "#22c55e"
        srv_name = (inst["name"][:13] if inst else "AMP Server")
        if err or not isinstance(st, dict):
            items = [
                (srv_name, state_label, 0.0, state_color),
                ("Server CPU", "--", 0.0, "#64748b"),
                ("Server RAM", "--", 0.0, "#64748b"),
                ("Status", state_label[:10], 0.0, state_color),
            ][:span]
        else:
            users, max_users, _ = _extract_metric(metrics, "Active Users", "Players")
            cpu, _, _ = _extract_metric(metrics, "CPU Usage", "CPU")
            mem, mem_max, mem_unit = _extract_metric(metrics, "Memory Usage", "Memory")
            mem_pct = (mem / mem_max * 100.0) if mem_max > 0 else min(100.0, mem / 40.96)
            mem_str = f"{mem / 1024.0:.1f}GB" if (mem >= 1024 and mem_unit.upper() == "MB") else (f"{int(round(mem))}{mem_unit or 'MB'}" if mem > 0 else "--")
            ply_str = f"{int(users)}/{int(max_users)}" if max_users > 0 else state_label
            ply_pct = (users / max_users * 100.0) if max_users > 0 else (100.0 if state_code == 20 else 0.0)
            items = [
                (srv_name, ply_str, ply_pct, "#22c55e" if state_code == 20 else state_color),
                ("Server CPU", f"{int(round(cpu))}%", cpu, "#38bdf8" if cpu < 75 else "#ef4444"),
                ("Server RAM", mem_str, mem_pct, "#a855f7"),
                ("Status", state_label[:10], 100.0 if state_code == 20 else 0.0, accent),
            ][:span]
        seg_w = 86.0
        total_w = seg_w * span
        h = 94.0
        parts = [
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total_w:.0f} {h:.0f}" preserveAspectRatio="none">',
        ]
        for idx, (lbl, val, pct, col) in enumerate(items):
            x0 = idx * seg_w
            if idx > 0:
                parts.append(f'<line x1="{x0:.1f}" y1="12" x2="{x0:.1f}" y2="{h - 12:.1f}" stroke="{border}" stroke-width="1"/>')
            bw = seg_w - 14.0
            fw = round((max(0.0, min(100.0, pct)) / 100.0) * bw, 1)
            val_sz = "15" if len(val) >= 6 else ("17" if len(val) >= 5 else "19.5")
            parts.append(f'<text x="{x0 + 7:.1f}" y="22" fill="{sub}" font-family="Segoe UI, sans-serif" font-size="12" font-weight="700">{_xe(lbl[:11])}</text>')
            parts.append(f'<text x="{x0 + seg_w - 7:.1f}" y="53" text-anchor="end" fill="{txt}" font-family="Segoe UI, sans-serif" font-size="{val_sz}" font-weight="800">{_xe(val)}</text>')
            parts.append(f'<rect x="{x0 + 7:.1f}" y="72" width="{bw:.1f}" height="10" rx="5" fill="{border}"/>')
            if fw > 0.5:
                parts.append(f'<rect x="{x0 + 7:.1f}" y="72" width="{fw:.1f}" height="10" rx="5" fill="{col}"/>')
        parts.append("</svg>")
        return {"label": "", "image": "data:image/svg+xml;utf8," + urllib.parse.quote("".join(parts), safe=""), "color": "", "col_span": span}

    if widget_id == "instance_metrics":
        cpu, _, _ = _extract_metric(metrics, "CPU Usage", "CPU")
        mem, mem_max, mem_unit = _extract_metric(metrics, "Memory Usage", "Memory")
        if mem >= 1024 and mem_unit.upper() == "MB":
            mem_str = f"{mem / 1024.0:.1f}GB"
        elif mem > 0:
            mem_str = f"{int(round(mem))}{mem_unit or 'MB'}"
        else:
            mem_str = state_label
        return {"label": f"CPU {int(round(cpu))}%\n{mem_str[:12]}", "color": state_color}

    return {"label": inst["name"][:12], "color": state_color}


def on_widget_press(widget_id: str, params: dict, ctx: dict):
    _ensure_data_dir(ctx)
    if widget_id != "instance_status":
        return
    behavior = str(params.get("press_behavior") or "toggle_guarded")
    if behavior == "refresh":
        res = poll_widget("instance_status", params, ctx)
        sid = ctx.get("slot_id")
        if sid and isinstance(res, dict):
            if callable(ctx.get("set_slot_label")) and "label" in res:
                ctx["set_slot_label"](sid, res["label"])
            if callable(ctx.get("set_slot_color")) and "color" in res:
                ctx["set_slot_color"](sid, res["color"])
        return
    ikey = str(params.get("instance_key") or "")
    panel, inst = _resolve_instance(ikey)
    if not panel or not inst:
        return
    iid = "" if not panel.get("is_ads", True) else inst["id"]
    st, err = _amp_call(panel, "Core/GetStatus", {}, instance_id=iid)
    is_running = bool(not err and isinstance(st, dict) and _safe_int(st.get("State"), 0) == 20)
    if is_running and behavior == "toggle_guarded":
        execute("power_control", {"instance_key": ikey, "operation": "stop", "safety_guard": True}, ctx)
    elif not is_running:
        execute("power_control", {"instance_key": ikey, "operation": "start", "safety_guard": False}, ctx)
