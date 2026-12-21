from fastapi import FastAPI, WebSocket, WebSocketDisconnect, UploadFile, File, Request, Form
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from datetime import datetime
from contextlib import asynccontextmanager
import importlib.util
import io
import logging
import logging.handlers
import atexit
import keyboard
import platform
import traceback
import uvicorn
import json
import os
import shutil
import asyncio
import requests
import subprocess
import psutil
import socket
import serial
import serial.tools.list_ports
import struct
import sys
import queue
import tempfile
import threading
import time
import ctypes
import copy
import re
import random
import hmac
import secrets
import webbrowser
import urllib.parse
import zipfile
from concurrent.futures import ThreadPoolExecutor
import audio_switch
import esp32_bridge
from server import bundles as server_bundles
from server import discord_ipc as server_discord_ipc
from server import system_utils as server_system_utils

if sys.platform == "win32":
    import msvcrt
    from ctypes import wintypes
    try:
        import winsound
    except ImportError:
        winsound = None
else:
    import select
    winsound = None

try:
    import GPUtil
except ImportError:
    GPUtil = None


# LIFESPAN
@asynccontextmanager
async def lifespan(app: FastAPI):
    global main_event_loop
    main_event_loop = asyncio.get_running_loop()
    load_addons()
    await sync_audio_toggle_buttons(all_profiles=True, broadcast=False)
    threading.Thread(target=discord_ipc_worker, daemon=True).start()
    threading.Thread(
        target=ESP32_SYNC.prewarm_profiles,
        args=(copy.deepcopy(PAD_DATA.get("profiles", {})), copy.deepcopy(PAD_DATA.get("settings", {}))),
        daemon=True,
    ).start()
    tasks = [
        asyncio.create_task(widget_loop()),
        asyncio.create_task(serial_loop()),
        asyncio.create_task(auto_switch_loop()),
    ]
    yield
    for t in tasks:
        t.cancel()
    _disconnect_serial_sync()


app = FastAPI(lifespan=lifespan)

_LAN_PUBLIC_PATHS = {"/api/health", "/api/feedback", "/api/layer", "/pad"}


@app.middleware("http")
async def _local_access_guard(request: Request, call_next):
    if not _is_local_request(request):
        path = request.url.path or "/"
        if path not in _LAN_PUBLIC_PATHS and not path.startswith("/static/") and not path.startswith("/uploads/"):
            return JSONResponse(status_code=403, content={"ok": False, "message": "Forbidden: local access only."})
    return await call_next(request)

IS_FROZEN = bool(getattr(sys, "frozen", False))
_appdata = os.environ.get("APPDATA") or os.path.expanduser("~")
if IS_FROZEN:
    BASE_DIR = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(sys.executable)))
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("ZANDECK_DATA_DIR") or os.path.join(_appdata, "Zandeck")

STATIC_DIR = os.path.join(BASE_DIR, "static")
UPLOADS_DIR = os.path.join(DATA_DIR, "uploads")
ADDONS_DIR = os.path.join(DATA_DIR, "addons") if IS_FROZEN else os.path.join(BASE_DIR, "addons")
os.makedirs(DATA_DIR, exist_ok=True)
os.makedirs(STATIC_DIR, exist_ok=True)
os.makedirs(UPLOADS_DIR, exist_ok=True)
os.makedirs(ADDONS_DIR, exist_ok=True)

if IS_FROZEN:
    _bundled_addons = os.path.join(BASE_DIR, "addons")
    if os.path.isdir(_bundled_addons):
        for _fn in os.listdir(_bundled_addons):
            if _fn.endswith(".py"):
                _src = os.path.join(_bundled_addons, _fn)
                _dst = os.path.join(ADDONS_DIR, _fn)
                if os.path.isfile(_src) and (
                    not os.path.exists(_dst)
                    or os.path.getmtime(_src) > os.path.getmtime(_dst)
                ):
                    try:
                        shutil.copy2(_src, _dst)
                    except Exception:
                        pass

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
app.mount("/uploads", StaticFiles(directory=UPLOADS_DIR), name="uploads")

CONFIG_FILE = os.path.join(DATA_DIR, "pad_config.json")
USER_CONFIG_DIR = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "Zandeck")
os.makedirs(USER_CONFIG_DIR, exist_ok=True)
ZANDECK_APP_VERSION = "2.0.0"
GITHUB_REPO_SLUG = "ProZmonkey7/Zandeck"
LOG_FILE = os.path.join(USER_CONFIG_DIR, "zandeck.log")
ZANDECK_LOGGER = logging.getLogger("zandeck")
ZANDECK_LOGGER.setLevel(logging.INFO)
if not ZANDECK_LOGGER.handlers:
    try:
        _fh = logging.handlers.RotatingFileHandler(
            LOG_FILE, maxBytes=512 * 1024, backupCount=3, encoding="utf-8"
        )
        _fh.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
        ZANDECK_LOGGER.addHandler(_fh)
    except Exception:
        pass
ZANDECK_LOGGER.info("Zandeck Studio v%s starting (frozen=%s)", ZANDECK_APP_VERSION, IS_FROZEN)

_ORIG_SYS_EXCEPTHOOK = sys.excepthook


def _zandeck_excepthook(exc_type, exc_value, exc_tb):
    try:
        ZANDECK_LOGGER.error("Unhandled exception:\n%s", "".join(traceback.format_exception(exc_type, exc_value, exc_tb)))
    except Exception:
        pass
    _ORIG_SYS_EXCEPTHOOK(exc_type, exc_value, exc_tb)


sys.excepthook = _zandeck_excepthook
if hasattr(threading, "excepthook"):
    _ORIG_THREAD_EXCEPTHOOK = threading.excepthook

    def _zandeck_thread_excepthook(args):
        try:
            ZANDECK_LOGGER.error(
                "Unhandled thread exception (%s):\n%s",
                getattr(args.thread, "name", "thread"),
                "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback)),
            )
        except Exception:
            pass
        _ORIG_THREAD_EXCEPTHOOK(args)

    threading.excepthook = _zandeck_thread_excepthook

_UPDATE_CACHE = {"ts": 0.0, "data": None}
_UPDATE_CACHE_LOCK = threading.Lock()
_MARKETPLACE_CACHE = {"ts": 0.0, "data": None, "source": ""}
_MARKETPLACE_LOCK = threading.Lock()
_DEV_SIM_STATE = {"fw_update": False, "app_update": False}
DISCORD_CONFIG_FILE = os.path.join(USER_CONFIG_DIR, "discord_config.json")
CONFIG_LOCK = threading.Lock()
active_connections = []
active_serial = None
active_serial_port = ""
_manual_serial_disconnect = False
_serial_probe_backoff: dict[str, float] = {}
_last_seen_com_ports: set[str] = set()
ESP32_SYNC = esp32_bridge.Esp32DeckSync(BASE_DIR, DATA_DIR)
FLASHER = esp32_bridge.FlasherManager(BASE_DIR, DATA_DIR)
_esp32_sync_lock = asyncio.Lock()
_esp32_sync_queued = False
_esp32_sync_force = False
_esp32_sync_running = False

# Discord config
discord_connected = False
discord_last_error = ""
discord_cmd_queue = queue.Queue()
discord_reconnect_event = threading.Event()
discord_state = {
    "mute": False,
    "deaf": False,
    "ptt": False,
    "noise_suppression": False,
    "echo_cancellation": True,
    "automatic_gain_control": True,
    "output_volume": 100,
    "vc_channel_id": "",
    "vc_channel_name": "",
    "vc_members": [],
}
DEFAULT_DISCORD_CLIENT_ID = ""
DISCORD_REDIRECT_URI = "http://127.0.0.1"
main_event_loop = None

# Runtime managers and caches
_autoclickers = {}
_autoclicker_lock = threading.Lock()
_widget_timers = {}
_ext_ip_cache = {"value": "", "raw": "", "ts": 0.0}
_ping_cache = {}
_net_prev = {"sent": 0, "recv": 0, "ts": 0.0}
_ADDONS_LOCK = threading.Lock()
LOADED_ADDONS = {}
ADDON_ERRORS = []
_addon_widget_last_poll = {}
_last_audio_sync_ts = 0.0
_last_default_audio_id = None
_widget_refresh_event = None
_ALLOWED_UPLOAD_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg"}
_MAX_UPLOAD_BYTES = 5 * 1024 * 1024
_SAFE_SLOT_ID_RE = re.compile(r"^(?:[1-9]|1[0-5])$")


def _trigger_immediate_widget_refresh(profile_name: str | None = None, slot_id: str | None = None):
    """Clear addon poll throttle for changed widget(s) and wake widget_loop immediately."""
    if profile_name and slot_id:
        _addon_widget_last_poll.pop(f"{profile_name}:{slot_id}", None)
    elif profile_name:
        prefix = f"{profile_name}:"
        for k in [k for k in _addon_widget_last_poll if k.startswith(prefix)]:
            _addon_widget_last_poll.pop(k, None)
    else:
        _addon_widget_last_poll.clear()
    if _widget_refresh_event is not None:
        _widget_refresh_event.set()

_SAFE_HOST_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9.:-]{0,252}$")
_SAFE_SERVICE_RE = re.compile(r"^[a-zA-Z0-9._-]{1,128}$")
_SAFE_CHANNEL_RE = re.compile(r"^\d{15,22}$")
_SAFE_DRIVE_RE = re.compile(r"^[A-Za-z]:\\?$|^/$")
_SAFE_ADDON_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_]{0,47}$")
_SAFE_ADDON_FILE_RE = re.compile(r"^[a-z0-9][a-z0-9_]{0,47}\.py$")
_SAFE_HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")

bridge_feedback_state = {
    "layer": "",
    "status_text": "",
    "led_hex": "",
    "dnd_active": False,
    "source": "",
    "updated_at": "",
}


_VALID_SETTINGS_KEYS = {
    "theme",
    "icon_set",
    "auto_switch_profiles",
    "auto_switch_home_profile",
    "profile_apps",
    "custom_apps",
    "brightness",
    "grid_cols",
    "grid_rows",
    "deck_wallpaper",
    "button_opacity",
    "button_blur",
    "disabled_addons",
    "bridge_token",
    "last_com_port",
    "esp32_port",
    "esp32_board",
    "rotation",
    "invert_colors",
    "start_with_windows",
    "minimize_to_tray",
    "onboarding_completed",
}


def _sanitize_loaded_config(data: dict) -> dict:
    """Clean stagnant settings, orphaned profile_apps, missing upload paths, and stale widget snapshots."""
    profs = data.get("profiles")
    if not isinstance(profs, dict) or not profs:
        profs = {"Default Profile": {}}
    else:
        clean_profs = {}
        for pname, slots in profs.items():
            if not isinstance(pname, str) or not pname.strip() or not isinstance(slots, dict):
                continue
            clean_slots = {}
            for sid, scfg in slots.items():
                if not isinstance(scfg, dict):
                    continue
                s = dict(scfg)
                # Strip stale legacy widget snapshots that can linger across updates
                s.pop("base_image", None)
                s.pop("base_color", None)
                # Drop dead /uploads/... bg_image references if the file no longer exists
                bg_img = str(s.get("bg_image") or "")
                if bg_img.startswith("/uploads/"):
                    fp = os.path.join(UPLOADS_DIR, os.path.basename(bg_img))
                    if not os.path.isfile(fp):
                        s.pop("bg_image", None)
                clean_slots[str(sid)] = s
            clean_profs[pname] = clean_slots
        profs = clean_profs or {"Default Profile": {}}
    data["profiles"] = profs

    act = data.get("active_profile")
    if not isinstance(act, str) or act not in profs:
        data["active_profile"] = next(iter(profs.keys()))

    raw_st = data.get("settings")
    st = {}
    if isinstance(raw_st, dict):
        for k, v in raw_st.items():
            if k in _VALID_SETTINGS_KEYS:
                st[k] = v
    # Prune profile_apps pointing to deleted pages
    if isinstance(st.get("profile_apps"), dict):
        st["profile_apps"] = {k: v for k, v in st["profile_apps"].items() if k in profs}
    # Drop missing uploaded wallpaper file if deleted from disk
    wp = str(st.get("deck_wallpaper") or "")
    if wp.startswith("/uploads/"):
        if not os.path.isfile(os.path.join(UPLOADS_DIR, os.path.basename(wp))):
            st["deck_wallpaper"] = ""
    # Clamp numeric visual settings
    if "button_opacity" in st:
        try:
            st["button_opacity"] = max(0, min(100, int(st["button_opacity"])))
        except (TypeError, ValueError):
            st["button_opacity"] = 100
    if "button_blur" in st:
        try:
            st["button_blur"] = max(0, min(20, int(st["button_blur"])))
        except (TypeError, ValueError):
            st["button_blur"] = 0
    if "brightness" in st:
        try:
            st["brightness"] = max(10, min(100, int(st["brightness"])))
        except (TypeError, ValueError):
            st["brightness"] = 100
    data["settings"] = st

    # Cap disk icon_cache size on startup so old versioned JPEGs never linger indefinitely
    try:
        ic_dir = os.path.join(DATA_DIR, "icon_cache")
        if os.path.isdir(ic_dir):
            entries = sorted(
                (os.path.join(ic_dir, fn) for fn in os.listdir(ic_dir) if fn.endswith(".jpg")),
                key=lambda p: os.path.getmtime(p),
                reverse=True,
            )
            for stale_p in entries[180:]:
                try:
                    os.remove(stale_p)
                except OSError:
                    pass
    except Exception:
        pass

    return data


def load_config():
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                raise ValueError("pad_config.json root must be a JSON object")
            if "profiles" not in data or not isinstance(data["profiles"], dict):
                return _sanitize_loaded_config({"profiles": {"Default Profile": data if isinstance(data, dict) else {}}, "active_profile": "Default Profile"})
            return _sanitize_loaded_config(data)
        except Exception as e:
            print(f"[Zandeck] Could not parse {CONFIG_FILE}: {e}. Falling back to default layout.")
            try:
                shutil.copy2(CONFIG_FILE, CONFIG_FILE + ".bak")
            except Exception:
                pass
    return _sanitize_loaded_config({"profiles": {"Default Profile": {}}, "active_profile": "Default Profile"})


def save_config(data):
    with CONFIG_LOCK:
        tmp = f"{CONFIG_FILE}.{threading.get_ident()}.tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=4)
                f.flush()
                os.fsync(f.fileno())
            last_err = None
            for attempt in range(5):
                try:
                    os.replace(tmp, CONFIG_FILE)
                    last_err = None
                    break
                except PermissionError as pe:
                    last_err = pe
                    time.sleep(0.05 * (attempt + 1))
            if last_err is not None:
                raise last_err
        except Exception:
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)
            except OSError:
                pass
            raise


PAD_DATA = load_config()
if "settings" not in PAD_DATA or not isinstance(PAD_DATA["settings"], dict):
    PAD_DATA["settings"] = {}
PAD_DATA["settings"].setdefault("theme", "espresso")
PAD_DATA["settings"].setdefault("icon_set", "default")
PAD_DATA["settings"].setdefault("auto_switch_profiles", False)
PAD_DATA["settings"].setdefault("auto_switch_home_profile", "")
PAD_DATA["settings"].setdefault("profile_apps", {})
PAD_DATA["settings"].setdefault("custom_apps", [])
PAD_DATA["settings"].setdefault("brightness", 100)
if not isinstance(PAD_DATA["settings"].get("custom_apps"), list):
    PAD_DATA["settings"]["custom_apps"] = []
if not isinstance(PAD_DATA.get("custom_icons"), list):
    PAD_DATA["custom_icons"] = []


DEVICE_CONNS: dict[str, dict] = {}
_DEVICE_CONNS_LOCK = threading.RLock()


def _get_latest_fw_version() -> str:
    ini_path = os.path.join(BASE_DIR, "firmware", "platformio.ini")
    try:
        with open(ini_path, "r", encoding="utf-8", errors="ignore") as f:
            txt = f.read()
        m = re.search(r'ZANDECK_FW_VERSION=\\"([^"\\]+)\\"', txt)
        if m:
            return m.group(1).strip()
    except Exception:
        pass
    return "1.0.0"


LATEST_FW_VERSION = _get_latest_fw_version()


_parse_ver_tuple = server_bundles.parse_ver_tuple


def _map_board_name_to_model(board_name: str) -> str:
    low = str(board_name or "").lower()
    if "guition" in low or "jc4827" in low:
        return "guition-43"
    if "cyd" in low or "2432s028" in low:
        return "esp32-cyd-28"
    if "rp2040" in low or "pico" in low:
        return "rp2040-zero"
    if "wroom" in low:
        return "esp32-wroom"
    if "s2" in low:
        return "esp32-s2"
    if "s3" in low:
        return "esp32-s3"
    if low in esp32_bridge.BOARD_DEFS:
        return low
    return "rp2040-zero"


def _find_model_3d_url(model_id: str) -> str:
    candidates = [model_id]
    if model_id == "esp32-s2":
        candidates.append("esp32-s3")
    for folder in ("models", "modals"):
        models_dir = os.path.join(BASE_DIR, "static", folder)
        for cid in candidates:
            for ext in (".stl", ".glb", ".obj"):
                fn = f"{cid}{ext}"
                if os.path.isfile(os.path.join(models_dir, fn)):
                    return f"/static/{folder}/{fn}"
    case_stl = os.path.join(BASE_DIR, "case_3d", "zandeck_front_body.stl")
    if os.path.isfile(case_stl):
        return "/api/case/download/zandeck_front_body.stl"
    return ""


def _ensure_devices_initialized():
    devices = PAD_DATA.get("devices")
    if not isinstance(devices, dict) or not devices:
        PAD_DATA["devices"] = {
            "dev_primary": {
                "id": "dev_primary",
                "name": "Zandeck Pad",
                "model": "rp2040-zero",
                "port": "",
                "brightness": int(PAD_DATA.get("settings", {}).get("brightness", 100)),
                "rotation": int(PAD_DATA.get("settings", {}).get("esp32_rotation", 1)),
                "profiles": PAD_DATA["profiles"],
                "active_profile": PAD_DATA["active_profile"],
            }
        }
        PAD_DATA["active_device_id"] = "dev_primary"
    else:
        for did, dev in list(devices.items()):
            if not isinstance(dev, dict):
                devices.pop(did, None)
                continue
            dev["id"] = str(did)
            dev.setdefault("name", "Zandeck Pad")
            if dev.get("model") not in esp32_bridge.BOARD_DEFS:
                dev["model"] = "rp2040-zero"
            dev.setdefault("port", "")
            dev.setdefault("brightness", 100)
            dev.setdefault("rotation", 1)
            dev.setdefault("grid_cols", 5)
            dev.setdefault("grid_rows", 3)
            dev.setdefault("deck_wallpaper", "")
            dev.setdefault("button_opacity", 100)
            dev.setdefault("button_blur", 0)
            if not isinstance(dev.get("profiles"), dict) or not dev["profiles"]:
                dev["profiles"] = {"Default Profile": {}}
            if dev.get("active_profile") not in dev["profiles"]:
                dev["active_profile"] = next(iter(dev["profiles"].keys()))
        if not devices:
            st0 = PAD_DATA.get("settings") or {}
            PAD_DATA["devices"] = {
                "dev_primary": {
                    "id": "dev_primary",
                    "name": "Zandeck Pad",
                    "model": "rp2040-zero",
                    "port": "",
                    "brightness": int(st0.get("brightness", 100)),
                    "rotation": int(st0.get("esp32_rotation", 1)),
                    "deck_wallpaper": str(st0.get("deck_wallpaper") or ""),
                    "button_opacity": int(st0.get("button_opacity", 100)),
                    "button_blur": int(st0.get("button_blur", 0)),
                    "profiles": PAD_DATA["profiles"],
                    "active_profile": PAD_DATA["active_profile"],
                }
            }
        active_did = PAD_DATA.get("active_device_id")
        if active_did not in PAD_DATA["devices"]:
            active_did = next(iter(PAD_DATA["devices"].keys()))
            PAD_DATA["active_device_id"] = active_did
        active_dev = PAD_DATA["devices"][active_did]
        active_dev["profiles"] = PAD_DATA["profiles"]
        active_dev["active_profile"] = PAD_DATA["active_profile"]
        st0 = PAD_DATA.get("settings") or {}
        if not active_dev.get("deck_wallpaper") and st0.get("deck_wallpaper"):
            active_dev["deck_wallpaper"] = str(st0.get("deck_wallpaper") or "")
        if "button_opacity" in st0 and active_dev.get("button_opacity") == 100 and int(st0.get("button_opacity", 100)) != 100:
            active_dev["button_opacity"] = int(st0.get("button_opacity", 100))
        if "button_blur" in st0 and active_dev.get("button_blur") == 0 and int(st0.get("button_blur", 0)) != 0:
            active_dev["button_blur"] = int(st0.get("button_blur", 0))


def _sync_active_device_snapshot():
    active_did = PAD_DATA.get("active_device_id")
    dev = (PAD_DATA.get("devices") or {}).get(active_did)
    if isinstance(dev, dict):
        st = PAD_DATA.get("settings") or {}
        dev["profiles"] = PAD_DATA["profiles"]
        dev["active_profile"] = PAD_DATA["active_profile"]
        dev["brightness"] = int(st.get("brightness", dev.get("brightness", 100)))
        dev["rotation"] = int(st.get("esp32_rotation", dev.get("rotation", 1)))
        dev["grid_cols"] = max(2, min(6, int(st.get("grid_cols", dev.get("grid_cols", 5)))))
        dev["grid_rows"] = max(2, min(4, int(st.get("grid_rows", dev.get("grid_rows", 3)))))
        dev["deck_wallpaper"] = str(st.get("deck_wallpaper") or "")
        dev["button_opacity"] = max(0, min(100, int(st.get("button_opacity", 100))))
        dev["button_blur"] = max(0, min(20, int(st.get("button_blur", 0))))


def _resolve_device_for_port(port: str, board_info: dict | None = None) -> str:
    devices = PAD_DATA.setdefault("devices", {})
    inferred_model = _map_board_name_to_model((board_info or {}).get("board", "")) if board_info else ""
    for did, dev in devices.items():
        if dev.get("port") and dev["port"].upper() == port.upper():
            if not inferred_model or not dev.get("model") or dev.get("model") == inferred_model:
                if inferred_model:
                    dev["model"] = inferred_model
                return did
    if inferred_model:
        for did, dev in devices.items():
            if dev.get("model") == inferred_model:
                dev["port"] = port
                return did
    active_did = PAD_DATA.get("active_device_id")
    if active_did in devices:
        with _DEVICE_CONNS_LOCK:
            already_conn = active_did in DEVICE_CONNS and DEVICE_CONNS[active_did].get("port", "").upper() != port.upper()
        if not already_conn and not devices[active_did].get("port"):
            if not inferred_model or devices[active_did].get("model") == inferred_model:
                devices[active_did]["port"] = port
                if inferred_model:
                    devices[active_did]["model"] = inferred_model
                return active_did
    with _DEVICE_CONNS_LOCK:
        connected_ids = set(DEVICE_CONNS.keys())
    for did, dev in devices.items():
        if did not in connected_ids and (not dev.get("port") or (inferred_model and dev.get("model") == inferred_model)):
            dev["port"] = port
            if inferred_model:
                dev["model"] = inferred_model
            return did
    idx = len(devices) + 1
    new_id = f"dev_{int(time.time()) % 100000}_{idx}"
    model = inferred_model or "rp2040-zero"
    bname = (esp32_bridge.BOARD_DEFS.get(model) or {}).get("name", "Zandeck Pad")
    devices[new_id] = {
        "id": new_id,
        "name": f"{bname} #{idx}",
        "model": model,
        "port": port,
        "brightness": 100,
        "rotation": int((board_info or {}).get("rot", 1)),
        "deck_wallpaper": "",
        "button_opacity": 100,
        "button_blur": 0,
        "profiles": {"Default Profile": {}},
        "active_profile": "Default Profile",
    }
    save_config(PAD_DATA)
    return new_id


def _match_primary_device_id(devices_map: dict, port: str, board_info: dict, active_did: str) -> str:
    inferred_model = _map_board_name_to_model((board_info or {}).get("board", "")) if board_info else ""
    port_up = (port or "").upper()
    if port_up:
        for did, dev in devices_map.items():
            if (dev.get("port") or "").upper() == port_up and (not inferred_model or dev.get("model") == inferred_model):
                return did
    if inferred_model:
        for did, dev in devices_map.items():
            if dev.get("model") == inferred_model:
                return did
    if port_up:
        for did, dev in devices_map.items():
            if (dev.get("port") or "").upper() == port_up:
                return did
    return active_did if active_did in devices_map else ""


def serialize_devices() -> dict:
    _sync_active_device_snapshot()
    devices_map = PAD_DATA.get("devices") or {}
    active_did = PAD_DATA.get("active_device_id") or (next(iter(devices_map.keys())) if devices_map else "")
    latest_tuple = _parse_ver_tuple(LATEST_FW_VERSION)

    with _DEVICE_CONNS_LOCK:
        conns_snap = {
            did: {
                "port": c.get("port", ""),
                "connected": bool(c.get("ser") and getattr(c["ser"], "is_open", False)),
                "board_info": dict(c.get("board_info") or {}),
            }
            for did, c in DEVICE_CONNS.items()
        }

    primary_connected = bool(active_serial and getattr(active_serial, "is_open", False))
    if primary_connected and active_serial_port:
        mapped = any(c["connected"] and c["port"].upper() == active_serial_port.upper() for c in conns_snap.values())
        if not mapped:
            prim_binfo = dict(ESP32_SYNC.connected_board_info or {})
            target_did = _match_primary_device_id(devices_map, active_serial_port, prim_binfo, active_did)
            if target_did:
                conns_snap[target_did] = {
                    "port": active_serial_port,
                    "connected": True,
                    "board_info": prim_binfo,
                }

    items = []
    connected_count = 0
    for did, dev in devices_map.items():
        cinfo = conns_snap.get(did) or {}
        is_conn = bool(cinfo.get("connected"))
        if is_conn:
            connected_count += 1
        binfo = cinfo.get("board_info") or {}
        fw_ver = str(binfo.get("ver") or "").strip()
        if not IS_FROZEN and _DEV_SIM_STATE.get("fw_update") and is_conn:
            fw_ver = "0.9.0"
        if not is_conn:
            fw_status = "disconnected"
        elif not fw_ver:
            fw_status = "unknown"
        elif _parse_ver_tuple(fw_ver) < latest_tuple:
            fw_status = "update_available"
        else:
            fw_status = "up_to_date"
        model_id = dev.get("model") if dev.get("model") in esp32_bridge.BOARD_DEFS else "rp2040-zero"
        bdef = esp32_bridge.BOARD_DEFS.get(model_id, {})
        profs = dev.get("profiles") if isinstance(dev.get("profiles"), dict) else {}
        act_prof = str(dev.get("active_profile") or "Default Profile")
        raw_preview = profs.get(act_prof) if isinstance(profs.get(act_prof), dict) else {}
        preview_slots = {
            sid: {
                k: scfg[k]
                for k in ("action", "label", "color", "col_span", "image", "bg_image")
                if k in scfg
            }
            for sid, scfg in raw_preview.items()
            if isinstance(scfg, dict)
        }
        items.append({
            "id": did,
            "name": str(dev.get("name") or "Zandeck Pad"),
            "model": model_id,
            "model_name": bdef.get("name", model_id),
            "model_subtitle": bdef.get("subtitle", ""),
            "connected": is_conn,
            "port": cinfo.get("port") or dev.get("port") or "",
            "fw_version": fw_ver,
            "latest_fw_version": LATEST_FW_VERSION,
            "fw_status": fw_status,
            "brightness": int(dev.get("brightness", 100)),
            "rotation": int(dev.get("rotation", 1)),
            "grid_cols": max(2, min(6, int(dev.get("grid_cols", 5)))),
            "grid_rows": max(2, min(4, int(dev.get("grid_rows", 3)))),
            "deck_wallpaper": str(dev.get("deck_wallpaper") or ""),
            "button_opacity": max(0, min(100, int(dev.get("button_opacity", 100)))),
            "button_blur": max(0, min(20, int(dev.get("button_blur", 0)))),
            "active_profile": act_prof,
            "profile_count": len(profs),
            "is_active": (did == active_did),
            "board_info": binfo,
            "model_3d_url": _find_model_3d_url(model_id),
            "preview_slots": preview_slots,
        })

    available_models = [
        {
            "id": mid,
            "name": bdef.get("name", mid),
            "subtitle": bdef.get("subtitle", ""),
            "model_3d_url": _find_model_3d_url(mid),
        }
        for mid, bdef in esp32_bridge.BOARD_DEFS.items()
    ]
    return {
        "active_device_id": active_did,
        "latest_fw_version": LATEST_FW_VERSION,
        "connected_count": connected_count,
        "devices": items,
        "available_models": available_models,
    }


_ensure_devices_initialized()
save_config(PAD_DATA)


def load_discord_config_file() -> dict:
    if os.path.isfile(DISCORD_CONFIG_FILE):
        try:
            with open(DISCORD_CONFIG_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def save_discord_config_file(data: dict) -> None:
    with CONFIG_LOCK:
        os.makedirs(USER_CONFIG_DIR, exist_ok=True)
        tmp = f"{DISCORD_CONFIG_FILE}.{threading.get_ident()}.tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=4)
                f.flush()
                os.fsync(f.fileno())
            try:
                os.chmod(tmp, 0o600)
            except OSError:
                pass
            os.replace(tmp, DISCORD_CONFIG_FILE)
        except Exception:
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)
            except OSError:
                pass
            raise


DISCORD_DATA = load_discord_config_file()

_migrated_discord = False
_legacy_discord_obj = PAD_DATA.pop("discord", None)
if isinstance(_legacy_discord_obj, dict):
    if _legacy_discord_obj.get("client_id") and not DISCORD_DATA.get("discord_client_id"):
        DISCORD_DATA["discord_client_id"] = str(_legacy_discord_obj["client_id"]).strip()
    if _legacy_discord_obj.get("client_secret") and not DISCORD_DATA.get("discord_client_secret"):
        DISCORD_DATA["discord_client_secret"] = str(_legacy_discord_obj["client_secret"]).strip()
    _migrated_discord = True
for _dk in ("discord_client_id", "discord_client_secret", "discord_token", "discord_refresh_token"):
    if _dk in PAD_DATA:
        _val = PAD_DATA.pop(_dk, None)
        if isinstance(_val, str) and _val.strip() and not DISCORD_DATA.get(_dk):
            DISCORD_DATA[_dk] = _val.strip()
        _migrated_discord = True
if _migrated_discord:
    save_discord_config_file(DISCORD_DATA)
    save_config(PAD_DATA)


def get_discord_client_id() -> str:
    return (
        DISCORD_DATA.get("discord_client_id")
        or os.environ.get("DISCORD_CLIENT_ID")
        or DEFAULT_DISCORD_CLIENT_ID
    )


def get_discord_client_secret() -> str:
    return (
        DISCORD_DATA.get("discord_client_secret")
        or os.environ.get("DISCORD_CLIENT_SECRET")
        or ""
    )


def get_bridge_token() -> str:
    env_tok = str(os.environ.get("ZANDECK_BRIDGE_TOKEN") or "").strip()
    if env_tok:
        return env_tok
    return str(PAD_DATA.get("bridge_token") or "").strip()


def _is_local_request(request: Request) -> bool:
    host = request.client.host if request.client else ""
    return host in ("127.0.0.1", "::1", "localhost")


def _get_lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            if ip and not ip.startswith("127."):
                return ip
    except Exception:
        pass
    return "127.0.0.1"


def _effective_esp32_settings() -> dict:
    snap = copy.deepcopy(PAD_DATA.get("settings", {}))
    if bridge_feedback_state.get("led_hex"):
        snap["bridge_led_hex"] = bridge_feedback_state["led_hex"]
    if bridge_feedback_state.get("dnd_active"):
        snap["bridge_dnd_active"] = True
    return snap


def _resolve_layer_profile(layer_name: str) -> str | None:
    target = str(layer_name or "").strip()
    if not target:
        return None
    profiles = PAD_DATA.get("profiles", {})
    if target in profiles:
        return target
    target_low = target.lower()
    for p_name in profiles:
        if p_name.lower() == target_low:
            return p_name
    matches = [p_name for p_name in profiles if target_low in p_name.lower()]
    if len(matches) == 1:
        return matches[0]
    return None


def _require_bridge_token(request: Request):
    expected = get_bridge_token()
    if not expected:
        return JSONResponse(
            status_code=503,
            content={
                "ok": False,
                "message": "Zandeck Bridge Token is not configured yet. Set one in Settings -> Home Assistant Bridge (or ZANDECK_BRIDGE_TOKEN env var).",
            },
        )
    provided = str(request.headers.get("x-bridge-token") or "").strip()
    if not provided or not hmac.compare_digest(provided, expected):
        return JSONResponse(
            status_code=401,
            content={"ok": False, "message": "Invalid or missing X-Bridge-Token header."},
        )
    return None


# Broadcast helpers
async def broadcast_devices():
    await _broadcast_ws_json({"type": "devices_update", **serialize_devices()})


async def _run_esp32_sync_worker():
    global _esp32_sync_queued, _esp32_sync_force, _esp32_sync_running
    try:
        while True:
            force = _esp32_sync_force
            _esp32_sync_queued = False
            _esp32_sync_force = False
            _sync_active_device_snapshot()
            ser = active_serial
            if ser and ser.is_open:
                devices_map = PAD_DATA.get("devices") or {}
                prim_did = _match_primary_device_id(
                    devices_map,
                    active_serial_port or "",
                    dict(ESP32_SYNC.connected_board_info or {}),
                    PAD_DATA.get("active_device_id") or "",
                )
                prim_dev = devices_map.get(prim_did) if prim_did else None
                if isinstance(prim_dev, dict) and prim_did != PAD_DATA.get("active_device_id"):
                    p_prof = prim_dev.get("active_profile") or "Default Profile"
                    slots_snapshot = copy.deepcopy((prim_dev.get("profiles") or {}).get(p_prof, {}))
                    settings_snapshot = dict(_effective_esp32_settings())
                    settings_snapshot["brightness"] = int(prim_dev.get("brightness", 100))
                    settings_snapshot["esp32_rotation"] = int(prim_dev.get("rotation", 1))
                    settings_snapshot["grid_cols"] = max(2, min(6, int(prim_dev.get("grid_cols", 5))))
                    settings_snapshot["grid_rows"] = max(2, min(4, int(prim_dev.get("grid_rows", 3))))
                    settings_snapshot["deck_wallpaper"] = str(prim_dev.get("deck_wallpaper") or "")
                    settings_snapshot["button_opacity"] = max(0, min(100, int(prim_dev.get("button_opacity", 100))))
                    settings_snapshot["button_blur"] = max(0, min(20, int(prim_dev.get("button_blur", 0))))
                else:
                    active = PAD_DATA.get("active_profile", "Default Profile")
                    slots_snapshot = copy.deepcopy(PAD_DATA["profiles"].get(active, {}))
                    settings_snapshot = _effective_esp32_settings()
                await asyncio.to_thread(ESP32_SYNC.sync_layout, ser, slots_snapshot, settings_snapshot, force)
            with _DEVICE_CONNS_LOCK:
                extra_conns = list(DEVICE_CONNS.items())
            for did, cinfo in extra_conns:
                cser = cinfo.get("ser")
                if not (cser and getattr(cser, "is_open", False)):
                    continue
                if cser is ser:
                    continue
                dev = (PAD_DATA.get("devices") or {}).get(did)
                if not isinstance(dev, dict):
                    continue
                d_prof = dev.get("active_profile") or "Default Profile"
                d_slots = copy.deepcopy((dev.get("profiles") or {}).get(d_prof, {}))
                d_settings = dict(_effective_esp32_settings())
                d_settings["brightness"] = int(dev.get("brightness", 100))
                d_settings["esp32_rotation"] = int(dev.get("rotation", 1))
                d_settings["grid_cols"] = max(2, min(6, int(dev.get("grid_cols", 5))))
                d_settings["grid_rows"] = max(2, min(4, int(dev.get("grid_rows", 3))))
                d_settings["deck_wallpaper"] = str(dev.get("deck_wallpaper") or "")
                d_settings["button_opacity"] = max(0, min(100, int(dev.get("button_opacity", 100))))
                d_settings["button_blur"] = max(0, min(20, int(dev.get("button_blur", 0))))
                await asyncio.to_thread(cinfo["sync"].sync_layout, cser, d_slots, d_settings, force)
            if not _esp32_sync_queued:
                break
    finally:
        _esp32_sync_running = False


def schedule_esp32_sync(force: bool = False):
    global _esp32_sync_queued, _esp32_sync_force, _esp32_sync_running
    has_extra = False
    with _DEVICE_CONNS_LOCK:
        has_extra = any(c.get("ser") and getattr(c["ser"], "is_open", False) for c in DEVICE_CONNS.values())
    if not ((active_serial and active_serial.is_open) or has_extra):
        return
    if force:
        _esp32_sync_force = True
    _esp32_sync_queued = True
    if not _esp32_sync_running and main_event_loop and main_event_loop.is_running():
        _esp32_sync_running = True
        asyncio.create_task(_run_esp32_sync_worker())


async def _broadcast_ws_text(payload: str):
    dead = []
    for connection in list(active_connections):
        try:
            await connection.send_text(payload)
        except Exception:
            dead.append(connection)
    for conn in dead:
        if conn in active_connections:
            active_connections.remove(conn)


async def _broadcast_ws_json(payload: dict):
    await _broadcast_ws_text(json.dumps(payload))


_FOLDER_STACK: list[str] = []
_LP_TASKS: dict = {}
_LP_PENDING_TAP: dict = {}
_LP_FIRED: set = set()
_DT_TASKS: dict = {}


def _ensure_folder_profile(folder_id: str, display_name: str = "") -> str:
    fid = re.sub(r"[^a-zA-Z0-9_-]+", "_", str(folder_id or "").strip())[:48]
    if not fid:
        fid = f"f_{int(time.time() * 1000) % 1000000}"
    fkey = fid if fid.startswith("__folder__") else f"__folder__{fid}"
    profs = PAD_DATA.setdefault("profiles", {})
    if fkey not in profs or not isinstance(profs[fkey], dict):
        profs[fkey] = {
            "1": {
                "label": "Back",
                "action": "folder_back",
                "args": [],
                "color": "",
                "iconKey": "prev_track",
            }
        }
    return fkey


async def broadcast_state():
    payload = json.dumps({
        "type": "layout",
        "data": PAD_DATA["profiles"].get(PAD_DATA["active_profile"], {}),
        "profiles": PAD_DATA["profiles"],
        "active_profile": PAD_DATA["active_profile"],
        "folder_stack": list(_FOLDER_STACK),
    })
    await _broadcast_ws_text(payload)
    schedule_esp32_sync(force=False)


async def broadcast_widget_updates(profile_name: str, changed_slots: dict):
    """Send lightweight incremental updates for changed live widget slots."""
    if not changed_slots:
        return
    await _broadcast_ws_json({
        "type": "widget_update",
        "profile": profile_name,
        "slots": changed_slots,
    })
    schedule_esp32_sync(force=False)


async def broadcast_settings():
    await _broadcast_ws_json({"type": "settings", "data": PAD_DATA.get("settings", {})})
    if active_serial and active_serial.is_open:
        schedule_esp32_sync(force=False)


async def broadcast_bridge_feedback():
    await _broadcast_ws_json({"type": "bridge_feedback", "data": dict(bridge_feedback_state)})


async def broadcast_serial_data(text):
    await _broadcast_ws_json({"type": "serial_data", "data": text})


async def broadcast_serial_status(status: str, port: str = "", message: str = "", board_info: dict | None = None):
    payload = {"type": "serial_status", "status": status}
    if port:
        payload["port"] = port
    if message:
        payload["message"] = message
    if board_info:
        payload["board"] = board_info
    await _broadcast_ws_json(payload)


async def broadcast_flasher_event(msg_type: str, data):
    await _broadcast_ws_json({"type": msg_type, "data": data})


async def broadcast_discord_vc():
    await _broadcast_ws_json({
        "type": "discord_vc",
        "channel_id": discord_state.get("vc_channel_id", ""),
        "channel_name": discord_state.get("vc_channel_name", ""),
        "members": discord_state.get("vc_members", []),
        "mute": discord_state.get("mute", False),
        "deaf": discord_state.get("deaf", False),
        "ptt": discord_state.get("ptt", False),
        "noise_suppression": discord_state.get("noise_suppression", False),
        "output_volume": discord_state.get("output_volume", 100),
    })


async def update_discord_buttons():
    active = PAD_DATA.get("active_profile")
    updated = False
    if active in PAD_DATA["profiles"]:
        for _, cmd in PAD_DATA["profiles"][active].items():
            act = cmd.get("action")
            if act in ("discord_mute", "discord_deafen", "discord_ptt", "discord_noise"):
                if act == "discord_mute":
                    is_active = discord_state.get("mute", False)
                    active_hex = "#d92020"
                elif act == "discord_deafen":
                    is_active = discord_state.get("deaf", False)
                    active_hex = "#d92020"
                elif act == "discord_ptt":
                    is_active = discord_state.get("ptt", False)
                    active_hex = "#b45309"
                else:
                    is_active = discord_state.get("noise_suppression", False)
                    active_hex = "#15803d"

                base_color = cmd.get("base_color")
                if base_color is None:
                    cur = cmd.get("color", "")
                    base_color = "" if cur in ("#d92020", "#b45309", "#15803d", "#251a13") else cur
                    cmd["base_color"] = base_color
                new_color = active_hex if is_active else base_color
                if cmd.get("color") != new_color:
                    cmd["color"] = new_color
                    updated = True
    if updated:
        save_config(PAD_DATA)
        await broadcast_state()


def _resolve_audio_device_id(value: str, devices: list) -> str:
    """Match an audio_device toggle arg (ID or name) using the same priority as audio_switch._resolve."""
    val = str(value or "").strip()
    if not val or not devices:
        return ""
    low = val.lower()
    for d in devices:
        did = str(d.get("id") or "")
        if did and did.lower() == low:
            return did
    for d in devices:
        if str(d.get("name") or "").strip().lower() == low:
            return str(d.get("id") or "")
    for d in devices:
        if low in str(d.get("name") or "").lower():
            return str(d.get("id") or "")
    return ""


def _profile_has_audio_toggle(profile_slots: dict) -> bool:
    if not isinstance(profile_slots, dict):
        return False
    for cmd in profile_slots.values():
        if not isinstance(cmd, dict) or cmd.get("action") != "toggle":
            continue
        args = cmd.get("args")
        if isinstance(args, list) and len(args) == 2:
            if any(isinstance(st, dict) and st.get("action") == "audio_device" for st in args):
                return True
    return False


async def sync_audio_toggle_buttons(all_profiles: bool = False, broadcast: bool = True, force: bool = False) -> bool:
    """Align any toggle key with audio_device states to the currently active Windows playback device."""
    global _last_audio_sync_ts, _last_default_audio_id
    profiles_map = PAD_DATA.get("profiles") or {}
    if all_profiles:
        target_names = [name for name, slots in profiles_map.items() if _profile_has_audio_toggle(slots)]
    else:
        active = PAD_DATA.get("active_profile")
        target_names = [active] if active in profiles_map and _profile_has_audio_toggle(profiles_map[active]) else []

    if not target_names:
        return False

    # Fast-path: on periodic polls, skip full GetAllDevices() if default playback endpoint hasn't changed
    if not force and not all_profiles and _last_default_audio_id is not None:
        try:
            cur_def = await asyncio.to_thread(audio_switch.get_default_audio_device_id)
            _last_audio_sync_ts = time.monotonic()
            if cur_def and cur_def.lower() == _last_default_audio_id:
                return False
        except Exception:
            pass

    try:
        devices, err = await asyncio.to_thread(audio_switch.list_audio_devices)
    except Exception:
        return False

    _last_audio_sync_ts = time.monotonic()
    if err or not devices:
        return False

    default_dev = next((d for d in devices if d.get("default")), None)
    if not default_dev or not default_dev.get("id"):
        return False
    default_id = str(default_dev["id"]).lower()
    _last_default_audio_id = default_id

    updated = False
    for prof_name in target_names:
        slots = profiles_map.get(prof_name)
        if not isinstance(slots, dict):
            continue
        for cmd in slots.values():
            if not isinstance(cmd, dict) or cmd.get("action") != "toggle":
                continue
            args = cmd.get("args")
            if not (isinstance(args, list) and len(args) == 2):
                continue

            cur_idx = 1 if cmd.get("toggle_state", 0) == 1 else 0
            matched_idx = None
            for idx in (cur_idx, 1 - cur_idx):
                st = args[idx]
                if not isinstance(st, dict) or st.get("action") != "audio_device":
                    continue
                st_args = st.get("args") or []
                if not st_args:
                    continue
                resolved = _resolve_audio_device_id(st_args[0], devices)
                if resolved and resolved.lower() == default_id:
                    matched_idx = idx
                    break

            if matched_idx is None:
                continue

            sd = args[matched_idx]
            sd_color = sd.get("color", "")
            target_color = sd_color if isinstance(sd_color, str) and sd_color.startswith("#") else ""
            target_label = sd.get("label", "") if sd.get("label") is not None else cmd.get("label", "")
            target_image = sd.get("image") or cmd.get("image", "")

            if (
                cmd.get("toggle_state") != matched_idx
                or cmd.get("label") != target_label
                or cmd.get("color") != target_color
                or cmd.get("image") != target_image
            ):
                cmd["toggle_state"] = matched_idx
                cmd["label"] = target_label
                cmd["color"] = target_color
                cmd["image"] = target_image
                updated = True

    if updated:
        save_config(PAD_DATA)
        if broadcast:
            await broadcast_state()
    return updated


async def send_discord_cmd(opcode, payload):
    """Queue outbound IPC messages safely from FastAPI's async loop"""
    if discord_connected:
        discord_cmd_queue.put((opcode, payload))
    else:
        print("[Discord IPC] Cannot send command: Discord is not connected/authenticated.")


# Discord IPC
OP_HANDSHAKE, OP_FRAME, OP_CLOSE, OP_PING, OP_PONG = 0, 1, 2, 3, 4

if sys.platform == "win32":
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel32.PeekNamedPipe.argtypes = [
        wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD),
    ]
    _kernel32.PeekNamedPipe.restype = wintypes.BOOL


_DiscordConn = server_discord_ipc.DiscordConn
_discord_pipe_paths = server_discord_ipc.discord_pipe_paths
_open_discord_conn = server_discord_ipc.open_discord_conn
_write_ipc_frame = server_discord_ipc.write_ipc_frame
_read_ipc_exact = server_discord_ipc.read_ipc_exact
_read_ipc_frame = server_discord_ipc.read_ipc_frame
_parse_discord_voice_member = server_discord_ipc.parse_discord_voice_member
_parse_discord_voice_states = server_discord_ipc.parse_discord_voice_states


def _notify_discord_status(status):
    if not main_event_loop:
        return

    async def _send():
        for conn in list(active_connections):
            try:
                await conn.send_json({"type": "discord_status", "status": status})
            except Exception:
                pass
        await broadcast_discord_vc()

    asyncio.run_coroutine_threadsafe(_send(), main_event_loop)


_parse_discord_voice_member = server_discord_ipc.parse_discord_voice_member
_parse_discord_voice_states = server_discord_ipc.parse_discord_voice_states


def _store_discord_tokens(access, refresh=None):
    def _apply():
        if access:
            DISCORD_DATA["discord_token"] = access
        else:
            DISCORD_DATA.pop("discord_token", None)
        if refresh:
            DISCORD_DATA["discord_refresh_token"] = refresh
        else:
            DISCORD_DATA.pop("discord_refresh_token", None)
        save_discord_config_file(DISCORD_DATA)

    if main_event_loop:
        main_event_loop.call_soon_threadsafe(_apply)
    else:
        _apply()


def _notify_discord_error(err_msg: str):
    global discord_last_error
    discord_last_error = str(err_msg or "")
    if not main_event_loop:
        return

    async def _send():
        for conn in list(active_connections):
            try:
                await conn.send_json({"type": "discord_error", "error": discord_last_error})
            except Exception:
                pass

    try:
        asyncio.run_coroutine_threadsafe(_send(), main_event_loop)
    except Exception:
        pass


def _discord_log(msg: str):
    print(msg)
    if main_event_loop:
        try:
            asyncio.run_coroutine_threadsafe(broadcast_serial_data(msg), main_event_loop)
        except Exception:
            pass


def _discord_token_request(extra):
    secret = get_discord_client_secret()
    if not secret:
        msg = "Discord Client Secret is missing. Paste your Client Secret in Step 3 and click Authorize."
        _notify_discord_error(msg)
        _discord_log(f"[Discord OAuth Error]: {msg}")
        return None

    data = {"client_id": get_discord_client_id(), "client_secret": secret}
    data.update(extra)
    url = "https://discord.com/api/oauth2/token"
    headers = {
        "User-Agent": "ZandeckStudio/1.0 (+http://127.0.0.1)",
        "Accept": "application/json",
        "Content-Type": "application/x-www-form-urlencoded",
    }

    verify_arg = True
    try:
        import certifi
        ca_path = certifi.where()
        if ca_path and os.path.isfile(ca_path):
            verify_arg = ca_path
    except Exception:
        pass

    status_code = 0
    raw_text = ""
    try:
        resp = requests.post(url, data=data, headers=headers, timeout=12, verify=verify_arg)
        status_code = resp.status_code
        raw_text = resp.text or ""
    except (requests.exceptions.SSLError, OSError) as ssl_err:
        # Fallback to Python stdlib ssl (uses Windows native certificate store in frozen .exe)
        try:
            import ssl
            import urllib.error
            import urllib.request
            encoded = urllib.parse.urlencode(data).encode("utf-8")
            req = urllib.request.Request(url, data=encoded, headers=headers, method="POST")
            ctx = ssl.create_default_context()
            try:
                with urllib.request.urlopen(req, timeout=12, context=ctx) as ur:
                    status_code = ur.status
                    raw_text = ur.read().decode("utf-8", errors="replace")
            except urllib.error.HTTPError as he:
                status_code = he.code
                raw_text = he.read().decode("utf-8", errors="replace")
        except Exception as fb_err:
            msg = f"OAuth network/SSL error: {fb_err} (initial: {ssl_err})"
            _notify_discord_error(msg)
            _discord_log(f"[Discord OAuth Error]: {msg}")
            return None
    except Exception as e:
        msg = f"OAuth network error: {e}"
        _notify_discord_error(msg)
        _discord_log(f"[Discord OAuth Error]: {repr(e)}")
        return None

    try:
        body = json.loads(raw_text) if raw_text.strip() else {}
    except Exception:
        body = {"error": f"HTTP {status_code}", "error_description": raw_text[:200]}

    if status_code >= 400 or "access_token" not in body:
        err_desc = body.get("error_description") or body.get("error") or f"HTTP {status_code}"
        msg = f"Discord rejected token exchange ({status_code}): {err_desc}"
        _notify_discord_error(msg)
        _discord_log(f"[Discord OAuth Error]: {msg} ({body})")
        return body

    _notify_discord_error("")
    return body


def discord_ipc_worker():
    global discord_connected
    print("[Discord IPC] Searching for active Discord pipe...")

    while True:
        discord_reconnect_event.clear()
        conn = _open_discord_conn()
        if conn is None:
            discord_reconnect_event.wait(timeout=5)
            continue

        while not discord_cmd_queue.empty():
            try:
                discord_cmd_queue.get_nowait()
            except queue.Empty:
                break

        authenticated = False
        refresh_tried = False
        subscribed_vc_id = None
        client_id = get_discord_client_id()
        if not client_id:
            try:
                conn.close()
            except Exception:
                pass
            discord_reconnect_event.wait(timeout=5)
            continue

        try:
            _write_ipc_frame(conn, OP_HANDSHAKE, {"v": 1, "client_id": client_id})
            op, handshake = _read_ipc_frame(conn)
            if op is None:
                raise RuntimeError("Handshake returned empty response")
            if op == OP_CLOSE:
                raise RuntimeError(f"Discord closed the connection during handshake: {handshake}")

            access_token = DISCORD_DATA.get("discord_token")
            if not access_token:
                if not get_discord_client_secret():
                    # Don't spam an AUTHORIZE popup that can't complete without a Client Secret
                    conn.close()
                    discord_reconnect_event.wait(timeout=5)
                    continue
                print("[Discord IPC] Requesting authorization popup in Discord...")
                _write_ipc_frame(conn, OP_FRAME, {
                    "cmd": "AUTHORIZE",
                    "args": {
                        "client_id": client_id,
                        "scopes": ["rpc", "rpc.voice.read", "rpc.voice.write"],
                    },
                    "nonce": "auth_req",
                })
            else:
                print("[Discord IPC] Authenticating with saved token...")
                _write_ipc_frame(conn, OP_FRAME, {
                    "cmd": "AUTHENTICATE",
                    "args": {"access_token": access_token},
                    "nonce": "auth_token",
                })

            while not discord_reconnect_event.is_set():
                if authenticated:
                    while True:
                        try:
                            opcode, payload = discord_cmd_queue.get_nowait()
                        except queue.Empty:
                            break
                        _write_ipc_frame(conn, opcode, payload)

                if not conn.available():
                    time.sleep(0.02)
                    continue

                op, res = _read_ipc_frame(conn)
                if op is None:
                    break
                if op == OP_CLOSE:
                    print(f"[Discord IPC] Discord closed the connection: {res}")
                    break
                if op == OP_PING:
                    _write_ipc_frame(conn, OP_PONG, res)
                    continue
                if op != OP_FRAME:
                    continue

                nonce = res.get("nonce")
                evt = res.get("evt")
                cmd = res.get("cmd")

                if nonce == "auth_req":
                    if evt == "ERROR":
                        err_msg = (res.get("data") or {}).get("message") or str(res)
                        _notify_discord_error(f"Discord rejected authorization: {err_msg}")
                        _discord_log(f"[Discord Error] AUTHORIZE rejected: {res}")
                    else:
                        code = res.get("data", {}).get("code")
                        if code:
                            t_data = _discord_token_request({
                                "grant_type": "authorization_code",
                                "code": code,
                                "redirect_uri": DISCORD_REDIRECT_URI,
                            })
                            if t_data and "access_token" in t_data:
                                _store_discord_tokens(t_data["access_token"], t_data.get("refresh_token"))
                                _write_ipc_frame(conn, OP_FRAME, {
                                    "cmd": "AUTHENTICATE",
                                    "args": {"access_token": t_data["access_token"]},
                                    "nonce": "auth_token",
                                })
                            else:
                                print(f"[Discord OAuth Error]: {t_data}")

                elif nonce == "auth_token" or (cmd == "AUTHENTICATE" and evt != "ERROR"):
                    if evt == "ERROR":
                        refresh = DISCORD_DATA.get("discord_refresh_token")
                        if refresh and not refresh_tried:
                            refresh_tried = True
                            t_data = _discord_token_request({
                                "grant_type": "refresh_token",
                                "refresh_token": refresh,
                            })
                            if t_data and "access_token" in t_data:
                                _store_discord_tokens(t_data["access_token"], t_data.get("refresh_token", refresh))
                                _write_ipc_frame(conn, OP_FRAME, {
                                    "cmd": "AUTHENTICATE",
                                    "args": {"access_token": t_data["access_token"]},
                                    "nonce": "auth_token",
                                })
                                continue
                        _store_discord_tokens(None, None)
                        break

                    authenticated = True
                    discord_connected = True
                    _notify_discord_error("")
                    _notify_discord_status("connected")
                    _write_ipc_frame(conn, OP_FRAME, {"cmd": "SUBSCRIBE", "evt": "VOICE_SETTINGS_UPDATE", "nonce": "sub1"})
                    _write_ipc_frame(conn, OP_FRAME, {"cmd": "SUBSCRIBE", "evt": "VOICE_CHANNEL_SELECT", "nonce": "sub_vc"})
                    _write_ipc_frame(conn, OP_FRAME, {"cmd": "GET_VOICE_SETTINGS", "nonce": "get1"})
                    _write_ipc_frame(conn, OP_FRAME, {"cmd": "GET_SELECTED_VOICE_CHANNEL", "nonce": "get_vc"})

                elif evt == "VOICE_SETTINGS_UPDATE" or (cmd in ("GET_VOICE_SETTINGS", "SET_VOICE_SETTINGS") and evt != "ERROR"):
                    args = res.get("data") or {}
                    if "mute" in args:
                        discord_state["mute"] = bool(args["mute"])
                    if "deaf" in args:
                        discord_state["deaf"] = bool(args["deaf"])
                    mode = args.get("mode")
                    if isinstance(mode, dict) and "type" in mode:
                        discord_state["ptt"] = mode.get("type") == "PUSH_TO_TALK"
                    if "noise_suppression" in args:
                        discord_state["noise_suppression"] = bool(args["noise_suppression"])
                    if "echo_cancellation" in args:
                        discord_state["echo_cancellation"] = bool(args["echo_cancellation"])
                    if "automatic_gain_control" in args:
                        discord_state["automatic_gain_control"] = bool(args["automatic_gain_control"])
                    output = args.get("output")
                    if isinstance(output, dict) and "volume" in output:
                        try:
                            discord_state["output_volume"] = max(0, min(200, int(round(float(output["volume"])))))
                        except (TypeError, ValueError):
                            pass
                    if main_event_loop:
                        asyncio.run_coroutine_threadsafe(update_discord_buttons(), main_event_loop)
                        asyncio.run_coroutine_threadsafe(broadcast_discord_vc(), main_event_loop)

                elif evt == "VOICE_CHANNEL_SELECT":
                    data = res.get("data") or {}
                    ch_id = str(data.get("channel_id") or "")
                    if subscribed_vc_id and subscribed_vc_id != ch_id:
                        for ev_name in ("VOICE_STATE_CREATE", "VOICE_STATE_UPDATE", "VOICE_STATE_DELETE"):
                            _write_ipc_frame(conn, OP_FRAME, {
                                "cmd": "UNSUBSCRIBE",
                                "evt": ev_name,
                                "args": {"channel_id": subscribed_vc_id},
                                "nonce": f"unsub_{ev_name}",
                            })
                        subscribed_vc_id = None
                    if ch_id:
                        discord_state["vc_channel_id"] = ch_id
                        _write_ipc_frame(conn, OP_FRAME, {"cmd": "GET_SELECTED_VOICE_CHANNEL", "nonce": "get_vc"})
                    else:
                        discord_state["vc_channel_id"] = ""
                        discord_state["vc_channel_name"] = ""
                        discord_state["vc_members"] = []
                        if main_event_loop:
                            asyncio.run_coroutine_threadsafe(broadcast_discord_vc(), main_event_loop)

                elif cmd == "GET_SELECTED_VOICE_CHANNEL" and evt != "ERROR":
                    data = res.get("data")
                    if isinstance(data, dict) and data.get("id"):
                        ch_id = str(data.get("id"))
                        discord_state["vc_channel_id"] = ch_id
                        discord_state["vc_channel_name"] = str(data.get("name") or "Voice")
                        discord_state["vc_members"] = _parse_discord_voice_states(data.get("voice_states") or [])
                        if subscribed_vc_id != ch_id:
                            if subscribed_vc_id:
                                for ev_name in ("VOICE_STATE_CREATE", "VOICE_STATE_UPDATE", "VOICE_STATE_DELETE"):
                                    _write_ipc_frame(conn, OP_FRAME, {
                                        "cmd": "UNSUBSCRIBE",
                                        "evt": ev_name,
                                        "args": {"channel_id": subscribed_vc_id},
                                        "nonce": f"unsub_{ev_name}",
                                    })
                            for ev_name in ("VOICE_STATE_CREATE", "VOICE_STATE_UPDATE", "VOICE_STATE_DELETE"):
                                _write_ipc_frame(conn, OP_FRAME, {
                                    "cmd": "SUBSCRIBE",
                                    "evt": ev_name,
                                    "args": {"channel_id": ch_id},
                                    "nonce": f"sub_{ev_name}",
                                })
                            subscribed_vc_id = ch_id
                    else:
                        discord_state["vc_channel_id"] = ""
                        discord_state["vc_channel_name"] = ""
                        discord_state["vc_members"] = []
                    if main_event_loop:
                        asyncio.run_coroutine_threadsafe(broadcast_discord_vc(), main_event_loop)

                elif evt in ("VOICE_STATE_CREATE", "VOICE_STATE_UPDATE", "VOICE_STATE_DELETE"):
                    parsed = _parse_discord_voice_member(res.get("data") or {})
                    if parsed:
                        members = [m for m in discord_state.get("vc_members", []) if m.get("id") != parsed["id"]]
                        if evt != "VOICE_STATE_DELETE":
                            members.append(parsed)
                        discord_state["vc_members"] = members
                        if main_event_loop:
                            asyncio.run_coroutine_threadsafe(broadcast_discord_vc(), main_event_loop)

                elif evt == "ERROR":
                    print(f"[Discord Error] {res}")
                    if cmd == "SET_VOICE_SETTINGS":
                        # Re-sync real voice state from Discord so the UI never drifts out of sync
                        _write_ipc_frame(conn, OP_FRAME, {"cmd": "GET_VOICE_SETTINGS", "nonce": "get_err_sync"})

        except Exception as e:
            print(f"[Discord IPC Loop Error]: {repr(e)}")
        finally:
            discord_connected = False
            discord_state["vc_channel_id"] = ""
            discord_state["vc_channel_name"] = ""
            discord_state["vc_members"] = []
            conn.close()
            _notify_discord_status("disconnected")
            if not discord_reconnect_event.is_set():
                time.sleep(5)


# Widgets
def find_lhm_value(node, sensor_type, keywords):
    if not node:
        return None
    text, node_type = node.get("Text", "").lower(), node.get("Type", "")
    if node_type == sensor_type and any(k in text for k in keywords):
        return node.get("Value", "").replace(".0", "")
    for child in node.get("Children", []):
        if result := find_lhm_value(child, sensor_type, keywords):
            return result
    return None


def fetch_lhm_data():
    try:
        return requests.get("http://127.0.0.1:8085/data.json", timeout=1).json()
    except Exception:
        return None


# Real windows integrations (spotify, autoclicker, services, widgets)
def _find_spotify_hwnd():
    if sys.platform != "win32":
        return None, ""
    user32 = ctypes.windll.user32
    found = [None, ""]

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def _enum_cb(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        try:
            if psutil.Process(pid.value).name().lower() != "spotify.exe":
                return True
        except Exception:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value.strip()
        if title:
            found[0] = hwnd
            found[1] = title
            return False
        return True

    try:
        user32.EnumWindows(_enum_cb, 0)
    except Exception:
        pass
    return found[0], found[1]


def _get_spotify_now_playing():
    hwnd, title = _find_spotify_hwnd()
    if not hwnd or not title:
        return "Spotify\nClosed"
    if title.lower() in ("spotify", "spotify free", "spotify premium", "advertisement"):
        return "Spotify\nPaused"
    if " - " in title:
        artist, track = title.split(" - ", 1)
        return f"{artist[:12]}\n{track[:12]}"
    return title[:14]


def _endpoint_volume(dev):
    """Return IAudioEndpointVolume for old (raw IMMDevice) and new (AudioDevice wrapper) pycaw."""
    import comtypes
    from ctypes import cast, POINTER
    from pycaw.pycaw import IAudioEndpointVolume
    ev = getattr(dev, "EndpointVolume", None)
    if ev is not None:
        return ev
    raw = getattr(dev, "_dev", dev)
    iface = raw.Activate(IAudioEndpointVolume._iid_, comtypes.CLSCTX_ALL, None)
    return cast(iface, POINTER(IAudioEndpointVolume))


def _app_volume_action(exe_name, op="mute", step=10):
    if sys.platform != "win32":
        return
    try:
        from pycaw.pycaw import AudioUtilities, ISimpleAudioVolume
        with audio_switch._Com():
            target = str(exe_name or "").strip().lower()
            if not target:
                return
            sessions = AudioUtilities.GetAllSessions()
            for session in sessions:
                proc = session.Process
                if not proc:
                    continue
                if proc.name().lower() != target:
                    continue
                vol = session._ctl.QueryInterface(ISimpleAudioVolume)
                if op == "mute":
                    vol.SetMute(0 if vol.GetMute() else 1, None)
                elif op == "up":
                    cur = vol.GetMasterVolume()
                    vol.SetMasterVolume(min(1.0, cur + (float(step) / 100.0)), None)
                elif op == "down":
                    cur = vol.GetMasterVolume()
                    vol.SetMasterVolume(max(0.0, cur - (float(step) / 100.0)), None)
                elif op == "set":
                    vol.SetMasterVolume(max(0.0, min(1.0, float(step) / 100.0)), None)
    except Exception as e:
        print(f"[AppVolume] Error for {exe_name}: {e}")


def _get_master_volume_pct():
    if sys.platform != "win32":
        return "N/A"
    try:
        import comtypes
        from ctypes import cast, POINTER
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
        with audio_switch._Com():
            devices = AudioUtilities.GetSpeakers()
            volume = _endpoint_volume(devices)
            if volume.GetMute():
                return "Muted"
            return f"{int(round(volume.GetMasterVolumeLevelScalar() * 100))}%"
    except Exception:
        return "N/A"


def _spotify_action(subcmd, arg=""):
    sub = str(subcmd or "play_pause").strip().lower()
    if sub in ("play_pause", "next", "prev"):
        app_cmds = {"play_pause": 14, "next": 11, "prev": 12}
        hwnd, _ = _find_spotify_hwnd()
        if hwnd and sys.platform == "win32":
            ctypes.windll.user32.PostMessageW(hwnd, 0x0319, 0, app_cmds[sub] << 16)
        else:
            fallback = {"play_pause": "play/pause media", "next": "next track", "prev": "previous track"}
            keyboard.send(fallback[sub])
    elif sub == "vol_up":
        _app_volume_action("spotify.exe", "up", float(arg or 10))
    elif sub == "vol_down":
        _app_volume_action("spotify.exe", "down", float(arg or 10))
    elif sub == "mute_app":
        _app_volume_action("spotify.exe", "mute", 0)
    elif sub == "focus":
        hwnd, _ = _find_spotify_hwnd()
        if hwnd and sys.platform == "win32":
            ctypes.windll.user32.ShowWindow(hwnd, 9)
            ctypes.windll.user32.SetForegroundWindow(hwnd)
    elif sub == "open_uri":
        uri = str(arg or "").strip()
        if uri.startswith(("spotify:", "https://open.spotify.com/")):
            if sys.platform == "win32" and uri.startswith("spotify:"):
                os.startfile(uri)
            else:
                webbrowser.open(uri)


def _send_mouse_click(button="left"):
    if sys.platform != "win32":
        return
    u32 = ctypes.windll.user32
    flags = {
        "left": (0x0002, 0x0004),
        "right": (0x0008, 0x0010),
        "middle": (0x0020, 0x0040),
    }
    down_f, up_f = flags.get(button, flags["left"])
    u32.mouse_event(down_f, 0, 0, 0, 0)
    u32.mouse_event(up_f, 0, 0, 0, 0)


def _autoclicker_worker(stop_evt, button, cps, mode, burst_count, jitter_pct, slot_key):
    interval = 1.0 / max(0.5, min(50.0, float(cps)))
    jitter = max(0.0, min(0.5, float(jitter_pct) / 100.0))
    remaining = max(1, min(500, int(burst_count))) if mode == "burst" else None
    try:
        while not stop_evt.is_set():
            _send_mouse_click(button)
            if remaining is not None:
                remaining -= 1
                if remaining <= 0:
                    break
            delay = interval * (1.0 + random.uniform(-jitter, jitter)) if jitter > 0 else interval
            if stop_evt.wait(max(0.005, delay)):
                break
    finally:
        with _autoclicker_lock:
            if _autoclickers.get(slot_key) is stop_evt:
                _autoclickers.pop(slot_key, None)


def _service_action(service_name, op="toggle"):
    name = str(service_name or "").strip()
    if not _SAFE_SERVICE_RE.match(name):
        print(f"[Service] Invalid service name: {name!r}")
        return
    if sys.platform != "win32":
        print("[Service] Windows Service control is only supported on Windows.")
        return
    op = str(op or "toggle").strip().lower()
    if op == "toggle":
        try:
            status = psutil.win_service_get(name).status().lower()
            op = "stop" if status == "running" else "start"
        except Exception as e:
            print(f"[Service] Could not query {name}: {e}")
            return
    if op == "restart":
        subprocess.run(["sc", "stop", name], shell=False, capture_output=True, text=True, timeout=10)
        time.sleep(1.5)
        subprocess.run(["sc", "start", name], shell=False, capture_output=True, text=True, timeout=10)
    elif op in ("start", "stop"):
        res = subprocess.run(["sc", op, name], shell=False, capture_output=True, text=True, timeout=10)
        if res.returncode != 0:
            print(f"[Service] sc {op} {name} returned {res.returncode}: {res.stdout.strip()}")


def _system_power_action(mode="lock"):
    m = str(mode or "lock").strip().lower()
    if sys.platform != "win32":
        return
    if m == "lock":
        ctypes.windll.user32.LockWorkStation()
    elif m == "sleep":
        ctypes.windll.powrprof.SetSuspendState(0, 1, 0)
    elif m == "monitor_off":
        ctypes.windll.user32.SendMessageW(0xFFFF, 0x0112, 0xF170, 2)
    elif m == "empty_recycle_bin":
        ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, 0x07)
    elif m == "restart":
        subprocess.run(["shutdown", "/r", "/t", "0"], shell=False)
    elif m == "shutdown":
        subprocess.run(["shutdown", "/s", "/t", "0"], shell=False)


def _window_ctrl_action(mode="always_on_top"):
    if sys.platform != "win32":
        return
    m = str(mode or "always_on_top").strip().lower()
    u32 = ctypes.windll.user32
    hwnd = u32.GetForegroundWindow()
    if not hwnd:
        return
    if m == "always_on_top":
        ex_style = u32.GetWindowLongW(hwnd, -20)
        is_top = bool(ex_style & 0x0008)
        u32.SetWindowPos(hwnd, -2 if is_top else -1, 0, 0, 0, 0, 0x0001 | 0x0002)
    elif m == "snap_left":
        keyboard.send("windows+left")
    elif m == "snap_right":
        keyboard.send("windows+right")
    elif m == "maximize":
        u32.ShowWindow(hwnd, 9 if u32.IsZoomed(hwnd) else 3)
    elif m == "minimize":
        u32.ShowWindow(hwnd, 6)
    elif m == "close":
        u32.PostMessageW(hwnd, 0x0010, 0, 0)
    elif m == "kill_app":
        pid = wintypes.DWORD(0)
        u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value and pid.value != os.getpid():
            try:
                proc = psutil.Process(pid.value)
                if proc.name().lower() not in ("explorer.exe", "csrss.exe", "winlogon.exe", "dwm.exe"):
                    proc.terminate()
            except Exception as e:
                print(f"[WindowCtrl] Kill failed: {e}")


def _set_clipboard_text(text):
    if sys.platform != "win32":
        return
    u32 = ctypes.windll.user32
    k32 = ctypes.windll.kernel32
    u32.OpenClipboard(0)
    try:
        u32.EmptyClipboard()
        if text:
            raw = (str(text) + "\0").encode("utf-16-le")
            hmem = k32.GlobalAlloc(0x0042, len(raw))
            ptr = k32.GlobalLock(hmem)
            ctypes.memmove(ptr, raw, len(raw))
            k32.GlobalUnlock(hmem)
            u32.SetClipboardData(13, hmem)
    finally:
        u32.CloseClipboard()


def _clipboard_action(mode="copy_paste", text=""):
    m = str(mode or "copy_paste").strip().lower()
    if m == "clear":
        _set_clipboard_text("")
    elif m == "copy":
        _set_clipboard_text(str(text or ""))
    else:
        _set_clipboard_text(str(text or ""))
        time.sleep(0.05)
        keyboard.send("ctrl+v")


def _play_sound_action(path):
    p = str(path or "").strip()
    if not p or not p.lower().endswith(".wav") or not os.path.isfile(p):
        print(f"[Soundboard] Invalid or missing .wav file: {p!r}")
        return
    if winsound is not None:
        winsound.PlaySound(p, winsound.SND_FILENAME | winsound.SND_ASYNC)


def _http_request_action(method="POST", url="", body="{}"):
    m = str(method or "POST").strip().upper()
    u = str(url or "").strip()
    if m not in ("GET", "POST", "PUT") or not u.startswith(("http://", "https://")):
        print(f"[HTTP API] Invalid request: {m} {u!r}")
        return
    if m == "GET":
        requests.get(u, timeout=5)
    else:
        payload = body
        if isinstance(body, str):
            try:
                payload = json.loads(body) if body.strip() else {}
            except ValueError:
                payload = {"body": body}
        requests.request(m, u, json=payload, timeout=5)


def _fmt_ip_label(ip: str) -> str:
    parts = str(ip or "").strip().split(".")
    if len(parts) == 4:
        return f"{parts[0]}.{parts[1]}.\n{parts[2]}.{parts[3]}"
    return str(ip or "").replace(".", ".\n", 1)


def _fetch_external_ip(force=False):
    now = time.time()
    if not force and _ext_ip_cache["value"] and (now - _ext_ip_cache["ts"] < 60):
        return _ext_ip_cache["value"]
    try:
        resp = requests.get("https://api.ipify.org?format=json", timeout=4)
        ip = str(resp.json().get("ip", "")).strip()
        if ip:
            _ext_ip_cache["raw"] = ip
            _ext_ip_cache["value"] = _fmt_ip_label(ip)
            _ext_ip_cache["ts"] = now
            return _ext_ip_cache["value"]
    except Exception:
        pass
    return _ext_ip_cache["value"] or "Offline"


def _ping_host(host):
    target = str(host or "1.1.1.1").strip()
    if not _SAFE_HOST_RE.match(target):
        return "Invalid\nHost"
    now = time.time()
    cached = _ping_cache.get(target)
    if cached and (now - cached["ts"] < 5.0):
        return cached["value"]
    cmd = ["ping", "-n", "1", "-w", "1000", target] if sys.platform == "win32" else ["ping", "-c", "1", "-W", "1", target]
    try:
        res = subprocess.run(cmd, shell=False, capture_output=True, text=True, timeout=3)
        out = res.stdout or ""
        m = re.search(r"(?:time|temps|zeit)\s*[=<]\s*(\d+(?:\.\d+)?)\s*ms", out, re.IGNORECASE)
        if res.returncode == 0 and m:
            ms_val = int(round(float(m.group(1))))
            label = f"{ms_val} ms\n{target[:12]}"
        elif res.returncode == 0 and "<1ms" in out.lower():
            label = f"<1 ms\n{target[:12]}"
        else:
            label = f"Timeout\n{target[:12]}"
    except Exception:
        label = f"Err\n{target[:12]}"
    _ping_cache[target] = {"value": label, "ts": now}
    return label


def _get_foreground_exe() -> str:
    if sys.platform != "win32":
        return ""
    try:
        u32 = ctypes.windll.user32
        hwnd = u32.GetForegroundWindow()
        if not hwnd:
            return ""
        pid = wintypes.DWORD(0)
        u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if not pid.value:
            return ""
        return psutil.Process(pid.value).name()
    except Exception:
        return ""


def _get_active_app_name():
    exe = _get_foreground_exe()
    if not exe:
        return "Desktop"
    return exe.replace(".exe", "")[:12]


def _browse_for_exe_sync() -> str:
    """Open a native file picker filtered to *.exe and return the selected executable path (or empty)."""
    if sys.platform == "win32":
        class OPENFILENAMEW(ctypes.Structure):
            _fields_ = [
                ("lStructSize", wintypes.DWORD),
                ("hwndOwner", wintypes.HWND),
                ("hInstance", wintypes.HINSTANCE),
                ("lpstrFilter", wintypes.LPCWSTR),
                ("lpstrCustomFilter", wintypes.LPWSTR),
                ("nMaxCustFilter", wintypes.DWORD),
                ("nFilterIndex", wintypes.DWORD),
                ("lpstrFile", wintypes.LPWSTR),
                ("nMaxFile", wintypes.DWORD),
                ("lpstrFileTitle", wintypes.LPWSTR),
                ("nMaxFileTitle", wintypes.DWORD),
                ("lpstrInitialDir", wintypes.LPCWSTR),
                ("lpstrTitle", wintypes.LPCWSTR),
                ("Flags", wintypes.DWORD),
                ("nFileOffset", wintypes.WORD),
                ("nFileExtension", wintypes.WORD),
                ("lpstrDefExt", wintypes.LPCWSTR),
                ("lCustData", wintypes.LPARAM),
                ("lpfnHook", ctypes.c_void_p),
                ("lpTemplateName", wintypes.LPCWSTR),
                ("pvReserved", ctypes.c_void_p),
                ("dwReserved", wintypes.DWORD),
                ("FlagsEx", wintypes.DWORD),
            ]

        buf = ctypes.create_unicode_buffer(4096)
        ofn = OPENFILENAMEW()
        ofn.lStructSize = ctypes.sizeof(OPENFILENAMEW)
        ofn.hwndOwner = 0
        ofn.lpstrFilter = "Windows Applications (*.exe)\0*.exe\0All Files (*.*)\0*.*\0\0"
        ofn.nFilterIndex = 1
        ofn.lpstrFile = ctypes.cast(buf, wintypes.LPWSTR)
        ofn.nMaxFile = len(buf)
        ofn.lpstrTitle = "Select Application Executable (.exe)"
        ofn.Flags = 0x00001000 | 0x00000800 | 0x00000008  # FILEMUSTEXIST | PATHMUSTEXIST | NOCHANGEDIR
        if ctypes.windll.comdlg32.GetOpenFileNameW(ctypes.byref(ofn)):
            return buf.value.strip()
        return ""

    # Fallback for non-Windows dev environments
    try:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        try:
            root.attributes("-topmost", True)
        except Exception:
            pass
        selected = filedialog.askopenfilename(
            title="Select Application Executable (.exe)",
            filetypes=[("Applications", "*.exe"), ("All Files", "*.*")],
        )
        root.destroy()
        return str(selected or "").strip()
    except Exception:
        return ""


def _add_custom_app_to_settings(exe_name: str) -> tuple[str, list[str]]:
    clean = os.path.basename(str(exe_name or "").strip().strip('"').strip("'"))
    if not clean:
        return "", list(PAD_DATA.get("settings", {}).get("custom_apps") or [])
    if not re.match(r"^[a-zA-Z0-9 _.\-()]{1,120}$", clean):
        return "", list(PAD_DATA.get("settings", {}).get("custom_apps") or [])
    if "." not in clean:
        clean = f"{clean}.exe"
    custom_apps = PAD_DATA.setdefault("settings", {}).setdefault("custom_apps", [])
    if not isinstance(custom_apps, list):
        custom_apps = []
        PAD_DATA["settings"]["custom_apps"] = custom_apps
    if not any(str(a).lower() == clean.lower() for a in custom_apps):
        custom_apps.append(clean)
        save_config(PAD_DATA)
    return clean, list(custom_apps)


_AUTO_SWITCH_IGNORED_EXES = server_system_utils.AUTO_SWITCH_IGNORED_EXES
_OWN_PID = server_system_utils.OWN_PID
_get_foreground_exe_and_pid = server_system_utils.get_foreground_exe_and_pid
_list_running_window_apps = server_system_utils.list_running_window_apps


async def auto_switch_loop():
    last_fg_exe = ""
    last_auto_target = ""
    pre_auto_profile = ""
    while True:
        try:
            settings = PAD_DATA.get("settings") or {}
            if settings.get("auto_switch_profiles"):
                fg_exe, fg_pid = await asyncio.to_thread(_get_foreground_exe_and_pid)
                fg_low = (fg_exe or "").strip().lower()
                if fg_low and fg_pid != _OWN_PID and fg_low not in _AUTO_SWITCH_IGNORED_EXES and fg_low != last_fg_exe:
                    last_fg_exe = fg_low
                    app_map = settings.get("profile_apps") or {}
                    profs = PAD_DATA.get("profiles", {})
                    matched_prof = ""
                    for prof_name, mapped_exe in app_map.items():
                        if (
                            isinstance(mapped_exe, str)
                            and mapped_exe.strip().lower() == fg_low
                            and prof_name in profs
                        ):
                            matched_prof = prof_name
                            break

                    cur_prof = PAD_DATA.get("active_profile", "")
                    if matched_prof:
                        if not last_auto_target and cur_prof and not cur_prof.startswith("__folder__"):
                            pre_auto_profile = cur_prof
                        last_auto_target = matched_prof
                        if cur_prof != matched_prof:
                            _FOLDER_STACK.clear()
                            PAD_DATA["active_profile"] = matched_prof
                            await update_discord_buttons()
                            await sync_audio_toggle_buttons(all_profiles=False, broadcast=False)
                            save_config(PAD_DATA)
                            await broadcast_state()
                    elif last_auto_target:
                        home_cfg = str(settings.get("auto_switch_home_profile") or "").strip()
                        return_target = home_cfg if (home_cfg and home_cfg in profs) else (pre_auto_profile if pre_auto_profile in profs else "")
                        last_auto_target = ""
                        if return_target and cur_prof != return_target:
                            _FOLDER_STACK.clear()
                            PAD_DATA["active_profile"] = return_target
                            await update_discord_buttons()
                            await sync_audio_toggle_buttons(all_profiles=False, broadcast=False)
                            save_config(PAD_DATA)
                            await broadcast_state()
            else:
                last_fg_exe = ""
                last_auto_target = ""
        except Exception:
            pass
        await asyncio.sleep(0.5)


async def widget_loop():
    global _widget_refresh_event
    if _widget_refresh_event is None:
        _widget_refresh_event = asyncio.Event()
    while True:
        changed_slots = {}
        active = PAD_DATA.get("active_profile", "Default Profile")
        lhm_data = None

        widget_entries = []
        if active in PAD_DATA["profiles"]:
            widget_entries = [
                (sid, c) for sid, c in PAD_DATA["profiles"][active].items()
                if c.get("action") == "widget"
            ]

        if any((c.get("args") or ["cpu"])[0] in ("cpu_temp", "gpu", "gpu_temp") for _, c in widget_entries):
            lhm_data = await asyncio.to_thread(fetch_lhm_data)

        for sid, cmd in widget_entries:
            slot_changed = False
            w_args = cmd.get("args") or ["cpu"]
            w_type = w_args[0] if w_args else "cpu"
            new_label = cmd.get("label", "")

            if w_type == "cpu":
                new_label = f"{psutil.cpu_percent()}%"
            elif w_type == "ram":
                new_label = f"{psutil.virtual_memory().percent}%"
            elif w_type == "cpu_temp":
                new_label = find_lhm_value(lhm_data, "Temperature", ["core average", "cpu package", "core max", "tctl/tdie", "core temp"]) or "N/A"
            elif w_type == "gpu":
                new_label = find_lhm_value(lhm_data, "Load", ["gpu core", "gpu 3d", "gpu video"]) or "N/A"
            elif w_type == "gpu_temp":
                new_label = find_lhm_value(lhm_data, "Temperature", ["gpu core", "gpu hotspot", "gpu edge"]) or "N/A"
            elif w_type == "disk":
                drv = str(w_args[1] if len(w_args) > 1 else "C:\\").strip() or "C:\\"
                if _SAFE_DRIVE_RE.match(drv):
                    try:
                        usage = await asyncio.to_thread(psutil.disk_usage, drv)
                        new_label = f"{usage.percent:.0f}%\n{drv[:3]}"
                    except Exception:
                        new_label = "N/A"
                else:
                    new_label = "Invalid"
            elif w_type == "net_speed":
                io = psutil.net_io_counters()
                now = time.time()
                if _net_prev["ts"] > 0 and now > _net_prev["ts"]:
                    dt = now - _net_prev["ts"]
                    down_mb = max(0.0, (io.bytes_recv - _net_prev["recv"]) / dt / (1024 * 1024))
                    up_mb = max(0.0, (io.bytes_sent - _net_prev["sent"]) / dt / (1024 * 1024))
                    new_label = f"↓ {down_mb:.1f}\n↑ {up_mb:.1f}"
                else:
                    new_label = "↓ 0.0\n↑ 0.0"
                _net_prev["sent"], _net_prev["recv"], _net_prev["ts"] = io.bytes_sent, io.bytes_recv, now
            elif w_type == "time":
                new_label = datetime.now().strftime("%I:%M %p")
            elif w_type == "date":
                new_label = datetime.now().strftime("%a\n%b %d")
            elif w_type == "uptime":
                secs = max(0, int(time.time() - psutil.boot_time()))
                days, rem = divmod(secs, 86400)
                hrs, rem = divmod(rem, 3600)
                mins = rem // 60
                new_label = f"{days}d {hrs:02d}h" if days > 0 else f"{hrs:02d}h {mins:02d}m"
            elif w_type == "battery":
                batt = psutil.sensors_battery()
                if batt is None:
                    new_label = "AC Power"
                else:
                    plug = " ⚡" if batt.power_plugged else ""
                    new_label = f"{int(round(batt.percent))}%{plug}"
            elif w_type == "sys_vol":
                new_label = await asyncio.to_thread(_get_master_volume_pct)
            elif w_type == "active_app":
                new_label = await asyncio.to_thread(_get_active_app_name)
            elif w_type == "ip":
                lan = await asyncio.to_thread(_get_lan_ip)
                new_label = _fmt_ip_label(lan) if lan and lan != "127.0.0.1" else "Offline"
            elif w_type == "ext_ip":
                new_label = await asyncio.to_thread(_fetch_external_ip, False)
            elif w_type == "ping":
                host = str(w_args[1] if len(w_args) > 1 else "1.1.1.1").strip() or "1.1.1.1"
                new_label = await asyncio.to_thread(_ping_host, host)
            elif w_type == "discord_vc":
                ch_name = discord_state.get("vc_channel_name", "")
                members = discord_state.get("vc_members") or []
                if not ch_name:
                    new_label = "No VC"
                else:
                    names = ", ".join(m.get("name", "")[:8] for m in members[:2])
                    new_label = f"{len(members)} VC\n{names or ch_name[:10]}"
            elif w_type == "spotify_now":
                new_label = await asyncio.to_thread(_get_spotify_now_playing)
            elif w_type == "timer":
                t_key = f"{active}:{sid}"
                t_info = _widget_timers.get(t_key)
                if t_info and t_info.get("running"):
                    total = int(t_info.get("elapsed", 0) + (time.time() - t_info.get("started_at", time.time())))
                    m_val, s_val = divmod(total, 60)
                    new_label = f"{m_val:02d}:{s_val:02d}"
                elif t_info:
                    total = int(t_info.get("elapsed", 0))
                    m_val, s_val = divmod(total, 60)
                    new_label = f"{m_val:02d}:{s_val:02d}"
                elif not new_label:
                    new_label = "00:00"
            elif isinstance(w_type, str) and w_type.startswith("addon:"):
                parts = w_type.split(":", 2)
                if len(parts) == 3:
                    a_id, aw_id = parts[1], parts[2]
                    a_entry = LOADED_ADDONS.get(a_id)
                    disabled = _get_disabled_addons()
                    if a_entry and a_id not in disabled:
                        poll_fn = getattr(a_entry["module"], "poll_widget", None)
                        if callable(poll_fn):
                            w_meta = next((w for w in a_entry["manifest"].get("widgets", []) if w.get("id") == aw_id), {})
                            interval = max(2, min(3600, int(w_meta.get("interval") or 5)))
                            p_key = f"{active}:{sid}"
                            now_ts = time.time()
                            if now_ts - _addon_widget_last_poll.get(p_key, 0.0) >= interval:
                                _addon_widget_last_poll[p_key] = now_ts
                                w_params = w_args[1] if len(w_args) > 1 and isinstance(w_args[1], dict) else {}
                                try:
                                    res = await asyncio.to_thread(
                                        poll_fn, aw_id, w_params, _build_addon_ctx(sid, active, a_id)
                                    )
                                    if isinstance(res, str) and res.strip():
                                        new_label = res
                                    elif isinstance(res, dict):
                                        if isinstance(res.get("label"), str):
                                            new_label = res["label"]
                                        if "color" in res:
                                            if "base_color" not in cmd:
                                                cmd["base_color"] = cmd.get("color", "")
                                            c_val = res.get("color")
                                            if isinstance(c_val, str) and re.match(r"^#[0-9a-fA-F]{6}$", c_val):
                                                next_color = c_val
                                            else:
                                                next_color = cmd.get("base_color", "")
                                            if next_color != cmd.get("color"):
                                                cmd["color"] = next_color
                                                slot_changed = True
                                        if "image" in res:
                                            if "base_image" not in cmd:
                                                cmd["base_image"] = cmd.get("image", "")
                                            raw_img = res.get("image")
                                            if isinstance(raw_img, str) and raw_img:
                                                safe_img = _sanitize_addon_image_uri(raw_img)
                                                next_img = safe_img if safe_img else cmd.get("base_image", "")
                                            else:
                                                next_img = cmd.get("base_image", "")
                                            if next_img != cmd.get("image"):
                                                cmd["image"] = next_img
                                                slot_changed = True
                                        if "col_span" in res:
                                            try:
                                                sid_num = int(sid)
                                                max_span = 5 - ((sid_num - 1) % 5)
                                                next_span = max(1, min(max_span, int(res["col_span"])))
                                            except (TypeError, ValueError):
                                                next_span = 1
                                            if next_span != int(cmd.get("col_span") or 1):
                                                if next_span > 1:
                                                    cmd["col_span"] = next_span
                                                else:
                                                    cmd.pop("col_span", None)
                                                slot_changed = True
                                except Exception as e:
                                    print(f"[Add-On:{a_id}] widget '{aw_id}' poll failed: {e}")

            if new_label != cmd.get("label"):
                cmd["label"] = new_label
                slot_changed = True
            if slot_changed:
                changed_slots[sid] = copy.deepcopy(cmd)

        if changed_slots:
            await broadcast_widget_updates(active, changed_slots)

        if time.monotonic() - _last_audio_sync_ts >= 6.0:
            await sync_audio_toggle_buttons(all_profiles=False, broadcast=True)

        try:
            await asyncio.wait_for(_widget_refresh_event.wait(), timeout=2.0)
            _widget_refresh_event.clear()
        except asyncio.TimeoutError:
            pass


def _resolve_spanning_owner(prof_slots: dict, btn_id: str) -> tuple[str, int | None]:
    try:
        idx = int(btn_id)
    except (TypeError, ValueError):
        return btn_id, None
    st = PAD_DATA.get("settings") or {}
    cols = max(2, min(6, int(st.get("grid_cols", 5))))
    rows = max(2, min(4, int(st.get("grid_rows", 3))))
    if idx < 1 or idx > cols * rows:
        return btn_id, None
    row_start = ((idx - 1) // cols) * cols + 1
    for cand in range(row_start, idx):
        c_cfg = prof_slots.get(str(cand))
        if isinstance(c_cfg, dict) and c_cfg.get("action"):
            span = int(c_cfg.get("col_span") or 1)
            if span > 1 and cand + span > idx:
                return str(cand), idx - cand
    return btn_id, None


async def _run_single_slot_tap(btn_id: str, active: str, cmd: dict, segment: int | None = None):
    global _last_audio_sync_ts
    action = cmd.get("action", "hotkey")
    args = cmd.get("args", [])

    if action == "toggle":
        ns = 1 if cmd.get("toggle_state", 0) == 0 else 0
        if len(args) == 2:
            sd = args[ns]
            sd_act = sd.get("action", "hotkey")
            sd_args = sd.get("args") or []
            if sd_act == "audio_device":
                _last_audio_sync_ts = time.monotonic()
                if sd_args:
                    _, msg = await asyncio.to_thread(audio_switch.set_default_audio_device, sd_args[0])
                    print(f"[Audio] {msg}")
            else:
                await execute_macro(sd_act, sd_args, slot_id=btn_id, profile_name=active)
            sd_color = sd.get("color", "")
            cmd.update({
                "toggle_state": ns,
                "label": sd.get("label", ""),
                "color": sd_color if isinstance(sd_color, str) and sd_color.startswith("#") else "",
                "image": sd.get("image", ""),
            })
            save_config(PAD_DATA)
            await broadcast_state()
        return

    if action == "open_folder":
        fid = str(args[0]) if args else f"slot_{btn_id}"
        fname = str(args[1]) if len(args) > 1 else str(cmd.get("label") or "Folder")
        fkey = _ensure_folder_profile(fid, fname)
        if not _FOLDER_STACK or _FOLDER_STACK[-1] != active:
            _FOLDER_STACK.append(active)
        PAD_DATA["active_profile"] = fkey
        save_config(PAD_DATA)
        await broadcast_state()
        return

    if action == "folder_back":
        target = ""
        while _FOLDER_STACK:
            cand = _FOLDER_STACK.pop()
            if cand in PAD_DATA.get("profiles", {}):
                target = cand
                break
        if not target:
            for pname in PAD_DATA.get("profiles", {}):
                if not pname.startswith("__folder__"):
                    target = pname
                    break
        if target:
            PAD_DATA["active_profile"] = target
            save_config(PAD_DATA)
            await broadcast_state()
        return

    await execute_macro(action, args, slot_id=btn_id, profile_name=active, segment=segment)


def _schedule_double_tap_wait(key, btn_id: str, active: str, cmd: dict, segment: int | None):
    dt = cmd.get("double_tap")
    try:
        win_s = max(0.18, min(0.60, float((dt or {}).get("window_ms") or 320) / 1000.0))
    except (TypeError, ValueError):
        win_s = 0.32
    old_dt = _DT_TASKS.pop(key, None)
    if old_dt:
        old_dt.cancel()

    async def _dt_timer(k=key, w=win_s, b=btn_id, prof=active, c=cmd, seg=segment):
        try:
            await asyncio.sleep(w)
            await _run_single_slot_tap(b, prof, c, segment=seg)
        except asyncio.CancelledError:
            pass
        finally:
            if _DT_TASKS.get(k) is asyncio.current_task():
                _DT_TASKS.pop(k, None)

    _DT_TASKS[key] = asyncio.create_task(_dt_timer())


async def handle_slot_press_down(btn_id: str, source_key, allow_repeat: bool = True, segment: int | None = None):
    active = PAD_DATA.get("active_profile", "Default Profile")
    prof_slots = PAD_DATA["profiles"].get(active, {})
    owner_id, inferred_seg = _resolve_spanning_owner(prof_slots, btn_id)
    if owner_id != btn_id:
        btn_id = owner_id
        if segment is None:
            segment = inferred_seg
    if btn_id not in prof_slots:
        return
    cmd = prof_slots[btn_id]
    action = cmd.get("action", "hotkey")
    args = cmd.get("args", [])

    key = (source_key, btn_id)
    dt = cmd.get("double_tap")
    has_dt = isinstance(dt, dict) and bool(dt.get("action")) and action not in ("open_folder", "folder_back")
    if has_dt and key in _DT_TASKS:
        pending_dt = _DT_TASKS.pop(key, None)
        if pending_dt:
            pending_dt.cancel()
        old_lp = _LP_TASKS.pop(key, None)
        if old_lp:
            old_lp.cancel()
        _LP_PENDING_TAP.pop(key, None)
        await execute_macro(str(dt.get("action")), list(dt.get("args") or []), slot_id=btn_id, profile_name=active)
        return

    lp = cmd.get("long_press")
    if isinstance(lp, dict) and lp.get("action") and action not in ("open_folder", "folder_back"):
        old_lp = _LP_TASKS.pop(key, None)
        if old_lp:
            old_lp.cancel()
        _LP_FIRED.discard(key)
        _LP_PENDING_TAP[key] = (btn_id, active, cmd, segment)
        try:
            delay_s = max(0.25, min(2.0, float(lp.get("delay_ms") or 550) / 1000.0))
        except (TypeError, ValueError):
            delay_s = 0.55

        async def _lp_timer(k=key, d=delay_s, lp_act=str(lp.get("action")), lp_args=list(lp.get("args") or []), b=btn_id, prof=active):
            try:
                await asyncio.sleep(d)
                _LP_PENDING_TAP.pop(k, None)
                _LP_FIRED.add(k)
                await execute_macro(lp_act, lp_args, slot_id=b, profile_name=prof)
            except asyncio.CancelledError:
                pass
            finally:
                if _LP_TASKS.get(k) is asyncio.current_task():
                    _LP_TASKS.pop(k, None)

        _LP_TASKS[key] = asyncio.create_task(_lp_timer())
        return

    if has_dt:
        _schedule_double_tap_wait(key, btn_id, active, cmd, segment)
        return

    await _run_single_slot_tap(btn_id, active, cmd, segment=segment)
    if allow_repeat and _is_slot_repeatable(cmd):
        old_task = _ws_hold_tasks.pop((source_key, btn_id), None)
        if old_task:
            old_task.cancel()

        async def _repeat_hold(b_id=btn_id, act=action, a_list=list(args), prof=active):
            try:
                await asyncio.sleep(0.38)
                for _ in range(45):
                    await execute_macro(act, a_list, slot_id=b_id, profile_name=prof)
                    await asyncio.sleep(0.18)
            except asyncio.CancelledError:
                pass

        _ws_hold_tasks[(source_key, btn_id)] = asyncio.create_task(_repeat_hold())


def handle_slot_press_up(btn_id: str, source_key):
    key = (source_key, btn_id)
    old_task = _ws_hold_tasks.pop(key, None)
    if old_task:
        old_task.cancel()
    old_lp = _LP_TASKS.pop(key, None)
    if old_lp:
        old_lp.cancel()
    if key in _LP_FIRED:
        _LP_FIRED.discard(key)
        _LP_PENDING_TAP.pop(key, None)
        return
    pending = _LP_PENDING_TAP.pop(key, None)
    if pending:
        b_id, active, cmd, seg = pending
        dt = cmd.get("double_tap")
        has_dt = isinstance(dt, dict) and bool(dt.get("action")) and cmd.get("action") not in ("open_folder", "folder_back")
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = main_event_loop if (main_event_loop and main_event_loop.is_running()) else None
        if loop and loop.is_running():
            if has_dt:
                loop.call_soon(_schedule_double_tap_wait, key, b_id, active, cmd, seg)
            else:
                loop.create_task(_run_single_slot_tap(b_id, active, cmd, segment=seg))


def _connect_serial_sync(port: str, baud: int = esp32_bridge.ESP32_SERIAL_BAUD) -> tuple[bool, str]:
    global active_serial, active_serial_port, _manual_serial_disconnect
    try:
        if active_serial and active_serial.is_open:
            try:
                active_serial.close()
            except Exception:
                pass
        ser = serial.Serial(port, baud, timeout=0, write_timeout=2.5)
        try:
            ser.dtr = True
            ser.rts = False
        except Exception:
            pass
        time.sleep(0.05)
        active_serial = ser
        active_serial_port = port
        _manual_serial_disconnect = False
        _serial_probe_backoff.pop(port, None)
        ESP32_SYNC.reset_cache()
        ESP32_SYNC.send_command(ser, {"t": "hello"})
        return True, ""
    except Exception as e:
        active_serial = None
        active_serial_port = ""
        return False, str(e)


def _probe_and_connect_serial_sync(baud: int = esp32_bridge.ESP32_SERIAL_BAUD) -> tuple[bool, str, dict]:
    """Scan available USB COM ports, handshake with Zandeck firmware, and auto-connect."""
    global active_serial, active_serial_port
    if active_serial and active_serial.is_open:
        return True, active_serial_port, dict(ESP32_SYNC.connected_board_info)
    if FLASHER.busy:
        return False, "", {}

    now = time.monotonic()
    ports = [
        p for p in esp32_bridge.FlasherManager.list_sorted_com_ports()
        if not esp32_bridge.FlasherManager.is_legacy_com1(p)
    ]
    for port in ports:
        if FLASHER.busy:
            return False, "", {}
        last_fail = _serial_probe_backoff.get(port, 0.0)
        if now - last_fail < 2.0:
            continue
        ser = None
        try:
            ser = serial.Serial(port, baud, timeout=0.05, write_timeout=0.5)
            try:
                ser.dtr = True
                ser.rts = False
            except Exception:
                pass
            time.sleep(0.06)
            try:
                ser.reset_input_buffer()
            except Exception:
                pass
            ser.write(b'{"t":"hello"}\n')
            ser.flush()

            start_ts = time.monotonic()
            deadline = start_ts + 0.65
            sent_retry = False
            buf = ""
            matched = False
            board_info: dict = {}
            while time.monotonic() < deadline:
                if not sent_retry and (time.monotonic() - start_ts) >= 0.28:
                    sent_retry = True
                    try:
                        ser.write(b'{"t":"hello"}\n')
                        ser.flush()
                    except Exception:
                        break
                waiting = ser.in_waiting
                chunk = ser.read(waiting if waiting > 0 else 1)
                if chunk:
                    buf += chunk.decode("utf-8", errors="ignore")
                    while "\n" in buf:
                        line, buf = buf.split("\n", 1)
                        s = line.strip()
                        if s.startswith("{") and s.endswith("}"):
                            try:
                                pkt = json.loads(s)
                                pt = pkt.get("t")
                                if pt == "ready":
                                    matched = True
                                    board_info = {
                                        "board": pkt.get("board", "Zandeck Pad"),
                                        "drv": pkt.get("drv", "ILI9488"),
                                        "ver": pkt.get("ver", "1.0"),
                                        "w": pkt.get("w", 480),
                                        "h": pkt.get("h", 320),
                                        "rot": pkt.get("rot", 1),
                                        "cache": int(pkt.get("cache") or 0),
                                    }
                                    break
                                elif pt == "pong":
                                    matched = True
                                    break
                            except Exception:
                                pass
                    if matched:
                        break
                else:
                    time.sleep(0.02)

            if matched:
                ser.timeout = 0
                ser.write_timeout = 2.5
                active_serial = ser
                active_serial_port = port
                _serial_probe_backoff.pop(port, None)
                ESP32_SYNC.reset_cache()
                if board_info:
                    ESP32_SYNC.connected_board_info = board_info
                return True, port, board_info
            else:
                try:
                    ser.close()
                except Exception:
                    pass
                _serial_probe_backoff[port] = time.monotonic()
        except Exception:
            if ser is not None:
                try:
                    ser.close()
                except Exception:
                    pass
            _serial_probe_backoff[port] = time.monotonic()

    return False, "", {}


def _disconnect_serial_sync():
    global active_serial, active_serial_port
    for k in [k for k in _ws_hold_tasks if k[0] == "esp32_hw"]:
        t = _ws_hold_tasks.pop(k, None)
        if t:
            t.cancel()
    ser = active_serial
    active_serial = None
    active_serial_port = ""
    if ser and getattr(ser, "is_open", False):
        try:
            ESP32_SYNC.send_command(ser, {"t": "bye"})
            ser.flush()
            time.sleep(0.02)
        except Exception:
            pass
        try:
            ser.close()
        except Exception:
            pass
    ESP32_SYNC.reset_cache()
    ESP32_SYNC.connected_board_info = {}


atexit.register(_disconnect_serial_sync)


async def _handle_esp32_serial_line(line: str):
    stripped = line.strip()
    if not stripped:
        return
    if stripped.startswith("{") and stripped.endswith("}"):
        try:
            pkt = json.loads(stripped)
            t = pkt.get("t")
            if t == "down":
                slot_id = str(pkt.get("s") or "")
                if slot_id:
                    devices_map = PAD_DATA.get("devices") or {}
                    prim_did = _match_primary_device_id(
                        devices_map,
                        active_serial_port or "",
                        dict(ESP32_SYNC.connected_board_info or {}),
                        PAD_DATA.get("active_device_id") or "",
                    )
                    if prim_did and prim_did != PAD_DATA.get("active_device_id"):
                        prim_dev = devices_map.get(prim_did)
                        if isinstance(prim_dev, dict):
                            p_prof = prim_dev.get("active_profile") or "Default Profile"
                            p_slots = (prim_dev.get("profiles") or {}).get(p_prof, {})
                            slot_cfg = p_slots.get(slot_id)
                            if isinstance(slot_cfg, dict) and slot_cfg.get("action"):
                                asyncio.create_task(execute_action(
                                    slot_cfg["action"],
                                    slot_cfg.get("args", []),
                                    slot_id=slot_id,
                                    profile_name=p_prof,
                                ))
                        return
                    await handle_slot_press_down(slot_id, "esp32_hw", allow_repeat=True)
                return
            if t == "up":
                slot_id = str(pkt.get("s") or "")
                if slot_id:
                    handle_slot_press_up(slot_id, "esp32_hw")
                return
            if t == "ready":
                ESP32_SYNC.connected_board_info = {
                    "board": pkt.get("board", "ESP32"),
                    "drv": pkt.get("drv", "ILI9488"),
                    "ver": pkt.get("ver", "1.0"),
                    "w": pkt.get("w", 480),
                    "h": pkt.get("h", 320),
                    "rot": pkt.get("rot", 1),
                    "cache": int(pkt.get("cache") or 0),
                }
                if active_serial_port:
                    _resolve_device_for_port(active_serial_port, ESP32_SYNC.connected_board_info)
                await broadcast_serial_status(
                    "connected", port=active_serial_port, board_info=ESP32_SYNC.connected_board_info
                )
                await broadcast_devices()
                schedule_esp32_sync(force=True)
                await broadcast_serial_data(
                    f"[Pad Ready] {pkt.get('board', 'ESP32')} v{pkt.get('ver', '1.0')} | {pkt.get('drv', 'ILI9488')} | {pkt.get('w', 480)}x{pkt.get('h', 320)} | rot={pkt.get('rot', 1)}\n"
                )
                return
            if t == "status":
                heap_kb = round((pkt.get("free_heap") or 0) / 1024.0, 1)
                await broadcast_serial_data(
                    f"[Status] {pkt.get('board', 'Pad')} v{pkt.get('ver', '1.0')} | Driver={pkt.get('drv', '?')}{' (INV)' if pkt.get('inv') else ''} | "
                    f"Brightness={pkt.get('br', 100)}% | Rot={pkt.get('rot', 1)} | Keys={pkt.get('active_slots', 0)}/15 | "
                    f"Uptime={pkt.get('uptime_s', 0)}s | FreeRAM={heap_kb}KB\n"
                )
                return
            if t == "bl":
                if "pct" in pkt:
                    await broadcast_serial_data(f"[Backlight] Brightness set to {pkt['pct']}%\n")
                else:
                    await broadcast_serial_data(f"[Backlight] PWM={pkt.get('pwm', 0)}\n")
                return
            if t == "pins":
                await broadcast_serial_data(
                    f"[Pins] {pkt.get('drv', '?')} | TFT: CS={pkt.get('cs')} RST={pkt.get('rst')} DC={pkt.get('dc')} MOSI={pkt.get('mosi')} SCK={pkt.get('sck')} BL={pkt.get('bl')} | "
                    f"Touch: CLK={pkt.get('t_clk')} CS={pkt.get('t_cs')} DIN={pkt.get('t_din')} DO={pkt.get('t_do')}\n"
                )
                return
            if t == "restart":
                await broadcast_serial_data(f"[Pad] {pkt.get('msg', 'Rebooting...')}\n")
                return
            if t == "help":
                cmds = ", ".join(pkt.get("cmds") or [])
                await broadcast_serial_data(f"[Commands] {cmds}\n")
                return
            if t == "err":
                await broadcast_serial_data(f"[Error] {pkt.get('msg', stripped)}\n")
                return
            if t == "cal_done":
                await broadcast_serial_data("[Pad] Touch calibration saved to flash!\n")
                return
            if t == "pong":
                await broadcast_serial_data("[Pad] PONG\n")
                return
        except Exception:
            pass
    await broadcast_serial_data(stripped + "\n")


async def serial_loop():
    global active_serial, _manual_serial_disconnect, _last_seen_com_ports
    rx_buf = ""
    last_hb_ts = 0.0
    last_probe_ts = 0.0
    while True:
        try:
            now = time.monotonic()
            if active_serial and active_serial.is_open:
                try:
                    ser = active_serial
                    waiting = ser.in_waiting
                    if waiting > 0:
                        raw_bytes = await asyncio.to_thread(ser.read, waiting)
                        data = raw_bytes.decode("utf-8", errors="ignore")
                        rx_buf += data
                        while "\n" in rx_buf:
                            line, rx_buf = rx_buf.split("\n", 1)
                            await _handle_esp32_serial_line(line)
                        if len(rx_buf) > 4096:
                            rx_buf = ""
                    if now - last_hb_ts >= 2.0:
                        last_hb_ts = now
                        ok = await asyncio.to_thread(ESP32_SYNC.send_command, ser, {"t": "hb"})
                        if not ok:
                            raise IOError("Heartbeat write failed")
                except Exception:
                    _disconnect_serial_sync()
                    rx_buf = ""
                    _serial_probe_backoff.clear()
                    await broadcast_serial_status("disconnected")
                    await broadcast_devices()
                    await broadcast_serial_data("[USB] Macro pad disconnected - waiting to auto-reconnect...\n")
            else:
                rx_buf = ""
                if not FLASHER.busy and (now - last_probe_ts) >= 1.2:
                    last_probe_ts = now
                    cur_ports = {
                        p for p in esp32_bridge.FlasherManager.list_sorted_com_ports()
                        if not esp32_bridge.FlasherManager.is_legacy_com1(p)
                    }
                    new_ports = cur_ports - _last_seen_com_ports
                    _last_seen_com_ports = cur_ports
                    if new_ports:
                        # A USB device was newly plugged in - re-enable auto-connect and clear backoff
                        _manual_serial_disconnect = False
                        for np in new_ports:
                            _serial_probe_backoff.pop(np, None)
                    if not _manual_serial_disconnect and cur_ports:
                        ok, port, info = await asyncio.to_thread(_probe_and_connect_serial_sync)
                        if ok:
                            last_hb_ts = time.monotonic()
                            _resolve_device_for_port(port, info or None)
                            await broadcast_serial_status(
                                "connected", port=port, board_info=info or None
                            )
                            await broadcast_devices()
                            board_name = (info or {}).get("board", "Zandeck Pad")
                            await broadcast_serial_data(f"[Auto-Connect] Connected to {board_name} on {port}\n")
                            schedule_esp32_sync(force=True)

            with _DEVICE_CONNS_LOCK:
                sec_items = list(DEVICE_CONNS.items())
            for did, cinfo in sec_items:
                cser = cinfo.get("ser")
                if not cser or not getattr(cser, "is_open", False):
                    continue
                try:
                    cwait = cser.in_waiting
                    if cwait > 0:
                        raw_b = await asyncio.to_thread(cser.read, cwait)
                        cinfo["rx_buf"] = cinfo.get("rx_buf", "") + raw_b.decode("utf-8", errors="ignore")
                        while "\n" in cinfo["rx_buf"]:
                            ln, cinfo["rx_buf"] = cinfo["rx_buf"].split("\n", 1)
                            s_ln = ln.strip()
                            if s_ln.startswith("{") and s_ln.endswith("}"):
                                try:
                                    spkt = json.loads(s_ln)
                                    st = spkt.get("t")
                                    if st == "ready":
                                        cinfo["board_info"] = {
                                            "board": spkt.get("board", "Zandeck Pad"),
                                            "drv": spkt.get("drv", "ILI9488"),
                                            "ver": spkt.get("ver", "1.0"),
                                            "w": spkt.get("w", 480),
                                            "h": spkt.get("h", 320),
                                            "rot": spkt.get("rot", 1),
                                            "cache": int(spkt.get("cache") or 0),
                                        }
                                        dev = (PAD_DATA.get("devices") or {}).get(did)
                                        if isinstance(dev, dict):
                                            dev["model"] = _map_board_name_to_model(cinfo["board_info"]["board"])
                                        await broadcast_devices()
                                        schedule_esp32_sync(force=True)
                                    elif st == "down":
                                        sid = str(spkt.get("s") or "")
                                        dev = (PAD_DATA.get("devices") or {}).get(did)
                                        if sid and isinstance(dev, dict):
                                            d_prof = dev.get("active_profile") or "Default Profile"
                                            d_slots = (dev.get("profiles") or {}).get(d_prof, {})
                                            slot_cfg = d_slots.get(sid)
                                            if isinstance(slot_cfg, dict) and slot_cfg.get("action"):
                                                asyncio.create_task(execute_action(
                                                    slot_cfg["action"],
                                                    slot_cfg.get("args", []),
                                                    slot_id=sid,
                                                    profile_name=d_prof,
                                                ))
                                except Exception:
                                    pass
                        if len(cinfo.get("rx_buf", "")) > 4096:
                            cinfo["rx_buf"] = ""
                    if now - float(cinfo.get("last_hb", 0.0)) >= 2.0:
                        cinfo["last_hb"] = now
                        ok_hb = await asyncio.to_thread(cinfo["sync"].send_command, cser, {"t": "hb"})
                        if not ok_hb:
                            raise IOError("Secondary heartbeat failed")
                except Exception:
                    with _DEVICE_CONNS_LOCK:
                        DEVICE_CONNS.pop(did, None)
                    try:
                        cser.close()
                    except Exception:
                        pass
                    await broadcast_devices()
        except Exception as e:
            print(f"[SerialLoop] Error: {e}")
        await asyncio.sleep(0.015)


# ROUTES
@app.get("/api/health")
async def health_check():
    return {"ok": True, "app": "zandeck"}


_NO_CACHE_HEADERS = {"Cache-Control": "no-store, no-cache, must-revalidate"}


@app.get("/")
async def serve_root():
    return FileResponse(os.path.join(STATIC_DIR, "config.html"), headers=_NO_CACHE_HEADERS)


@app.get("/config")
async def serve_config():
    return FileResponse(os.path.join(STATIC_DIR, "config.html"), headers=_NO_CACHE_HEADERS)


@app.get("/pad")
async def serve_pad():
    return FileResponse(os.path.join(STATIC_DIR, "pad.html"), headers=_NO_CACHE_HEADERS)


@app.get("/api/discord/config")
async def get_discord_config():
    return {
        "client_id": get_discord_client_id(),
        "has_secret": bool(get_discord_client_secret()),
        "connected": discord_connected,
        "last_error": discord_last_error,
    }


@app.post("/api/discord/config")
async def save_discord_config(request: Request):
    body = await request.json()
    if "client_id" in body and str(body["client_id"]).strip():
        DISCORD_DATA["discord_client_id"] = str(body["client_id"]).strip()
    if "client_secret" in body and str(body["client_secret"]).strip():
        DISCORD_DATA["discord_client_secret"] = str(body["client_secret"]).strip()
    save_discord_config_file(DISCORD_DATA)
    return {"status": "success"}


@app.get("/api/discord/vc")
async def get_discord_vc():
    return {
        "connected": discord_connected,
        "channel_id": discord_state.get("vc_channel_id", ""),
        "channel_name": discord_state.get("vc_channel_name", ""),
        "members": discord_state.get("vc_members", []),
        "mute": discord_state.get("mute", False),
        "deaf": discord_state.get("deaf", False),
        "ptt": discord_state.get("ptt", False),
        "noise_suppression": discord_state.get("noise_suppression", False),
        "output_volume": discord_state.get("output_volume", 100),
    }


@app.post("/api/discord/action")
async def trigger_discord_action(request: Request):
    body = await request.json()
    act = str(body.get("action") or "").strip()
    if act in ("discord_mute", "discord_deafen", "discord_leave_vc", "discord_ptt", "discord_noise"):
        await execute_macro(act, body.get("args") or [])
        return {"status": "ok"}
    return JSONResponse({"status": "error", "message": "Unsupported Discord action"}, status_code=400)


@app.post("/api/discord/authorize")
async def trigger_discord_authorize(request: Request):
    body = await request.json()
    if "client_id" in body and str(body["client_id"]).strip():
        DISCORD_DATA["discord_client_id"] = str(body["client_id"]).strip()
    if "client_secret" in body and str(body["client_secret"]).strip():
        DISCORD_DATA["discord_client_secret"] = str(body["client_secret"]).strip()
    if not get_discord_client_id():
        msg = "Client ID is required. Copy your Application ID from Discord Developer Portal."
        _notify_discord_error(msg)
        return JSONResponse(status_code=400, content={"status": "error", "message": msg})
    if not get_discord_client_secret():
        msg = "Client Secret is required. Copy it from Discord Developer Portal -> OAuth2 -> Reset Secret."
        _notify_discord_error(msg)
        return JSONResponse(status_code=400, content={"status": "error", "message": msg})
    DISCORD_DATA.pop("discord_token", None)
    DISCORD_DATA.pop("discord_refresh_token", None)
    save_discord_config_file(DISCORD_DATA)
    _notify_discord_error("")
    discord_reconnect_event.set()
    return {"status": "queued"}


@app.get("/api/export")
async def export_config():
    export_obj = {
        "profiles": PAD_DATA.get("profiles", {"Default Profile": {}}),
        "active_profile": PAD_DATA.get("active_profile", "Default Profile"),
        "settings": PAD_DATA.get("settings", {}),
        "custom_icons": PAD_DATA.get("custom_icons", []),
    }
    formatted = json.dumps(export_obj, indent=2)
    return Response(
        content=formatted,
        media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="zandeck_layouts_backup.json"'},
    )


@app.get("/api/apps/running")
async def api_list_running_apps():
    apps = await asyncio.to_thread(_list_running_window_apps)
    return {
        "ok": True,
        "platform": sys.platform,
        "apps": apps,
        "custom_apps": PAD_DATA.get("settings", {}).get("custom_apps", []),
    }


@app.post("/api/apps/browse")
async def api_browse_app_exe():
    selected = await asyncio.to_thread(_browse_for_exe_sync)
    if not selected:
        return {"ok": False, "cancelled": True, "exe": ""}
    exe, custom_apps = _add_custom_app_to_settings(selected)
    if not exe:
        return JSONResponse(status_code=400, content={"ok": False, "message": "Invalid executable filename"})
    await broadcast_settings()
    return {"ok": True, "exe": exe, "path": selected, "custom_apps": custom_apps}


@app.post("/api/apps/custom")
async def api_add_custom_app(request: Request):
    body = await request.json()
    raw_exe = str((body or {}).get("exe") or "").strip()
    exe, custom_apps = _add_custom_app_to_settings(raw_exe)
    if not exe:
        return JSONResponse(status_code=400, content={"ok": False, "message": "Enter a valid executable name (e.g. blender.exe)"})
    await broadcast_settings()
    return {"ok": True, "exe": exe, "custom_apps": custom_apps}


@app.get("/api/bridge/status")
async def api_bridge_status(request: Request):
    token = get_bridge_token()
    env_managed = bool(str(os.environ.get("ZANDECK_BRIDGE_TOKEN") or "").strip())
    lan_ip = await asyncio.to_thread(_get_lan_ip)
    resp = {
        "ok": True,
        "configured": bool(token),
        "env_managed": env_managed,
        "base_url": f"http://{lan_ip}:8000",
        "port": 8000,
        "active_profile": PAD_DATA.get("active_profile", "Default Profile"),
        "profiles": list(PAD_DATA.get("profiles", {}).keys()),
        "feedback": dict(bridge_feedback_state),
    }
    if _is_local_request(request):
        resp["token"] = token
    return resp


@app.post("/api/bridge/token")
async def api_bridge_token(request: Request):
    if not _is_local_request(request):
        return JSONResponse(status_code=403, content={"ok": False, "message": "Bridge token can only be managed locally from Zandeck Studio."})
    if str(os.environ.get("ZANDECK_BRIDGE_TOKEN") or "").strip():
        return JSONResponse(status_code=409, content={"ok": False, "message": "Token is controlled by ZANDECK_BRIDGE_TOKEN environment variable."})
    body = await request.json()
    if not isinstance(body, dict):
        return JSONResponse(status_code=400, content={"ok": False, "message": "Invalid JSON body."})
    action = str(body.get("action") or "set").strip().lower()
    if action == "generate":
        new_token = secrets.token_urlsafe(24)
    elif action == "clear":
        new_token = ""
    else:
        new_token = str(body.get("token") or "").strip()
        if len(new_token) < 8 or len(new_token) > 128 or any(ch.isspace() for ch in new_token):
            return JSONResponse(status_code=400, content={"ok": False, "message": "Token must be 8–128 non-whitespace characters."})
    PAD_DATA["bridge_token"] = new_token
    save_config(PAD_DATA)
    return {"ok": True, "configured": bool(new_token), "token": new_token}


@app.post("/api/app/uninstall-ui")
async def api_launch_uninstall_ui(request: Request):
    if not _is_local_request(request):
        return JSONResponse(status_code=403, content={"ok": False, "message": "Uninstall menu can only be launched locally."})
    try:
        if sys.platform == "win32":
            if IS_FROZEN:
                exe = sys.executable
                params = "--uninstall"
                cwd = os.path.dirname(os.path.abspath(sys.executable))
            else:
                exe = sys.executable
                params = f'"{os.path.join(BASE_DIR, "desktop_app.py")}" --uninstall'
                cwd = BASE_DIR
            rc = ctypes.windll.shell32.ShellExecuteW(None, "open", exe, params, cwd, 1)
            if int(rc) <= 32:
                return JSONResponse(status_code=500, content={"ok": False, "message": f"ShellExecuteW failed (code {rc})."})
            return {"ok": True}

        cmd = [sys.executable, "--uninstall"] if IS_FROZEN else [sys.executable, os.path.join(BASE_DIR, "desktop_app.py"), "--uninstall"]
        cwd = os.path.dirname(os.path.abspath(sys.executable)) if IS_FROZEN else BASE_DIR
        subprocess.Popen(
            cmd,
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            close_fds=True,
        )
        return {"ok": True}
    except Exception as e:
        return JSONResponse(status_code=500, content={"ok": False, "message": f"Could not open uninstall menu: {e}"})


@app.post("/api/feedback")
async def api_bridge_feedback(request: Request):
    auth_err = _require_bridge_token(request)
    if auth_err is not None:
        return auth_err
    try:
        body = await request.json()
    except Exception:
        return JSONResponse(status_code=400, content={"ok": False, "message": "Invalid JSON payload."})
    if not isinstance(body, dict):
        return JSONResponse(status_code=400, content={"ok": False, "message": "Payload must be a JSON object."})

    raw_layer = str(body.get("layer") or "").strip()[:80]
    raw_status = re.sub(r"[\x00-\x1f\x7f]+", " ", str(body.get("status_text") or "")).strip()[:64]
    raw_led = str(body.get("led_hex") or "").strip()
    if raw_led and not _SAFE_HEX_COLOR_RE.match(raw_led):
        return JSONResponse(status_code=400, content={"ok": False, "message": "led_hex must be a #RRGGBB hex color."})
    dnd_active = bool(body.get("dnd_active", False))

    switched_to = None
    if raw_layer:
        matched = _resolve_layer_profile(raw_layer)
        if matched and matched != PAD_DATA.get("active_profile"):
            PAD_DATA["active_profile"] = matched
            await update_discord_buttons()
            await sync_audio_toggle_buttons(all_profiles=False, broadcast=False)
            save_config(PAD_DATA)
            switched_to = matched

    bridge_feedback_state.update({
        "layer": switched_to or raw_layer or PAD_DATA.get("active_profile", "Default Profile"),
        "status_text": raw_status or "Synced",
        "led_hex": raw_led,
        "dnd_active": dnd_active,
        "source": str(body.get("source") or "home_assistant").strip()[:48],
        "updated_at": datetime.now().strftime("%H:%M:%S"),
    })

    if active_serial and active_serial.is_open:
        settings_snapshot = _effective_esp32_settings()
        await asyncio.to_thread(ESP32_SYNC.sync_theme, active_serial, settings_snapshot, False)
    if switched_to:
        await broadcast_state()
    await broadcast_bridge_feedback()

    return {
        "ok": True,
        "active_profile": PAD_DATA.get("active_profile", "Default Profile"),
        "switched_layer": switched_to,
        "feedback": dict(bridge_feedback_state),
    }


@app.post("/api/layer")
async def api_bridge_set_layer(request: Request):
    auth_err = _require_bridge_token(request)
    if auth_err is not None:
        return auth_err
    try:
        body = await request.json()
    except Exception:
        return JSONResponse(status_code=400, content={"ok": False, "message": "Invalid JSON payload."})
    if not isinstance(body, dict):
        return JSONResponse(status_code=400, content={"ok": False, "message": "Payload must be a JSON object."})

    raw_layer = str(body.get("layer") or "").strip()[:80]
    source = re.sub(r"[\x00-\x1f\x7f]+", " ", str(body.get("source") or "external")).strip()[:48]
    if not raw_layer:
        return JSONResponse(status_code=400, content={"ok": False, "message": "Missing required 'layer' field."})

    matched = _resolve_layer_profile(raw_layer)
    if not matched:
        return JSONResponse(
            status_code=404,
            content={
                "ok": False,
                "message": f"Layer '{raw_layer}' does not match any Zandeck layout profile.",
                "available_profiles": list(PAD_DATA.get("profiles", {}).keys()),
            },
        )

    PAD_DATA["active_profile"] = matched
    await update_discord_buttons()
    await sync_audio_toggle_buttons(all_profiles=False, broadcast=False)
    save_config(PAD_DATA)

    bridge_feedback_state.update({
        "layer": matched,
        "status_text": f"Layer switched ({source})" if source else "Layer switched",
        "source": source,
        "updated_at": datetime.now().strftime("%H:%M:%S"),
    })
    await broadcast_state()
    await broadcast_bridge_feedback()

    return {
        "ok": True,
        "layer": matched,
        "active_profile": matched,
        "source": source,
    }


def _validate_upload(slot_id: str, filename: str, raw: bytes) -> tuple[str, str]:
    if not _SAFE_SLOT_ID_RE.match(str(slot_id or "")):
        return "", "Invalid slot ID (must be 1-15)."
    if len(raw) == 0 or len(raw) > _MAX_UPLOAD_BYTES:
        return "", "Image must be between 1 byte and 5 MB."
    base = os.path.basename(filename or "icon.png")
    ext = os.path.splitext(base)[1].lower()
    if ext not in _ALLOWED_UPLOAD_EXTS:
        return "", "Only PNG, JPG, WEBP, GIF, and SVG images are allowed."
    safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", os.path.splitext(base)[0])[:48] or "icon"
    return f"{safe_stem}{ext}", ""


@app.post("/upload/{slot_id}")
async def upload_image(slot_id: str, file: UploadFile = File(...)):
    raw = await file.read(_MAX_UPLOAD_BYTES + 1)
    safe_name, err = _validate_upload(slot_id, file.filename or "icon.png", raw)
    if err:
        return JSONResponse(status_code=400, content={"status": "error", "message": err})
    os.makedirs(UPLOADS_DIR, exist_ok=True)
    fname = f"slot_{slot_id}_{safe_name}"
    fpath = os.path.join(UPLOADS_DIR, fname)
    await asyncio.to_thread(lambda: open(fpath, "wb").write(raw))
    web_path = f"/uploads/{fname}"
    active = PAD_DATA["active_profile"]
    if slot_id in PAD_DATA["profiles"][active]:
        PAD_DATA["profiles"][active][slot_id]["image"] = web_path
        PAD_DATA["profiles"][active][slot_id].pop("iconKey", None)
        save_config(PAD_DATA)
        await broadcast_state()
    return {"status": "success", "image": web_path}


@app.post("/api/upload-bg")
async def upload_bg_image(file: UploadFile = File(...)):
    raw = await file.read(_MAX_UPLOAD_BYTES + 1)
    safe_name, err = _validate_upload("1", file.filename or "wallpaper.png", raw)
    if err:
        return JSONResponse(status_code=400, content={"status": "error", "message": err})
    os.makedirs(UPLOADS_DIR, exist_ok=True)
    fname = f"bg_{int(time.time() * 1000)}_{safe_name}"
    fpath = os.path.join(UPLOADS_DIR, fname)
    await asyncio.to_thread(lambda: open(fpath, "wb").write(raw))
    return {"status": "success", "image": f"/uploads/{fname}"}


@app.post("/upload/{slot_id}/toggle/{state_idx}")
async def upload_toggle_image(slot_id: str, state_idx: int, file: UploadFile = File(...)):
    if state_idx not in (0, 1):
        return JSONResponse(status_code=400, content={"status": "error", "message": "Invalid state index"})
    raw = await file.read(_MAX_UPLOAD_BYTES + 1)
    safe_name, err = _validate_upload(slot_id, file.filename or "toggle_icon.png", raw)
    if err:
        return JSONResponse(status_code=400, content={"status": "error", "message": err})
    os.makedirs(UPLOADS_DIR, exist_ok=True)
    fname = f"slot_{slot_id}_t{state_idx}_{safe_name}"
    fpath = os.path.join(UPLOADS_DIR, fname)
    await asyncio.to_thread(lambda: open(fpath, "wb").write(raw))
    web_path = f"/uploads/{fname}"

    active = PAD_DATA.get("active_profile", "Default Profile")
    slot_cfg = PAD_DATA.get("profiles", {}).get(active, {}).get(slot_id)
    if isinstance(slot_cfg, dict):
        args = slot_cfg.get("args")
        if isinstance(args, list) and len(args) > state_idx and isinstance(args[state_idx], dict):
            args[state_idx]["image"] = web_path
            if slot_cfg.get("toggle_state", 0) == state_idx:
                slot_cfg["image"] = web_path
            save_config(PAD_DATA)
            await broadcast_state()

    return {"status": "success", "image": web_path}


@app.post("/api/upload-bg")
async def upload_bg_image(file: UploadFile = File(...)):
    raw = await file.read(_MAX_UPLOAD_BYTES + 1)
    safe_name, err = _validate_upload("1", file.filename or "wallpaper.png", raw)
    if err:
        return JSONResponse(status_code=400, content={"status": "error", "message": err})
    os.makedirs(UPLOADS_DIR, exist_ok=True)
    fname = f"bg_{int(time.time() * 1000)}_{safe_name}"
    fpath = os.path.join(UPLOADS_DIR, fname)
    await asyncio.to_thread(lambda: open(fpath, "wb").write(raw))
    return {"status": "success", "image": f"/uploads/{fname}"}


SEQUENCE_KEYS = {
    "vol_up": "volume up", "vol_down": "volume down", "mute": "volume mute",
    "play_pause": "play/pause media", "next": "next track", "prev": "previous track",
}


def parse_sequence(raw):
    steps = []
    if isinstance(raw, list):
        for st in raw:
            if isinstance(st, dict):
                steps.append((str(st.get("type", "")).strip().lower(), str(st.get("value", "") or "").strip()))
    elif isinstance(raw, str):
        for line in raw.split("\n"):
            if ":" in line:
                t, v = line.split(":", 1)
                steps.append((t.strip().lower(), v.strip()))
    return steps


async def run_sequence_step(step_type, value):
    if step_type == "hotkey":
        if value:
            keyboard.send(value)
    elif step_type == "write":
        if value:
            await asyncio.to_thread(keyboard.write, value, 0.01)
    elif step_type in ("sleep", "delay"):
        await asyncio.sleep(float(value or 0))
    elif step_type == "launch":
        await execute_macro("launch", [value])
    elif step_type == "url":
        if value:
            if not value.lower().startswith(("http://", "https://")):
                value = "https://" + value
            await execute_macro("launch", [value])
    elif step_type in SEQUENCE_KEYS:
        keyboard.send(SEQUENCE_KEYS[step_type])
    elif step_type == "spotify_play":
        await execute_macro("spotify", ["play_pause", ""])
    elif step_type == "spotify_next":
        await execute_macro("spotify", ["next", ""])
    elif step_type == "spotify_prev":
        await execute_macro("spotify", ["prev", ""])
    elif step_type in ("discord_mute", "discord_deafen", "discord_leave_vc", "discord_ptt", "audio_device"):
        await execute_macro(step_type, [value])
    else:
        print(f"[Sequence] Unknown step type: {step_type!r}")


async def execute_macro(action, args, slot_id=None, profile_name=None, segment=None):
    try:
        if action == "hotkey":
            keys = [k.strip() for k in args if k and k.strip()]
            if keys:
                keyboard.send("+".join(keys))
        elif action == "write":
            if args and args[0]:
                await asyncio.to_thread(keyboard.write, args[0], 0.01)
        elif action == "launch":
            if args and args[0]:
                path = args[0].strip()
                if path.startswith("http://") or path.startswith("https://"):
                    webbrowser.open(path)
                elif os.path.isdir(path) or os.path.isfile(path):
                    if sys.platform == "win32":
                        os.startfile(path)
                    else:
                        subprocess.Popen(["xdg-open", path])
                else:
                    import shlex
                    try:
                        tokens = shlex.split(path, posix=(os.name != "nt"))
                        if os.name == "nt":
                            tokens = [t[1:-1] if len(t) >= 2 and t[0] == t[-1] and t[0] in ('"', "'") else t for t in tokens]
                        if tokens:
                            subprocess.Popen(tokens, shell=False)
                    except Exception:
                        if sys.platform == "win32":
                            os.startfile(path)
        elif action == "webhook":
            if args and args[0]:
                url = args[0]
                payload = args[1] if len(args) > 1 and isinstance(args[1], dict) else {"content": "Hello from Zandeck!"}
                await asyncio.to_thread(requests.post, url, json=payload, timeout=3)
        elif action == "discord_mute":
            target_state = not discord_state.get("mute", False)
            await send_discord_cmd(OP_FRAME, {
                "cmd": "SET_VOICE_SETTINGS",
                "args": {"mute": target_state},
                "nonce": "set1",
            })
        elif action == "discord_deafen":
            target_state = not discord_state.get("deaf", False)
            await send_discord_cmd(OP_FRAME, {
                "cmd": "SET_VOICE_SETTINGS",
                "args": {"deaf": target_state},
                "nonce": "set2",
            })
        elif action == "discord_leave_vc":
            await send_discord_cmd(OP_FRAME, {
                "cmd": "SELECT_VOICE_CHANNEL",
                "args": {"channel_id": None},
                "nonce": "leave_vc",
            })
        elif action == "discord_join_vc":
            ch_id = str(args[0] if args else "").strip()
            force = bool(args[1]) if len(args) > 1 else True
            if _SAFE_CHANNEL_RE.match(ch_id):
                await send_discord_cmd(OP_FRAME, {
                    "cmd": "SELECT_VOICE_CHANNEL",
                    "args": {"channel_id": ch_id, "force": force},
                    "nonce": "join_vc",
                })
        elif action == "discord_ptt":
            next_mode = "VOICE_ACTIVITY" if discord_state.get("ptt", False) else "PUSH_TO_TALK"
            await send_discord_cmd(OP_FRAME, {
                "cmd": "SET_VOICE_SETTINGS",
                "args": {"mode": {"type": next_mode}},
                "nonce": "set_ptt",
            })
        elif action == "discord_volume":
            mode = str(args[0] if args else "up").strip().lower()
            amt = float(args[1] if len(args) > 1 else 10)
            cur = float(discord_state.get("output_volume", 100))
            if mode == "set":
                next_vol = amt
            elif mode == "down":
                next_vol = cur - amt
            else:
                next_vol = cur + amt
            next_vol = max(0.0, min(200.0, next_vol))
            await send_discord_cmd(OP_FRAME, {
                "cmd": "SET_VOICE_SETTINGS",
                "args": {"output": {"volume": next_vol}},
                "nonce": "set_vol",
            })
        elif action == "discord_noise":
            next_ns = not discord_state.get("noise_suppression", False)
            await send_discord_cmd(OP_FRAME, {
                "cmd": "SET_VOICE_SETTINGS",
                "args": {
                    "noise_suppression": next_ns,
                    "echo_cancellation": bool(discord_state.get("echo_cancellation", True)),
                    "automatic_gain_control": bool(discord_state.get("automatic_gain_control", True)),
                },
                "nonce": "set_ns",
            })
            await send_discord_cmd(OP_FRAME, {
                "cmd": "GET_VOICE_SETTINGS",
                "nonce": "get_ns_verify",
            })
        elif action == "discord_text_channel":
            ch_id = str(args[0] if args else "").strip()
            if _SAFE_CHANNEL_RE.match(ch_id):
                await send_discord_cmd(OP_FRAME, {
                    "cmd": "SELECT_TEXT_CHANNEL",
                    "args": {"channel_id": ch_id},
                    "nonce": "sel_txt",
                })
        elif action == "spotify":
            subcmd = args[0] if args else "play_pause"
            arg_val = args[1] if len(args) > 1 else ""
            await asyncio.to_thread(_spotify_action, subcmd, arg_val)
        elif action == "autoclicker":
            btn = str(args[0] if args else "left").lower()
            cps = float(args[1] if len(args) > 1 else 10)
            mode = str(args[2] if len(args) > 2 else "toggle").lower()
            burst = int(args[3] if len(args) > 3 else 10)
            jitter = float(args[4] if len(args) > 4 else 0)
            prof = profile_name or PAD_DATA.get("active_profile", "Default Profile")
            slot_key = f"{prof}:{slot_id or 'global'}"
            slot_obj = PAD_DATA.get("profiles", {}).get(prof, {}).get(str(slot_id)) if slot_id else None

            if mode == "burst":
                stop_evt = threading.Event()
                threading.Thread(
                    target=_autoclicker_worker,
                    args=(stop_evt, btn, cps, "burst", burst, jitter, f"burst:{time.time()}"),
                    daemon=True,
                ).start()
            else:
                with _autoclicker_lock:
                    existing_evt = _autoclickers.pop(slot_key, None)
                if existing_evt is not None:
                    existing_evt.set()
                    if isinstance(slot_obj, dict):
                        base = slot_obj.get("base_color", "")
                        slot_obj["color"] = base
                        save_config(PAD_DATA)
                        await broadcast_state()
                else:
                    stop_evt = threading.Event()
                    with _autoclicker_lock:
                        _autoclickers[slot_key] = stop_evt
                    if isinstance(slot_obj, dict):
                        if "base_color" not in slot_obj:
                            cur = slot_obj.get("color", "")
                            slot_obj["base_color"] = "" if cur == "#15803d" else cur
                        slot_obj["color"] = "#15803d"
                        save_config(PAD_DATA)
                        await broadcast_state()
                    threading.Thread(
                        target=_autoclicker_worker,
                        args=(stop_evt, btn, cps, "toggle", burst, jitter, slot_key),
                        daemon=True,
                    ).start()
        elif action == "service":
            svc_name = args[0] if args else ""
            svc_op = args[1] if len(args) > 1 else "toggle"
            await asyncio.to_thread(_service_action, svc_name, svc_op)
        elif action == "app_volume":
            exe = args[0] if args else ""
            op = args[1] if len(args) > 1 else "mute"
            step = args[2] if len(args) > 2 else 10
            await asyncio.to_thread(_app_volume_action, exe, op, step)
        elif action == "system_power":
            mode = args[0] if args else "lock"
            await asyncio.to_thread(_system_power_action, mode)
        elif action == "window_ctrl":
            mode = args[0] if args else "always_on_top"
            await asyncio.to_thread(_window_ctrl_action, mode)
        elif action == "clipboard":
            mode = args[0] if args else "copy_paste"
            text = args[1] if len(args) > 1 else ""
            await asyncio.to_thread(_clipboard_action, mode, text)
        elif action == "play_sound":
            wav_path = args[0] if args else ""
            await asyncio.to_thread(_play_sound_action, wav_path)
        elif action == "http_request":
            method = args[0] if args else "POST"
            url = args[1] if len(args) > 1 else ""
            body = args[2] if len(args) > 2 else "{}"
            await asyncio.to_thread(_http_request_action, method, url, body)
        elif action == "widget":
            w_type = args[0] if args else ""
            prof = profile_name or PAD_DATA.get("active_profile", "Default Profile")
            if w_type == "timer" and slot_id:
                t_key = f"{prof}:{slot_id}"
                t_info = _widget_timers.get(t_key)
                if not t_info:
                    _widget_timers[t_key] = {"running": True, "elapsed": 0.0, "started_at": time.time()}
                elif t_info["running"]:
                    t_info["elapsed"] += time.time() - t_info["started_at"]
                    t_info["running"] = False
                elif t_info["elapsed"] > 0:
                    _widget_timers.pop(t_key, None)
                    slot_obj = PAD_DATA.get("profiles", {}).get(prof, {}).get(str(slot_id))
                    if isinstance(slot_obj, dict):
                        slot_obj["label"] = "00:00"
                        await broadcast_state()
                else:
                    t_info["running"] = True
                    t_info["started_at"] = time.time()
            elif w_type == "ext_ip":
                await asyncio.to_thread(_fetch_external_ip, True)
                if _ext_ip_cache.get("raw"):
                    await asyncio.to_thread(_set_clipboard_text, _ext_ip_cache["raw"])
            elif w_type == "spotify_now":
                await asyncio.to_thread(_spotify_action, "play_pause", "")
            elif isinstance(w_type, str) and w_type.startswith("addon:"):
                parts = w_type.split(":", 2)
                if len(parts) == 3:
                    a_id, aw_id = parts[1], parts[2]
                    a_entry = LOADED_ADDONS.get(a_id)
                    if a_entry and a_id not in _get_disabled_addons():
                        press_fn = getattr(a_entry["module"], "on_widget_press", None)
                        if callable(press_fn):
                            w_params = args[1] if len(args) > 1 and isinstance(args[1], dict) else {}
                            await asyncio.to_thread(
                                press_fn, aw_id, w_params, _build_addon_ctx(slot_id, prof, a_id, segment=segment)
                            )
                            _trigger_immediate_widget_refresh(prof, slot_id)
        elif action == "addon":
            if isinstance(args, list) and len(args) >= 2:
                a_id = str(args[0] or "")
                a_act = str(args[1] or "")
                a_params = args[2] if len(args) > 2 and isinstance(args[2], dict) else {}
                a_entry = LOADED_ADDONS.get(a_id)
                if not a_entry:
                    print(f"[Add-On] '{a_id}' is not installed")
                elif a_id in _get_disabled_addons():
                    print(f"[Add-On] '{a_id}' is disabled")
                else:
                    exec_fn = getattr(a_entry["module"], "execute", None)
                    if callable(exec_fn):
                        prof = profile_name or PAD_DATA.get("active_profile", "Default Profile")
                        await asyncio.to_thread(
                            exec_fn, a_act, a_params, _build_addon_ctx(slot_id, prof, a_id)
                        )
        elif action == "sequence":
            if args and args[0]:
                for step_type, step_value in parse_sequence(args[0]):
                    try:
                        await run_sequence_step(step_type, step_value)
                    except Exception as e:
                        print(f"[Sequence] Step '{step_type}' failed: {e}")
        elif action == "profile_swap":
            if args and args[0] in PAD_DATA["profiles"]:
                PAD_DATA["active_profile"] = args[0]
                await update_discord_buttons()
                await sync_audio_toggle_buttons(all_profiles=False, broadcast=False)
                save_config(PAD_DATA)
                await broadcast_state()
        elif action == "audio_device":
            if args and args[0]:
                ok, msg = await asyncio.to_thread(audio_switch.set_default_audio_device, args[0])
                print(f"[Audio] {msg}")
                if ok:
                    await sync_audio_toggle_buttons(all_profiles=False, broadcast=True)
    except Exception as e:
        print(f"Action failed: {e}")


def _ensure_active_profile() -> str:
    profs = PAD_DATA.setdefault("profiles", {})
    if not isinstance(profs, dict) or not profs:
        profs = {"Default Profile": {}}
        PAD_DATA["profiles"] = profs
    act = PAD_DATA.get("active_profile")
    if not isinstance(act, str) or act not in profs or not isinstance(profs.get(act), dict):
        act = next(iter(profs.keys()))
        if not isinstance(profs.get(act), dict):
            profs[act] = {}
        PAD_DATA["active_profile"] = act
    return act


async def _handle_ui_command(payload: dict, websocket: WebSocket | None = None):
    global active_serial
    active = _ensure_active_profile()
    msg_type = payload.get("type")

    if msg_type == "get_com_ports":
        ports = esp32_bridge.FlasherManager.list_sorted_com_ports()
        rp2040_mount = esp32_bridge.FlasherManager.find_rpi_rp2_mount()
        resp = {
            "type": "com_ports",
            "data": ports or ["No devices found"],
            "rp2040_mount": rp2040_mount,
        }
        if websocket:
            await websocket.send_json(resp)
        return resp

    elif msg_type == "connect_serial":
        global _manual_serial_disconnect
        _manual_serial_disconnect = False
        port = str(payload.get("port") or "").strip()
        if not port or port.upper() == "AUTO" or port == "No devices found":
            _serial_probe_backoff.clear()
            ok, detected_port, info = await asyncio.to_thread(_probe_and_connect_serial_sync)
            if ok:
                await broadcast_serial_status("connected", port=detected_port, board_info=info or None)
                schedule_esp32_sync(force=True)
                return {"type": "serial_status", "status": "connected", "port": detected_port}
            resp = {"type": "serial_status", "status": "error", "message": "No Zandeck macro pad found on USB"}
            if websocket:
                await websocket.send_json(resp)
            return resp
        ok, err_msg = _connect_serial_sync(port, esp32_bridge.ESP32_SERIAL_BAUD)
        if ok:
            await broadcast_serial_status("connected", port=port, board_info=ESP32_SYNC.connected_board_info or None)
            schedule_esp32_sync(force=True)
            return {"type": "serial_status", "status": "connected", "port": port}
        else:
            resp = {"type": "serial_status", "status": "error", "message": err_msg}
            if websocket:
                await websocket.send_json(resp)
            return resp

    elif msg_type == "disconnect_serial":
        _manual_serial_disconnect = True
        _disconnect_serial_sync()
        await broadcast_serial_status("disconnected")
        return {"type": "serial_status", "status": "disconnected"}

    elif msg_type == "send_serial":
        cmd = str(payload.get("command") or "").strip()
        if not cmd:
            return {"ok": False}
        if active_serial and active_serial.is_open:
            ok = ESP32_SYNC.send_raw_line(active_serial, cmd)
            if not ok:
                await broadcast_serial_data("[Error] Failed to write command to USB serial port.\n")
            return {"ok": ok}
        await broadcast_serial_data("[Not Connected] Waiting for Zandeck pad on USB...\n")
        return {"ok": False}

    elif msg_type in ("press", "press_down"):
        btn_id = str(payload.get("button"))
        seg = payload.get("segment")
        try:
            seg = int(seg) if seg is not None else None
        except (TypeError, ValueError):
            seg = None
        await handle_slot_press_down(btn_id, id(websocket) if websocket else 0, allow_repeat=(msg_type == "press_down"), segment=seg)
        return {"ok": True}

    elif msg_type == "press_up":
        btn_id = str(payload.get("button"))
        handle_slot_press_up(btn_id, id(websocket) if websocket else 0)
        return {"ok": True}

    elif msg_type == "update_layout":
        sid = str(payload.get("slot"))
        existing = PAD_DATA["profiles"][active].get(sid, {})
        new_args = payload.get("args")
        if new_args is None:
            new_args = existing.get("args", [])

        updated_slot = {
            "label": payload.get("label", existing.get("label", "")),
            "action": payload.get("action", existing.get("action", "hotkey")),
            "args": new_args,
            "color": payload.get("color", existing.get("color", "")),
            "image": payload.get("image", existing.get("image", "")),
        }
        if "iconKey" in payload:
            if payload["iconKey"]:
                updated_slot["iconKey"] = payload["iconKey"]
        elif "iconKey" in existing:
            updated_slot["iconKey"] = existing["iconKey"]
        if "bg_image" in payload:
            if payload["bg_image"]:
                updated_slot["bg_image"] = str(payload["bg_image"])
        elif "bg_image" in existing:
            updated_slot["bg_image"] = existing["bg_image"]
        if "bg_opacity" in existing:
            updated_slot["bg_opacity"] = existing["bg_opacity"]
        if "long_press" in payload:
            lp_in = payload["long_press"]
            if isinstance(lp_in, dict) and lp_in.get("action"):
                updated_slot["long_press"] = {
                    "action": str(lp_in["action"])[:48],
                    "args": lp_in.get("args") if isinstance(lp_in.get("args"), list) else [],
                    "delay_ms": max(250, min(2000, int(lp_in.get("delay_ms") or 550))),
                }
        elif "long_press" in existing:
            updated_slot["long_press"] = existing["long_press"]
        if "double_tap" in payload:
            dt_in = payload["double_tap"]
            if isinstance(dt_in, dict) and dt_in.get("action"):
                updated_slot["double_tap"] = {
                    "action": str(dt_in["action"])[:48],
                    "args": dt_in.get("args") if isinstance(dt_in.get("args"), list) else [],
                    "window_ms": max(180, min(600, int(dt_in.get("window_ms") or 320))),
                }
        elif "double_tap" in existing:
            updated_slot["double_tap"] = existing["double_tap"]
        if updated_slot.get("action") == "open_folder":
            f_args = updated_slot.get("args") or []
            fid = str(f_args[0]) if f_args else f"slot_{sid}_{int(time.time()) % 10000}"
            fname = str(f_args[1]) if len(f_args) > 1 else (updated_slot.get("label") or "Folder")
            fkey = _ensure_folder_profile(fid, fname)
            updated_slot["args"] = [fkey, fname]
        if "toggle_state" in existing:
            updated_slot["toggle_state"] = existing["toggle_state"]

        if updated_slot["action"] == "toggle":
            t_idx = 1 if updated_slot.get("toggle_state", 0) == 1 else 0
            if (
                isinstance(updated_slot["args"], list)
                and len(updated_slot["args"]) == 2
                and isinstance(updated_slot["args"][t_idx], dict)
            ):
                for st in updated_slot["args"]:
                    if isinstance(st, dict):
                        sc = st.get("color", "")
                        st["color"] = sc if isinstance(sc, str) and sc.startswith("#") else ""
                updated_slot["color"] = updated_slot["args"][t_idx]["color"]

        if updated_slot["action"] in ("discord_mute", "discord_deafen", "discord_ptt", "discord_noise"):
            updated_slot["base_color"] = updated_slot["color"]
            if updated_slot["action"] == "discord_mute" and discord_state.get("mute", False):
                updated_slot["color"] = "#d92020"
            elif updated_slot["action"] == "discord_deafen" and discord_state.get("deaf", False):
                updated_slot["color"] = "#d92020"
            elif updated_slot["action"] == "discord_ptt" and discord_state.get("ptt", False):
                updated_slot["color"] = "#b45309"
            elif updated_slot["action"] == "discord_noise" and discord_state.get("noise_suppression", False):
                updated_slot["color"] = "#2563eb"

        if updated_slot["action"] == "autoclicker":
            updated_slot["base_color"] = updated_slot["color"]

        PAD_DATA["profiles"][active][sid] = updated_slot
        if updated_slot["action"] == "toggle":
            await sync_audio_toggle_buttons(all_profiles=False, broadcast=False, force=True)
        save_config(PAD_DATA)
        await broadcast_state()
        if updated_slot["action"] == "widget":
            _trigger_immediate_widget_refresh(active, sid)

    elif msg_type == "clear_slot":
        sid = str(payload.get("slot"))
        if sid in PAD_DATA["profiles"][active]:
            del PAD_DATA["profiles"][active][sid]
            save_config(PAD_DATA)
            await broadcast_state()

    elif msg_type == "move_slot":
        src, dst = str(payload.get("source")), str(payload.get("target"))
        if src in PAD_DATA["profiles"][active]:
            temp = PAD_DATA["profiles"][active].get(dst)
            PAD_DATA["profiles"][active][dst] = PAD_DATA["profiles"][active][src]
            if temp:
                PAD_DATA["profiles"][active][src] = temp
            elif src != dst:
                del PAD_DATA["profiles"][active][src]
            save_config(PAD_DATA)
            await broadcast_state()

    elif msg_type == "restore_layout":
        prof_name = payload.get("profile") or active
        slots_obj = payload.get("slots")
        if prof_name in PAD_DATA["profiles"] and isinstance(slots_obj, dict):
            PAD_DATA["profiles"][prof_name] = slots_obj
            save_config(PAD_DATA)
            await broadcast_state()

    elif msg_type == "clear_profile":
        del_name = payload.get("profile")
        if del_name in PAD_DATA["profiles"]:
            if len(PAD_DATA["profiles"]) > 1:
                del PAD_DATA["profiles"][del_name]
                PAD_DATA.get("settings", {}).get("profile_apps", {}).pop(del_name, None)
                if active == del_name:
                    PAD_DATA["active_profile"] = next(iter(PAD_DATA["profiles"].keys()))
            else:
                # Only 1 page left: clear all keys on it instead of leaving 0 pages
                PAD_DATA["profiles"][del_name] = {}
            save_config(PAD_DATA)
            await broadcast_state()
            await broadcast_settings()

    elif msg_type == "rename_profile":
        old_name = payload.get("old_name")
        new_name = (payload.get("new_name") or "").strip()
        if (
            old_name
            and old_name in PAD_DATA["profiles"]
            and new_name
            and new_name not in PAD_DATA["profiles"]
        ):
            PAD_DATA["profiles"][new_name] = PAD_DATA["profiles"].pop(old_name)
            apps = PAD_DATA.get("settings", {}).get("profile_apps", {})
            if old_name in apps:
                apps[new_name] = apps.pop(old_name)
            if active == old_name:
                PAD_DATA["active_profile"] = new_name
            save_config(PAD_DATA)
            await broadcast_state()
            await broadcast_settings()

    elif msg_type == "duplicate_profile":
        src_name = payload.get("source")
        dst_name = (payload.get("target") or "").strip()
        if src_name in PAD_DATA["profiles"] and dst_name and dst_name not in PAD_DATA["profiles"]:
            PAD_DATA["profiles"][dst_name] = copy.deepcopy(PAD_DATA["profiles"][src_name])
            PAD_DATA["active_profile"] = dst_name
            save_config(PAD_DATA)
            await broadcast_state()

    elif msg_type == "import_config":
        imported = payload.get("data")
        if isinstance(imported, dict) and isinstance(imported.get("profiles"), dict):
            profs = imported["profiles"] or {"Default Profile": {}}
            PAD_DATA["profiles"] = profs
            act = imported.get("active_profile")
            PAD_DATA["active_profile"] = act if act in profs else next(iter(profs.keys()))
            if isinstance(imported.get("settings"), dict):
                PAD_DATA["settings"].update(imported["settings"])
            if isinstance(imported.get("custom_icons"), list):
                PAD_DATA["custom_icons"] = imported["custom_icons"]
            discord_changed = False
            for dkey in (
                "discord_client_id",
                "discord_client_secret",
                "discord_token",
                "discord_refresh_token",
            ):
                val = imported.get(dkey)
                if isinstance(val, str) and val.strip():
                    DISCORD_DATA[dkey] = val.strip()
                    discord_changed = True
            save_config(PAD_DATA)
            if discord_changed:
                save_discord_config_file(DISCORD_DATA)
                discord_reconnect_event.set()
            await broadcast_settings()
            await broadcast_state()

    elif msg_type == "add_profile_with_slots":
        base_name = str(payload.get("profile") or "New Page").strip() or "New Page"
        slots_obj = payload.get("slots")
        if not isinstance(slots_obj, dict):
            slots_obj = {}
        final_name = base_name
        suffix = 2
        while final_name in PAD_DATA["profiles"]:
            final_name = f"{base_name} ({suffix})"
            suffix += 1
        PAD_DATA["profiles"][final_name] = copy.deepcopy(slots_obj)
        PAD_DATA["active_profile"] = final_name
        await update_discord_buttons()
        await sync_audio_toggle_buttons(all_profiles=False, broadcast=False)
        save_config(PAD_DATA)
        await broadcast_state()

    elif msg_type in ("switch_profile", "add_profile"):
        new_name = payload.get("profile")
        if msg_type == "add_profile" and new_name and new_name not in PAD_DATA["profiles"]:
            PAD_DATA["profiles"][new_name] = {}
        if new_name in PAD_DATA["profiles"]:
            if not str(new_name).startswith("__folder__"):
                _FOLDER_STACK.clear()
            PAD_DATA["active_profile"] = new_name
            await update_discord_buttons()
            await sync_audio_toggle_buttons(all_profiles=False, broadcast=False, force=True)
            save_config(PAD_DATA)
            await broadcast_state()
            _trigger_immediate_widget_refresh(new_name)

    elif msg_type == "open_folder":
        fid = str(payload.get("folder_id") or "").strip()
        fname = str(payload.get("name") or "Folder").strip()
        if fid:
            cur = PAD_DATA.get("active_profile", "Default Profile")
            fkey = _ensure_folder_profile(fid, fname)
            if not _FOLDER_STACK or _FOLDER_STACK[-1] != cur:
                _FOLDER_STACK.append(cur)
            PAD_DATA["active_profile"] = fkey
            save_config(PAD_DATA)
            await broadcast_state()
            _trigger_immediate_widget_refresh(fkey)

    elif msg_type == "folder_back":
        target = ""
        steps = max(1, int(payload.get("steps") or 1))
        for _ in range(steps):
            if _FOLDER_STACK:
                cand = _FOLDER_STACK.pop()
                if cand in PAD_DATA.get("profiles", {}):
                    target = cand
        if not target:
            for pname in PAD_DATA.get("profiles", {}):
                if not pname.startswith("__folder__"):
                    target = pname
                    break
        if target:
            PAD_DATA["active_profile"] = target
            save_config(PAD_DATA)
            await broadcast_state()
            _trigger_immediate_widget_refresh(target)

    elif msg_type == "get_audio_devices":
        devices, error = await asyncio.to_thread(audio_switch.list_audio_devices)
        resp = {"type": "audio_devices", "data": devices, "error": error}
        if websocket:
            await websocket.send_json(resp)
        return resp

    cur_act = _ensure_active_profile()
    return {
        "type": "layout",
        "data": PAD_DATA["profiles"].get(cur_act, {}),
        "profiles": PAD_DATA["profiles"],
        "active_profile": cur_act,
        "settings": PAD_DATA.get("settings", {}),
    }


@app.post("/api/ws-action")
async def api_ws_action_fallback(request: Request):
    """HTTP fallback for UI layout/profile actions when WebSocket is reconnecting or unavailable."""
    payload = await request.json()
    if not isinstance(payload, dict):
        return JSONResponse(status_code=400, content={"ok": False, "message": "Invalid payload"})
    return await _handle_ui_command(payload, websocket=None)


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    global active_serial, _last_audio_sync_ts
    client_host = websocket.client.host if websocket.client else ""
    if client_host not in ("127.0.0.1", "::1", "localhost"):
        await websocket.close(code=1008)
        return
    await websocket.accept()
    await websocket.send_json({"type": "settings", "data": PAD_DATA.get("settings", {})})
    if active_serial and active_serial.is_open:
        await websocket.send_json({
            "type": "serial_status",
            "status": "connected",
            "port": active_serial_port,
            "board_info": ESP32_SYNC.connected_board_info or None,
        })
    if discord_connected:
        await websocket.send_json({"type": "discord_status", "status": "connected"})
    elif discord_last_error:
        await websocket.send_json({"type": "discord_error", "error": discord_last_error})
    await websocket.send_json({
        "type": "discord_vc",
        "channel_id": discord_state.get("vc_channel_id", ""),
        "channel_name": discord_state.get("vc_channel_name", ""),
        "members": discord_state.get("vc_members", []),
        "mute": discord_state.get("mute", False),
        "deaf": discord_state.get("deaf", False),
        "ptt": discord_state.get("ptt", False),
        "noise_suppression": discord_state.get("noise_suppression", False),
        "output_volume": discord_state.get("output_volume", 100),
    })

    active_connections.append(websocket)
    await sync_audio_toggle_buttons(all_profiles=False, broadcast=False)
    await websocket.send_json({
        "type": "layout",
        "data": PAD_DATA["profiles"].get(PAD_DATA["active_profile"], {}),
        "profiles": PAD_DATA["profiles"],
        "active_profile": PAD_DATA["active_profile"],
    })

    try:
        while True:
            raw = await websocket.receive_text()
            try:
                payload = json.loads(raw)
                if isinstance(payload, dict):
                    await _handle_ui_command(payload, websocket=websocket)
            except WebSocketDisconnect:
                raise
            except Exception as e:
                print(f"[WebSocket] Error handling message: {repr(e)}")

    except WebSocketDisconnect:
        pass
    finally:
        ws_key = id(websocket)
        for k in [k for k in _ws_hold_tasks if k[0] == ws_key]:
            t = _ws_hold_tasks.pop(k, None)
            if t:
                t.cancel()
        if websocket in active_connections:
            active_connections.remove(websocket)


@app.post("/api/settings")
async def update_settings(request: Request):
    incoming = await request.json()
    if isinstance(incoming, dict):
        PAD_DATA.setdefault("settings", {}).update(incoming)
        save_config(PAD_DATA)
        await broadcast_settings()
        if any(k in incoming for k in ("theme", "deck_wallpaper", "button_opacity", "button_blur")):
            _trigger_immediate_widget_refresh()
    return {"status": "success"}


# ICON STUDIO - ICONIFY OPEN VECTOR ENGINE + 6-PACK AUTO-RESTYLER
_ALLOWED_ICON_STYLES = {"default", "set 2", "duotone", "neon", "pixel", "blueprint"}

_ICONIFY_HOSTS = (
    "https://api.iconify.design",
    "https://api.simplesvg.com",
)

_ICONIFY_STYLE_PREFIXES = {
    "default": "lucide,tabler,ph,heroicons,ri,mingcute,simple-icons",
    "set 2": "mdi,fa6-solid,bi,heroicons-solid,mingcute,simple-icons",
    "duotone": "ph,solar,iconamoon,lucide,tabler,simple-icons",
    "neon": "lucide,tabler,ph,mdi,simple-icons",
    "pixel": "pixelarticons,memory,streamline-pixel,lucide",
    "blueprint": "lucide,tabler,carbon,mdi,simple-icons",
}

_ICON_STOP_WORDS = {
    "a", "an", "the", "for", "of", "to", "in", "on", "with", "and", "or", "my",
    "me", "make", "create", "generate", "draw", "icon", "icons", "vector", "svg",
    "button", "key", "macro", "pad", "deck", "style", "please", "simple", "clean",
    "minimal", "modern", "symbol", "graphic", "shape",
}

_ICON_QUERY_SYNONYMS = (
    (re.compile(r"\b(previous|prev|skip\s*back|track\s*back|rewind|go\s*back)\b", re.IGNORECASE), "skip-back"),
    (re.compile(r"\b(next\s*track|skip\s*forward|track\s*forward|fast\s*forward)\b", re.IGNORECASE), "skip-forward"),
    (re.compile(r"\b(play\s*/?\s*pause|playpause)\b", re.IGNORECASE), "play pause"),
    (re.compile(r"\b(mute\s*mic|mic\s*mute|microphone\s*slash|mute\s*microphone)\b", re.IGNORECASE), "mic-off"),
    (re.compile(r"\b(deafen|headphone\s*off|headset\s*mute)\b", re.IGNORECASE), "headphone-off"),
    (re.compile(r"\b(screen\s*record|record\s*video|recording)\b", re.IGNORECASE), "video record"),
    (re.compile(r"\b(dark\s*mode|night\s*mode)\b", re.IGNORECASE), "moon"),
    (re.compile(r"\b(light\s*mode|day\s*mode)\b", re.IGNORECASE), "sun"),
    (re.compile(r"\b(game\s*mode|gaming|controller)\b", re.IGNORECASE), "gamepad"),
    (re.compile(r"\b(screenshot|screen\s*capture)\b", re.IGNORECASE), "camera"),
)

_HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_ICON_ID_RE = re.compile(r"^[a-z0-9-]+:[a-z0-9-]+$")
_DANGEROUS_TAG_BLOCK_RE = re.compile(
    r"<\s*(script|foreignObject|iframe|object|embed|style|link|meta|image|use|animate|animateTransform|animateMotion|set|a|audio|video|canvas|form|input)\b[^>]*>[\s\S]*?<\s*/\s*\1\s*>",
    re.IGNORECASE,
)
_DANGEROUS_TAG_SELF_RE = re.compile(
    r"<\s*(script|foreignObject|iframe|object|embed|style|link|meta|image|use|animate|animateTransform|animateMotion|set|a|audio|video|canvas|form|input)\b[^>]*/?>",
    re.IGNORECASE,
)
_EVENT_HANDLER_RE = re.compile(r"""\s+on[a-z0-9_-]+\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)""", re.IGNORECASE)
_HREF_ATTR_RE = re.compile(r"""\s+(?:xlink:)?href\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)""", re.IGNORECASE)
_UNSAFE_PROTO_RE = re.compile(r"(?:javascript|vbscript|data|https?):", re.IGNORECASE)
_OPACITY_LAYER_RE = re.compile(r'opacity="(?:0?\.[1-6])"', re.IGNORECASE)
_FILL_OPACITY_LAYER_RE = re.compile(r'fill-opacity="(?:0?\.[1-6])"', re.IGNORECASE)
_ANY_OPACITY_LAYER_RE = re.compile(r'(?:fill-)?opacity="(?:0?\.[1-6])"', re.IGNORECASE)

_ICON_CACHE_LOCK = threading.Lock()
_ICON_SEARCH_CACHE: dict = {}
_ICON_DATA_CACHE: dict = {}
_ICON_CACHE_TTL_SEC = 1800.0


def _normalize_icon_query(raw_prompt: str) -> str:
    trimmed = raw_prompt.strip()
    for pattern, replacement in _ICON_QUERY_SYNONYMS:
        if pattern.search(trimmed):
            return replacement
    tokens = [
        t for t in re.sub(r"[^a-z0-9\s-]", " ", trimmed.lower()).split()
        if len(t) > 1 and t not in _ICON_STOP_WORDS
    ]
    if not tokens:
        return re.sub(r"[^a-zA-Z0-9\s-]", " ", trimmed).strip()[:48]
    return " ".join(tokens[:3])


def _sanitize_svg_body(raw_body: str) -> str:
    clean = re.sub(r"<!--[\s\S]*?-->", "", str(raw_body or ""))
    clean = _DANGEROUS_TAG_BLOCK_RE.sub("", clean)
    clean = _DANGEROUS_TAG_SELF_RE.sub("", clean)
    clean = _EVENT_HANDLER_RE.sub("", clean)
    clean = _HREF_ATTR_RE.sub("", clean)
    clean = _UNSAFE_PROTO_RE.sub("", clean)
    clean = re.sub(r"</?svg\b[^>]*>", "", clean, flags=re.IGNORECASE).strip()
    if not clean or len(clean) > 20000:
        return ""
    return clean


def _format_icon_display_name(icon_id: str) -> str:
    raw_name = icon_id.split(":", 1)[1] if ":" in icon_id else icon_id
    raw_name = re.sub(
        r"-(duotone|line|fill|outline|bold|solid|sharp|round|regular|bulk|two-tone)$",
        "",
        raw_name,
        flags=re.IGNORECASE,
    )
    parts = [p.capitalize() for p in raw_name.split("-") if p][:3]
    return " ".join(parts) if parts else "Custom Icon"


def _style_icon_svg(raw: dict, style: str, custom_primary: str, custom_accent: str) -> str:
    safe_body = _sanitize_svg_body(raw.get("body", ""))
    if not safe_body:
        return ""

    try:
        w = float(raw.get("width", 24))
        h = float(raw.get("height", 24))
    except Exception:
        w, h = 24.0, 24.0
    if w <= 0:
        w = 24.0
    if h <= 0:
        h = 24.0

    max_dim = max(w, h)
    pad = 5.0 if style == "blueprint" else 4.0
    target_size = 32.0 - pad * 2.0
    scale = target_size / max_dim
    tx = round((32.0 - w * scale) / 2.0, 3)
    ty = round((32.0 - h * scale) / 2.0, 3)
    sc = round(scale, 4)
    transform = f"translate({tx} {ty}) scale({sc})"

    if style == "pixel":
        primary = custom_primary or "#f3e5d8"
        accent = custom_accent or "#facc15"
        body = _OPACITY_LAYER_RE.sub(f'fill="{accent}" opacity="0.85"', safe_body).replace("currentColor", primary)
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32" shape-rendering="crispEdges">'
            f'<g transform="{transform}" color="{primary}">{body}</g></svg>'
        )

    if style == "blueprint":
        primary = custom_primary or "#67e8f9"
        accent = custom_accent or "#38bdf8"
        frame = (
            f'<path d="M2 7V2h5M25 2h5v5M30 25v5h-5M7 30H2v-5" '
            f'fill="none" stroke="{accent}" stroke-width="1.2" opacity="0.72"/>'
        )
        body = _OPACITY_LAYER_RE.sub(f'fill="{accent}" opacity="0.28"', safe_body).replace("currentColor", primary)
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
            f'{frame}<g transform="{transform}" color="{primary}">{body}</g></svg>'
        )

    if style == "neon":
        primary = custom_primary or "#38bdf8"
        accent = custom_accent or "#facc15"
        body = _OPACITY_LAYER_RE.sub(f'fill="{accent}" opacity="0.45"', safe_body).replace("currentColor", primary)
        return (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
            '<defs><filter id="ng" x="-30%" y="-30%" width="160%" height="160%">'
            '<feGaussianBlur stdDeviation="1.35" result="b"/>'
            '<feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>'
            f'</filter></defs><g filter="url(#ng)" transform="{transform}" color="{primary}">{body}</g></svg>'
        )

    if style == "duotone":
        primary = custom_primary or "#f3e5d8"
        accent = custom_accent or "#ff4d4d"
        if _ANY_OPACITY_LAYER_RE.search(safe_body):
            body = _OPACITY_LAYER_RE.sub(f'fill="{accent}" opacity="0.65"', safe_body)
            body = _FILL_OPACITY_LAYER_RE.sub(f'fill="{accent}" fill-opacity="0.65"', body)
            body = body.replace("currentColor", primary)
            return (
                f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
                f'<g transform="{transform}" color="{primary}">{body}</g></svg>'
            )
        accent_layer = safe_body.replace("currentColor", accent)
        primary_layer = safe_body.replace("currentColor", primary)
        tx2 = round(tx + 0.9, 3)
        ty2 = round(ty + 0.9, 3)
        return (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
            f'<g transform="translate({tx2} {ty2}) scale({sc})" opacity="0.42" color="{accent}">{accent_layer}</g>'
            f'<g transform="{transform}" color="{primary}">{primary_layer}</g></svg>'
        )

    primary = custom_primary or "#f3e5d8"
    body = safe_body.replace("currentColor", primary)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
        f'<g transform="{transform}" color="{primary}">{body}</g></svg>'
    )


def sanitize_svg_markup(raw_svg: str, style: str = "default") -> str:
    cleaned = re.sub(r"<\?[\s\S]*?\?>", "", str(raw_svg or ""))
    cleaned = re.sub(r"<!DOCTYPE[\s\S]*?>", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"<!--[\s\S]*?-->", "", cleaned).strip()

    match = re.search(r"<svg\b[^>]*>([\s\S]*?)</svg>", cleaned, flags=re.IGNORECASE)
    if not match:
        raise ValueError("Invalid SVG icon markup.")

    inner = _sanitize_svg_body(match.group(1))
    if len(inner) < 8 or len(inner) > 20000:
        raise ValueError("SVG icon failed safety or size validation.")

    if style == "pixel":
        return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32" shape-rendering="crispEdges">{inner}</svg>'
    if style == "blueprint":
        frame = (
            ""
            if "M2 7V2h5" in inner
            else '<path d="M2 7V2h5M25 2h5v5M30 25v5h-5M7 30H2v-5" fill="none" stroke="#38bdf8" stroke-width="1.2" opacity="0.72"/>'
        )
        return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">{frame}{inner}</svg>'
    if style == "neon":
        if "<filter" in inner.lower():
            return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">{inner}</svg>'
        return (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
            '<defs><filter id="ng" x="-30%" y="-30%" width="160%" height="160%">'
            '<feGaussianBlur stdDeviation="1.35" result="b"/>'
            '<feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>'
            f'</filter></defs><g filter="url(#ng)">{inner}</g></svg>'
        )
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">{inner}</svg>'


def _iconify_fetch_json(path_and_query: str) -> dict:
    last_err = None
    for host in _ICONIFY_HOSTS:
        try:
            resp = requests.get(
                f"{host}{path_and_query}",
                headers={"Accept": "application/json", "User-Agent": "Zandeck-IconStudio/1.0"},
                timeout=8,
            )
            if resp.ok:
                data = resp.json()
                if isinstance(data, dict):
                    return data
            last_err = RuntimeError(f"Iconify API returned HTTP {resp.status_code}")
        except Exception as e:
            last_err = e
    raise RuntimeError(str(last_err) if last_err else "Could not reach Iconify icon service.")


def _search_iconify_ids(query: str, style: str) -> tuple[list[str], dict]:
    cache_key = f"{style}::{query.lower()}"
    now = time.time()
    with _ICON_CACHE_LOCK:
        cached = _ICON_SEARCH_CACHE.get(cache_key)
        if cached and (now - cached["ts"]) < _ICON_CACHE_TTL_SEC:
            return list(cached["icons"]), dict(cached["collections"])

    preferred_prefixes = _ICONIFY_STYLE_PREFIXES.get(style, _ICONIFY_STYLE_PREFIXES["default"])
    collected: list[str] = []
    seen: set[str] = set()
    collections: dict = {}

    def push_results(data: dict):
        raw_icons = data.get("icons")
        cols = data.get("collections")
        if isinstance(cols, dict):
            for k, v in cols.items():
                if isinstance(v, dict) and isinstance(v.get("name"), str):
                    collections[k] = v["name"]
        if isinstance(raw_icons, list):
            for item in raw_icons:
                if isinstance(item, str) and _ICON_ID_RE.match(item) and item not in seen:
                    seen.add(item)
                    collected.append(item)

    qs = urllib.parse.urlencode({"query": query, "limit": "24", "prefixes": preferred_prefixes})
    push_results(_iconify_fetch_json(f"/search?{qs}"))

    if style == "duotone":
        collected.sort(key=lambda i: 0 if "duotone" in i else 1)
    elif style == "set 2":
        collected.sort(key=lambda i: 0 if re.search(r"(-fill|-solid|^mdi:|^fa6-solid:|^simple-icons:)", i) else 1)
    elif style == "pixel":
        collected.sort(key=lambda i: 0 if re.match(r"^(pixelarticons|memory|streamline-pixel):", i) else 1)

    if len(collected) < 12:
        g_qs = urllib.parse.urlencode({"query": query, "limit": "24"})
        push_results(_iconify_fetch_json(f"/search?{g_qs}"))

    trimmed = collected[:18]
    with _ICON_CACHE_LOCK:
        if len(_ICON_SEARCH_CACHE) > 300:
            _ICON_SEARCH_CACHE.clear()
        _ICON_SEARCH_CACHE[cache_key] = {"ts": now, "icons": trimmed, "collections": collections}
    return trimmed, collections


def _fetch_icon_bodies_bulk(icon_ids: list[str]) -> dict:
    result: dict = {}
    by_prefix: dict[str, list[str]] = {}

    with _ICON_CACHE_LOCK:
        for icon_id in icon_ids:
            cached = _ICON_DATA_CACHE.get(icon_id)
            if cached:
                result[icon_id] = cached
                continue
            prefix, name = icon_id.split(":", 1)
            by_prefix.setdefault(prefix, []).append(name)

    def fetch_prefix(prefix: str, names: list[str]):
        found = {}
        try:
            qs = urllib.parse.urlencode({"icons": ",".join(names)})
            data = _iconify_fetch_json(f"/{urllib.parse.quote(prefix, safe='')}.json?{qs}")
            default_w = data.get("width", 24) if isinstance(data.get("width"), (int, float)) else 24
            default_h = data.get("height", 24) if isinstance(data.get("height"), (int, float)) else 24
            icons_map = data.get("icons") if isinstance(data.get("icons"), dict) else {}
            aliases_map = data.get("aliases") if isinstance(data.get("aliases"), dict) else {}

            for name in names:
                entry = icons_map.get(name)
                if not entry and isinstance(aliases_map.get(name), dict):
                    parent = aliases_map[name].get("parent")
                    if parent:
                        entry = icons_map.get(parent)
                if isinstance(entry, dict) and isinstance(entry.get("body"), str):
                    found[f"{prefix}:{name}"] = {
                        "body": entry["body"],
                        "width": entry.get("width", default_w) if isinstance(entry.get("width"), (int, float)) else default_w,
                        "height": entry.get("height", default_h) if isinstance(entry.get("height"), (int, float)) else default_h,
                    }
        except Exception:
            pass
        return found

    if by_prefix:
        with ThreadPoolExecutor(max_workers=min(6, len(by_prefix))) as pool:
            futures = [pool.submit(fetch_prefix, p, n) for p, n in by_prefix.items()]
            for fut in futures:
                batch = fut.result()
                if batch:
                    with _ICON_CACHE_LOCK:
                        if len(_ICON_DATA_CACHE) > 1500:
                            _ICON_DATA_CACHE.clear()
                        _ICON_DATA_CACHE.update(batch)
                    result.update(batch)

    return result


def _search_and_style_icons(prompt: str, style: str, primary_color: str, accent_color: str) -> dict:
    clean_query = _normalize_icon_query(prompt)
    icons, collections = _search_iconify_ids(clean_query, style)

    if not icons and " " in clean_query:
        first_word = clean_query.split(" ", 1)[0]
        if first_word:
            icons, collections = _search_iconify_ids(first_word, style)

    if not icons:
        raise LookupError(
            f'No vector icons found for "{clean_query}". Try simpler keywords like "skip forward", "mic mute", "spotify", or "volume".'
        )

    body_map = _fetch_icon_bodies_bulk(icons)
    results = []
    for icon_id in icons:
        raw = body_map.get(icon_id)
        if not raw:
            continue
        svg = _style_icon_svg(raw, style, primary_color, accent_color)
        if not svg:
            continue
        prefix = icon_id.split(":", 1)[0]
        results.append(
            {
                "id": icon_id,
                "name": _format_icon_display_name(icon_id),
                "collection": collections.get(prefix, prefix),
                "svg": svg,
                "dataUri": "data:image/svg+xml;utf8," + urllib.parse.quote(svg, safe=""),
                "style": style,
            }
        )

    if not results:
        raise RuntimeError("Could not load vector SVG data from Iconify. Please try again.")

    primary_item = results[0]
    return {
        "name": primary_item["name"],
        "svg": primary_item["svg"],
        "dataUri": primary_item["dataUri"],
        "style": style,
        "queryUsed": clean_query,
        "results": results,
    }


async def _handle_icon_search_request(request: Request):
    try:
        body = await request.json()
    except Exception:
        return JSONResponse(status_code=400, content={"error": "Invalid JSON body."})

    prompt = str(body.get("prompt") or "").strip()
    if len(prompt) < 1 or len(prompt) > 240:
        return JSONResponse(
            status_code=400,
            content={"error": "Describe the icon in a word or short sentence (1 to 240 characters)."},
        )

    style = str(body.get("style") or "default")
    if style not in _ALLOWED_ICON_STYLES:
        style = "default"

    primary_color = str(body.get("primaryColor") or "")
    if not _HEX_COLOR_RE.match(primary_color):
        primary_color = ""
    accent_color = str(body.get("accentColor") or "")
    if not _HEX_COLOR_RE.match(accent_color):
        accent_color = ""

    try:
        return await asyncio.to_thread(
            _search_and_style_icons, prompt, style, primary_color, accent_color
        )
    except LookupError as e:
        return JSONResponse(status_code=404, content={"error": str(e)})
    except Exception as e:
        print(f"[Icon Studio] Iconify lookup error: {repr(e)}")
        return JSONResponse(status_code=502, content={"error": str(e)})


@app.post("/api/icons/generate")
async def generate_vector_icon(request: Request):
    return await _handle_icon_search_request(request)


@app.post("/api/icons/search")
async def search_vector_icons(request: Request):
    return await _handle_icon_search_request(request)


@app.get("/api/icons/custom")
async def list_custom_icons():
    icons = PAD_DATA.get("custom_icons")
    return {"icons": icons if isinstance(icons, list) else []}


@app.post("/api/icons/custom")
async def save_custom_icon(request: Request):
    try:
        body = await request.json()
        style = str(body.get("style") or "default")
        if style not in _ALLOWED_ICON_STYLES:
            style = "default"
        svg = sanitize_svg_markup(str(body.get("svg") or ""), style)
        name = str(body.get("name") or "Custom Icon").strip()[:32] or "Custom Icon"
        prompt = str(body.get("prompt") or "").strip()[:240]
        data_uri = "data:image/svg+xml;utf8," + urllib.parse.quote(svg, safe="")
        item = {
            "id": f"ci-{int(time.time() * 1000)}",
            "name": name,
            "prompt": prompt,
            "style": style,
            "svg": svg,
            "dataUri": data_uri,
            "createdAt": datetime.now().isoformat(),
        }
        icons = PAD_DATA.setdefault("custom_icons", [])
        icons.insert(0, item)
        PAD_DATA["custom_icons"] = icons[:80]
        save_config(PAD_DATA)
        return {"status": "success", "icon": item}
    except Exception as e:
        return JSONResponse(status_code=400, content={"error": str(e)})


@app.delete("/api/icons/custom/{icon_id}")
async def delete_custom_icon(icon_id: str):
    icons = PAD_DATA.get("custom_icons")
    if isinstance(icons, list):
        PAD_DATA["custom_icons"] = [i for i in icons if str(i.get("id")) != icon_id]
        save_config(PAD_DATA)
    return {"status": "success"}


# Add-on engine
_DEFAULT_ADDON_TEMPLATE = '''"""
Zandeck Starter Add-On Template
Rename (remove leading underscore, e.g. my_app.py), place in addons/, and click Reload Add-Ons.
"""

ADDON = {
    "id": "my_custom_app",
    "name": "My Custom App",
    "version": "1.0.0",
    "author": "You",
    "description": "Template showing custom actions, dynamic dropdowns, and live widgets.",
    "color": "#38bdf8",
    "icons": {
        "starter": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect x="6" y="6" width="20" height="20" rx="5" fill="rgba(56,189,248,0.16)" stroke="#38bdf8" stroke-width="2.2"/><path d="M16 10v12M10 16h12" stroke="#f3e5d8" stroke-width="2.2" stroke-linecap="round"/></svg>',
    },
    "actions": [
        {
            "id": "say_hello",
            "label": "Hello App",
            "description": "Example action with text and dropdown fields.",
            "icon": "starter",
            "fields": [
                {"name": "target", "label": "Target", "type": "text", "default": "World"},
                {"name": "choice", "label": "Example Dropdown", "type": "dynamic_select", "source": "items", "default": "alpha"},
            ],
        }
    ],
    "widgets": [
        {
            "id": "status_badge",
            "label": "App Status",
            "description": "Example live widget refreshed every 5s.",
            "icon": "starter",
            "interval": 5,
            "fields": [{"name": "tag", "label": "Subtitle", "type": "text", "default": "Online"}],
        }
    ],
}


def get_options(source: str) -> list:
    if source == "items":
        return [{"value": "alpha", "label": "Option Alpha"}, {"value": "beta", "label": "Option Beta"}]
    return []


def execute(action_id: str, params: dict, ctx: dict):
    ctx["log"](f"[My Custom App] {action_id}: {params}")


def poll_widget(widget_id: str, params: dict, ctx: dict) -> str:
    return f"Ready\\n{str(params.get('tag') or 'Online')[:12]}"
'''


def _get_disabled_addons() -> set:
    raw = PAD_DATA.get("settings", {}).get("disabled_addons", [])
    return set(str(x) for x in raw) if isinstance(raw, list) else set()


def _sanitize_addon_svg(raw_svg: str) -> str:
    """Allow safe vector markup with add-on brand colors while stripping scripts/handlers."""
    text = str(raw_svg or "").strip()
    if "<svg" not in text.lower():
        return ""
    text = re.sub(r"<\s*(script|foreignObject|iframe|object|embed|style)[^>]*>[\s\S]*?<\s*/\s*\1\s*>", "", text, flags=re.I)
    text = re.sub(r"<\s*(script|foreignObject|iframe|object|embed|image)[^>]*/?\s*>", "", text, flags=re.I)
    text = re.sub(r"\son[a-z]+\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)", "", text, flags=re.I)
    text = re.sub(r"(?:xlink:)?href\s*=\s*(\"[^\"]*\"|'[^']*')", "", text, flags=re.I)
    text = re.sub(r"javascript\s*:", "", text, flags=re.I)
    return text if "<svg" in text.lower() and "</svg>" in text.lower() else ""


def _safe_open_url(url: str):
    clean = str(url or "").strip()
    if clean.startswith(("http://", "https://")):
        webbrowser.open(clean)


_ws_hold_tasks = {}


def _sanitize_addon_image_uri(raw_uri: str) -> str:
    """Allow safe raster base64 data URIs or sanitized inline SVG data URIs."""
    uri = str(raw_uri or "").strip()
    if not uri or len(uri) > 450000:
        return ""
    if re.match(r"^data:image/(png|jpeg|jpg|webp);base64,[A-Za-z0-9+/=]+$", uri):
        return uri
    if uri.startswith("data:image/svg+xml;utf8,"):
        decoded = urllib.parse.unquote(uri[len("data:image/svg+xml;utf8,"):])
        clean = _sanitize_addon_svg(decoded)
        return ("data:image/svg+xml;utf8," + urllib.parse.quote(clean, safe="")) if clean else ""
    return ""


def _get_addon_data_dir(addon_id: str) -> str:
    """Keep per-addon persistent storage inside addons/.data/<addon_id>/."""
    aid = str(addon_id or "").strip().lower()
    if not _SAFE_ADDON_ID_RE.match(aid):
        return ""
    root = os.path.realpath(os.path.join(DATA_DIR, "addons", ".data"))
    os.makedirs(root, exist_ok=True)
    target = os.path.realpath(os.path.join(root, aid))
    if not target.startswith(root + os.sep):
        return ""
    os.makedirs(target, exist_ok=True)
    return target


def _is_slot_repeatable(cmd: dict) -> bool:
    if not isinstance(cmd, dict):
        return False
    if cmd.get("action") != "addon":
        return False
    args = cmd.get("args") or []
    if len(args) < 2:
        return False
    a_entry = LOADED_ADDONS.get(str(args[0] or ""))
    if not a_entry:
        return False
    act_id = str(args[1] or "")
    for a in a_entry["manifest"].get("actions", []):
        if a.get("id") == act_id:
            return bool(a.get("repeatable"))
    return False


def _build_addon_ctx(slot_id=None, profile_name=None, addon_id=None, segment=None) -> dict:
    prof = profile_name or PAD_DATA.get("active_profile", "Default Profile")

    def _set_slot_label(sid, text):
        slot_obj = PAD_DATA.get("profiles", {}).get(prof, {}).get(str(sid))
        if isinstance(slot_obj, dict):
            slot_obj["label"] = str(text)
            if main_event_loop:
                asyncio.run_coroutine_threadsafe(broadcast_state(), main_event_loop)

    def _set_slot_color(sid, color):
        slot_obj = PAD_DATA.get("profiles", {}).get(prof, {}).get(str(sid))
        c = str(color or "").strip()
        if isinstance(slot_obj, dict) and (c == "" or re.match(r"^#[0-9a-fA-F]{6}$", c)):
            slot_obj["color"] = c
            if main_event_loop:
                asyncio.run_coroutine_threadsafe(broadcast_state(), main_event_loop)

    def _set_slot_image(sid, uri):
        slot_obj = PAD_DATA.get("profiles", {}).get(prof, {}).get(str(sid))
        if isinstance(slot_obj, dict):
            safe = _sanitize_addon_image_uri(uri) if uri else ""
            slot_obj["image"] = safe
            if main_event_loop:
                asyncio.run_coroutine_threadsafe(broadcast_state(), main_event_loop)

    def _set_slot_bg(sid, bg_uri, opacity=None):
        slot_obj = PAD_DATA.get("profiles", {}).get(prof, {}).get(str(sid))
        if isinstance(slot_obj, dict):
            safe_bg = _sanitize_addon_image_uri(bg_uri) if bg_uri else ""
            if safe_bg:
                slot_obj["bg_image"] = safe_bg
            else:
                slot_obj.pop("bg_image", None)
            if opacity is not None:
                try:
                    slot_obj["bg_opacity"] = max(0, min(100, int(opacity)))
                except (TypeError, ValueError):
                    pass
            save_config(PAD_DATA)
            if main_event_loop:
                asyncio.run_coroutine_threadsafe(broadcast_state(), main_event_loop)

    def _get_settings():
        return dict(PAD_DATA.get("settings") or {})

    def _update_settings(patch: dict):
        if not isinstance(patch, dict):
            return
        st = PAD_DATA.setdefault("settings", {})
        changed = False
        if "deck_wallpaper" in patch:
            raw_wp = str(patch.get("deck_wallpaper") or "").strip()
            st["deck_wallpaper"] = _sanitize_addon_image_uri(raw_wp) if raw_wp else ""
            changed = True
        if "button_opacity" in patch:
            try:
                st["button_opacity"] = max(0, min(100, int(patch["button_opacity"])))
                changed = True
            except (TypeError, ValueError):
                pass
        if "button_blur" in patch:
            try:
                st["button_blur"] = max(0, min(20, int(patch["button_blur"])))
                changed = True
            except (TypeError, ValueError):
                pass
        if changed:
            save_config(PAD_DATA)
            if main_event_loop:
                asyncio.run_coroutine_threadsafe(broadcast_settings(), main_event_loop)

    theme_id = str(PAD_DATA.get("settings", {}).get("theme") or "espresso")
    theme_palette = dict(esp32_bridge.ZANDECK_THEMES.get(theme_id, esp32_bridge.ZANDECK_THEMES["espresso"]))
    return {
        "log": lambda msg: print(str(msg)),
        "set_clipboard": _set_clipboard_text,
        "open_url": _safe_open_url,
        "slot_id": str(slot_id) if slot_id is not None else "",
        "segment": segment,
        "profile_name": prof,
        "theme_id": theme_id,
        "theme": theme_palette,
        "data_dir": _get_addon_data_dir(addon_id) if addon_id else "",
        "set_slot_label": _set_slot_label,
        "set_slot_color": _set_slot_color,
        "set_slot_image": _set_slot_image,
        "set_slot_bg": _set_slot_bg,
        "get_settings": _get_settings,
        "update_settings": _update_settings,
    }


def _normalize_addon_fields(fields) -> list:
    out = []
    if not isinstance(fields, list):
        return out
    for f in fields:
        if not isinstance(f, dict) or not f.get("name"):
            continue
        ftype = str(f.get("type") or "text")
        if ftype not in ("text", "number", "select", "dynamic_select", "checkbox"):
            ftype = "text"
        item = {
            "name": str(f["name"])[:48],
            "label": str(f.get("label") or f["name"])[:64],
            "type": ftype,
            "default": f.get("default", "" if ftype != "checkbox" else False),
            "placeholder": str(f.get("placeholder") or "")[:120],
        }
        if ftype == "number":
            if f.get("min") is not None:
                item["min"] = f["min"]
            if f.get("max") is not None:
                item["max"] = f["max"]
        if ftype == "select" and isinstance(f.get("options"), list):
            item["options"] = [
                {"value": str(o.get("value", "")), "label": str(o.get("label", o.get("value", "")))}
                for o in f["options"]
                if isinstance(o, dict)
            ]
        if ftype == "dynamic_select":
            item["source"] = str(f.get("source") or "")[:64]
        out.append(item)
    return out


def load_addons():
    """Discover and hot-load all *.py add-ons from ADDONS_DIR (skipping _*.py)."""
    os.makedirs(ADDONS_DIR, exist_ok=True)
    new_loaded = {}
    new_errors = []

    try:
        entries = sorted(os.listdir(ADDONS_DIR))
    except Exception as e:
        entries = []
        new_errors.append({"file": "addons/", "error": str(e)})

    for fname in entries:
        if not fname.endswith(".py") or fname.startswith("_") or fname.startswith("."):
            continue
        fpath = os.path.realpath(os.path.join(ADDONS_DIR, fname))
        if not fpath.startswith(os.path.realpath(ADDONS_DIR) + os.sep):
            continue
        try:
            stem = os.path.splitext(fname)[0]
            mod_name = f"zandeck_addon_{stem}_{int(time.time() * 1000)}"
            spec = importlib.util.spec_from_file_location(mod_name, fpath)
            if not spec or not spec.loader:
                raise RuntimeError("Could not create Python module spec")
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)

            manifest = getattr(mod, "ADDON", None)
            if not isinstance(manifest, dict):
                raise ValueError("Missing ADDON = {...} manifest dictionary")
            addon_id = str(manifest.get("id") or "").strip().lower()
            if not _SAFE_ADDON_ID_RE.match(addon_id):
                raise ValueError("ADDON['id'] must be lowercase letters, numbers, and underscores")

            icon_uris = {}
            raw_icons = manifest.get("icons")
            if isinstance(raw_icons, dict):
                for ik, raw_svg in raw_icons.items():
                    clean_svg = _sanitize_addon_svg(raw_svg)
                    if clean_svg:
                        icon_uris[str(ik)] = "data:image/svg+xml;utf8," + urllib.parse.quote(clean_svg, safe="")

            actions = []
            for a in (manifest.get("actions") or []):
                if not isinstance(a, dict) or not a.get("id"):
                    continue
                actions.append({
                    "id": str(a["id"])[:48],
                    "label": str(a.get("label") or a["id"])[:40],
                    "description": str(a.get("description") or "")[:240],
                    "icon": str(a.get("icon") or ""),
                    "repeatable": bool(a.get("repeatable", False)),
                    "fields": _normalize_addon_fields(a.get("fields")),
                })

            widgets = []
            for w in (manifest.get("widgets") or []):
                if not isinstance(w, dict) or not w.get("id"):
                    continue
                widgets.append({
                    "id": str(w["id"])[:48],
                    "label": str(w.get("label") or w["id"])[:40],
                    "description": str(w.get("description") or "")[:240],
                    "icon": str(w.get("icon") or ""),
                    "interval": max(2, min(3600, int(w.get("interval") or 5))),
                    "fields": _normalize_addon_fields(w.get("fields")),
                })

            setup_sections = []
            for sec in (manifest.get("setup") or []):
                if not isinstance(sec, dict) or not sec.get("id"):
                    continue
                btns = []
                for b in (sec.get("buttons") or []):
                    if not isinstance(b, dict) or not b.get("id"):
                        continue
                    btns.append({
                        "id": str(b["id"])[:48],
                        "label": str(b.get("label") or b["id"])[:40],
                        "variant": str(b.get("variant") or "secondary")[:16],
                    })
                setup_sections.append({
                    "id": str(sec["id"])[:48],
                    "title": str(sec.get("title") or sec["id"])[:64],
                    "description": str(sec.get("description") or "")[:320],
                    "fields": _normalize_addon_fields(sec.get("fields")),
                    "buttons": btns,
                })

            example_boards = []
            raw_boards = manifest.get("example_boards")
            if isinstance(raw_boards, list):
                for b in raw_boards[:6]:
                    if not isinstance(b, dict) or not isinstance(b.get("slots"), dict):
                        continue
                    bid = str(b.get("id") or "").strip()[:48]
                    bname = str(b.get("name") or bid or f"{manifest.get('name', addon_id)} Starter").strip()[:64]
                    if not bid:
                        bid = re.sub(r"[^a-z0-9_]+", "_", bname.lower()).strip("_")[:48] or "starter"
                    bdesc = str(b.get("description") or "")[:180]
                    clean_slots = {}
                    for raw_sid, raw_slot in b["slots"].items():
                        sid_str = str(raw_sid).strip()
                        if not sid_str.isdigit() or not (1 <= int(sid_str) <= 15) or not isinstance(raw_slot, dict):
                            continue
                        act = str(raw_slot.get("action") or "").strip()
                        slot_args = raw_slot.get("args") if isinstance(raw_slot.get("args"), list) else []
                        if not act and raw_slot.get("type"):
                            stype = str(raw_slot.get("type") or "").strip()
                            sdata = raw_slot.get("data") if isinstance(raw_slot.get("data"), dict) else {}
                            if stype == "addon":
                                act = "addon"
                                slot_args = [
                                    str(sdata.get("addon_id") or addon_id),
                                    str(sdata.get("action_id") or ""),
                                    sdata.get("params") if isinstance(sdata.get("params"), dict) else {},
                                ]
                            elif stype == "addon_widget":
                                act = "widget"
                                waid = str(sdata.get("addon_id") or addon_id)
                                wid = str(sdata.get("widget_id") or "")
                                slot_args = [
                                    f"addon:{waid}:{wid}",
                                    sdata.get("params") if isinstance(sdata.get("params"), dict) else {},
                                ]
                            elif stype == "switch_profile":
                                act = "switch_profile"
                                slot_args = [str(sdata.get("profile_id") or "_next")]
                            else:
                                act = stype
                        if not act:
                            continue
                        col = str(raw_slot.get("color") or "").strip()
                        if col and not re.match(r"^#[0-9a-fA-F]{6}$", col):
                            col = ""
                        slot_out = {
                            "label": str(raw_slot.get("label") or "")[:60],
                            "action": act[:48],
                            "args": slot_args,
                            "color": col,
                        }
                        icon_ref = str(raw_slot.get("icon") or "").strip()
                        if icon_ref and icon_ref in icon_uris:
                            slot_out["image"] = icon_uris[icon_ref]
                            slot_out["iconKey"] = ""
                        elif raw_slot.get("image"):
                            slot_out["image"] = _sanitize_addon_image_uri(raw_slot["image"])
                            slot_out["iconKey"] = ""
                        elif raw_slot.get("iconKey"):
                            slot_out["iconKey"] = str(raw_slot["iconKey"])[:32]
                        elif icon_ref:
                            slot_out["iconKey"] = icon_ref[:32]
                        if raw_slot.get("col_span"):
                            try:
                                sid_int = int(sid_str)
                                max_sp = 5 - ((sid_int - 1) % 5)
                                sp_val = max(1, min(max_sp, int(raw_slot["col_span"])))
                                if sp_val > 1:
                                    slot_out["col_span"] = sp_val
                            except (TypeError, ValueError):
                                pass
                        clean_slots[sid_str] = slot_out
                    if clean_slots:
                        example_boards.append({
                            "id": bid,
                            "name": bname,
                            "description": bdesc,
                            "slots": clean_slots,
                        })

            clean_manifest = {
                "id": addon_id,
                "name": str(manifest.get("name") or addon_id)[:48],
                "version": str(manifest.get("version") or "1.0.0")[:24],
                "author": str(manifest.get("author") or "Community")[:48],
                "description": str(manifest.get("description") or "")[:320],
                "color": str(manifest.get("color") or "")[:16],
                "actions": actions,
                "widgets": widgets,
                "setup": setup_sections,
                "example_boards": example_boards,
            }
            new_loaded[addon_id] = {
                "manifest": clean_manifest,
                "module": mod,
                "file": fname,
                "icon_uris": icon_uris,
            }
            print(f"[Add-Ons] Loaded '{clean_manifest['name']}' v{clean_manifest['version']} ({fname})")
        except Exception as e:
            print(f"[Add-Ons] Failed to load {fname}: {e}")
            new_errors.append({"file": fname, "error": str(e)})

    with _ADDONS_LOCK:
        for old_entry in LOADED_ADDONS.values():
            unload_fn = getattr(old_entry["module"], "on_unload", None)
            if callable(unload_fn):
                try:
                    unload_fn()
                except Exception:
                    pass
        LOADED_ADDONS.clear()
        LOADED_ADDONS.update(new_loaded)
        ADDON_ERRORS.clear()
        ADDON_ERRORS.extend(new_errors)
        _addon_widget_last_poll.clear()

    for addon_id, entry in list(new_loaded.items()):
        init_fn = getattr(entry["module"], "on_load", None)
        if callable(init_fn):
            try:
                init_fn(_build_addon_ctx(addon_id=addon_id))
            except Exception as ie:
                print(f"[Add-Ons] on_load('{addon_id}') warning: {ie}")


def _resolve_addon_dynamic_options(entry: dict) -> dict:
    mod = entry["module"]
    get_opts_fn = getattr(mod, "get_options", None)
    if not callable(get_opts_fn):
        return {}
    sources = set()
    for item in entry["manifest"].get("actions", []) + entry["manifest"].get("widgets", []) + entry["manifest"].get("setup", []):
        for f in item.get("fields", []):
            if f.get("type") == "dynamic_select" and f.get("source"):
                sources.add(f["source"])
    resolved = {}
    for src in sources:
        try:
            raw = get_opts_fn(src)
            if isinstance(raw, list):
                resolved[src] = [
                    {"value": str(o.get("value", "")), "label": str(o.get("label", o.get("value", "")))}
                    for o in raw
                    if isinstance(o, dict)
                ]
        except Exception as e:
            print(f"[Add-On:{entry['manifest']['id']}] get_options('{src}') error: {e}")
            resolved[src] = []
    return resolved


def serialize_addons() -> dict:
    disabled = _get_disabled_addons()
    items = []
    with _ADDONS_LOCK:
        snapshot = list(LOADED_ADDONS.values())
        errs = list(ADDON_ERRORS)
    for entry in snapshot:
        m = entry["manifest"]
        aid = m["id"]
        items.append({
            **m,
            "file": entry["file"],
            "enabled": aid not in disabled,
            "icons": entry["icon_uris"],
            "dynamic_options": _resolve_addon_dynamic_options(entry),
        })
    return {"addons": items, "errors": errs, "addons_dir": ADDONS_DIR}


async def broadcast_addons_updated():
    payload = {"type": "addons_updated", **await asyncio.to_thread(serialize_addons)}
    for conn in list(active_connections):
        try:
            await conn.send_json(payload)
        except Exception:
            pass


@app.get("/api/addons")
async def api_list_addons():
    return await asyncio.to_thread(serialize_addons)


@app.post("/api/addons/reload")
async def api_reload_addons():
    await asyncio.to_thread(load_addons)
    await broadcast_addons_updated()
    return await asyncio.to_thread(serialize_addons)


@app.post("/api/addons/toggle")
async def api_toggle_addon(request: Request):
    body = await request.json()
    aid = str(body.get("id") or "").strip().lower()
    enabled = bool(body.get("enabled", True))
    if not _SAFE_ADDON_ID_RE.match(aid):
        return JSONResponse(status_code=400, content={"error": "Invalid add-on ID"})
    disabled = _get_disabled_addons()
    if enabled:
        disabled.discard(aid)
    else:
        disabled.add(aid)
    PAD_DATA.setdefault("settings", {})["disabled_addons"] = sorted(disabled)
    save_config(PAD_DATA)
    await broadcast_addons_updated()
    return await asyncio.to_thread(serialize_addons)


@app.post("/api/addons/install")
async def api_install_addon(request: Request):
    ct = (request.headers.get("content-type") or "").lower()
    filename = ""
    raw_bytes = b""
    if "multipart/form-data" in ct:
        form = await request.form()
        up = form.get("file")
        if not up or not hasattr(up, "read"):
            return JSONResponse(status_code=400, content={"error": "No .py add-on file provided"})
        filename = os.path.basename(str(getattr(up, "filename", "") or "")).lower()
        raw_bytes = await up.read()
    else:
        body = await request.json()
        filename = os.path.basename(str(body.get("filename") or "")).lower()
        raw_bytes = str(body.get("code") or "").encode("utf-8")

    if not _SAFE_ADDON_FILE_RE.match(filename):
        return JSONResponse(
            status_code=400,
            content={"error": "Filename must be lowercase letters, numbers, or underscores ending in .py (e.g. modrinth.py)."},
        )
    if len(raw_bytes) == 0 or len(raw_bytes) > 262144:
        return JSONResponse(status_code=400, content={"error": "Add-on file must be between 1 byte and 256 KB."})

    os.makedirs(ADDONS_DIR, exist_ok=True)
    base_real = os.path.realpath(ADDONS_DIR)
    dest = os.path.realpath(os.path.join(base_real, filename))
    if not dest.startswith(base_real + os.sep):
        return JSONResponse(status_code=400, content={"error": "Invalid destination path"})

    with open(dest, "wb") as f:
        f.write(raw_bytes)

    await asyncio.to_thread(load_addons)
    await broadcast_addons_updated()
    return await asyncio.to_thread(serialize_addons)


@app.delete("/api/addons/{addon_id}")
async def api_delete_addon(addon_id: str):
    aid = addon_id.strip().lower()
    if not _SAFE_ADDON_ID_RE.match(aid):
        return JSONResponse(status_code=400, content={"error": "Invalid add-on ID"})
    entry = LOADED_ADDONS.get(aid)
    fname = entry["file"] if entry else f"{aid}.py"
    if not _SAFE_ADDON_FILE_RE.match(fname):
        return JSONResponse(status_code=400, content={"error": "Invalid add-on filename"})
    base_real = os.path.realpath(ADDONS_DIR)
    target = os.path.realpath(os.path.join(base_real, fname))
    if not target.startswith(base_real + os.sep):
        return JSONResponse(status_code=400, content={"error": "Invalid add-on path"})
    if os.path.isfile(target):
        os.remove(target)
    disabled = _get_disabled_addons()
    disabled.discard(aid)
    PAD_DATA.setdefault("settings", {})["disabled_addons"] = sorted(disabled)
    save_config(PAD_DATA)
    await asyncio.to_thread(load_addons)
    await broadcast_addons_updated()
    return await asyncio.to_thread(serialize_addons)


@app.get("/api/addons/{addon_id}/options/{source}")
async def api_addon_options(addon_id: str, source: str):
    aid = addon_id.strip().lower()
    entry = LOADED_ADDONS.get(aid)
    if not entry:
        return JSONResponse(status_code=404, content={"error": "Add-on not found", "options": []})
    fn = getattr(entry["module"], "get_options", None)
    if not callable(fn):
        return {"options": []}
    try:
        opts = await asyncio.to_thread(fn, source[:64])
        clean = [
            {"value": str(o.get("value", "")), "label": str(o.get("label", o.get("value", "")))}
            for o in (opts if isinstance(opts, list) else [])
            if isinstance(o, dict)
        ]
        return {"options": clean}
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e), "options": []})


@app.post("/api/addons/{addon_id}/command")
async def api_addon_command(addon_id: str, request: Request):
    aid = addon_id.strip().lower()
    if not _SAFE_ADDON_ID_RE.match(aid):
        return JSONResponse(status_code=400, content={"ok": False, "message": "Invalid add-on ID"})
    entry = LOADED_ADDONS.get(aid)
    if not entry:
        return JSONResponse(status_code=404, content={"ok": False, "message": "Add-on not found"})
    fn = getattr(entry["module"], "handle_command", None)
    if not callable(fn):
        return JSONResponse(status_code=400, content={"ok": False, "message": "This add-on does not define setup commands"})
    body = await request.json()
    command_id = str(body.get("command") or "").strip().lower()
    if not _SAFE_ADDON_ID_RE.match(command_id):
        return JSONResponse(status_code=400, content={"ok": False, "message": "Invalid command name"})
    payload = body.get("payload") if isinstance(body.get("payload"), dict) else {}
    try:
        res = await asyncio.to_thread(fn, command_id, payload, _build_addon_ctx(addon_id=aid))
        if not isinstance(res, dict):
            res = {"ok": True, "message": str(res or "Done")}
        if res.get("refresh_options", True):
            await broadcast_addons_updated()
        return {
            "ok": bool(res.get("ok", True)),
            "message": str(res.get("message") or ""),
            "addons": (await asyncio.to_thread(serialize_addons))["addons"],
        }
    except Exception as e:
        return JSONResponse(status_code=500, content={"ok": False, "message": str(e)})


@app.get("/api/addons/template")
async def api_addon_template():
    tpl_path = os.path.join(ADDONS_DIR, "_addon_template.py")
    if not os.path.isfile(tpl_path):
        tpl_path = os.path.join(BASE_DIR, "addons", "_addon_template.py")
    if os.path.isfile(tpl_path):
        return FileResponse(
            tpl_path,
            filename="zandeck_addon_template.py",
            media_type="text/x-python",
            headers={"Content-Disposition": 'attachment; filename="zandeck_addon_template.py"'},
        )
    return PlainTextResponse(
        _DEFAULT_ADDON_TEMPLATE,
        media_type="text/x-python",
        headers={"Content-Disposition": 'attachment; filename="zandeck_addon_template.py"'},
    )


# ESP32 firmware flasher & hardware control API
def _flasher_log_cb(line: str):
    if main_event_loop and main_event_loop.is_running():
        asyncio.run_coroutine_threadsafe(broadcast_flasher_event("flasher_log", line), main_event_loop)


def _flasher_status_cb(status_obj: dict):
    if main_event_loop and main_event_loop.is_running():
        asyncio.run_coroutine_threadsafe(broadcast_flasher_event("flasher_status", status_obj), main_event_loop)


def _flasher_disconnect_cb():
    _disconnect_serial_sync()
    if main_event_loop and main_event_loop.is_running():
        asyncio.run_coroutine_threadsafe(broadcast_serial_status("disconnected"), main_event_loop)


def _flasher_reconnect_cb(port: str):
    ok, _ = _connect_serial_sync(port, esp32_bridge.ESP32_SERIAL_BAUD)
    if ok and main_event_loop and main_event_loop.is_running():
        asyncio.run_coroutine_threadsafe(broadcast_serial_status("connected", port=port), main_event_loop)
        main_event_loop.call_soon_threadsafe(schedule_esp32_sync, True)


_redact_for_diagnostics = server_bundles.redact_for_diagnostics
_ZANDECK_ASSET_EXTS = server_bundles.ZANDECK_ASSET_EXTS


def _build_diagnostics_zip_bytes() -> bytes:
    return server_bundles.build_diagnostics_zip_bytes(
        log_file=LOG_FILE,
        app_version=ZANDECK_APP_VERSION,
        latest_fw_version=LATEST_FW_VERSION,
        is_frozen=IS_FROZEN,
        com_ports=esp32_bridge.FlasherManager.list_sorted_com_ports(),
        devices=serialize_devices().get("devices", []),
        loaded_addons=sorted(LOADED_ADDONS.keys()),
        addon_errors=list(ADDON_ERRORS),
        pad_data=PAD_DATA,
    )


def _build_zandeck_bundle_bytes(profile_name: str) -> bytes | None:
    return server_bundles.build_zandeck_bundle_bytes(
        PAD_DATA.get("profiles") or {},
        PAD_DATA.get("settings") or {},
        profile_name,
        UPLOADS_DIR,
        ZANDECK_APP_VERSION,
    )


@app.get("/api/deck/export/{profile_name}")
async def api_deck_export(profile_name: str):
    raw = await asyncio.to_thread(_build_zandeck_bundle_bytes, profile_name)
    if raw is None:
        return JSONResponse(status_code=404, content={"ok": False, "message": "Deck not found."})
    safe_fn = re.sub(r"[^a-zA-Z0-9._-]+", "_", profile_name).strip("_")[:48] or "zandeck_layout"
    return StreamingResponse(
        io.BytesIO(raw),
        media_type="application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{safe_fn}.zandeck"'},
    )


@app.post("/api/deck/import")
async def api_deck_import(file: UploadFile = File(...)):
    raw = await file.read()
    if len(raw) < 22 or len(raw) > 15 * 1024 * 1024:
        return JSONResponse(status_code=400, content={"ok": False, "message": "Invalid .zandeck file size."})
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw), "r")
    except zipfile.BadZipFile:
        return JSONResponse(status_code=400, content={"ok": False, "message": "Not a valid .zandeck archive."})

    with zf:
        if "manifest.json" not in zf.namelist():
            return JSONResponse(status_code=400, content={"ok": False, "message": "Missing manifest.json inside .zandeck file."})
        try:
            manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        except Exception:
            return JSONResponse(status_code=400, content={"ok": False, "message": "Corrupt manifest.json inside .zandeck file."})
        if not isinstance(manifest, dict) or manifest.get("format") != "zandeck_deck_v1" or not isinstance(manifest.get("slots"), dict):
            return JSONResponse(status_code=400, content={"ok": False, "message": "Unsupported .zandeck format."})

        asset_map: dict[str, str] = {}
        os.makedirs(UPLOADS_DIR, exist_ok=True)
        for member in zf.namelist():
            if not member.startswith("assets/") or member.endswith("/"):
                continue
            base_fn = os.path.basename(member)
            ext = os.path.splitext(base_fn.lower())[1]
            if not base_fn or ext not in _ZANDECK_ASSET_EXTS:
                continue
            data_bytes = zf.read(member)
            if len(data_bytes) > 6 * 1024 * 1024:
                continue
            safe_stem = re.sub(r"[^a-zA-Z0-9_-]+", "_", os.path.splitext(base_fn)[0])[:40] or "asset"
            dest_fn = f"{safe_stem}_{secrets.token_hex(4)}{ext}"
            dest_path = os.path.realpath(os.path.join(UPLOADS_DIR, dest_fn))
            if dest_path.startswith(os.path.realpath(UPLOADS_DIR) + os.sep):
                with open(dest_path, "wb") as out_f:
                    out_f.write(data_bytes)
                asset_map[base_fn] = f"/uploads/{dest_fn}"

    profs = PAD_DATA.setdefault("profiles", {})
    raw_folders = manifest.get("folders") if isinstance(manifest.get("folders"), dict) else {}
    folder_remap: dict[str, str] = {}
    for old_fk in raw_folders:
        clean_stem = re.sub(r"[^a-zA-Z0-9_-]+", "_", str(old_fk).replace("__folder__", ""))[:32] or "folder"
        new_fk = f"__folder__{clean_stem}_{secrets.token_hex(3)}"
        folder_remap[str(old_fk)] = new_fk

    def _restore_slots(slots_in: dict) -> dict:
        out_slots = {}
        for sid, scfg in slots_in.items():
            sid_str = str(sid).strip()
            if not sid_str.isdigit() or not (1 <= int(sid_str) <= 24) or not isinstance(scfg, dict):
                continue
            s = copy.deepcopy(scfg)
            for k in ("image", "bg_image"):
                v = str(s.get(k) or "")
                if v.startswith("zandeck-asset://"):
                    fn = v[len("zandeck-asset://"):]
                    s[k] = asset_map.get(fn, "")
            if s.get("action") == "toggle" and isinstance(s.get("args"), list):
                for st in s["args"]:
                    if isinstance(st, dict):
                        tv = str(st.get("image") or "")
                        if tv.startswith("zandeck-asset://"):
                            st["image"] = asset_map.get(tv[len("zandeck-asset://"):], "")
            if s.get("action") == "open_folder" and isinstance(s.get("args"), list) and s["args"]:
                old_id = str(s["args"][0])
                old_key = old_id if old_id.startswith("__folder__") else f"__folder__{old_id}"
                if old_key in folder_remap:
                    s["args"][0] = folder_remap[old_key]
            out_slots[sid_str] = s
        return out_slots

    for old_fk, fslots in raw_folders.items():
        if isinstance(fslots, dict) and str(old_fk) in folder_remap:
            profs[folder_remap[str(old_fk)]] = _restore_slots(fslots)

    base_name = str(manifest.get("deck_name") or "Imported Deck").strip()[:48] or "Imported Deck"
    target_name = base_name
    idx = 2
    while target_name in profs:
        target_name = f"{base_name} ({idx})"
        idx += 1

    profs[target_name] = _restore_slots(manifest["slots"])
    _FOLDER_STACK.clear()
    PAD_DATA["active_profile"] = target_name
    _sync_active_device_snapshot()
    save_config(PAD_DATA)
    await broadcast_state()
    await broadcast_devices()
    return {"ok": True, "profile": target_name, "folders_imported": len(folder_remap), "assets_imported": len(asset_map)}


@app.get("/api/diagnostics/export")
async def api_diagnostics_export():
    ZANDECK_LOGGER.info("Exporting diagnostic bundle")
    raw = await asyncio.to_thread(_build_diagnostics_zip_bytes)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    return StreamingResponse(
        io.BytesIO(raw),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="zandeck_diagnostics_{ts}.zip"'},
    )


def _check_github_updates_sync(force: bool = False) -> dict:
    return server_bundles.check_github_updates_sync(
        app_version=ZANDECK_APP_VERSION,
        repo_slug=GITHUB_REPO_SLUG,
        force=force,
        sim_update=bool(not IS_FROZEN and _DEV_SIM_STATE.get("app_update")),
        logger=ZANDECK_LOGGER,
    )


@app.get("/api/system/running-apps")
async def api_system_running_apps():
    apps = await asyncio.to_thread(_list_running_window_apps)
    return {"apps": apps}


@app.get("/api/updates/check")
async def api_updates_check(force: int = 0):
    return await asyncio.to_thread(_check_github_updates_sync, bool(force))


def _load_raw_marketplace_registry(force: bool = False) -> tuple[dict, str]:
    return server_bundles.load_raw_marketplace_registry(
        repo_slug=GITHUB_REPO_SLUG,
        app_version=ZANDECK_APP_VERSION,
        base_dir=BASE_DIR,
        force=force,
    )


def _get_marketplace_payload_sync(force: bool = False) -> dict:
    return server_bundles.build_marketplace_payload(
        repo_slug=GITHUB_REPO_SLUG,
        app_version=ZANDECK_APP_VERSION,
        base_dir=BASE_DIR,
        loaded_addons=LOADED_ADDONS,
        force=force,
    )


@app.get("/api/marketplace/registry")
async def api_marketplace_registry(force: int = 0):
    return await asyncio.to_thread(_get_marketplace_payload_sync, bool(force))


@app.post("/api/marketplace/install")
async def api_marketplace_install(request: Request):
    body = await request.json()
    aid = str(body.get("id") or "").strip().lower()
    if not aid:
        return JSONResponse(status_code=400, content={"ok": False, "message": "Missing add-on id."})
    reg_data, _ = await asyncio.to_thread(_load_raw_marketplace_registry, False)
    target = None
    for item in reg_data.get("addons") or []:
        if isinstance(item, dict) and str(item.get("id") or "").strip().lower() == aid:
            target = item
            break
    if not target:
        return JSONResponse(status_code=404, content={"ok": False, "message": "Add-on not found in registry."})
    fn = os.path.basename(str(target.get("filename") or f"{aid}.py"))
    if not fn.endswith(".py") or fn.startswith("_"):
        return JSONResponse(status_code=400, content={"ok": False, "message": "Invalid add-on filename."})
    dl_url = str(target.get("download_url") or "").strip()
    raw_bytes = None
    if dl_url.startswith("https://raw.githubusercontent.com/"):
        try:
            r = await asyncio.to_thread(
                requests.get,
                dl_url,
                headers={"User-Agent": f"ZandeckStudio/{ZANDECK_APP_VERSION}"},
                timeout=8.0,
            )
            if r.status_code == 200 and r.content:
                raw_bytes = r.content
        except Exception:
            pass
    if raw_bytes is None:
        local_fallback = os.path.join(BASE_DIR, "addons", fn)
        if os.path.isfile(local_fallback):
            with open(local_fallback, "rb") as f:
                raw_bytes = f.read()
    if not raw_bytes or len(raw_bytes) > 512 * 1024:
        return JSONResponse(status_code=502, content={"ok": False, "message": "Could not download add-on file."})
    try:
        src_text = raw_bytes.decode("utf-8")
        compile(src_text, fn, "exec")
        if "ADDON" not in src_text:
            raise ValueError("Missing ADDON manifest")
    except Exception as exc:
        return JSONResponse(status_code=400, content={"ok": False, "message": f"Invalid add-on file: {exc}"})
    os.makedirs(ADDONS_DIR, exist_ok=True)
    dest_path = os.path.realpath(os.path.join(ADDONS_DIR, fn))
    if not dest_path.startswith(os.path.realpath(ADDONS_DIR) + os.sep):
        return JSONResponse(status_code=400, content={"ok": False, "message": "Invalid destination path."})
    with open(dest_path, "wb") as out_f:
        out_f.write(raw_bytes)
    await asyncio.to_thread(load_addons)
    await broadcast_addons_updated()
    return {
        "ok": True,
        "id": aid,
        "version": str(target.get("version") or "1.0.0"),
        "message": f"Installed {target.get('name', aid)} v{target.get('version', '1.0.0')}",
    }


@app.get("/api/dev/info")
async def api_dev_info():
    if IS_FROZEN:
        return JSONResponse(status_code=404, content={"detail": "Not Found"})
    return {
        "dev_mode": True,
        "data_dir": DATA_DIR,
        "base_dir": BASE_DIR,
        "sim": dict(_DEV_SIM_STATE),
    }


@app.post("/api/dev/action")
async def api_dev_action(request: Request):
    if IS_FROZEN:
        return JSONResponse(status_code=404, content={"detail": "Not Found"})
    body = await request.json()
    act = str(body.get("action") or "").strip()
    if act == "open_appdata":
        if os.name == "nt":
            os.startfile(DATA_DIR)
        return {"ok": True, "message": f"Opened {DATA_DIR}"}
    if act == "open_installer_ui":
        script = os.path.join(BASE_DIR, "installer_ui.py")
        if not os.path.isfile(script):
            return JSONResponse(status_code=404, content={"ok": False, "message": "installer_ui.py not found"})
        subprocess.Popen([sys.executable, script], cwd=BASE_DIR, stdin=subprocess.DEVNULL)
        return {"ok": True, "message": "Launched installer UI preview"}
    if act == "open_uninstaller_ui":
        script = os.path.join(BASE_DIR, "uninstaller_ui.py")
        if not os.path.isfile(script):
            return JSONResponse(status_code=404, content={"ok": False, "message": "uninstaller_ui.py not found"})
        subprocess.Popen([sys.executable, script], cwd=BASE_DIR, stdin=subprocess.DEVNULL)
        return {"ok": True, "message": "Launched uninstaller UI preview"}
    if act == "write_test_log":
        ZANDECK_LOGGER.warning("Dev sandbox test warning entry")
        ZANDECK_LOGGER.error("Dev sandbox test error entry")
        return {"ok": True, "message": "Wrote test entries to zandeck.log"}
    if act == "toggle_sim_fw_update":
        _DEV_SIM_STATE["fw_update"] = not _DEV_SIM_STATE["fw_update"]
        await broadcast_devices()
        return {"ok": True, "sim": dict(_DEV_SIM_STATE), "message": f"Simulated firmware update: {'ON' if _DEV_SIM_STATE['fw_update'] else 'OFF'}"}
    if act == "toggle_sim_app_update":
        _DEV_SIM_STATE["app_update"] = not _DEV_SIM_STATE["app_update"]
        server_bundles.clear_update_cache()
        return {"ok": True, "sim": dict(_DEV_SIM_STATE), "message": f"Simulated app update: {'ON' if _DEV_SIM_STATE['app_update'] else 'OFF'}"}
    return JSONResponse(status_code=400, content={"ok": False, "message": "Unknown dev action"})


@app.get("/api/devices")
async def api_devices_list():
    return serialize_devices()


@app.post("/api/devices/select")
async def api_devices_select(request: Request):
    body = await request.json()
    did = str(body.get("device_id") or "").strip()
    devices = PAD_DATA.get("devices") or {}
    if did not in devices:
        return JSONResponse(status_code=404, content={"ok": False, "message": "Device not found."})
    _sync_active_device_snapshot()
    _FOLDER_STACK.clear()
    PAD_DATA["active_device_id"] = did
    dev = devices[did]
    if not isinstance(dev.get("profiles"), dict) or not dev["profiles"]:
        dev["profiles"] = {"Default Profile": {}}
    if dev.get("active_profile") not in dev["profiles"]:
        dev["active_profile"] = next(iter(dev["profiles"].keys()))
    PAD_DATA["profiles"] = dev["profiles"]
    PAD_DATA["active_profile"] = dev["active_profile"]
    st = PAD_DATA.setdefault("settings", {})
    st["brightness"] = int(dev.get("brightness", 100))
    st["esp32_rotation"] = int(dev.get("rotation", 1))
    st["grid_cols"] = max(2, min(6, int(dev.get("grid_cols", 5))))
    st["grid_rows"] = max(2, min(4, int(dev.get("grid_rows", 3))))
    st["deck_wallpaper"] = str(dev.get("deck_wallpaper") or "")
    st["button_opacity"] = max(0, min(100, int(dev.get("button_opacity", 100))))
    st["button_blur"] = max(0, min(20, int(dev.get("button_blur", 0))))
    save_config(PAD_DATA)
    await broadcast_state()
    await broadcast_settings()
    await broadcast_devices()
    return {"ok": True, **serialize_devices()}


@app.post("/api/devices/add")
async def api_devices_add(request: Request):
    body = await request.json()
    name = str(body.get("name") or "").strip()[:48] or f"Zandeck Pad {len(PAD_DATA.get('devices') or {}) + 1}"
    model = str(body.get("model") or "rp2040-zero").strip()
    if model not in esp32_bridge.BOARD_DEFS:
        model = "rp2040-zero"
    port = str(body.get("port") or "").strip()
    devices = PAD_DATA.setdefault("devices", {})
    did = f"dev_{int(time.time() * 1000) % 1000000}_{len(devices) + 1}"
    devices[did] = {
        "id": did,
        "name": name,
        "model": model,
        "port": port,
        "brightness": 100,
        "rotation": 1,
        "deck_wallpaper": "",
        "button_opacity": 100,
        "button_blur": 0,
        "profiles": {"Default Profile": {}},
        "active_profile": "Default Profile",
    }
    save_config(PAD_DATA)
    await broadcast_devices()
    return {"ok": True, "device_id": did, **serialize_devices()}


@app.post("/api/devices/{device_id}/update")
async def api_devices_update(device_id: str, request: Request):
    devices = PAD_DATA.get("devices") or {}
    dev = devices.get(device_id)
    if not isinstance(dev, dict):
        return JSONResponse(status_code=404, content={"ok": False, "message": "Device not found."})
    body = await request.json()
    if "name" in body:
        new_name = str(body.get("name") or "").strip()[:48]
        if new_name:
            dev["name"] = new_name
    if "model" in body:
        m = str(body.get("model") or "").strip()
        if m in esp32_bridge.BOARD_DEFS:
            dev["model"] = m
    if "port" in body:
        dev["port"] = str(body.get("port") or "").strip()[:32]
    if "brightness" in body:
        try:
            br = max(10, min(100, int(body["brightness"])))
            dev["brightness"] = br
            if device_id == PAD_DATA.get("active_device_id"):
                PAD_DATA.setdefault("settings", {})["brightness"] = br
                await broadcast_settings()
        except (TypeError, ValueError):
            pass
    if "rotation" in body:
        try:
            rot = 3 if int(body["rotation"]) == 3 else 1
            dev["rotation"] = rot
            if device_id == PAD_DATA.get("active_device_id"):
                PAD_DATA.setdefault("settings", {})["esp32_rotation"] = rot
            target_ser = None
            with _DEVICE_CONNS_LOCK:
                c = DEVICE_CONNS.get(device_id)
                if c and c.get("ser") and getattr(c["ser"], "is_open", False):
                    target_ser = c["ser"]
            if target_ser is None and device_id == PAD_DATA.get("active_device_id") and active_serial and active_serial.is_open:
                target_ser = active_serial
            if target_ser:
                await asyncio.to_thread(ESP32_SYNC.send_command, target_ser, {"t": "rot", "v": rot})
        except (TypeError, ValueError):
            pass
    if "grid_cols" in body or "grid_rows" in body:
        try:
            gc = max(2, min(6, int(body.get("grid_cols", dev.get("grid_cols", 5)))))
            gr = max(2, min(4, int(body.get("grid_rows", dev.get("grid_rows", 3)))))
            dev["grid_cols"] = gc
            dev["grid_rows"] = gr
            if device_id == PAD_DATA.get("active_device_id"):
                st = PAD_DATA.setdefault("settings", {})
                st["grid_cols"] = gc
                st["grid_rows"] = gr
                await broadcast_settings()
        except (TypeError, ValueError):
            pass
    save_config(PAD_DATA)
    schedule_esp32_sync(force=False)
    await broadcast_devices()
    return {"ok": True, **serialize_devices()}


@app.post("/api/devices/{device_id}/connect")
async def api_devices_connect(device_id: str, request: Request):
    devices = PAD_DATA.get("devices") or {}
    dev = devices.get(device_id)
    if not isinstance(dev, dict):
        return JSONResponse(status_code=404, content={"ok": False, "message": "Device not found."})
    try:
        body = await request.json()
    except Exception:
        body = {}
    port = str(body.get("port") or dev.get("port") or "").strip()
    if not port or port.upper() == "AUTO":
        ok, found_port, binfo = await asyncio.to_thread(_probe_and_connect_serial_sync)
        if not ok:
            return JSONResponse(status_code=400, content={"ok": False, "message": "No Zandeck device detected over USB."})
        dev["port"] = found_port
        if binfo and binfo.get("board"):
            dev["model"] = _map_board_name_to_model(binfo["board"])
        save_config(PAD_DATA)
        await broadcast_serial_status("connected", port=found_port, board_info=binfo)
        await broadcast_devices()
        schedule_esp32_sync(force=True)
        return {"ok": True, "port": found_port, **serialize_devices()}

    if device_id == PAD_DATA.get("active_device_id"):
        ok, err = await asyncio.to_thread(_connect_serial_sync, port)
        if not ok:
            return JSONResponse(status_code=400, content={"ok": False, "message": f"Could not connect: {err}"})
        dev["port"] = port
        save_config(PAD_DATA)
        await broadcast_serial_status("connected", port=port)
        await broadcast_devices()
        schedule_esp32_sync(force=True)
        return {"ok": True, "port": port, **serialize_devices()}
    else:
        def _open_extra():
            ser = serial.Serial(port, esp32_bridge.ESP32_SERIAL_BAUD, timeout=0, write_timeout=2.5)
            try:
                ser.dtr = True
                ser.rts = False
            except Exception:
                pass
            time.sleep(0.05)
            sync_inst = esp32_bridge.Esp32DeckSync(BASE_DIR, DATA_DIR)
            sync_inst.send_command(ser, {"t": "hello"})
            with _DEVICE_CONNS_LOCK:
                old = DEVICE_CONNS.pop(device_id, None)
                if old and old.get("ser") and getattr(old["ser"], "is_open", False):
                    try:
                        old["ser"].close()
                    except Exception:
                        pass
                DEVICE_CONNS[device_id] = {
                    "ser": ser,
                    "port": port,
                    "sync": sync_inst,
                    "board_info": {},
                    "rx_buf": "",
                    "last_hb": time.monotonic(),
                }
        try:
            await asyncio.to_thread(_open_extra)
        except Exception as e:
            return JSONResponse(status_code=400, content={"ok": False, "message": f"Could not connect on {port}: {e}"})
        dev["port"] = port
        save_config(PAD_DATA)
        await broadcast_devices()
        schedule_esp32_sync(force=True)
        return {"ok": True, "port": port, **serialize_devices()}


@app.post("/api/devices/{device_id}/disconnect")
async def api_devices_disconnect(device_id: str):
    global _manual_serial_disconnect
    with _DEVICE_CONNS_LOCK:
        old = DEVICE_CONNS.pop(device_id, None)
    if old and old.get("ser") and getattr(old["ser"], "is_open", False):
        try:
            old["sync"].send_command(old["ser"], {"t": "bye"})
            old["ser"].close()
        except Exception:
            pass
    if device_id == PAD_DATA.get("active_device_id"):
        _manual_serial_disconnect = True
        await asyncio.to_thread(_disconnect_serial_sync)
        await broadcast_serial_status("disconnected")
    await broadcast_devices()
    return {"ok": True, **serialize_devices()}


@app.post("/api/devices/{device_id}/calibrate")
async def api_devices_calibrate(device_id: str):
    target_ser = None
    with _DEVICE_CONNS_LOCK:
        c = DEVICE_CONNS.get(device_id)
        if c and c.get("ser") and getattr(c["ser"], "is_open", False):
            target_ser = c["ser"]
    if target_ser is None and device_id == PAD_DATA.get("active_device_id") and active_serial and active_serial.is_open:
        target_ser = active_serial
    if not target_ser:
        return JSONResponse(status_code=400, content={"ok": False, "message": "Connect this device over USB first."})
    ok = await asyncio.to_thread(ESP32_SYNC.send_command, target_ser, {"t": "cal"})
    return {"ok": ok, "message": "Tap the 4 corner targets on your device screen to calibrate touch." if ok else "Failed to start calibration."}


@app.delete("/api/devices/{device_id}")
async def api_devices_delete(device_id: str):
    devices = PAD_DATA.get("devices") or {}
    if device_id not in devices:
        return JSONResponse(status_code=404, content={"ok": False, "message": "Device not found."})
    if len(devices) <= 1:
        return JSONResponse(status_code=400, content={"ok": False, "message": "You must keep at least one device."})
    with _DEVICE_CONNS_LOCK:
        old = DEVICE_CONNS.pop(device_id, None)
    if old and old.get("ser") and getattr(old["ser"], "is_open", False):
        try:
            old["ser"].close()
        except Exception:
            pass
    devices.pop(device_id, None)
    if PAD_DATA.get("active_device_id") == device_id:
        next_did = next(iter(devices.keys()))
        PAD_DATA["active_device_id"] = next_did
        dev = devices[next_did]
        PAD_DATA["profiles"] = dev["profiles"]
        PAD_DATA["active_profile"] = dev["active_profile"]
    save_config(PAD_DATA)
    await broadcast_state()
    await broadcast_devices()
    return {"ok": True, **serialize_devices()}


@app.get("/api/flasher/status")
async def api_flasher_status():
    st = await asyncio.to_thread(FLASHER.get_status)
    st["serial_connected"] = bool(active_serial and active_serial.is_open)
    st["serial_port"] = active_serial_port
    st["board_info"] = ESP32_SYNC.connected_board_info
    st["rotation"] = int(PAD_DATA.get("settings", {}).get("esp32_rotation", 1))
    return st


@app.post("/api/flasher/install-tools")
async def api_flasher_install_tools():
    ok, msg = FLASHER.start_install_tools(log_cb=_flasher_log_cb, status_cb=_flasher_status_cb)
    return JSONResponse(status_code=200 if ok else 409, content={"ok": ok, "message": msg})


@app.post("/api/flasher/flash")
async def api_flasher_flash(request: Request):
    body = await request.json()
    board_id = str(body.get("board") or "esp32-s3").strip()
    port = str(body.get("port") or "").strip()
    baud = str(body.get("baud") or "921600").strip()
    usb_mode = str(body.get("usb_mode") or "cdc").strip().lower()
    use_prebuilt = bool(body.get("use_prebuilt", False))
    bin_path = os.path.join(FLASHER.prebuilt_dir, f"{board_id}.bin") if use_prebuilt else None

    ok, msg = FLASHER.start_flash(
        board_id=board_id,
        port=port,
        baud=baud,
        usb_mode=usb_mode,
        bin_path=bin_path,
        disconnect_cb=_flasher_disconnect_cb,
        reconnect_cb=_flasher_reconnect_cb,
        log_cb=_flasher_log_cb,
        status_cb=_flasher_status_cb,
    )
    return JSONResponse(status_code=200 if ok else 400, content={"ok": ok, "message": msg})


@app.post("/api/flasher/upload-bin")
async def api_flasher_upload_bin(
    board: str = Form("esp32-s3"),
    port: str = Form(""),
    baud: str = Form("921600"),
    file: UploadFile = File(...),
):
    fname = os.path.basename(file.filename or "")
    ext = os.path.splitext(fname.lower())[1]
    if ext not in (".bin", ".uf2"):
        return JSONResponse(status_code=400, content={"ok": False, "message": "Select a valid .bin or .uf2 firmware file."})
    data = await file.read()
    if len(data) < 1024 or len(data) > 16 * 1024 * 1024:
        return JSONResponse(status_code=400, content={"ok": False, "message": "Invalid firmware file size."})
    os.makedirs(FLASHER.upload_bin_dir, exist_ok=True)
    safe_board = board if board in esp32_bridge.BOARD_DEFS else "esp32-s3"
    dest = os.path.join(FLASHER.upload_bin_dir, f"{safe_board}{ext}")
    with open(dest, "wb") as f:
        f.write(data)
    ok, msg = FLASHER.start_flash(
        board_id=safe_board,
        port=port,
        baud=baud,
        bin_path=dest,
        disconnect_cb=_flasher_disconnect_cb,
        reconnect_cb=_flasher_reconnect_cb,
        log_cb=_flasher_log_cb,
        status_cb=_flasher_status_cb,
    )
    return JSONResponse(status_code=200 if ok else 400, content={"ok": ok, "message": msg})


@app.post("/api/flasher/calibrate")
async def api_flasher_calibrate():
    if not (active_serial and active_serial.is_open):
        return JSONResponse(status_code=400, content={"ok": False, "message": "Connect your ESP32 over USB first."})
    ok = await asyncio.to_thread(ESP32_SYNC.send_command, active_serial, {"t": "cal"})
    return {"ok": ok, "message": "Tap the 4 corner crosshairs on your 3.5\" screen to calibrate touch." if ok else "Failed to send command."}


@app.post("/api/flasher/rotate")
async def api_flasher_rotate(request: Request):
    body = await request.json()
    cur = int(PAD_DATA.get("settings", {}).get("esp32_rotation", 1))
    rot = 3 if int(body.get("rotation", 3 if cur == 1 else 1)) == 3 else 1
    PAD_DATA.setdefault("settings", {})["esp32_rotation"] = rot
    save_config(PAD_DATA)
    if active_serial and active_serial.is_open:
        await asyncio.to_thread(ESP32_SYNC.send_command, active_serial, {"t": "rot", "v": rot})
    return {"ok": True, "rotation": rot, "message": f"Screen rotation set to {'180° Flipped' if rot == 3 else 'Standard Landscape'}."}


@app.get("/api/flasher/firmware-zip")
async def api_flasher_firmware_zip():
    fw_dir = FLASHER.firmware_dir
    if not os.path.isdir(fw_dir):
        return JSONResponse(status_code=404, content={"ok": False, "message": "firmware/ folder not found"})
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for root_dir, dirs, files in os.walk(fw_dir):
            dirs[:] = [d for d in dirs if d not in (".pio", "__pycache__")]
            for fn in files:
                full = os.path.join(root_dir, fn)
                rel = os.path.relpath(full, fw_dir)
                zf.write(full, os.path.join("zandeck_firmware", rel))
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="zandeck_esp32_firmware.zip"'},
    )


_CASE_3D_ALLOWED_FILES = {
    "zandeck_front_body.stl": "application/octet-stream",
    "zandeck_backplate_snapfit.stl": "application/octet-stream",
    "zandeck_case_parametric.scad": "text/plain; charset=utf-8",
    "PRINT_GUIDE.txt": "text/plain; charset=utf-8",
}


@app.get("/api/case/download/{filename}")
async def api_case_download_file(filename: str):
    media_type = _CASE_3D_ALLOWED_FILES.get(filename)
    if not media_type:
        return JSONResponse(status_code=404, content={"ok": False, "message": "Unknown case file"})
    case_path = os.path.join(BASE_DIR, "case_3d", filename)
    if not os.path.isfile(case_path):
        return JSONResponse(status_code=404, content={"ok": False, "message": f"{filename} not found in case_3d/"})
    return FileResponse(case_path, filename=filename, media_type=media_type)


def _build_case_zip_bytes(case_dir: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for fn in _CASE_3D_ALLOWED_FILES:
            full = os.path.join(case_dir, fn)
            if os.path.isfile(full):
                zf.write(full, os.path.join("zandeck_3d_case", fn))
    return buf.getvalue()


@app.get("/api/case/bundle.zip")
async def api_case_bundle_zip():
    case_dir = os.path.join(BASE_DIR, "case_3d")
    if not os.path.isdir(case_dir):
        return JSONResponse(status_code=404, content={"ok": False, "message": "case_3d/ folder not found"})
    raw = await asyncio.to_thread(_build_case_zip_bytes, case_dir)
    return StreamingResponse(
        io.BytesIO(raw),
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="zandeck_3d_case_files.zip"'},
    )


def run_server(host: str | None = None, port: int | None = None):
    """Run FastAPI/uvicorn safely in both dev and PyInstaller --noconsole frozen builds."""
    if host is None:
        host = os.environ.get("ZANDECK_HOST", "127.0.0.1")
    if port is None:
        try:
            port = int(os.environ.get("ZANDECK_PORT", "8000"))
        except ValueError:
            port = 8000
    if sys.stdout is None or sys.stderr is None:
        try:
            log_path = os.path.join(DATA_DIR, "zandeck_server.log")
            log_fh = open(log_path, "a", encoding="utf-8", buffering=1)
        except Exception:
            log_fh = open(os.devnull, "w", encoding="utf-8")
        if sys.stdout is None:
            sys.stdout = log_fh
        if sys.stderr is None:
            sys.stderr = log_fh
    uvicorn.run(
        app,
        host=host,
        port=port,
        log_config=None if IS_FROZEN else uvicorn.config.LOGGING_CONFIG,
    )


if __name__ == "__main__":
    run_server()
