"""
Zandeck Add-On: Modrinth App Integration
Drop this file into your Zandeck `addons/` folder and click "Reload Add-Ons".
Zero extra pip packages required — uses Python stdlib + psutil/requests already in Zandeck.
"""

from datetime import datetime
import json
import os
import re
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.parse
import webbrowser
import zipfile

try:
    import psutil
except ImportError:
    psutil = None

try:
    import requests
except ImportError:
    requests = None

# --- Custom Brand SVGs (32x32 viewBox, sanitized automatically by Zandeck) ---
_SVG_MODRINTH = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<circle cx="16" cy="16" r="11" fill="rgba(27,217,106,0.16)" stroke="#1bd96a" stroke-width="2.2"/>'
    '<path d="M11 20.5V12l5 3.5 5-3.5v8.5" fill="none" stroke="#f3e5d8" stroke-width="2.2" '
    'stroke-linecap="round" stroke-linejoin="round"/>'
    '<circle cx="16" cy="21" r="2" fill="#1bd96a"/>'
    '</svg>'
)

_SVG_MODRINTH_FOLDER = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<path d="M5 10a2 2 0 0 1 2-2h5l2 2h11a2 2 0 0 1 2 2v11a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V10Z" '
    'fill="rgba(27,217,106,0.16)" stroke="#f3e5d8" stroke-width="2"/>'
    '<path d="M5 14h22" stroke="#1bd96a" stroke-width="2"/>'
    '<circle cx="22" cy="20" r="2.2" fill="#1bd96a"/>'
    '</svg>'
)

_SVG_MODRINTH_BACKUP = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<rect x="6" y="6" width="20" height="20" rx="3" fill="rgba(27,217,106,0.14)" stroke="#f3e5d8" stroke-width="2"/>'
    '<path d="M16 10v9M12.5 16 16 19.5 19.5 16" fill="none" stroke="#1bd96a" stroke-width="2.2" '
    'stroke-linecap="round" stroke-linejoin="round"/>'
    '<path d="M11 22.5h10" stroke="#f3e5d8" stroke-width="2" stroke-linecap="round"/>'
    '</svg>'
)

_SVG_MODRINTH_LOG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<rect x="7" y="6" width="18" height="21" rx="2.5" fill="rgba(27,217,106,0.14)" stroke="#f3e5d8" stroke-width="2"/>'
    '<path d="M11 12h10M11 16.5h10M11 21h6" stroke="#1bd96a" stroke-width="2" stroke-linecap="round"/>'
    '</svg>'
)

_SVG_MODRINTH_KILL = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<circle cx="16" cy="16" r="10.5" fill="rgba(239,68,68,0.18)" stroke="#f3e5d8" stroke-width="2"/>'
    '<path d="M11.5 11.5 20.5 20.5M20.5 11.5 11.5 20.5" stroke="#ef4444" stroke-width="2.4" stroke-linecap="round"/>'
    '</svg>'
)

_SVG_MODRINTH_STATS = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<path d="M6 23V16M12.5 23V11M19 23V14M25.5 23V8" stroke="#f3e5d8" stroke-width="2.6" stroke-linecap="round"/>'
    '<path d="M25.5 8v15" stroke="#1bd96a" stroke-width="2.8" stroke-linecap="round"/>'
    '</svg>'
)


# --- Required Add-On Manifest ---
ADDON = {
    "id": "modrinth",
    "name": "Modrinth",
    "version": "1.0.0",
    "author": "Zandeck",
    "description": (
        "Modrinth App integration: auto-discovers installed Minecraft profiles, opens instance/mods folders, "
        "backs up saves, copies latest logs, kills hung Java instances, and tracks live MC status & Modrinth API stats."
    ),
    "color": "#1bd96a",
    "icons": {
        "modrinth": _SVG_MODRINTH,
        "modrinth_folder": _SVG_MODRINTH_FOLDER,
        "modrinth_backup": _SVG_MODRINTH_BACKUP,
        "modrinth_log": _SVG_MODRINTH_LOG,
        "modrinth_kill": _SVG_MODRINTH_KILL,
        "modrinth_stats": _SVG_MODRINTH_STATS,
    },
    "actions": [
        {
            "id": "app_control",
            "label": "Modrinth App",
            "description": "Focus/launch the Modrinth desktop app or jump straight to Modrinth Discover.",
            "icon": "modrinth",
            "fields": [
                {
                    "name": "mode",
                    "label": "Action",
                    "type": "select",
                    "default": "focus",
                    "options": [
                        {"value": "focus", "label": "Launch / Focus Modrinth App"},
                        {"value": "browse_mods", "label": "Browse Mods on modrinth.com"},
                        {"value": "browse_modpacks", "label": "Browse Modpacks on modrinth.com"},
                        {"value": "browse_shaders", "label": "Browse Shaders on modrinth.com"},
                        {"value": "browse_resourcepacks", "label": "Browse Resource Packs"},
                    ],
                }
            ],
        },
        {
            "id": "open_folder",
            "label": "MR Folder",
            "description": "Open a Modrinth Minecraft instance folder (mods, shaders, saves, screenshots, logs).",
            "icon": "modrinth_folder",
            "fields": [
                {
                    "name": "profile",
                    "label": "Modrinth Profile",
                    "type": "dynamic_select",
                    "source": "profiles",
                    "default": "",
                    "placeholder": "Auto-discovered from Modrinth App",
                },
                {
                    "name": "subfolder",
                    "label": "Subfolder",
                    "type": "select",
                    "default": "mods",
                    "options": [
                        {"value": "root", "label": "Instance Root"},
                        {"value": "mods", "label": "mods/"},
                        {"value": "resourcepacks", "label": "resourcepacks/"},
                        {"value": "shaderpacks", "label": "shaderpacks/"},
                        {"value": "screenshots", "label": "screenshots/"},
                        {"value": "saves", "label": "saves/ (Worlds)"},
                        {"value": "config", "label": "config/"},
                        {"value": "logs", "label": "logs/"},
                        {"value": "crash-reports", "label": "crash-reports/"},
                    ],
                },
            ],
        },
        {
            "id": "open_project",
            "label": "MR Project",
            "description": "Open a specific mod, modpack, or shader page on modrinth.com.",
            "icon": "modrinth",
            "fields": [
                {
                    "name": "slug",
                    "label": "Project Slug or ID",
                    "type": "text",
                    "default": "sodium",
                    "placeholder": "e.g. sodium, iris, fabric-api, cobblemon",
                },
                {
                    "name": "tab",
                    "label": "Page Section",
                    "type": "select",
                    "default": "overview",
                    "options": [
                        {"value": "overview", "label": "Project Overview"},
                        {"value": "versions", "label": "Versions & Downloads"},
                        {"value": "changelog", "label": "Changelog"},
                    ],
                },
            ],
        },
        {
            "id": "backup_saves",
            "label": "Backup MC",
            "description": "Zip a Modrinth profile's saves/ folder into a timestamped backup inside profiles/<name>/backups/.",
            "icon": "modrinth_backup",
            "fields": [
                {
                    "name": "profile",
                    "label": "Modrinth Profile",
                    "type": "dynamic_select",
                    "source": "profiles",
                    "default": "",
                    "placeholder": "Select Modrinth profile",
                }
            ],
        },
        {
            "id": "copy_log",
            "label": "Copy MC Log",
            "description": "Copy the tail of logs/latest.log from a Modrinth profile straight to your clipboard.",
            "icon": "modrinth_log",
            "fields": [
                {
                    "name": "profile",
                    "label": "Modrinth Profile",
                    "type": "dynamic_select",
                    "source": "profiles",
                    "default": "",
                    "placeholder": "Select Modrinth profile",
                },
                {
                    "name": "lines",
                    "label": "Lines to Copy",
                    "type": "number",
                    "default": 40,
                    "min": 5,
                    "max": 300,
                },
            ],
        },
        {
            "id": "kill_minecraft",
            "label": "Kill MC",
            "description": "Force-close any frozen Minecraft Java process launched from Modrinth App (double-press safety guard).",
            "icon": "modrinth_kill",
            "fields": [
                {
                    "name": "safety_guard",
                    "label": "Safety Guard (Double-press within 5s to confirm)",
                    "type": "checkbox",
                    "default": True,
                }
            ],
        },
    ],
    "widgets": [
        {
            "id": "running_instance",
            "label": "MC Status",
            "description": "Displays which Modrinth Minecraft profile is currently running. Tap to open Modrinth.",
            "icon": "modrinth",
            "interval": 3,
            "fields": [],
        },
        {
            "id": "project_stats",
            "label": "MR Stats",
            "description": "Live Modrinth v2 API downloads or followers for any mod/modpack slug. Tap to open page.",
            "icon": "modrinth_stats",
            "interval": 60,
            "fields": [
                {
                    "name": "slug",
                    "label": "Project Slug",
                    "type": "text",
                    "default": "sodium",
                    "placeholder": "e.g. sodium, iris, cobblemon",
                },
                {
                    "name": "metric",
                    "label": "Metric",
                    "type": "select",
                    "default": "downloads",
                    "options": [
                        {"value": "downloads", "label": "Total Downloads"},
                        {"value": "followers", "label": "Followers"},
                    ],
                },
            ],
        },
    ],
    "example_boards": [
        {
            "id": "modrinth_minecraft",
            "name": "Modrinth Minecraft Deck",
            "description": "Live running instance & project stats, instant folder shortcuts, one-tap world backups, log copy, and safe kill.",
            "slots": {
                "1": {"label": "Instance", "type": "addon_widget", "color": "", "data": {"addon_id": "modrinth", "widget_id": "running_instance", "params": {}}},
                "2": {"label": "Sodium DL", "type": "addon_widget", "color": "", "data": {"addon_id": "modrinth", "widget_id": "project_stats", "params": {"slug": "sodium", "metric": "downloads"}}},
                "4": {"label": "Modrinth", "type": "addon", "color": "", "icon": "launch", "data": {"addon_id": "modrinth", "action_id": "app_control", "params": {"mode": "focus"}}},
                "5": {"label": "Browse Mods", "type": "addon", "color": "", "icon": "website", "data": {"addon_id": "modrinth", "action_id": "app_control", "params": {"mode": "browse_mods"}}},
                "6": {"label": "Mods Dir", "type": "addon", "color": "", "icon": "folder", "data": {"addon_id": "modrinth", "action_id": "open_folder", "params": {"profile": "", "subfolder": "mods"}}},
                "7": {"label": "Saves Dir", "type": "addon", "color": "", "icon": "folder", "data": {"addon_id": "modrinth", "action_id": "open_folder", "params": {"profile": "", "subfolder": "saves"}}},
                "8": {"label": "Shaders", "type": "addon", "color": "", "icon": "folder", "data": {"addon_id": "modrinth", "action_id": "open_folder", "params": {"profile": "", "subfolder": "shaderpacks"}}},
                "9": {"label": "Screens", "type": "addon", "color": "", "icon": "camera", "data": {"addon_id": "modrinth", "action_id": "open_folder", "params": {"profile": "", "subfolder": "screenshots"}}},
                "10": {"label": "Logs Dir", "type": "addon", "color": "", "icon": "folder", "data": {"addon_id": "modrinth", "action_id": "open_folder", "params": {"profile": "", "subfolder": "logs"}}},
                "11": {"label": "Backup", "type": "addon", "color": "#166534", "icon": "disk", "data": {"addon_id": "modrinth", "action_id": "backup_saves", "params": {"profile": ""}}},
                "12": {"label": "Copy Log", "type": "addon", "color": "", "icon": "clipboard", "data": {"addon_id": "modrinth", "action_id": "copy_log", "params": {"profile": "", "lines": 40}}},
                "13": {"label": "Kill MC", "type": "addon", "color": "#991b1b", "icon": "power", "data": {"addon_id": "modrinth", "action_id": "kill_minecraft", "params": {"safety_guard": True}}},
                "15": {"label": "Next Deck", "type": "switch_profile", "color": "", "icon": "swap", "data": {"profile_id": "_next"}},
            },
        },
    ],
}


# --- Helpers, Thread-Safe Caches & Safe Path Confinement ---
_STATE_LOCK = threading.Lock()
_SAFE_SLUG_RE = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")
_ALLOWED_SUBFOLDERS = {
    "root": "",
    "mods": "mods",
    "resourcepacks": "resourcepacks",
    "shaderpacks": "shaderpacks",
    "screenshots": "screenshots",
    "saves": "saves",
    "config": "config",
    "logs": "logs",
    "crash-reports": "crash-reports",
}
_STATS_CACHE: dict = {}       # slug -> {"ts": float, "data": dict}
_STATS_INFLIGHT: set = set()
_PROC_CACHE: dict = {"mc_profile": "", "app_open": False, "ts": 0.0}
_PROC_INFLIGHT = False
_PROC_TTL = 5.0
_GUARD_ARMED: dict = {}       # guard_key -> expires_ts
_GUARD_TIMERS: dict = {}      # guard_key -> threading.Timer
_UNLOADED = False
_HTTP_SESSION = None


def _get_http_session():
    global _HTTP_SESSION
    if requests is None:
        return None
    with _STATE_LOCK:
        if _HTTP_SESSION is None:
            s = requests.Session()
            s.headers.update({"User-Agent": "Zandeck-Modrinth-Addon/1.0"})
            _HTTP_SESSION = s
        return _HTTP_SESSION


def _get_modrinth_data_dir() -> str:
    """Locate Modrinth App's data folder across standard Windows/macOS/Linux paths."""
    candidates = []
    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA", "")
        if appdata:
            candidates.append(os.path.join(appdata, "ModrinthApp"))
            candidates.append(os.path.join(appdata, "com.modrinth.theseus"))
    elif sys.platform == "darwin":
        home = os.path.expanduser("~")
        candidates.append(os.path.join(home, "Library", "Application Support", "ModrinthApp"))
        candidates.append(os.path.join(home, "Library", "Application Support", "com.modrinth.theseus"))
    else:
        xdg = os.environ.get("XDG_DATA_HOME", os.path.expanduser("~/.local/share"))
        candidates.append(os.path.join(xdg, "ModrinthApp"))
        candidates.append(os.path.join(xdg, "com.modrinth.theseus"))

    for base in candidates:
        if os.path.isdir(base):
            # Check if user configured a custom_dir in settings.json
            settings_path = os.path.join(base, "settings.json")
            if os.path.isfile(settings_path):
                try:
                    with open(settings_path, "r", encoding="utf-8") as f:
                        cfg = json.load(f)
                    custom_dir = cfg.get("custom_dir")
                    if isinstance(custom_dir, str) and os.path.isdir(custom_dir):
                        return custom_dir
                except Exception:
                    pass
            return base
    return candidates[0] if candidates else ""


def _get_profiles_root() -> str:
    base = _get_modrinth_data_dir()
    return os.path.join(base, "profiles") if base else ""


def _resolve_profile_dir(profile_folder: str) -> str:
    """Strictly confine profile directory resolution inside Modrinth's profiles/ root."""
    if not profile_folder or "/" in profile_folder or "\\" in profile_folder or ".." in profile_folder:
        return ""
    root = _get_profiles_root()
    if not root or not os.path.isdir(root):
        return ""
    root_real = os.path.realpath(root)
    candidate = os.path.realpath(os.path.join(root_real, profile_folder))
    if not candidate.startswith(root_real + os.sep):
        return ""
    return candidate if os.path.isdir(candidate) else ""


def _discover_profiles() -> list:
    """Read Modrinth profiles from read-only app.db with filesystem fallback."""
    base = _get_modrinth_data_dir()
    found = []
    seen = set()

    db_path = os.path.join(base, "app.db") if base else ""
    if db_path and os.path.isfile(db_path):
        conn = None
        try:
            import pathlib
            uri = pathlib.Path(db_path).resolve().as_uri() + "?mode=ro"
            conn = sqlite3.connect(uri, uri=True, timeout=1.5)
            cur = conn.cursor()
            cur.execute(
                "SELECT path, name, game_version, mod_loader FROM profiles ORDER BY last_played DESC, name ASC"
            )
            for row in cur.fetchall():
                folder = str(row[0] or "").strip()
                name = str(row[1] or folder).strip()
                mc_ver = str(row[2] or "").strip()
                loader = str(row[3] or "").strip()
                if not folder or folder in seen:
                    continue
                seen.add(folder)
                meta = " · ".join(p for p in (mc_ver, loader) if p)
                label = f"{name} ({meta})" if meta else name
                found.append({"value": folder, "label": label})
        except Exception:
            pass
        finally:
            if conn:
                try:
                    conn.close()
                except Exception:
                    pass

    profiles_dir = _get_profiles_root()
    if profiles_dir and os.path.isdir(profiles_dir):
        try:
            for entry in sorted(os.listdir(profiles_dir)):
                if entry in seen or entry.startswith("."):
                    continue
                full = os.path.join(profiles_dir, entry)
                if os.path.isdir(full):
                    seen.add(entry)
                    found.append({"value": entry, "label": entry})
        except Exception:
            pass

    return found


def _find_modrinth_exe() -> str:
    if sys.platform != "win32":
        return ""
    local_app = os.environ.get("LOCALAPPDATA", "")
    prog_files = os.environ.get("PROGRAMFILES", "C:\\Program Files")
    candidates = [
        os.path.join(local_app, "Modrinth App", "Modrinth App.exe"),
        os.path.join(local_app, "Programs", "Modrinth App", "Modrinth App.exe"),
        os.path.join(prog_files, "Modrinth App", "Modrinth App.exe"),
    ]
    for p in candidates:
        if p and os.path.isfile(p):
            return p
    return ""


def _open_folder_native(path: str):
    if not path or not os.path.exists(path):
        return
    if sys.platform == "win32":
        os.startfile(path)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path], shell=False)
    else:
        subprocess.Popen(["xdg-open", path], shell=False)


def _is_modrinth_mc_cmd(joined_lower: str) -> bool:
    if "modrinthapp" in joined_lower or "com.modrinth.theseus" in joined_lower:
        return True
    base = _get_modrinth_data_dir()
    if base and base.lower() in joined_lower:
        return True
    profs = _get_profiles_root()
    if profs and profs.lower() in joined_lower:
        return True
    return False


def _find_running_modrinth_mc():
    """Return list of (proc, profile_name) for Minecraft Java processes launched via Modrinth."""
    if psutil is None:
        return []
    matches = []
    # Only read cmdline for Java processes instead of every OS process
    for proc in psutil.process_iter(["pid", "name"]):
        try:
            pname = (proc.info.get("name") or "").lower()
            if pname not in ("javaw.exe", "java.exe", "java"):
                continue
            cmd = proc.cmdline() or []
            joined = " ".join(cmd)
            if not _is_modrinth_mc_cmd(joined.lower()):
                continue
            profile_name = "Minecraft"
            for i, arg in enumerate(cmd):
                if arg == "--gameDir" and i + 1 < len(cmd):
                    profile_name = os.path.basename(os.path.normpath(cmd[i + 1])) or "Minecraft"
                    break
            matches.append((proc, profile_name))
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return matches


def _scan_modrinth_status() -> tuple[str, bool]:
    """Single-pass process check returning (running_mc_profile_or_empty, modrinth_app_open)."""
    if psutil is None:
        return "", False
    mc_profile = ""
    app_open = False
    for proc in psutil.process_iter(["pid", "name"]):
        try:
            pname = (proc.info.get("name") or "").lower()
            if not app_open and "modrinth" in pname:
                app_open = True
            if not mc_profile and pname in ("javaw.exe", "java.exe", "java"):
                cmd = proc.cmdline() or []
                joined = " ".join(cmd).lower()
                if _is_modrinth_mc_cmd(joined):
                    mc_profile = "Minecraft"
                    for i, arg in enumerate(cmd):
                        if arg == "--gameDir" and i + 1 < len(cmd):
                            mc_profile = os.path.basename(os.path.normpath(cmd[i + 1])) or "Minecraft"
                            break
            if mc_profile and app_open:
                break
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return mc_profile, app_open


def _trigger_proc_scan_async(force: bool = False):
    """Refresh Modrinth/Minecraft process status in the background without blocking widget polls."""
    global _PROC_INFLIGHT
    now = time.time()
    with _STATE_LOCK:
        if _UNLOADED or _PROC_INFLIGHT:
            return
        if not force and (now - _PROC_CACHE["ts"]) < _PROC_TTL:
            return
        _PROC_INFLIGHT = True

    def _worker():
        global _PROC_INFLIGHT
        try:
            mc_profile, app_open = _scan_modrinth_status()
            with _STATE_LOCK:
                if not _UNLOADED:
                    _PROC_CACHE["mc_profile"] = mc_profile
                    _PROC_CACHE["app_open"] = app_open
                    _PROC_CACHE["ts"] = time.time()
        finally:
            with _STATE_LOCK:
                _PROC_INFLIGHT = False

    threading.Thread(target=_worker, daemon=True).start()


def _format_compact(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}K"
    return str(n)


def _refresh_project_stats_async(slug: str):
    """Fetch Modrinth v2 project metadata on a background thread so poll_widget never blocks."""
    with _STATE_LOCK:
        if _UNLOADED or slug in _STATS_INFLIGHT:
            return
        _STATS_INFLIGHT.add(slug)

    def _worker():
        fetched = None
        try:
            sess = _get_http_session()
            if sess is not None:
                r = sess.get(f"https://api.modrinth.com/v2/project/{slug}", timeout=5)
                if r.status_code == 200:
                    data = r.json()
                    if isinstance(data, dict):
                        fetched = data
        except Exception:
            pass
        finally:
            with _STATE_LOCK:
                if not _UNLOADED:
                    now = time.time()
                    if fetched is not None:
                        _STATS_CACHE[slug] = {"ts": now, "data": fetched}
                    elif slug in _STATS_CACHE:
                        # Back off ~15s on transient failure instead of hammering API every poll
                        _STATS_CACHE[slug]["ts"] = now - 40.0
                    else:
                        _STATS_CACHE[slug] = {"ts": now - 40.0, "data": None}
                    while len(_STATS_CACHE) > 64:
                        oldest = min(_STATS_CACHE.items(), key=lambda kv: kv[1].get("ts", 0))[0]
                        _STATS_CACHE.pop(oldest, None)
                _STATS_INFLIGHT.discard(slug)

    threading.Thread(target=_worker, daemon=True).start()


def _get_cached_modrinth_project(slug: str) -> tuple[dict | None, bool]:
    """Return (cached_data_or_none, is_loading) without blocking on HTTP."""
    clean = (slug or "").strip()
    if not _SAFE_SLUG_RE.match(clean):
        return None, False
    now = time.time()
    with _STATE_LOCK:
        cached = _STATS_CACHE.get(clean)
        is_stale = not cached or (now - cached["ts"]) >= 55
    if is_stale:
        _refresh_project_stats_async(clean)
    if cached:
        return cached["data"], False
    return None, True


def _read_log_tail(filepath: str, n_lines: int, max_bytes: int = 262144) -> str:
    """Read the last `n_lines` of a potentially huge log file by seeking backwards in chunks."""
    chunk_size = 8192
    chunks = []
    bytes_read = 0
    newline_count = 0
    with open(filepath, "rb") as f:
        f.seek(0, os.SEEK_END)
        pos = f.tell()
        while pos > 0 and bytes_read < max_bytes and newline_count <= n_lines:
            read_len = min(chunk_size, pos, max_bytes - bytes_read)
            pos -= read_len
            f.seek(pos)
            data = f.read(read_len)
            if not data:
                break
            chunks.append(data)
            bytes_read += len(data)
            newline_count += data.count(b"\n")
    raw = b"".join(reversed(chunks))
    text = raw.decode("utf-8", errors="replace")
    lines = text.splitlines(keepends=True)
    return "".join(lines[-n_lines:])


def _check_kill_guard(guard_key: str, ctx: dict) -> bool:
    """Double-press 5s safety guard for destructive Minecraft process termination."""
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
                set_lbl(sid, "Kill MC")
            return True
        arm_exp = now + 5.0
        _GUARD_ARMED[guard_key] = arm_exp
    if sid and callable(set_lbl):
        set_lbl(sid, "Confirm\nKill MC?")

        def _clear_arm(k=guard_key, expected=arm_exp, s_id=sid, fn=set_lbl):
            with _STATE_LOCK:
                if _GUARD_ARMED.get(k) != expected:
                    return
                _GUARD_ARMED.pop(k, None)
                _GUARD_TIMERS.pop(k, None)
            try:
                fn(s_id, "Kill MC")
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


# --- Zandeck Add-On Hooks ---
def on_load(ctx: dict):
    global _UNLOADED
    with _STATE_LOCK:
        _UNLOADED = False
    _trigger_proc_scan_async(force=True)


def on_unload():
    global _UNLOADED, _HTTP_SESSION, _PROC_INFLIGHT
    with _STATE_LOCK:
        _UNLOADED = True
        timers = list(_GUARD_TIMERS.values())
        _GUARD_TIMERS.clear()
        _STATS_CACHE.clear()
        _STATS_INFLIGHT.clear()
        _GUARD_ARMED.clear()
        _PROC_CACHE["mc_profile"] = ""
        _PROC_CACHE["app_open"] = False
        _PROC_CACHE["ts"] = 0.0
        _PROC_INFLIGHT = False
        sess = _HTTP_SESSION
        _HTTP_SESSION = None
    for t in timers:
        try:
            t.cancel()
        except Exception:
            pass
    if sess is not None:
        try:
            sess.close()
        except Exception:
            pass


def get_options(source: str) -> list:
    if source == "profiles":
        profiles = _discover_profiles()
        if not profiles:
            return [{"value": "", "label": "No Modrinth profiles detected"}]
        return profiles
    return []


def execute(action_id: str, params: dict, ctx: dict):
    log = ctx.get("log", print)
    open_url = ctx.get("open_url")

    if action_id == "app_control":
        mode = str(params.get("mode") or "focus")
        web_routes = {
            "browse_mods": "https://modrinth.com/mods",
            "browse_modpacks": "https://modrinth.com/modpacks",
            "browse_shaders": "https://modrinth.com/shaders",
            "browse_resourcepacks": "https://modrinth.com/resourcepacks",
        }
        if mode in web_routes:
            if open_url:
                open_url(web_routes[mode])
            else:
                webbrowser.open(web_routes[mode])
            log(f"[Modrinth] Opened {web_routes[mode]}")
            return

        exe = _find_modrinth_exe()
        if exe:
            subprocess.Popen([exe], shell=False)
            log(f"[Modrinth] Launched {exe}")
        elif sys.platform == "win32":
            try:
                os.startfile("modrinth://")
                log("[Modrinth] Opened modrinth:// protocol")
            except Exception:
                if callable(open_url):
                    open_url("https://modrinth.com/app")
                else:
                    webbrowser.open("https://modrinth.com/app")
        else:
            if callable(open_url):
                open_url("https://modrinth.com/app")
            else:
                webbrowser.open("https://modrinth.com/app")
        return

    if action_id == "open_folder":
        profile = str(params.get("profile") or "").strip()
        sub_key = str(params.get("subfolder") or "mods").strip()
        if sub_key not in _ALLOWED_SUBFOLDERS:
            sub_key = "root"
        prof_dir = _resolve_profile_dir(profile)
        if not prof_dir:
            root = _get_profiles_root()
            if root and os.path.isdir(root):
                _open_folder_native(root)
                log("[Modrinth] Profile not selected — opened profiles root")
            else:
                log("[Modrinth] Modrinth profiles folder not found")
            return
        sub = _ALLOWED_SUBFOLDERS[sub_key]
        target = os.path.join(prof_dir, sub) if sub else prof_dir
        os.makedirs(target, exist_ok=True)
        _open_folder_native(target)
        log(f"[Modrinth] Opened {target}")
        return

    if action_id == "open_project":
        slug = str(params.get("slug") or "sodium").strip()
        if not _SAFE_SLUG_RE.match(slug):
            log("[Modrinth] Invalid project slug")
            return
        tab = str(params.get("tab") or "overview")
        suffix = {"versions": "/versions", "changelog": "/changelog"}.get(tab, "")
        url = f"https://modrinth.com/project/{slug}{suffix}"
        if open_url:
            open_url(url)
        else:
            webbrowser.open(url)
        log(f"[Modrinth] Opened {url}")
        return

    if action_id == "backup_saves":
        profile = str(params.get("profile") or "").strip()
        prof_dir = _resolve_profile_dir(profile)
        if not prof_dir:
            log("[Modrinth] Select a valid Modrinth profile to back up")
            return
        saves_dir = os.path.join(prof_dir, "saves")
        if not os.path.isdir(saves_dir):
            log(f"[Modrinth] No saves/ directory found in {profile}")
            return
        backups_dir = os.path.join(prof_dir, "backups")
        os.makedirs(backups_dir, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        zip_path = os.path.join(backups_dir, f"saves-{stamp}.zip")
        tmp_zip = zip_path + ".tmp"
        skipped = 0
        try:
            with zipfile.ZipFile(tmp_zip, "w", zipfile.ZIP_DEFLATED) as zf:
                for root_walk, _, files in os.walk(saves_dir):
                    for fname in files:
                        full = os.path.join(root_walk, fname)
                        rel = os.path.relpath(full, saves_dir)
                        try:
                            zf.write(full, rel)
                        except (PermissionError, OSError):
                            skipped += 1
            os.replace(tmp_zip, zip_path)
            note = f" (skipped {skipped} locked file(s))" if skipped else ""
            log(f"[Modrinth] Backed up saves to {zip_path}{note}")
        except Exception as exc:
            try:
                if os.path.exists(tmp_zip):
                    os.remove(tmp_zip)
            except OSError:
                pass
            log(f"[Modrinth] Backup failed: {exc}")
        return

    if action_id == "copy_log":
        profile = str(params.get("profile") or "").strip()
        prof_dir = _resolve_profile_dir(profile)
        if not prof_dir:
            log("[Modrinth] Select a valid Modrinth profile")
            return
        log_file = os.path.join(prof_dir, "logs", "latest.log")
        if not os.path.isfile(log_file):
            log(f"[Modrinth] No logs/latest.log found in {profile}")
            return
        try:
            n_lines = max(5, min(300, int(params.get("lines") or 40)))
        except (TypeError, ValueError):
            n_lines = 40
        tail = _read_log_tail(log_file, n_lines)
        set_clip = ctx.get("set_clipboard")
        if set_clip:
            set_clip(tail)
        log(f"[Modrinth] Copied last {n_lines} lines of {profile}/logs/latest.log")
        return

    if action_id == "kill_minecraft":
        if bool(params.get("safety_guard", True)):
            gkey = f"kill_mc::{ctx.get('slot_id', '')}"
            if not _check_kill_guard(gkey, ctx):
                log("[Modrinth] Safety Guard armed for Kill MC — press again within 5s to confirm.")
                return
        running = _find_running_modrinth_mc()
        if not running:
            log("[Modrinth] No running Modrinth Minecraft instances found")
            return
        for proc, prof_name in running:
            try:
                proc.terminate()
                log(f"[Modrinth] Terminated Minecraft ({prof_name}, PID {proc.pid})")
            except Exception as e:
                log(f"[Modrinth] Could not terminate PID {proc.pid}: {e}")
        _trigger_proc_scan_async(force=True)
        return


def poll_widget(widget_id: str, params: dict, ctx: dict) -> str:
    if widget_id == "running_instance":
        _trigger_proc_scan_async(force=False)
        with _STATE_LOCK:
            mc_profile = _PROC_CACHE["mc_profile"]
            app_open = _PROC_CACHE["app_open"]
        if mc_profile:
            return f"Playing\n{mc_profile[:12]}"
        if app_open:
            return "Modrinth\nOpen"
        return "Modrinth\nIdle"

    if widget_id == "project_stats":
        slug = str(params.get("slug") or "sodium").strip()
        metric = str(params.get("metric") or "downloads")
        data, loading = _get_cached_modrinth_project(slug)
        if not data:
            return f"{'Loading...' if loading else 'N/A'}\n{slug[:12]}"
        val = int(data.get("followers" if metric == "followers" else "downloads") or 0)
        title = str(data.get("title") or slug)[:12]
        return f"{_format_compact(val)}\n{title}"

    return "Modrinth"


def on_widget_press(widget_id: str, params: dict, ctx: dict):
    if widget_id == "running_instance":
        execute("app_control", {"mode": "focus"}, ctx)
    elif widget_id == "project_stats":
        slug = str(params.get("slug") or "sodium").strip()
        execute("open_project", {"slug": slug, "tab": "overview"}, ctx)
