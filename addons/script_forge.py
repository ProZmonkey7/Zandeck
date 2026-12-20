"""
Zandeck Add-On: Script Forge
Drop this file into your Zandeck `addons/` folder and click "Reload Folder".

Turn macro keys into live script launchers, scheduled data feeds, progress-bar
dashboards, and continuously streaming command monitors.
Uses only stdlib/bundled packages - uses Python's standard library.
"""

import base64
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.parse
from xml.sax.saxutils import escape as _xml_escape


# CUSTOM SCRIPT FORGE SVGs (32x32, amber/cyan terminal aesthetic)
_SVG_FORGE = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<rect x="4" y="5" width="24" height="22" rx="4" fill="rgba(245,158,11,0.16)" stroke="#f59e0b" stroke-width="2"/>'
    '<path d="M9.5 12.5l4.2 3.5-4.2 3.5M15.5 19.5h7" fill="none" stroke="#f3e5d8" '
    'stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>'
    '</svg>'
)

_SVG_RUN = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<circle cx="16" cy="16" r="11" fill="rgba(245,158,11,0.16)" stroke="#f3e5d8" stroke-width="2"/>'
    '<path d="M13 11l8.5 5-8.5 5V11Z" fill="#f59e0b"/>'
    '</svg>'
)

_SVG_STREAM = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<rect x="4" y="6" width="24" height="20" rx="4" fill="rgba(245,158,11,0.14)" stroke="#f3e5d8" stroke-width="2"/>'
    '<path d="M7.5 17.5h3.5l2.2-5.5 3.4 8 2.4-4.5h5.5" fill="none" stroke="#f59e0b" '
    'stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>'
    '</svg>'
)

_SVG_BAR = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<rect x="4" y="11" width="24" height="10" rx="4" fill="rgba(245,158,11,0.14)" stroke="#f3e5d8" stroke-width="2"/>'
    '<rect x="7" y="14" width="13" height="4" rx="2" fill="#f59e0b"/>'
    '</svg>'
)

_SVG_STATUS = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<circle cx="16" cy="16" r="10.5" fill="rgba(34,197,94,0.16)" stroke="#f3e5d8" stroke-width="2"/>'
    '<circle cx="16" cy="16" r="4.5" fill="#22c55e"/>'
    '</svg>'
)

_SVG_INPUT = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<rect x="4" y="7" width="24" height="18" rx="4" fill="rgba(245,158,11,0.16)" stroke="#f3e5d8" stroke-width="2"/>'
    '<path d="M10 16h12M18 12l4 4-4 4" fill="none" stroke="#f59e0b" stroke-width="2.2" '
    'stroke-linecap="round" stroke-linejoin="round"/>'
    '</svg>'
)

_SVG_REFRESH = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<path d="M23.5 13a8.5 8.5 0 1 0 1 6.5" fill="none" stroke="#f3e5d8" stroke-width="2.2" stroke-linecap="round"/>'
    '<path d="M24 8v5h-5" fill="none" stroke="#f59e0b" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>'
    '</svg>'
)


# Add-on manifest
ADDON = {
    "id": "script_forge",
    "name": "Script Forge",
    "version": "1.0.0",
    "author": "Zandeck",
    "description": (
        "Run local scripts & programs on demand, on a polling schedule, or as live "
        "streaming feeds - turning keys into dynamic text, progress bars, and status tiles."
    ),
    "color": "#f59e0b",
    "icons": {
        "forge": _SVG_FORGE,
        "run": _SVG_RUN,
        "stream": _SVG_STREAM,
        "bar": _SVG_BAR,
        "status": _SVG_STATUS,
        "input": _SVG_INPUT,
        "refresh": _SVG_REFRESH,
    },
    "setup": [
        {
            "id": "register_task",
            "title": "1. Register a Script or Program",
            "description": (
                "Scripts run directly without a shell for safety. Output plain text, a 0–100 number, "
                "or JSON like {\"label\":\"Build\",\"value\":75,\"color\":\"#22c55e\"}."
            ),
            "fields": [
                {
                    "name": "task_name",
                    "label": "Task Name",
                    "type": "text",
                    "default": "",
                    "placeholder": "e.g. Deploy Status or GPU Temp Feed",
                },
                {
                    "name": "executable",
                    "label": "Executable / Interpreter",
                    "type": "text",
                    "default": "python",
                    "placeholder": "python, node, git, pwsh, or full path to executable",
                },
                {
                    "name": "arguments",
                    "label": "Arguments / Script Path",
                    "type": "text",
                    "default": "",
                    "placeholder": "e.g. C:\\scripts\\status.py --short",
                },
                {
                    "name": "cwd",
                    "label": "Working Directory (Optional)",
                    "type": "text",
                    "default": "",
                    "placeholder": "Leave blank to use Zandeck folder",
                },
                {
                    "name": "mode",
                    "label": "Default Execution Mode",
                    "type": "select",
                    "default": "poll",
                    "options": [
                        {"value": "once", "label": "Run Once (On Press)"},
                        {"value": "poll", "label": "Scheduled Poll (Interval)"},
                        {"value": "stream", "label": "Live Stream (Continuous stdout)"},
                    ],
                },
                {
                    "name": "timeout_sec",
                    "label": "Run Timeout (Seconds)",
                    "type": "number",
                    "default": 10,
                    "min": 1,
                    "max": 60,
                },
            ],
            "buttons": [
                {"id": "save_task", "label": "Save Script Task", "variant": "primary"},
                {"id": "test_new_task", "label": "Save & Test Run", "variant": "secondary"},
            ],
        },
        {
            "id": "manage_tasks",
            "title": "2. Manage Saved Scripts & Streams",
            "description": "Test saved tasks, stop active streaming scripts, or remove tasks.",
            "fields": [
                {
                    "name": "task_id",
                    "label": "Saved Script Task",
                    "type": "dynamic_select",
                    "source": "tasks",
                    "default": "",
                }
            ],
            "buttons": [
                {"id": "test_task", "label": "Run Test", "variant": "primary"},
                {"id": "stop_stream", "label": "Stop Stream", "variant": "secondary"},
                {"id": "remove_task", "label": "Delete Task", "variant": "secondary"},
            ],
        },
    ],
    "actions": [
        {
            "id": "run_task",
            "label": "Run Script",
            "description": "Execute a saved script once and optionally show its output on the key.",
            "icon": "run",
            "fields": [
                {
                    "name": "task_id",
                    "label": "Script Task",
                    "type": "dynamic_select",
                    "source": "tasks",
                    "default": "",
                },
                {
                    "name": "extra_args",
                    "label": "Extra Arguments (Optional)",
                    "type": "text",
                    "default": "",
                    "placeholder": "e.g. --env prod",
                },
                {
                    "name": "show_output",
                    "label": "Display result on key after run",
                    "type": "checkbox",
                    "default": True,
                },
            ],
        },
        {
            "id": "stream_control",
            "label": "Stream Feed",
            "description": "Start, stop, or toggle a continuously streaming background script.",
            "icon": "stream",
            "fields": [
                {
                    "name": "task_id",
                    "label": "Script Task",
                    "type": "dynamic_select",
                    "source": "tasks",
                    "default": "",
                },
                {
                    "name": "command",
                    "label": "Stream Control",
                    "type": "select",
                    "default": "toggle",
                    "options": [
                        {"value": "toggle", "label": "Toggle Start / Stop"},
                        {"value": "start", "label": "Start Live Stream"},
                        {"value": "stop", "label": "Stop Live Stream"},
                        {"value": "restart", "label": "Restart Live Stream"},
                    ],
                },
            ],
        },
        {
            "id": "send_stdin",
            "label": "Send Input",
            "description": "Send a line of text into a running live stream script's standard input.",
            "icon": "input",
            "fields": [
                {
                    "name": "task_id",
                    "label": "Running Stream Task",
                    "type": "dynamic_select",
                    "source": "tasks",
                    "default": "",
                },
                {
                    "name": "message",
                    "label": "Input Line",
                    "type": "text",
                    "default": "",
                    "placeholder": "e.g. reload or next",
                },
            ],
        },
        {
            "id": "refresh_all",
            "label": "Refresh Feeds",
            "description": "Force-refresh cached outputs for all polled Script Forge dashboards.",
            "icon": "refresh",
            "fields": [],
        },
    ],
    "widgets": [
        {
            "id": "live_text",
            "label": "Forge Text",
            "description": "Live 1–2 line dashboard tile fed by a polled or streaming script.",
            "icon": "forge",
            "interval": 5,
            "fields": [
                {
                    "name": "task_id",
                    "label": "Script Task",
                    "type": "dynamic_select",
                    "source": "tasks",
                    "default": "",
                },
                {
                    "name": "title_prefix",
                    "label": "Fallback Title",
                    "type": "text",
                    "default": "",
                    "placeholder": "Optional line 2 label",
                },
                {
                    "name": "poll_seconds",
                    "label": "Min Poll Interval (sec)",
                    "type": "number",
                    "default": 5,
                    "min": 2,
                    "max": 3600,
                },
                {
                    "name": "press_action",
                    "label": "On Key Press",
                    "type": "select",
                    "default": "refresh",
                    "options": [
                        {"value": "refresh", "label": "Force Run / Refresh"},
                        {"value": "toggle_stream", "label": "Toggle Live Stream"},
                        {"value": "none", "label": "Do Nothing"},
                    ],
                },
            ],
        },
        {
            "id": "progress_bar",
            "label": "Forge Meter",
            "description": "Renders a live visual progress bar on the key from script numeric or JSON output.",
            "icon": "bar",
            "interval": 5,
            "fields": [
                {
                    "name": "task_id",
                    "label": "Script Task",
                    "type": "dynamic_select",
                    "source": "tasks",
                    "default": "",
                },
                {
                    "name": "max_value",
                    "label": "Max Value",
                    "type": "number",
                    "default": 100,
                    "min": 1,
                    "max": 1000000,
                },
                {
                    "name": "span",
                    "label": "Meter Width",
                    "type": "select",
                    "default": "1",
                    "options": [
                        {"value": "1", "label": "1 Key (Standard)"},
                        {"value": "2", "label": "2 Keys Wide"},
                        {"value": "3", "label": "3 Keys Wide"},
                        {"value": "4", "label": "4 Keys Wide"},
                    ],
                },
                {
                    "name": "bar_color",
                    "label": "Bar Fill Color",
                    "type": "select",
                    "default": "auto",
                    "options": [
                        {"value": "auto", "label": "Follow App Theme (Default)"},
                        {"value": "#f59e0b", "label": "Amber"},
                        {"value": "#22c55e", "label": "Emerald Green"},
                        {"value": "#38bdf8", "label": "Sky Blue"},
                        {"value": "#a855f7", "label": "Violet"},
                        {"value": "#ef4444", "label": "Crimson"},
                    ],
                },
                {
                    "name": "unit",
                    "label": "Unit Suffix",
                    "type": "text",
                    "default": "%",
                    "placeholder": "%, MB, ms...",
                },
                {
                    "name": "poll_seconds",
                    "label": "Min Poll Interval (sec)",
                    "type": "number",
                    "default": 5,
                    "min": 2,
                    "max": 3600,
                },
            ],
        },
        {
            "id": "status_led",
            "label": "Forge Status",
            "description": "Color-coded health indicator (green on exit 0, red on failure or threshold).",
            "icon": "status",
            "interval": 10,
            "fields": [
                {
                    "name": "task_id",
                    "label": "Script Task",
                    "type": "dynamic_select",
                    "source": "tasks",
                    "default": "",
                },
                {
                    "name": "ok_label",
                    "label": "Healthy Label",
                    "type": "text",
                    "default": "Healthy",
                },
                {
                    "name": "fail_label",
                    "label": "Alert Label",
                    "type": "text",
                    "default": "Alert",
                },
                {
                    "name": "poll_seconds",
                    "label": "Min Poll Interval (sec)",
                    "type": "number",
                    "default": 10,
                    "min": 2,
                    "max": 3600,
                },
            ],
        },
    ],
    "example_boards": [
        {
            "id": "script_forge_runner",
            "name": "Script Forge Runner",
            "description": "Live script output tiles, health LED, stream start/stop controls, stdin trigger, and 3-key Forge Meter touchbar.",
            "slots": {
                "1": {"label": "Live Out", "type": "addon_widget", "color": "", "data": {"addon_id": "script_forge", "widget_id": "live_text", "params": {"task_id": "", "title_prefix": "", "poll_seconds": 5, "press_action": "refresh"}}},
                "2": {"label": "Health LED", "type": "addon_widget", "color": "", "data": {"addon_id": "script_forge", "widget_id": "status_led", "params": {"task_id": "", "ok_label": "Healthy", "fail_label": "Alert", "poll_seconds": 10}}},
                "4": {"label": "Run Task", "type": "addon", "color": "#166534", "icon": "launch", "data": {"addon_id": "script_forge", "action_id": "run_task", "params": {"task_id": "", "extra_args": "", "show_output": True}}},
                "5": {"label": "Refresh All", "type": "addon", "color": "", "icon": "swap", "data": {"addon_id": "script_forge", "action_id": "refresh_all", "params": {}}},
                "6": {"label": "Stream On", "type": "addon", "color": "", "icon": "media", "data": {"addon_id": "script_forge", "action_id": "stream_control", "params": {"task_id": "", "command": "toggle"}}},
                "7": {"label": "Stop Stream", "type": "addon", "color": "#991b1b", "icon": "power", "data": {"addon_id": "script_forge", "action_id": "stream_control", "params": {"task_id": "", "command": "stop"}}},
                "8": {"label": "Send Stdin", "type": "addon", "color": "", "icon": "text", "data": {"addon_id": "script_forge", "action_id": "send_stdin", "params": {"task_id": "", "message": "status"}}},
                "11": {"label": "Forge Meter", "type": "addon_widget", "color": "", "col_span": 3, "data": {"addon_id": "script_forge", "widget_id": "progress_bar", "params": {"task_id": "", "max_value": 100, "span": "3", "bar_color": "auto", "unit": "%", "poll_seconds": 5}}},
                "15": {"label": "Next Deck", "type": "switch_profile", "color": "", "icon": "swap", "data": {"profile_id": "_next"}},
            },
        },
    ],
}


# Internal state, persistence & validation
_STATE_LOCK = threading.RLock()
_DATA_DIR = ""
_LOADED = False
_LOADED_DIR = ""
_TASKS: dict = {}           # task_id -> task dict
_RESULTS: dict = {}         # task_id -> {"raw", "parsed", "ok", "rc", "ts"}
_STREAMS: dict = {}         # task_id -> {"proc": Popen, "running": bool}
_RUN_INFLIGHT: set = set()  # task_id currently running asynchronously
_MANUALLY_STOPPED: set = set()  # task_id explicitly stopped by user (don't auto-respawn on poll)
_STREAM_LAST_START: dict = {}   # task_id -> monotonic/epoch timestamp of last start attempt

_SAFE_ID_RE = re.compile(r"^[a-z0-9_]{1,48}$")
_HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_NUM_RE = re.compile(r"-?\d+(?:\.\d+)?")
_MAX_OUTPUT_BYTES = 65536
_MAX_STREAMS = 12

# Shell / script-host binaries blocked by default unless explicitly permitted in policy.json
_BLOCKED_SHELLS = {
    "sh", "bash", "zsh", "dash", "fish", "ksh", "csh", "tcsh",
    "cmd", "cmd.exe", "powershell", "powershell.exe", "pwsh", "pwsh.exe",
    "wscript", "wscript.exe", "cscript", "cscript.exe",
    "mshta", "mshta.exe", "rundll32", "rundll32.exe", "regsvr32", "regsvr32.exe",
}
_INLINE_EVAL_FLAGS = {"-c", "-e", "--eval", "-r", "/c", "/k", "-command", "-encodedcommand", "-enc"}
_EVAL_INTERPRETERS = {"python", "python3", "python.exe", "python3.exe", "node", "node.exe", "perl", "ruby", "php"}


def _ensure_data_dir(ctx: dict | None = None) -> str:
    global _DATA_DIR
    if ctx and ctx.get("data_dir"):
        _DATA_DIR = str(ctx["data_dir"])
    elif not _DATA_DIR:
        _DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".data", "script_forge")
    os.makedirs(_DATA_DIR, exist_ok=True)
    return _DATA_DIR


def _tasks_file() -> str:
    return os.path.join(_ensure_data_dir(), "tasks.json")


def _policy_file() -> str:
    return os.path.join(_ensure_data_dir(), "policy.json")


def _load_policy() -> dict:
    """Load optional local execution policy (policy.json) with safe defaults."""
    policy = {
        "allow_shells": os.environ.get("ZANDECK_SCRIPT_FORGE_ALLOW_SHELLS") == "1",
        "allow_extra_eval": False,
        "allowed_executables": [],
    }
    path = _policy_file()
    if not os.path.isfile(path):
        return policy
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        if isinstance(raw, dict):
            if "allow_shells" in raw:
                policy["allow_shells"] = bool(raw.get("allow_shells"))
            if "allow_extra_eval" in raw:
                policy["allow_extra_eval"] = bool(raw.get("allow_extra_eval"))
            allowed = raw.get("allowed_executables")
            if isinstance(allowed, list):
                policy["allowed_executables"] = [str(x).strip().lower() for x in allowed if str(x).strip()]
    except Exception:
        pass
    return policy


def _slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")[:40]
    return s or f"task_{int(time.time()) % 100000}"


def _load_tasks(force: bool = False):
    global _LOADED, _LOADED_DIR
    cur_dir = _ensure_data_dir()
    with _STATE_LOCK:
        if not force and _LOADED and _LOADED_DIR == cur_dir:
            return
    path = _tasks_file()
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
        for tid, rec in raw.items():
            if not isinstance(rec, dict) or not _SAFE_ID_RE.match(str(tid)):
                continue
            exe = str(rec.get("executable") or "").strip()
            if not exe:
                continue
            loaded[str(tid)] = {
                "id": str(tid),
                "name": str(rec.get("name") or tid)[:48],
                "executable": exe[:260],
                "arguments": str(rec.get("arguments") or "")[:1000],
                "cwd": str(rec.get("cwd") or "")[:260],
                "mode": str(rec.get("mode") or "poll") if rec.get("mode") in ("once", "poll", "stream") else "poll",
                "timeout_sec": max(1, min(60, int(rec.get("timeout_sec") or 10))),
            }
        with _STATE_LOCK:
            _TASKS.clear()
            _TASKS.update(loaded)
            _LOADED = True
            _LOADED_DIR = cur_dir
    except Exception:
        with _STATE_LOCK:
            _LOADED = True
            _LOADED_DIR = cur_dir


def _save_tasks(log=print) -> bool:
    path = _tasks_file()
    with _STATE_LOCK:
        payload = dict(_TASKS)
        tmp = f"{path}.{threading.get_ident()}.tmp"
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
            log(f"[Script Forge] Failed to save tasks: {exc}")
            return False


def _resolve_executable(exe: str) -> tuple[str, str]:
    """Resolve and validate an executable against Script Forge's safety policy."""
    cleaned = str(exe or "").strip().strip('"').strip("'")
    if not cleaned or any(ch in cleaned for ch in ("\x00", "\n", "\r")):
        return "", "Invalid executable name."
    if ".." in cleaned.replace("\\", "/").split("/"):
        return "", "Relative parent traversal ('..') is not allowed in executable paths."

    if cleaned.lower() in ("python", "python3") and not getattr(sys, "frozen", False):
        resolved = sys.executable
    elif os.path.isabs(cleaned):
        resolved = os.path.realpath(cleaned)
        if not os.path.isfile(resolved):
            return "", f"Executable not found: {cleaned}"
    else:
        if "/" in cleaned or "\\" in cleaned:
            return "", "Use an executable name on PATH or a full absolute path."
        found = shutil.which(cleaned)
        if not found:
            return "", f"Executable not found: {cleaned}"
        resolved = os.path.realpath(found)

    if os.name != "nt" and not os.access(resolved, os.X_OK):
        return "", f"File is not executable: {resolved}"

    policy = _load_policy()
    base_name = os.path.basename(resolved).lower()
    raw_name = os.path.basename(cleaned).lower()
    allowed_list = policy.get("allowed_executables") or []
    if allowed_list:
        if base_name not in allowed_list and raw_name not in allowed_list and resolved.lower() not in allowed_list:
            return "", f"Executable '{raw_name}' is not in policy.json allowed_executables."
    elif not policy.get("allow_shells") and (base_name in _BLOCKED_SHELLS or raw_name in _BLOCKED_SHELLS):
        return "", (
            f"Shell interpreter '{raw_name}' is blocked by default for safety. "
            "Invoke a script/binary directly, or enable allow_shells in policy.json."
        )
    return resolved, ""


def _build_argv(task: dict, extra_args: str = "") -> tuple[list | None, str]:
    exe_path, err = _resolve_executable(task.get("executable", ""))
    if not exe_path:
        return None, err or f"Executable not found: {task.get('executable', '')}"
    try:
        posix_mode = os.name != "nt"
        base_args = shlex.split(str(task.get("arguments") or ""), posix=posix_mode)
        add_args = shlex.split(str(extra_args or ""), posix=posix_mode) if extra_args else []
        if not posix_mode:
            def _unquote(tok: str) -> str:
                if len(tok) >= 2 and tok[0] == tok[-1] and tok[0] in ('"', "'"):
                    return tok[1:-1]
                return tok
            base_args = [_unquote(t) for t in base_args]
            add_args = [_unquote(t) for t in add_args]
    except ValueError as exc:
        return None, f"Invalid argument syntax: {exc}"

    # Prevent action-time extra_args from smuggling inline eval flags into interpreters
    if add_args:
        policy = _load_policy()
        base_name = os.path.basename(exe_path).lower()
        if not policy.get("allow_extra_eval") and (base_name in _EVAL_INTERPRETERS or base_name.startswith("python")):
            for tok in add_args:
                low = tok.lower()
                is_eval_flag = (
                    low in _INLINE_EVAL_FLAGS
                    or any(low.startswith(f + "=") for f in _INLINE_EVAL_FLAGS)
                    or (not base_args and len(low) > 2 and low[:2] in ("-c", "-e", "-r"))
                )
                if is_eval_flag:
                    return None, f"Blocked inline eval flag '{tok}' in extra_args."
    return [exe_path, *base_args, *add_args], ""


def _safe_cwd(cwd: str) -> str | None:
    c = str(cwd or "").strip()
    if not c:
        return None
    expanded = os.path.abspath(os.path.expanduser(c))
    return expanded if os.path.isdir(expanded) else None


def _parse_output(raw_text: str) -> dict:
    """Parse plain text, numeric value, or JSON object from script stdout."""
    text = (raw_text or "").strip()
    if not text:
        return {"label": "", "sub": "", "value": None, "max": None, "color": ""}
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    last_line = lines[-1] if lines else ""

    # Try JSON payload (either whole output or last line for streams)
    for candidate in (text, last_line):
        if candidate.startswith("{") and candidate.endswith("}"):
            try:
                obj = json.loads(candidate)
                if isinstance(obj, dict):
                    color = str(obj.get("color") or "").strip()
                    if not _HEX_COLOR_RE.match(color):
                        color = ""
                    val = obj.get("value", obj.get("percent"))
                    num_val = float(val) if isinstance(val, (int, float)) and not isinstance(val, bool) else None
                    mx = obj.get("max")
                    num_max = float(mx) if isinstance(mx, (int, float)) and not isinstance(mx, bool) and mx > 0 else None
                    return {
                        "label": str(obj.get("label", obj.get("text", "")))[:24],
                        "sub": str(obj.get("sub", obj.get("subtitle", "")))[:20],
                        "value": num_val,
                        "max": num_max,
                        "color": color,
                    }
            except Exception:
                pass

    # Fallback: plain 1-2 line text + optional numeric extraction
    line1 = lines[0][:18] if lines else ""
    line2 = lines[1][:18] if len(lines) > 1 else ""
    m = _NUM_RE.search(last_line)
    num_val = float(m.group(0)) if m else None
    return {"label": line1, "sub": line2, "value": num_val, "max": None, "color": ""}


def _run_task_once(task: dict, extra_args: str = "") -> dict:
    argv, err = _build_argv(task, extra_args)
    if not argv:
        res = {"raw": err, "parsed": {"label": "Err", "sub": "Bad Exe", "value": None, "max": None, "color": "#7f1d1d"}, "ok": False, "rc": -1, "ts": time.time()}
        with _STATE_LOCK:
            _RESULTS[task["id"]] = res
        return res

    timeout = max(1, min(60, int(task.get("timeout_sec") or 10)))
    cwd = _safe_cwd(task.get("cwd", ""))
    try:
        kw = {
            "stdout": subprocess.PIPE,
            "stderr": subprocess.PIPE,
            "timeout": timeout,
            "shell": False,
            "cwd": cwd,
        }
        if os.name == "nt":
            kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.run(argv, **kw)
        stdout_bytes = (proc.stdout or b"")[:_MAX_OUTPUT_BYTES]
        stderr_bytes = (proc.stderr or b"")[:4096]
        raw = stdout_bytes.decode("utf-8", errors="replace").strip()
        if not raw and stderr_bytes:
            raw = stderr_bytes.decode("utf-8", errors="replace").strip()
        ok = proc.returncode == 0
        parsed = _parse_output(raw)
        res = {"raw": raw, "parsed": parsed, "ok": ok, "rc": proc.returncode, "ts": time.time()}
    except subprocess.TimeoutExpired:
        res = {"raw": f"Timed out after {timeout}s", "parsed": {"label": "Timeout", "sub": f">{timeout}s", "value": None, "max": None, "color": "#92400e"}, "ok": False, "rc": -2, "ts": time.time()}
    except Exception as exc:
        res = {"raw": str(exc)[:180], "parsed": {"label": "Error", "sub": "Failed", "value": None, "max": None, "color": "#7f1d1d"}, "ok": False, "rc": -3, "ts": time.time()}

    with _STATE_LOCK:
        _RESULTS[task["id"]] = res
    return res


def _terminate_process_tree(proc):
    """Terminate a process and all of its spawned child processes cleanly."""
    if not proc or proc.poll() is not None:
        return
    if os.name == "nt":
        tk = shutil.which("taskkill")
        if tk:
            try:
                subprocess.run(
                    [tk, "/F", "/T", "/PID", str(proc.pid)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=3,
                    shell=False,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                return
            except Exception:
                pass
        try:
            proc.terminate()
            proc.wait(timeout=1.5)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
        return

    # POSIX: kill the entire process group created via start_new_session=True
    try:
        pgid = os.getpgid(proc.pid)
        os.killpg(pgid, signal.SIGTERM)
        proc.wait(timeout=1.5)
        return
    except ProcessLookupError:
        return
    except Exception:
        pass
    try:
        pgid = os.getpgid(proc.pid)
        os.killpg(pgid, signal.SIGKILL)
        proc.wait(timeout=1.0)
        return
    except Exception:
        pass
    try:
        proc.kill()
    except Exception:
        pass


def _stop_stream(task_id: str, manual: bool = False) -> bool:
    with _STATE_LOCK:
        if manual:
            _MANUALLY_STOPPED.add(task_id)
        entry = _STREAMS.pop(task_id, None)
    if not entry:
        return False
    entry["running"] = False
    proc = entry.get("proc")
    _terminate_process_tree(proc)
    return True


def _start_stream(task: dict, log=print) -> tuple[bool, str]:
    tid = task["id"]
    _stop_stream(tid, manual=False)
    with _STATE_LOCK:
        _MANUALLY_STOPPED.discard(tid)
        _STREAM_LAST_START[tid] = time.time()
        if len(_STREAMS) >= _MAX_STREAMS:
            return False, f"Stream limit reached ({_MAX_STREAMS} active streams)."
    argv, err = _build_argv(task)
    if not argv:
        return False, err
    cwd = _safe_cwd(task.get("cwd", ""))
    try:
        kw = {
            "stdin": subprocess.PIPE,
            "stdout": subprocess.PIPE,
            "stderr": subprocess.STDOUT,
            "shell": False,
            "cwd": cwd,
            "bufsize": 1,
            "text": True,
            "encoding": "utf-8",
            "errors": "replace",
        }
        if os.name == "nt":
            kw["creationflags"] = (
                getattr(subprocess, "CREATE_NO_WINDOW", 0)
                | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            )
        else:
            kw["start_new_session"] = True
        proc = subprocess.Popen(argv, **kw)
    except Exception as exc:
        return False, f"Could not start stream: {exc}"

    entry = {"proc": proc, "running": True}
    with _STATE_LOCK:
        _STREAMS[tid] = entry
        _RESULTS[tid] = {
            "raw": "Streaming...",
            "parsed": {"label": "Live", "sub": task["name"][:12], "value": None, "max": None, "color": "#166534"},
            "ok": True,
            "rc": 0,
            "ts": time.time(),
        }

    def _reader():
        try:
            assert proc.stdout is not None
            for line in proc.stdout:
                if not entry["running"]:
                    break
                text = line.strip()[:4096]
                if not text:
                    continue
                parsed = _parse_output(text)
                with _STATE_LOCK:
                    _RESULTS[tid] = {"raw": text, "parsed": parsed, "ok": True, "rc": 0, "ts": time.time()}
        except Exception:
            pass
        finally:
            rc = proc.poll()
            with _STATE_LOCK:
                was_current = _STREAMS.get(tid) is entry
                if was_current:
                    _STREAMS.pop(tid, None)
                    prev = _RESULTS.get(tid, {})
                    stopped_cleanly = (not entry["running"]) or (rc == 0)
                    _RESULTS[tid] = {
                        "raw": prev.get("raw", "Stream ended"),
                        "parsed": prev.get("parsed", {"label": "Stopped", "sub": "", "value": None, "max": None, "color": ""}),
                        "ok": stopped_cleanly,
                        "rc": rc if rc is not None else 0,
                        "ts": time.time(),
                    }
            log(f"[Script Forge] Stream '{task['name']}' exited (code {rc})")

    threading.Thread(target=_reader, daemon=True).start()
    return True, f"Live stream '{task['name']}' started."


def _is_stream_active(task_id: str) -> bool:
    with _STATE_LOCK:
        entry = _STREAMS.get(task_id)
        if not entry:
            return False
        proc = entry.get("proc")
        return bool(proc and proc.poll() is None)


def _make_progress_bar_uri(pct: float, title: str, readout: str, fill_hex: str, span: int = 1, theme: dict | None = None) -> str:
    clamped = max(0.0, min(100.0, float(pct)))
    t = theme if isinstance(theme, dict) else {}
    bg = t.get("panel") or "#141118"
    border = t.get("border") or "rgba(255,255,255,0.12)"
    txt = t.get("text") or "#f8fafc"
    sub = t.get("muted") or "#cbd5e1"
    default_accent = t.get("accent") or "#f59e0b"
    color = fill_hex if _HEX_COLOR_RE.match(fill_hex or "") else default_accent

    if span > 1:
        w = 86.0 * max(2, min(4, span))
        h = 94.0
        bw = w - 20.0
        bar_w = round((clamped / 100.0) * bw, 1)
        safe_title = _xml_escape((title or "")[: span * 9])
        safe_readout = _xml_escape((readout or f"{int(round(clamped))}%")[:10])
        fill_rect = f'<rect x="10" y="72" width="{bar_w:.1f}" height="10" rx="5" fill="{color}"/>' if bar_w > 0.5 else ""
        svg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.0f} {h:.0f}" preserveAspectRatio="none">'
            f'<text x="10" y="28" fill="{sub}" font-family="Segoe UI, sans-serif" font-size="13" font-weight="700">{safe_title}</text>'
            f'<text x="{w - 10:.0f}" y="54" text-anchor="end" fill="{txt}" font-family="Segoe UI, sans-serif" font-size="21" font-weight="800">{safe_readout}</text>'
            f'<rect x="10" y="72" width="{bw:.1f}" height="10" rx="5" fill="{border}"/>'
            f'{fill_rect}'
            '</svg>'
        )
        return "data:image/svg+xml;utf8," + urllib.parse.quote(svg, safe="")

    bar_w = round((clamped / 100.0) * 56.0, 1)
    safe_title = _xml_escape((title or "")[:12])
    safe_readout = _xml_escape((readout or f"{int(round(clamped))}%")[:10])
    fill_rect_sm = f'<rect x="8" y="35" width="{bar_w}" height="10" rx="5" fill="{color}"/>' if bar_w > 0.5 else ""
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 72 72">'
        f'<rect x="2" y="2" width="68" height="68" rx="12" fill="{bg}" stroke="{border}" stroke-width="2"/>'
        f'<text x="36" y="26" text-anchor="middle" fill="{txt}" font-family="sans-serif" font-size="14" font-weight="700">{safe_readout}</text>'
        f'<rect x="8" y="35" width="56" height="10" rx="5" fill="{border}"/>'
        f'{fill_rect_sm}'
        f'<text x="36" y="60" text-anchor="middle" fill="{sub}" font-family="sans-serif" font-size="9.5" font-weight="600">{safe_title}</text>'
        '</svg>'
    )
    return "data:image/svg+xml;utf8," + urllib.parse.quote(svg, safe="")


# Lifecycle, dynamic options & setup commands
def on_load(ctx: dict):
    _ensure_data_dir(ctx)
    _load_tasks(force=True)


def on_unload():
    with _STATE_LOCK:
        ids = list(_STREAMS.keys())
        _RUN_INFLIGHT.clear()
        _MANUALLY_STOPPED.clear()
        _STREAM_LAST_START.clear()
    for tid in ids:
        _stop_stream(tid)


def get_options(source: str) -> list:
    if source == "tasks":
        _load_tasks()
        with _STATE_LOCK:
            if not _TASKS:
                return [{"value": "", "label": "No scripts saved - add one in Setup below"}]
            out = []
            for t in _TASKS.values():
                live_tag = " · LIVE" if t["id"] in _STREAMS else ""
                out.append({
                    "value": t["id"],
                    "label": f"{t['name']} ({t['mode']}{live_tag})",
                })
            return out
    return []


def handle_command(command_id: str, payload: dict, ctx: dict) -> dict:
    _ensure_data_dir(ctx)
    _load_tasks()
    log = ctx.get("log", print)

    if command_id in ("save_task", "test_new_task"):
        name = str(payload.get("task_name") or "").strip()[:48]
        exe = str(payload.get("executable") or "").strip()[:260]
        args = str(payload.get("arguments") or "").strip()[:1000]
        cwd = str(payload.get("cwd") or "").strip()[:260]
        mode = str(payload.get("mode") or "poll")
        if mode not in ("once", "poll", "stream"):
            mode = "poll"
        try:
            timeout_sec = max(1, min(60, int(payload.get("timeout_sec") or 10)))
        except (TypeError, ValueError):
            timeout_sec = 10

        if not name:
            return {"ok": False, "message": "Enter a Task Name first.", "refresh_options": False}
        resolved_exe, exe_err = _resolve_executable(exe)
        if not resolved_exe:
            return {"ok": False, "message": exe_err or f"Executable '{exe}' was not found.", "refresh_options": False}
        if cwd and not _safe_cwd(cwd):
            return {"ok": False, "message": f"Working directory does not exist: {cwd}", "refresh_options": False}

        tid = _slugify(name)
        rec = {
            "id": tid,
            "name": name,
            "executable": exe,
            "arguments": args,
            "cwd": cwd,
            "mode": mode,
            "timeout_sec": timeout_sec,
        }
        with _STATE_LOCK:
            _TASKS[tid] = rec
        if not _save_tasks(log=log):
            return {"ok": False, "message": "Could not write tasks.json to disk.", "refresh_options": False}
        log(f"[Script Forge] Saved task '{name}' ({exe})")

        if command_id == "test_new_task":
            if mode == "stream":
                ok, msg = _start_stream(rec, log=log)
                return {"ok": ok, "message": msg, "refresh_options": True}
            res = _run_task_once(rec)
            snippet = (res["raw"] or "(no output)")[:90]
            return {
                "ok": res["ok"],
                "message": f"Saved '{name}'. Exit {res['rc']}: {snippet}",
                "refresh_options": True,
            }

        return {"ok": True, "message": f"Saved script task '{name}'. Assign it to any key!", "refresh_options": True}

    if command_id == "test_task":
        tid = str(payload.get("task_id") or "").strip()
        with _STATE_LOCK:
            task = dict(_TASKS[tid]) if tid in _TASKS else None
        if not task:
            return {"ok": False, "message": "Select a saved script task first.", "refresh_options": False}
        if task.get("mode") == "stream":
            ok, msg = _start_stream(task, log=log)
            return {"ok": ok, "message": msg, "refresh_options": True}
        res = _run_task_once(task)
        snippet = (res["raw"] or "(no output)")[:100]
        return {"ok": res["ok"], "message": f"Exit {res['rc']}: {snippet}", "refresh_options": True}

    if command_id == "stop_stream":
        tid = str(payload.get("task_id") or "").strip()
        if _stop_stream(tid, manual=True):
            return {"ok": True, "message": "Stopped live stream.", "refresh_options": True}
        return {"ok": False, "message": "No active live stream for that task.", "refresh_options": False}

    if command_id == "remove_task":
        tid = str(payload.get("task_id") or "").strip()
        _stop_stream(tid, manual=False)
        with _STATE_LOCK:
            removed = _TASKS.pop(tid, None)
            _RESULTS.pop(tid, None)
            _MANUALLY_STOPPED.discard(tid)
            _STREAM_LAST_START.pop(tid, None)
        _save_tasks()
        if not removed:
            return {"ok": False, "message": "Task not found.", "refresh_options": False}
        return {"ok": True, "message": f"Deleted task '{removed['name']}'.", "refresh_options": True}

    return {"ok": False, "message": f"Unknown command '{command_id}'", "refresh_options": False}


# Action execution & live widgets
def _resolve_task(task_id: str) -> dict | None:
    _load_tasks()
    with _STATE_LOCK:
        if task_id and task_id in _TASKS:
            return dict(_TASKS[task_id])
        if _TASKS:
            return dict(next(iter(_TASKS.values())))
    return None


def execute(action_id: str, params: dict, ctx: dict):
    _ensure_data_dir(ctx)
    log = ctx.get("log", print)

    if action_id == "refresh_all":
        with _STATE_LOCK:
            _RESULTS.clear()
        log("[Script Forge] Cleared cached outputs - all feeds will refresh on next poll.")
        return

    task = _resolve_task(str(params.get("task_id") or ""))
    if not task:
        log("[Script Forge] No script tasks registered yet. Open Script Forge Setup.")
        return

    if action_id == "run_task":
        extra = str(params.get("extra_args") or "")
        res = _run_task_once(task, extra_args=extra)
        log(f"[Script Forge] Ran '{task['name']}' (exit {res['rc']}): {(res['raw'] or '')[:100]}")
        if params.get("show_output", True):
            sid = ctx.get("slot_id")
            set_lbl = ctx.get("set_slot_label")
            if sid and callable(set_lbl):
                p = res["parsed"]
                line1 = p.get("label") or ("OK" if res["ok"] else f"Exit {res['rc']}")
                line2 = p.get("sub") or task["name"][:12]
                set_lbl(sid, f"{line1[:13]}\n{line2[:13]}")
        return

    if action_id == "stream_control":
        cmd = str(params.get("command") or "toggle")
        active = _is_stream_active(task["id"])
        if cmd == "stop" or (cmd == "toggle" and active):
            _stop_stream(task["id"], manual=True)
            log(f"[Script Forge] Stopped stream '{task['name']}'")
        else:
            ok, msg = _start_stream(task, log=log)
            log(f"[Script Forge] {msg}")
        return

    if action_id == "send_stdin":
        msg = str(params.get("message") or "").replace("\r", "").replace("\n", " ")[:512]
        with _STATE_LOCK:
            entry = _STREAMS.get(task["id"])
        proc = entry.get("proc") if entry else None
        if not proc or proc.poll() is not None or not proc.stdin:
            log(f"[Script Forge] Stream '{task['name']}' is not currently running.")
            return
        try:
            proc.stdin.write(msg + "\n")
            proc.stdin.flush()
            log(f"[Script Forge] Sent input to '{task['name']}': {msg[:60]}")
        except Exception as exc:
            log(f"[Script Forge] Could not write to stream stdin: {exc}")


def _run_task_async(task: dict, extra_args: str = ""):
    """Run a task on a deduplicated background daemon thread so UI/widget presses never block."""
    tid = task["id"]
    with _STATE_LOCK:
        if tid in _RUN_INFLIGHT:
            return
        _RUN_INFLIGHT.add(tid)

    def _worker():
        try:
            _run_task_once(task, extra_args=extra_args)
        finally:
            with _STATE_LOCK:
                _RUN_INFLIGHT.discard(tid)

    threading.Thread(target=_worker, daemon=True).start()


def _get_or_poll_result(task: dict, min_interval: int, log=print) -> dict:
    tid = task["id"]
    if task.get("mode") == "stream":
        if not _is_stream_active(tid):
            now = time.time()
            with _STATE_LOCK:
                manually_stopped = tid in _MANUALLY_STOPPED
                last_start = _STREAM_LAST_START.get(tid, 0.0)
            if not manually_stopped and (now - last_start) >= 15.0:
                _start_stream(task, log=log)
        with _STATE_LOCK:
            return dict(_RESULTS.get(tid) or {"raw": "Stopped" if tid in _MANUALLY_STOPPED else "Waiting...", "parsed": {"label": "Stopped" if tid in _MANUALLY_STOPPED else "Waiting...", "sub": task["name"][:12], "value": None, "max": None, "color": ""}, "ok": True, "rc": 0, "ts": 0})

    now = time.time()
    with _STATE_LOCK:
        cached = _RESULTS.get(tid)
    if cached and (now - cached.get("ts", 0)) < max(2, min_interval):
        return cached
    # Non-blocking stale-while-revalidate refresh
    _run_task_async(task)
    if cached:
        return cached
    return {
        "raw": "Running...",
        "parsed": {"label": "Running...", "sub": task["name"][:12], "value": None, "max": None, "color": ""},
        "ok": True,
        "rc": 0,
        "ts": 0,
    }


def poll_widget(widget_id: str, params: dict, ctx: dict):
    _ensure_data_dir(ctx)
    log = ctx.get("log", print)
    task = _resolve_task(str(params.get("task_id") or ""))
    if not task:
        if widget_id == "progress_bar":
            try:
                span = max(1, min(4, int(params.get("span") or 1)))
            except (TypeError, ValueError):
                span = 1
            if span > 1:
                theme = ctx.get("theme") if isinstance(ctx, dict) else None
                uri = _make_progress_bar_uri(0.0, "Add Script", "Setup", "", span=span, theme=theme)
                return {"label": "", "image": uri, "color": "", "col_span": span}
        return {"label": "Add Script\nin Setup", "color": ""}

    try:
        min_int = max(2, min(3600, int(params.get("poll_seconds") or 5)))
    except (TypeError, ValueError):
        min_int = 5

    res = _get_or_poll_result(task, min_int, log=log)
    p = res.get("parsed") or {}

    if widget_id == "live_text":
        line1 = p.get("label") or ("OK" if res.get("ok") else f"Err {res.get('rc')}")
        fallback_sub = str(params.get("title_prefix") or "").strip() or task["name"][:12]
        line2 = p.get("sub") or fallback_sub
        return {"label": f"{line1[:14]}\n{line2[:14]}", "color": p.get("color") or ""}

    if widget_id == "progress_bar":
        try:
            max_val = float(p.get("max") or params.get("max_value") or 100)
        except (TypeError, ValueError):
            max_val = 100.0
        if max_val <= 0:
            max_val = 100.0
        val = p.get("value")
        pct = (float(val) / max_val) * 100.0 if val is not None else 0.0
        unit = ("%" if params.get("unit") is None else str(params.get("unit")))[:4]
        readout = f"{int(round(val))}{unit}" if val is not None else "--"
        title = p.get("label") or task["name"][:12]
        try:
            span = max(1, min(4, int(params.get("span") or 1)))
        except (TypeError, ValueError):
            span = 1
        bar_col_param = str(params.get("bar_color") or "auto")
        fill = p.get("color") or ("" if bar_col_param == "auto" else bar_col_param)
        theme = ctx.get("theme") if isinstance(ctx, dict) else None
        uri = _make_progress_bar_uri(pct, title, readout, fill, span=span, theme=theme)
        out = {"label": "", "image": uri, "color": ""}
        if span > 1:
            out["col_span"] = span
        return out

    if widget_id == "status_led":
        ok = bool(res.get("ok"))
        ok_lbl = str(params.get("ok_label") or "Healthy")[:13]
        fail_lbl = str(params.get("fail_label") or "Alert")[:13]
        line1 = p.get("label") or (ok_lbl if ok else fail_lbl)
        color = p.get("color") or ("#166534" if ok else "#991b1b")
        return {"label": f"{line1[:13]}\n{task['name'][:12]}", "color": color}

    return {"label": task["name"][:12]}


def on_widget_press(widget_id: str, params: dict, ctx: dict):
    _ensure_data_dir(ctx)
    tid = str(params.get("task_id") or "")
    if widget_id == "live_text":
        pa = str(params.get("press_action") or "refresh")
        if pa == "none":
            return
        if pa == "toggle_stream":
            execute("stream_control", {"task_id": tid, "command": "toggle"}, ctx)
            return
    task = _resolve_task(tid)
    if task:
        if task.get("mode") == "stream":
            _start_stream(task, log=ctx.get("log", print))
        else:
            _run_task_async(task)
