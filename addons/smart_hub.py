"""
Zandeck Add-On: Smart Hub (Home Assistant Entity, Service & Dial Controller)
Drop this file into your Zandeck `addons/` folder and click "Reload Folder".

Connect directly to your Home Assistant server (local LAN or Nabu Casa HTTPS)
using a Long-Lived Access Token. Automatically syncs all entities (lights,
switches, sensors, climate thermostats, scenes, scripts, covers, locks, media
players) with live state tiles, custom label templates, full service calling,
and repeatable dimmer/thermostat dial controls.

Uses only stdlib/bundled packages - uses Python stdlib + `requests`.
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


# CUSTOM SMART HUB SVGs (32x32, home cyan-blue aesthetic)
_SVG_HOME = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<path d="M5 15.5L16 6l11 9.5V26a1.5 1.5 0 0 1-1.5 1.5h-19A1.5 1.5 0 0 1 5 26V15.5Z" '
    'fill="rgba(14,165,233,0.18)" stroke="#f3e5d8" stroke-width="2" stroke-linejoin="round"/>'
    '<circle cx="16" cy="18" r="3" fill="#0ea5e9"/>'
    '</svg>'
)

_SVG_BULB = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<path d="M16 6a7.5 7.5 0 0 0-4.5 13.5c.7.6 1.2 1.5 1.3 2.5h6.4c.1-1 .6-1.9 1.3-2.5A7.5 7.5 0 0 0 16 6Z" '
    'fill="rgba(14,165,233,0.2)" stroke="#f3e5d8" stroke-width="2"/>'
    '<path d="M13 25h6" stroke="#0ea5e9" stroke-width="2.4" stroke-linecap="round"/>'
    '</svg>'
)

_SVG_DIAL = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<circle cx="16" cy="16" r="10.5" fill="rgba(14,165,233,0.16)" stroke="#f3e5d8" stroke-width="2"/>'
    '<path d="M16 16l5-5" stroke="#0ea5e9" stroke-width="2.5" stroke-linecap="round"/>'
    '<circle cx="16" cy="16" r="2.2" fill="#f3e5d8"/>'
    '</svg>'
)

_SVG_SCENE = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<path d="M16 5l2.5 7.5L26 15l-7.5 2.5L16 25l-2.5-7.5L6 15l7.5-2.5L16 5Z" '
    'fill="rgba(14,165,233,0.22)" stroke="#0ea5e9" stroke-width="2" stroke-linejoin="round"/>'
    '</svg>'
)

_SVG_SENSOR = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<rect x="4" y="6" width="24" height="20" rx="4" fill="rgba(14,165,233,0.15)" stroke="#f3e5d8" stroke-width="2"/>'
    '<path d="M8 18h4l2.2-5 3.4 8 2.2-3h4.2" fill="none" stroke="#0ea5e9" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>'
    '</svg>'
)

_SVG_SERVICE = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<rect x="5" y="6" width="22" height="20" rx="4" fill="rgba(14,165,233,0.16)" stroke="#f3e5d8" stroke-width="2"/>'
    '<path d="M12 12l8 4-8 4v-8Z" fill="#0ea5e9"/>'
    '</svg>'
)


# Add-on manifest
ADDON = {
    "id": "smart_hub",
    "name": "Smart Hub",
    "version": "1.0.0",
    "author": "Zandeck",
    "description": (
        "Full Home Assistant integration: auto-sync all entities, real-time state & sensor tiles "
        "with color highlights and templates, call any service, trigger scenes/scripts, and step dimmers/thermostats."
    ),
    "color": "#0ea5e9",
    "icons": {
        "home": _SVG_HOME,
        "bulb": _SVG_BULB,
        "dial": _SVG_DIAL,
        "scene": _SVG_SCENE,
        "sensor": _SVG_SENSOR,
        "service": _SVG_SERVICE,
    },
    "setup": [
        {
            "id": "connect_ha",
            "title": "1. Connect Home Assistant Server",
            "description": (
                "Create a Long-Lived Access Token in Home Assistant (Profile -> Security -> Long-Lived Access Tokens) "
                "and paste it below. All lights, switches, sensors, scenes, and scripts sync automatically."
            ),
            "fields": [
                {
                    "name": "base_url",
                    "label": "Home Assistant URL",
                    "type": "text",
                    "default": "http://homeassistant.local:8123",
                    "placeholder": "http://192.168.1.100:8123 or https://xxx.ui.nabu.casa",
                },
                {
                    "name": "access_token",
                    "label": "Long-Lived Access Token",
                    "type": "text",
                    "default": "",
                    "placeholder": "eyJ0eXAiOiJKV1Qi... (stored locally, never logged)",
                },
                {
                    "name": "verify_tls",
                    "label": "Verify HTTPS SSL Certificate",
                    "type": "checkbox",
                    "default": True,
                },
            ],
            "buttons": [
                {"id": "connect_sync", "label": "Connect & Sync Entities", "variant": "primary"},
                {"id": "resync_entities", "label": "Re-Sync Entities", "variant": "secondary"},
            ],
        }
    ],
    "actions": [
        {
            "id": "entity_action",
            "label": "Entity Toggle",
            "description": "Toggle, Turn On, or Turn Off any synced Home Assistant light, switch, fan, cover, or lock.",
            "icon": "bulb",
            "fields": [
                {
                    "name": "entity_id",
                    "label": "Entity",
                    "type": "dynamic_select",
                    "source": "controllable",
                    "default": "",
                },
                {
                    "name": "action",
                    "label": "Action",
                    "type": "select",
                    "default": "toggle",
                    "options": [
                        {"value": "toggle", "label": "Toggle"},
                        {"value": "turn_on", "label": "Turn On"},
                        {"value": "turn_off", "label": "Turn Off"},
                    ],
                },
            ],
        },
        {
            "id": "call_service",
            "label": "Call Service",
            "description": "Invoke any Home Assistant domain/service with optional JSON service data.",
            "icon": "service",
            "fields": [
                {
                    "name": "service",
                    "label": "Service (domain/service)",
                    "type": "text",
                    "default": "light/turn_on",
                    "placeholder": "e.g. light/turn_on or climate/set_temperature",
                },
                {
                    "name": "entity_id",
                    "label": "Target Entity (Optional)",
                    "type": "dynamic_select",
                    "source": "all_entities",
                    "default": "",
                },
                {
                    "name": "service_data_json",
                    "label": "Extra JSON Data (Optional)",
                    "type": "text",
                    "default": "",
                    "placeholder": 'e.g. {"brightness_pct": 60}',
                },
            ],
        },
        {
            "id": "step_dial",
            "label": "Dimmer / Dial",
            "description": "Repeatable dial/key to step light brightness, thermostat temp, or media volume up/down.",
            "icon": "dial",
            "repeatable": True,
            "fields": [
                {
                    "name": "entity_id",
                    "label": "Light / Climate / Media Entity",
                    "type": "dynamic_select",
                    "source": "controllable",
                    "default": "",
                },
                {
                    "name": "step_mode",
                    "label": "Dial Adjustment",
                    "type": "select",
                    "default": "bright_up",
                    "options": [
                        {"value": "bright_up", "label": "Light Brightness +10%"},
                        {"value": "bright_down", "label": "Light Brightness -10%"},
                        {"value": "temp_up", "label": "Thermostat +1°"},
                        {"value": "temp_down", "label": "Thermostat -1°"},
                        {"value": "vol_up", "label": "Media Volume +5%"},
                        {"value": "vol_down", "label": "Media Volume -5%"},
                    ],
                },
            ],
        },
        {
            "id": "trigger_scene",
            "label": "Scene / Script",
            "description": "Activate a Home Assistant Scene or run a Script in one tap.",
            "icon": "scene",
            "fields": [
                {
                    "name": "entity_id",
                    "label": "Scene or Script",
                    "type": "dynamic_select",
                    "source": "scenes_scripts",
                    "default": "",
                }
            ],
        },
    ],
    "widgets": [
        {
            "id": "live_entity",
            "label": "HA Entity Live",
            "description": "Real-time entity tile with state color highlight and custom label template. Tap to toggle!",
            "icon": "home",
            "interval": 4,
            "fields": [
                {
                    "name": "entity_id",
                    "label": "Entity",
                    "type": "dynamic_select",
                    "source": "all_entities",
                    "default": "",
                },
                {
                    "name": "label_template",
                    "label": "Label Template (Optional)",
                    "type": "text",
                    "default": "",
                    "placeholder": "e.g. {state} {unit} or {brightness}%",
                },
                {
                    "name": "on_color",
                    "label": "Active ('on') Tile Color",
                    "type": "select",
                    "default": "#b45309",
                    "options": [
                        {"value": "#b45309", "label": "Warm Amber (Lights)"},
                        {"value": "#166534", "label": "Emerald Green"},
                        {"value": "#0369a1", "label": "Cool Blue"},
                        {"value": "#7e22ce", "label": "Purple"},
                        {"value": "#991b1b", "label": "Crimson Alert"},
                    ],
                },
            ],
        },
        {
            "id": "live_sensor",
            "label": "HA Sensor",
            "description": "Live sensor value & unit (temperature, watts, humidity, door, battery).",
            "icon": "sensor",
            "interval": 6,
            "fields": [
                {
                    "name": "entity_id",
                    "label": "Sensor Entity",
                    "type": "dynamic_select",
                    "source": "sensors",
                    "default": "",
                },
                {
                    "name": "short_title",
                    "label": "Short Subtitle (Optional)",
                    "type": "text",
                    "default": "",
                    "placeholder": "Overrides friendly name",
                },
            ],
        },
        {
            "id": "thermostat_tile",
            "label": "HA Climate",
            "description": "Shows current temperature vs target setpoint & HVAC mode.",
            "icon": "dial",
            "interval": 8,
            "fields": [
                {
                    "name": "entity_id",
                    "label": "Climate Entity",
                    "type": "dynamic_select",
                    "source": "climates",
                    "default": "",
                }
            ],
        },
    ],
    "example_boards": [
        {
            "id": "smart_hub_home",
            "name": "Smart Hub Home Control",
            "description": "Live Home Assistant light/switch tiles, thermostat, sensor readout, brightness steppers, and one-tap scenes.",
            "slots": {
                "1": {"label": "Desk Light", "type": "addon_widget", "color": "", "data": {"addon_id": "smart_hub", "widget_id": "live_entity", "params": {"entity_id": "", "label_template": "", "on_color": "#b45309"}}},
                "2": {"label": "Room Lamp", "type": "addon_widget", "color": "", "data": {"addon_id": "smart_hub", "widget_id": "live_entity", "params": {"entity_id": "", "label_template": "", "on_color": "#0369a1"}}},
                "3": {"label": "Sensor", "type": "addon_widget", "color": "", "data": {"addon_id": "smart_hub", "widget_id": "live_sensor", "params": {"entity_id": "", "short_title": "Temp"}}},
                "4": {"label": "Climate", "type": "addon_widget", "color": "", "data": {"addon_id": "smart_hub", "widget_id": "thermostat_tile", "params": {"entity_id": ""}}},
                "5": {"label": "All Off", "type": "addon", "color": "#991b1b", "icon": "power", "data": {"addon_id": "smart_hub", "action_id": "entity_action", "params": {"entity_id": "", "action": "turn_off"}}},
                "6": {"label": "Bright +", "type": "addon", "color": "", "icon": "vol_up", "data": {"addon_id": "smart_hub", "action_id": "step_dial", "params": {"entity_id": "", "step_mode": "bright_up"}}},
                "7": {"label": "Bright -", "type": "addon", "color": "", "icon": "vol_down", "data": {"addon_id": "smart_hub", "action_id": "step_dial", "params": {"entity_id": "", "step_mode": "bright_down"}}},
                "8": {"label": "Temp +", "type": "addon", "color": "", "icon": "gpu", "data": {"addon_id": "smart_hub", "action_id": "step_dial", "params": {"entity_id": "", "step_mode": "temp_up"}}},
                "9": {"label": "Temp -", "type": "addon", "color": "", "icon": "gpu", "data": {"addon_id": "smart_hub", "action_id": "step_dial", "params": {"entity_id": "", "step_mode": "temp_down"}}},
                "11": {"label": "Focus Scene", "type": "addon", "color": "", "icon": "toggle", "data": {"addon_id": "smart_hub", "action_id": "trigger_scene", "params": {"entity_id": ""}}},
                "12": {"label": "Movie Scene", "type": "addon", "color": "", "icon": "media", "data": {"addon_id": "smart_hub", "action_id": "trigger_scene", "params": {"entity_id": ""}}},
                "13": {"label": "Night Scene", "type": "addon", "color": "", "icon": "clock", "data": {"addon_id": "smart_hub", "action_id": "trigger_scene", "params": {"entity_id": ""}}},
                "15": {"label": "Next Deck", "type": "switch_profile", "color": "", "icon": "swap", "data": {"profile_id": "_next"}},
            },
        },
    ],
}


# State, validation & home assistant rest client
_STATE_LOCK = threading.Lock()
_DATA_DIR = ""
_LOADED = False
_LOADED_DIR = ""
_CONFIG: dict = {"base_url": "", "access_token": "", "verify_tls": True, "entities": []}
_DIAL_LOCKS: dict = {}      # entity_id -> threading.Lock
_DIAL_STATE: dict = {}      # (entity_id, field) -> (value, ts)
_DIAL_OPTIMISTIC_TTL = 3.0

_ENTITY_ID_RE = re.compile(r"^[a-z0-9_]{1,32}\.[a-z0-9_]{1,80}$")
_SERVICE_RE = re.compile(r"^[a-z0-9_]{1,32}[/.][a-z0-9_]{1,64}$")
_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_SAFE_KEY_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
_MAX_SERVICE_JSON_LEN = 4096
_MAX_SERVICE_JSON_KEYS = 24
_MAX_SERVICE_JSON_DEPTH = 4


def _ensure_data_dir(ctx: dict | None = None) -> str:
    global _DATA_DIR
    if ctx and ctx.get("data_dir"):
        _DATA_DIR = str(ctx["data_dir"])
    elif not _DATA_DIR:
        _DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".data", "smart_hub")
    os.makedirs(_DATA_DIR, exist_ok=True)
    return _DATA_DIR


def _cfg_file() -> str:
    return os.path.join(_ensure_data_dir(), "config.json")


def _validate_ha_url(raw_url: str) -> tuple[str, str]:
    s = str(raw_url or "").strip().rstrip("/")
    if not s:
        return "", "Enter your Home Assistant URL (e.g. http://homeassistant.local:8123)."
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
        return "", "Invalid Home Assistant hostname."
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


def _load_config(force: bool = False):
    global _LOADED, _LOADED_DIR
    cur_dir = _ensure_data_dir()
    with _STATE_LOCK:
        if not force and _LOADED and _LOADED_DIR == cur_dir:
            return
    path = _cfg_file()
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
        url, err = _validate_ha_url(raw.get("base_url", ""))
        if err:
            with _STATE_LOCK:
                _LOADED = True
                _LOADED_DIR = cur_dir
            return
        with _STATE_LOCK:
            _CONFIG["base_url"] = url
            _CONFIG["access_token"] = str(raw.get("access_token") or "")[:512]
            _CONFIG["verify_tls"] = bool(raw.get("verify_tls", True))
            _CONFIG["entities"] = raw.get("entities") if isinstance(raw.get("entities"), list) else []
            _LOADED = True
            _LOADED_DIR = cur_dir
    except Exception:
        with _STATE_LOCK:
            _LOADED = True
            _LOADED_DIR = cur_dir


def _save_config(log=print) -> bool:
    path = _cfg_file()
    with _STATE_LOCK:
        payload = dict(_CONFIG)
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, path)
        return True
    except Exception as exc:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
        log(f"[Smart Hub] Failed to save config: {exc}")
        return False


def _ha_headers() -> dict:
    with _STATE_LOCK:
        tok = _CONFIG.get("access_token", "")
    return {"Authorization": f"Bearer {tok}", "Content-Type": "application/json", "Accept": "application/json"}


def _ha_get(path: str, timeout: float = 4.5) -> tuple[dict | list | None, str]:
    if requests is None:
        return None, "Python 'requests' required."
    with _STATE_LOCK:
        base = _CONFIG.get("base_url", "")
        v_tls = bool(_CONFIG.get("verify_tls", True))
    if not base:
        return None, "Home Assistant not configured."
    try:
        r = requests.get(f"{base}/api/{path.lstrip('/')}", headers=_ha_headers(), timeout=timeout, verify=v_tls)
        if r.status_code >= 400:
            return None, f"HTTP {r.status_code}"
        return r.json(), ""
    except Exception as exc:
        return None, str(exc)[:120]


def _ha_post(path: str, body: dict, timeout: float = 5.0) -> tuple[dict | list | None, str]:
    if requests is None:
        return None, "Python 'requests' required."
    with _STATE_LOCK:
        base = _CONFIG.get("base_url", "")
        v_tls = bool(_CONFIG.get("verify_tls", True))
    if not base:
        return None, "Home Assistant not configured."
    try:
        r = requests.post(f"{base}/api/{path.lstrip('/')}", json=body, headers=_ha_headers(), timeout=timeout, verify=v_tls)
        if r.status_code >= 400:
            return None, f"HTTP {r.status_code}"
        try:
            return r.json(), ""
        except Exception:
            return {"ok": True}, ""
    except Exception as exc:
        return None, str(exc)[:120]


def _sync_entities() -> tuple[bool, str]:
    data, err = _ha_get("states", timeout=6.0)
    if err or not isinstance(data, list):
        return False, f"Could not reach Home Assistant: {err or 'invalid response'}"
    ents = []
    for item in data:
        if not isinstance(item, dict):
            continue
        eid = str(item.get("entity_id") or "")
        if not _ENTITY_ID_RE.match(eid):
            continue
        attrs = item.get("attributes") if isinstance(item.get("attributes"), dict) else {}
        fname = str(attrs.get("friendly_name") or eid)[:44]
        domain = eid.split(".", 1)[0]
        ents.append({"id": eid, "name": fname, "domain": domain})
    ents.sort(key=lambda e: (e["domain"], e["name"].lower()))
    with _STATE_LOCK:
        _CONFIG["entities"] = ents[:400]
        saved_count = len(_CONFIG["entities"])
    if not _save_config():
        return False, "Synced entities in memory, but failed to write config.json."
    extra = f" (capped at {saved_count} of {len(ents)})" if len(ents) > saved_count else ""
    return True, f"Synced {saved_count} Home Assistant entities{extra}!"


# Lifecycle, dynamic options & setup commands
def on_load(ctx: dict):
    _ensure_data_dir(ctx)
    _load_config(force=True)


def on_unload():
    with _STATE_LOCK:
        _DIAL_STATE.clear()
        _DIAL_LOCKS.clear()


def get_options(source: str) -> list:
    _load_config()
    with _STATE_LOCK:
        ents = list(_CONFIG.get("entities") or [])
    if not ents:
        return [{"value": "", "label": "Connect Home Assistant in Setup to sync entities"}]

    if source == "controllable":
        doms = {"light", "switch", "fan", "cover", "lock", "input_boolean", "media_player", "climate", "vacuum", "humidifier"}
        f = [e for e in ents if e["domain"] in doms]
        return [{"value": e["id"], "label": f"{e['name']} ({e['id']})"} for e in (f or ents)]
    if source == "scenes_scripts":
        f = [e for e in ents if e["domain"] in ("scene", "script", "automation")]
        return [{"value": e["id"], "label": f"{e['name']} ({e['id']})"} for e in f] or [
            {"value": "", "label": "No scenes or scripts found"}
        ]
    if source == "sensors":
        f = [e for e in ents if e["domain"] in ("sensor", "binary_sensor")]
        return [{"value": e["id"], "label": f"{e['name']} ({e['id']})"} for e in (f or ents)]
    if source == "climates":
        f = [e for e in ents if e["domain"] == "climate"]
        return [{"value": e["id"], "label": f"{e['name']} ({e['id']})"} for e in f] or [
            {"value": "", "label": "No climate entities found"}
        ]
    if source == "all_entities":
        return [{"value": e["id"], "label": f"{e['name']} ({e['id']})"} for e in ents]
    return []


def handle_command(command_id: str, payload: dict, ctx: dict) -> dict:
    _ensure_data_dir(ctx)
    _load_config()

    if command_id == "connect_sync":
        url, err = _validate_ha_url(payload.get("base_url", ""))
        if err:
            return {"ok": False, "message": err, "refresh_options": False}
        tok = str(payload.get("access_token") or "").strip()
        if tok.lower().startswith("bearer "):
            tok = tok[7:].strip()
        tok = tok[:512]
        if not tok:
            return {"ok": False, "message": "Paste a Home Assistant Long-Lived Access Token.", "refresh_options": False}
        with _STATE_LOCK:
            prev_cfg = (
                _CONFIG.get("base_url", ""),
                _CONFIG.get("access_token", ""),
                _CONFIG.get("verify_tls", True),
            )
            _CONFIG["base_url"] = url
            _CONFIG["access_token"] = tok
            _CONFIG["verify_tls"] = bool(payload.get("verify_tls", True))
        ok, msg = _sync_entities()
        if not ok:
            with _STATE_LOCK:
                _CONFIG["base_url"], _CONFIG["access_token"], _CONFIG["verify_tls"] = prev_cfg
        return {"ok": ok, "message": msg, "refresh_options": ok}

    if command_id == "resync_entities":
        ok, msg = _sync_entities()
        return {"ok": ok, "message": msg, "refresh_options": ok}

    return {"ok": False, "message": f"Unknown command '{command_id}'", "refresh_options": False}


# Actions & live widgets
def _check_json_depth(obj, depth: int = 0) -> bool:
    if depth > _MAX_SERVICE_JSON_DEPTH:
        return False
    if isinstance(obj, dict):
        return all(_check_json_depth(v, depth + 1) for v in obj.values())
    if isinstance(obj, list):
        return len(obj) <= 64 and all(_check_json_depth(v, depth + 1) for v in obj)
    return isinstance(obj, (str, int, float, bool)) or obj is None


def _validate_service_data(raw_json: str, explicit_eid: str) -> tuple[dict | None, str]:
    """Safely parse and validate optional JSON service payload before merging."""
    if len(raw_json) > _MAX_SERVICE_JSON_LEN:
        return None, f"Service JSON exceeds {_MAX_SERVICE_JSON_LEN} bytes."
    try:
        parsed = json.loads(raw_json)
    except Exception as exc:
        return None, f"Invalid JSON service data: {exc}"
    if not isinstance(parsed, dict):
        return None, "Service data JSON must be an object (e.g. {\"brightness_pct\": 60})."
    if len(parsed) > _MAX_SERVICE_JSON_KEYS:
        return None, f"Service data JSON cannot exceed {_MAX_SERVICE_JSON_KEYS} keys."
    if not _check_json_depth(parsed):
        return None, "Service data JSON exceeds maximum allowed nesting depth."

    cleaned = {}
    for k, v in parsed.items():
        if not isinstance(k, str) or not _SAFE_KEY_RE.match(k):
            return None, f"Invalid service data key '{str(k)[:32]}'."
        if k == "entity_id":
            if explicit_eid:
                # Never allow JSON blob to silently overwrite the explicitly selected target entity
                continue
            if isinstance(v, str):
                if not _ENTITY_ID_RE.match(v):
                    return None, f"Invalid entity_id '{v[:40]}' in JSON service data."
            elif isinstance(v, list):
                if not v or not all(isinstance(x, str) and _ENTITY_ID_RE.match(x) for x in v):
                    return None, "Invalid entity_id list in JSON service data."
            else:
                return None, "entity_id in JSON service data must be a valid entity string or list."
        cleaned[k] = v
    return cleaned, ""


def _get_dial_lock(eid: str) -> threading.Lock:
    with _STATE_LOCK:
        lk = _DIAL_LOCKS.get(eid)
        if lk is None:
            lk = threading.Lock()
            _DIAL_LOCKS[eid] = lk
        return lk


def execute(action_id: str, params: dict, ctx: dict):
    _ensure_data_dir(ctx)
    _load_config()
    log = ctx.get("log", print)

    if action_id == "entity_action":
        eid = str(params.get("entity_id") or "").strip()
        act = str(params.get("action") or "toggle")
        if not _ENTITY_ID_RE.match(eid) or act not in ("toggle", "turn_on", "turn_off"):
            log("[Smart Hub] Select a valid Home Assistant entity.")
            return
        domain = eid.split(".", 1)[0]
        if domain == "cover":
            svc_path = f"services/cover/{'open_cover' if act == 'turn_on' else ('close_cover' if act == 'turn_off' else 'toggle')}"
        elif domain == "lock":
            if act == "toggle":
                st, gerr = _ha_get(f"states/{eid}")
                if gerr or not isinstance(st, dict):
                    log(f"[Smart Hub] Could not read lock state for {eid}: {gerr or 'unavailable'}")
                    return
                cur_state = str(st.get("state") or "").lower()
                svc_path = "services/lock/unlock" if cur_state == "locked" else "services/lock/lock"
            else:
                svc_path = "services/lock/unlock" if act == "turn_on" else "services/lock/lock"
        elif domain == "vacuum":
            if act == "toggle":
                st, gerr = _ha_get(f"states/{eid}")
                if gerr or not isinstance(st, dict):
                    log(f"[Smart Hub] Could not read vacuum state for {eid}: {gerr or 'unavailable'}")
                    return
                cur_state = str(st.get("state") or "").lower()
                svc_path = "services/vacuum/return_to_base" if cur_state == "cleaning" else "services/vacuum/start"
            else:
                svc_path = "services/vacuum/start" if act == "turn_on" else "services/vacuum/return_to_base"
        else:
            svc_path = f"services/homeassistant/{act}"
        _, err = _ha_post(svc_path, {"entity_id": eid})
        log(f"[Smart Hub] {act} {eid} -> {'OK' if not err else err}")
        return

    if action_id == "trigger_scene":
        eid = str(params.get("entity_id") or "").strip()
        if not _ENTITY_ID_RE.match(eid):
            log("[Smart Hub] Select a Scene or Script first.")
            return
        domain = eid.split(".", 1)[0]
        svc = "trigger" if domain == "automation" else "turn_on"
        _, err = _ha_post(f"services/{domain}/{svc}", {"entity_id": eid})
        log(f"[Smart Hub] Activated {eid} -> {'OK' if not err else err}")
        return

    if action_id == "call_service":
        raw_svc = str(params.get("service") or "").strip().lower()
        if not _SERVICE_RE.match(raw_svc):
            log("[Smart Hub] Enter a valid service like light/turn_on.")
            return
        domain, svc = raw_svc.replace(".", "/", 1).split("/", 1)
        body = {}
        eid = str(params.get("entity_id") or "").strip()
        explicit_eid = eid if (eid and _ENTITY_ID_RE.match(eid)) else ""
        if explicit_eid:
            body["entity_id"] = explicit_eid
        raw_json = str(params.get("service_data_json") or "").strip()
        if raw_json:
            extra, jerr = _validate_service_data(raw_json, explicit_eid)
            if jerr or extra is None:
                log(f"[Smart Hub] {jerr}")
                return
            body.update(extra)
        _, err = _ha_post(f"services/{domain}/{svc}", body)
        log(f"[Smart Hub] Called {domain}/{svc} -> {'OK' if not err else err}")
        return

    if action_id == "step_dial":
        eid = str(params.get("entity_id") or "").strip()
        mode = str(params.get("step_mode") or "bright_up")
        if not _ENTITY_ID_RE.match(eid):
            return
        if mode in ("bright_up", "bright_down"):
            delta = 10 if mode == "bright_up" else -10
            _, err = _ha_post("services/light/turn_on", {"entity_id": eid, "brightness_step_pct": delta})
            log(f"[Smart Hub] {eid} brightness {delta:+d}% ({'OK' if not err else err})")
            return

        # Serialize rapid dial repeats per entity & use short-lived optimistic target to prevent races
        dial_lock = _get_dial_lock(eid)
        with dial_lock:
            field = "temperature" if mode in ("temp_up", "temp_down") else ("volume_level" if mode in ("vol_up", "vol_down") else "")
            if not field:
                return
            now = time.time()
            with _STATE_LOCK:
                cached = _DIAL_STATE.get((eid, field))
            if cached and (now - cached[1]) < _DIAL_OPTIMISTIC_TTL:
                cur = cached[0]
            else:
                st, err = _ha_get(f"states/{eid}")
                if err or not isinstance(st, dict):
                    return
                attrs = st.get("attributes") if isinstance(st.get("attributes"), dict) else {}
                raw_val = attrs.get(field)
                if field == "temperature" and raw_val is None:
                    log(f"[Smart Hub] {eid} does not expose a single target temperature right now.")
                    return
                default_val = 0.5
                try:
                    cur = float(raw_val if raw_val is not None else default_val)
                except (TypeError, ValueError):
                    if field == "temperature":
                        log(f"[Smart Hub] Invalid target temperature on {eid}.")
                        return
                    cur = default_val

            if field == "temperature":
                nxt = round(cur + (1.0 if mode == "temp_up" else -1.0), 1)
                _, err2 = _ha_post("services/climate/set_temperature", {"entity_id": eid, "temperature": nxt})
                with _STATE_LOCK:
                    if not err2:
                        _DIAL_STATE[(eid, field)] = (nxt, time.time())
                    else:
                        _DIAL_STATE.pop((eid, field), None)
                log(f"[Smart Hub] {eid} target temp -> {nxt} ({'OK' if not err2 else err2})")
            else:
                nxt = max(0.0, min(1.0, round(cur + (0.05 if mode == "vol_up" else -0.05), 2)))
                _, err2 = _ha_post("services/media_player/volume_set", {"entity_id": eid, "volume_level": nxt})
                with _STATE_LOCK:
                    if not err2:
                        _DIAL_STATE[(eid, field)] = (nxt, time.time())
                    else:
                        _DIAL_STATE.pop((eid, field), None)
                log(f"[Smart Hub] {eid} volume -> {int(nxt * 100)}% ({'OK' if not err2 else err2})")


def _render_template(tpl: str, state: str, attrs: dict, fname: str) -> str:
    bright_raw = attrs.get("brightness")
    bright_pct = str(int(round((float(bright_raw) / 255.0) * 100))) if isinstance(bright_raw, (int, float)) else ""
    temp_val = attrs.get("current_temperature")
    if temp_val is None:
        temp_val = attrs.get("temperature")
    tokens = {
        "{state}": str(state),
        "{unit}": str(attrs.get("unit_of_measurement") or ""),
        "{friendly_name}": fname,
        "{brightness}": bright_pct,
        "{temperature}": "" if temp_val is None else str(temp_val),
    }
    out = tpl
    for k, v in tokens.items():
        out = out.replace(k, v)
    return out.strip()


def poll_widget(widget_id: str, params: dict, ctx: dict):
    _ensure_data_dir(ctx)
    _load_config()
    eid = str(params.get("entity_id") or "").strip()
    if not _ENTITY_ID_RE.match(eid):
        return {"label": "Pick Entity\nin Setup", "color": ""}

    st, err = _ha_get(f"states/{eid}")
    if err or not isinstance(st, dict):
        return {"label": f"HA Offline\n{eid.split('.', 1)[1][:11]}", "color": "#7f1d1d"}

    state = str(st.get("state") or "unknown")
    attrs = st.get("attributes") if isinstance(st.get("attributes"), dict) else {}
    fname = str(attrs.get("friendly_name") or eid.split(".", 1)[1])

    if widget_id == "thermostat_tile":
        raw_cur = attrs.get("current_temperature")
        raw_tgt = attrs.get("temperature")
        cur = "--" if raw_cur is None else raw_cur
        tgt = "--" if raw_tgt is None else raw_tgt
        col = "#b45309" if state == "heat" else ("#0369a1" if state == "cool" else "")
        return {"label": f"{cur}° -> {tgt}°\n{state.title()[:12]}", "color": col}

    if widget_id == "live_sensor":
        unit = str(attrs.get("unit_of_measurement") or "")
        sub = str(params.get("short_title") or "").strip() or fname
        val = f"{state}{unit}"
        return {"label": f"{val[:13]}\n{sub[:12]}", "color": ""}

    # live_entity
    on_col = str(params.get("on_color") or "#b45309")
    if not _HEX_RE.match(on_col):
        on_col = "#b45309"
    is_active = state.lower() in ("on", "open", "playing", "heating", "cooling", "home", "unlocked", "cleaning", "returning")
    tpl = str(params.get("label_template") or "").strip()
    if tpl:
        rendered = _render_template(tpl, state, attrs, fname)
        return {"label": f"{rendered[:13]}\n{fname[:12]}", "color": on_col if is_active else ""}

    bright_raw = attrs.get("brightness")
    if is_active and isinstance(bright_raw, (int, float)):
        pct = int(round((float(bright_raw) / 255.0) * 100))
        line1 = f"ON · {pct}%"
    else:
        unit = str(attrs.get("unit_of_measurement") or "")
        line1 = f"{state.upper()}{unit}" if len(state) <= 5 else f"{state}{unit}"
    return {"label": f"{line1[:13]}\n{fname[:12]}", "color": on_col if is_active else ""}


def on_widget_press(widget_id: str, params: dict, ctx: dict):
    if widget_id == "live_entity":
        execute("entity_action", {"entity_id": params.get("entity_id", ""), "action": "toggle"}, ctx)
