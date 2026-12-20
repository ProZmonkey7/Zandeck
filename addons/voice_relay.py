"""
Zandeck Add-On: Voice Relay (Smart Assistant Command Bridge)
Drop this file into your Zandeck `addons/` folder and click "Reload Folder".

Send preset natural-language smart-home & assistant commands from a single key,
hear spoken replies through your PC speakers, and press the key again to silence
the voice response immediately. Supports multi-profile setups, Assistant Relay
bridges, Home Assistant Assist Conversation API, and custom webhook endpoints.

Uses only stdlib/bundled packages - uses Python stdlib + `requests` + native OS TTS.
"""

import ipaddress
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.parse

try:
    import requests
except ImportError:
    requests = None


# CUSTOM VOICE RELAY SVGs (32x32, assistant blue/cyan aesthetic)
_SVG_VOICE = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<circle cx="10" cy="14" r="4" fill="#3b82f6"/>'
    '<circle cx="20.5" cy="11" r="2.8" fill="#ef4444"/>'
    '<circle cx="20.5" cy="19" r="3.4" fill="#eab308"/>'
    '<circle cx="26" cy="14.5" r="1.8" fill="#22c55e"/>'
    '<circle cx="11" cy="22.5" r="2.2" fill="#f3e5d8"/>'
    '</svg>'
)

_SVG_BROADCAST = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<path d="M6 14h5l11-6v16l-11-6H6a1.5 1.5 0 0 1-1.5-1.5v-1A1.5 1.5 0 0 1 6 14Z" '
    'fill="rgba(59,130,246,0.2)" stroke="#f3e5d8" stroke-width="2" stroke-linejoin="round"/>'
    '<path d="M25 11.5a6.5 6.5 0 0 1 0 9" fill="none" stroke="#3b82f6" stroke-width="2.2" stroke-linecap="round"/>'
    '</svg>'
)

_SVG_SILENCE = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<circle cx="16" cy="16" r="11" fill="rgba(59,130,246,0.16)" stroke="#f3e5d8" stroke-width="2"/>'
    '<path d="M11 11l10 10M21 11L11 21" stroke="#3b82f6" stroke-width="2.4" stroke-linecap="round"/>'
    '</svg>'
)

_SVG_ROUTINE = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<rect x="5" y="6" width="22" height="20" rx="4" fill="rgba(59,130,246,0.16)" stroke="#f3e5d8" stroke-width="2"/>'
    '<path d="M10 12h12M10 16h9M10 20h12" stroke="#3b82f6" stroke-width="2.2" stroke-linecap="round"/>'
    '</svg>'
)


# Add-on manifest
ADDON = {
    "id": "voice_relay",
    "name": "Voice Relay",
    "version": "1.0.0",
    "author": "Zandeck",
    "description": (
        "Trigger natural-language smart-home and assistant commands with a single key, "
        "hear spoken replies on your PC speakers (tap again to silence), and run multi-step voice routines."
    ),
    "color": "#3b82f6",
    "icons": {
        "voice": _SVG_VOICE,
        "broadcast": _SVG_BROADCAST,
        "silence": _SVG_SILENCE,
        "routine": _SVG_ROUTINE,
    },
    "setup": [
        {
            "id": "add_profile",
            "title": "1. Connect Assistant Bridge / Account Profile",
            "description": (
                "Connect a Home Assistant Assist server (/api/conversation/process), an Assistant Relay "
                "server (/assistant), or a custom assistant webhook. Supports multiple user profiles."
            ),
            "fields": [
                {
                    "name": "profile_name",
                    "label": "Account / Profile Name",
                    "type": "text",
                    "default": "Primary Home",
                    "placeholder": "e.g. Primary Home or Office",
                },
                {
                    "name": "backend",
                    "label": "Assistant Backend",
                    "type": "select",
                    "default": "ha_assist",
                    "options": [
                        {"value": "ha_assist", "label": "Home Assistant Assist (Conversation API)"},
                        {"value": "assistant_relay", "label": "Assistant Relay (Google Home Bridge)"},
                        {"value": "webhook", "label": "Custom Assistant JSON Webhook"},
                    ],
                },
                {
                    "name": "endpoint_url",
                    "label": "Server URL",
                    "type": "text",
                    "default": "",
                    "placeholder": "http://homeassistant.local:8123 or http://192.168.1.40:3000/assistant",
                },
                {
                    "name": "auth_token",
                    "label": "Access Token / Relay User (Optional)",
                    "type": "text",
                    "default": "",
                    "placeholder": "HA Long-Lived Token or Assistant Relay user name",
                },
                {
                    "name": "agent_id",
                    "label": "HA Conversation Agent ID (Optional)",
                    "type": "text",
                    "default": "",
                    "placeholder": "Leave blank to auto-detect Gemini/AI (e.g. conversation.google_generative_ai)",
                },
                {
                    "name": "language",
                    "label": "Language",
                    "type": "select",
                    "default": "en-US",
                    "options": [
                        {"value": "en-US", "label": "English (US)"},
                        {"value": "en-GB", "label": "English (UK)"},
                        {"value": "es-ES", "label": "Español"},
                        {"value": "de-DE", "label": "Deutsch"},
                        {"value": "fr-FR", "label": "Français"},
                        {"value": "pt-BR", "label": "Português"},
                    ],
                },
            ],
            "buttons": [
                {"id": "save_profile", "label": "Save Profile", "variant": "primary"},
                {"id": "test_profile", "label": "Save & Test", "variant": "secondary"},
            ],
        },
        {
            "id": "manage_profiles",
            "title": "2. Manage Profiles",
            "description": "Remove a saved Voice Relay account profile.",
            "fields": [
                {
                    "name": "profile_id",
                    "label": "Saved Profile",
                    "type": "dynamic_select",
                    "source": "profiles",
                    "default": "",
                }
            ],
            "buttons": [
                {"id": "remove_profile", "label": "Remove Profile", "variant": "secondary"},
            ],
        },
    ],
    "actions": [
        {
            "id": "ask_command",
            "label": "Voice Command",
            "description": "Send a natural-language command. Press again while speaking to silence immediately.",
            "icon": "voice",
            "fields": [
                {
                    "name": "profile_id",
                    "label": "Account Profile",
                    "type": "dynamic_select",
                    "source": "profiles",
                    "default": "",
                },
                {
                    "name": "query",
                    "label": "Command / Query",
                    "type": "text",
                    "default": "Turn on the studio lights",
                    "placeholder": "e.g. Turn on the studio lights",
                },
                {
                    "name": "speak_reply",
                    "label": "Speak response aloud on PC speakers",
                    "type": "checkbox",
                    "default": True,
                },
            ],
        },
        {
            "id": "broadcast",
            "label": "Broadcast",
            "description": "Broadcast a voice announcement to your smart speakers / relay.",
            "icon": "broadcast",
            "fields": [
                {
                    "name": "profile_id",
                    "label": "Account Profile",
                    "type": "dynamic_select",
                    "source": "profiles",
                    "default": "",
                },
                {
                    "name": "message",
                    "label": "Announcement Text",
                    "type": "text",
                    "default": "Dinner is ready!",
                    "placeholder": "Message to broadcast...",
                },
                {
                    "name": "speak_local",
                    "label": "Also speak locally on PC",
                    "type": "checkbox",
                    "default": False,
                },
            ],
        },
        {
            "id": "run_routine",
            "label": "Voice Routine",
            "description": "Send multiple semicolon-separated smart commands in sequence.",
            "icon": "routine",
            "fields": [
                {
                    "name": "profile_id",
                    "label": "Account Profile",
                    "type": "dynamic_select",
                    "source": "profiles",
                    "default": "",
                },
                {
                    "name": "commands",
                    "label": "Commands (separated by ;)",
                    "type": "text",
                    "default": "Turn on desk lamp; Set office lights to 50%",
                    "placeholder": "Cmd 1; Cmd 2; Cmd 3",
                },
            ],
        },
        {
            "id": "stop_speaking",
            "label": "Silence Reply",
            "description": "Immediately stop any active spoken assistant response.",
            "icon": "silence",
            "fields": [],
        },
    ],
    "widgets": [
        {
            "id": "assistant_tile",
            "label": "Assistant Live",
            "description": "Shows speaking status or last reply snippet. Press to silence immediately.",
            "icon": "voice",
            "interval": 2,
            "fields": [],
        }
    ],
    "example_boards": [
        {
            "id": "voice_relay_assistant",
            "name": "Voice Relay Assistant",
            "description": "Live assistant status tile, silent voice commands, room broadcasts, multi-step routines, and instant Stop Speaking.",
            "slots": {
                "1": {"label": "Assistant", "type": "addon_widget", "color": "", "data": {"addon_id": "voice_relay", "widget_id": "assistant_tile", "params": {}}},
                "2": {"label": "Weather", "type": "addon", "color": "", "icon": "globe_ext", "data": {"addon_id": "voice_relay", "action_id": "ask_command", "params": {"profile_id": "", "query": "What is the weather forecast today?", "speak_reply": True}}},
                "3": {"label": "Lights On", "type": "addon", "color": "", "icon": "toggle", "data": {"addon_id": "voice_relay", "action_id": "ask_command", "params": {"profile_id": "", "query": "Turn on the studio lights", "speak_reply": False}}},
                "4": {"label": "Lights Off", "type": "addon", "color": "", "icon": "power", "data": {"addon_id": "voice_relay", "action_id": "ask_command", "params": {"profile_id": "", "query": "Turn off the studio lights", "speak_reply": False}}},
                "5": {"label": "Silence", "type": "addon", "color": "#991b1b", "icon": "vol_mute", "data": {"addon_id": "voice_relay", "action_id": "stop_speaking", "params": {}}},
                "6": {"label": "Dinner!", "type": "addon", "color": "", "icon": "sound", "data": {"addon_id": "voice_relay", "action_id": "broadcast", "params": {"profile_id": "", "message": "Dinner is ready!", "speak_local": False}}},
                "7": {"label": "Going Live", "type": "addon", "color": "", "icon": "ptt", "data": {"addon_id": "voice_relay", "action_id": "broadcast", "params": {"profile_id": "", "message": "I am going live now, please knock before entering.", "speak_local": False}}},
                "11": {"label": "Morning", "type": "addon", "color": "", "icon": "clock", "data": {"addon_id": "voice_relay", "action_id": "run_routine", "params": {"profile_id": "", "commands": "Turn on desk lamp; Set office lights to 80%"}}},
                "12": {"label": "Goodnight", "type": "addon", "color": "", "icon": "power", "data": {"addon_id": "voice_relay", "action_id": "run_routine", "params": {"profile_id": "", "commands": "Turn off all lights; Set thermostat to 68 degrees"}}},
                "15": {"label": "Next Deck", "type": "switch_profile", "color": "", "icon": "swap", "data": {"profile_id": "_next"}},
            },
        },
    ],
}


# State, validation, bridge dispatch & safe local tts
_STATE_LOCK = threading.RLock()
_TTS_LOCK = threading.Lock()
_DATA_DIR = ""
_LOADED = False
_LOADED_DIR = ""
_PROFILES: dict = {}
_AGENT_CACHE: dict = {}
_TTS_PROC = None
_TTS_GEN = 0
_ROUTINE_GEN = 0
_LAST_REPLY = "Ready"
_SPEAKING = False

_SAFE_ID_RE = re.compile(r"^[a-z0-9_]{1,48}$")


def _ensure_data_dir(ctx: dict | None = None) -> str:
    global _DATA_DIR
    if ctx and ctx.get("data_dir"):
        _DATA_DIR = str(ctx["data_dir"])
    elif not _DATA_DIR:
        _DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".data", "voice_relay")
    os.makedirs(_DATA_DIR, exist_ok=True)
    return _DATA_DIR


def _profiles_file() -> str:
    return os.path.join(_ensure_data_dir(), "profiles.json")


def _slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")[:36]
    return s or f"prof_{int(time.time()) % 100000}"


def _validate_url(raw_url: str) -> tuple[str, str]:
    s = str(raw_url or "").strip().rstrip("/")
    if not s:
        return "", "Enter a server URL."
    if "://" not in s:
        if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:(?!\d)", s):
            return "", "Only http:// and https:// URLs are allowed."
        host_part = s.split("/", 1)[0]
        is_local_or_port = (
            ":" in host_part
            or host_part.lower() in ("localhost",)
            or host_part.lower().endswith((".local", ".lan", ".home", ".internal"))
        )
        try:
            ipaddress.ip_address(host_part.strip("[]"))
            is_local_or_port = True
        except ValueError:
            pass
        s = ("http://" if is_local_or_port else "https://") + s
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
        return "", "Invalid server hostname."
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


def _load_profiles(force: bool = False):
    global _LOADED, _LOADED_DIR
    cur_dir = _ensure_data_dir()
    with _STATE_LOCK:
        if not force and _LOADED and _LOADED_DIR == cur_dir:
            return
    path = _profiles_file()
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
            if not isinstance(rec, dict) or not _SAFE_ID_RE.match(str(pid)):
                continue
            url, err = _validate_url(rec.get("endpoint_url", ""))
            if err:
                continue
            loaded[str(pid)] = {
                "id": str(pid),
                "name": str(rec.get("name") or pid)[:40],
                "backend": str(rec.get("backend") or "ha_assist"),
                "endpoint_url": url,
                "auth_token": str(rec.get("auth_token") or "")[:1024],
                "agent_id": str(rec.get("agent_id") or "")[:120],
                "language": str(rec.get("language") or "en-US")[:12],
            }
        with _STATE_LOCK:
            _PROFILES.clear()
            _PROFILES.update(loaded)
            _LOADED = True
            _LOADED_DIR = cur_dir
    except Exception:
        with _STATE_LOCK:
            _LOADED = True
            _LOADED_DIR = cur_dir


def _save_profiles():
    path = _profiles_file()
    with _STATE_LOCK:
        payload = dict(_PROFILES)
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
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass


def _kill_proc_quiet(proc):
    if proc and proc.poll() is None:
        try:
            proc.terminate()
        except Exception:
            pass


def _stop_tts() -> bool:
    global _TTS_PROC, _SPEAKING, _TTS_GEN
    with _TTS_LOCK:
        _TTS_GEN += 1
        proc = _TTS_PROC
        _TTS_PROC = None
        was_speaking = _SPEAKING or bool(proc and proc.poll() is None)
        _SPEAKING = False
    _kill_proc_quiet(proc)
    return was_speaking


def _build_windows_tts_script() -> str:
    """PowerShell TTS script: reads text from env var ZANDECK_TTS_TEXT safely."""
    return (
        "$t = $env:ZANDECK_TTS_TEXT; "
        "if ([string]::IsNullOrWhiteSpace($t)) { exit 0 }; "
        "try { "
        "Add-Type -AssemblyName System.Speech -ErrorAction Stop; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "$s.Speak($t); "
        "} catch { "
        "$v = New-Object -ComObject SAPI.SpVoice; "
        "$v.Speak($t) | Out-Null; "
        "}"
    )


def _speak_text(text: str):
    global _TTS_PROC, _SPEAKING, _TTS_GEN
    clean = re.sub(r"[\x00-\x1f]+", " ", str(text or "")).strip()[:400]
    if not clean:
        return

    with _TTS_LOCK:
        _TTS_GEN += 1
        my_gen = _TTS_GEN
        prev_proc = _TTS_PROC
        _TTS_PROC = None
        _SPEAKING = False
    _kill_proc_quiet(prev_proc)

    proc = None
    try:
        if sys.platform == "win32":
            ps_exe = shutil.which("powershell") or shutil.which("pwsh")
            if ps_exe:
                # Pass text via environment variable so PowerShell -Command never parses it as code
                tts_env = os.environ.copy()
                tts_env["ZANDECK_TTS_TEXT"] = clean
                proc = subprocess.Popen(
                    [ps_exe, "-NoProfile", "-WindowStyle", "Hidden", "-Command", _build_windows_tts_script()],
                    shell=False,
                    env=tts_env,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
        elif sys.platform == "darwin" and shutil.which("say"):
            proc = subprocess.Popen(["say", "--", clean], shell=False)
        elif shutil.which("espeak-ng"):
            proc = subprocess.Popen(["espeak-ng", "--", clean], shell=False)
        elif shutil.which("espeak"):
            proc = subprocess.Popen(["espeak", "--", clean], shell=False)
    except Exception:
        proc = None

    if proc is None:
        return

    with _TTS_LOCK:
        if _TTS_GEN != my_gen:
            # A newer _speak_text or _stop_tts superseded us while spawning
            stale = True
        else:
            _TTS_PROC = proc
            _SPEAKING = True
            stale = False

    if stale:
        _kill_proc_quiet(proc)
        return

    def _watch(watched_proc, watched_gen: int):
        global _SPEAKING, _TTS_PROC
        try:
            watched_proc.wait(timeout=30)
        except Exception:
            _kill_proc_quiet(watched_proc)
        with _TTS_LOCK:
            if _TTS_GEN == watched_gen and _TTS_PROC is watched_proc:
                _TTS_PROC = None
                _SPEAKING = False

    threading.Thread(target=_watch, args=(proc, my_gen), daemon=True).start()


def _list_ha_agents(base: str, headers: dict) -> tuple[list[str], bool]:
    """Return (sorted list of custom conversation.* agent IDs, request_ok)."""
    cands = []
    ok = False
    try:
        r = requests.get(f"{base}/api/states", headers=headers, timeout=6.0)
        if r.status_code == 200:
            ok = True
            states = r.json()
            if isinstance(states, list):
                for st in states:
                    eid = str((st or {}).get("entity_id") or "")
                    if eid.startswith("conversation.") and eid != "conversation.home_assistant":
                        fname = str(((st or {}).get("attributes") or {}).get("friendly_name") or "")
                        cands.append((eid, fname.lower()))
    except Exception:
        pass
    preferred_kw = ("gemini", "google", "openai", "gpt", "claude", "ollama", "llama", "ai", "llm")
    cands.sort(key=lambda item: (0 if any(k in f"{item[0].lower()} {item[1]}" for k in preferred_kw) else 1, len(item[0]), item[0]))
    return [eid for eid, _ in cands], ok


def _discover_ha_agent_id(base: str, headers: dict) -> str:
    """Find a configured AI conversation agent (e.g. Gemini) in Home Assistant."""
    with _STATE_LOCK:
        if base in _AGENT_CACHE:
            return _AGENT_CACHE[base]
    agents, ok = _list_ha_agents(base, headers)
    found = agents[0] if agents else ""
    if ok:
        with _STATE_LOCK:
            _AGENT_CACHE[base] = found
    return found


def _send_to_profile(profile: dict, query: str, is_broadcast: bool = False) -> tuple[bool, str]:
    if requests is None:
        return False, "Python 'requests' required."
    backend = profile.get("backend", "ha_assist")
    url = profile["endpoint_url"]
    token = profile.get("auth_token", "")
    lang = profile.get("language", "en-US")

    try:
        if backend == "ha_assist":
            parsed = urllib.parse.urlparse(url)
            base = f"{parsed.scheme}://{parsed.netloc}" if parsed.scheme and parsed.netloc else url.rstrip("/")
            headers = {"Content-Type": "application/json"}
            if token:
                headers["Authorization"] = f"Bearer {token}"
            text = f"broadcast {query}" if is_broadcast else query
            payload = {"text": text, "language": lang[:2]}
            agent_id = str(profile.get("agent_id") or "").strip() or _discover_ha_agent_id(base, headers)
            if agent_id:
                payload["agent_id"] = agent_id
            # Modern Home Assistant Assist REST service endpoint (returns full speech response)
            ep_svc = f"{base}/api/services/conversation/process?return_response"
            r = requests.post(ep_svc, json=payload, headers=headers, timeout=30.0)
            if r.status_code in (400, 404, 405):
                # Fallback for older Home Assistant versions
                ep_legacy = f"{base}/api/conversation/process"
                r = requests.post(ep_legacy, json=payload, headers=headers, timeout=30.0)
            if r.status_code >= 400:
                detail = ""
                try:
                    detail = f" ({r.text.strip()[:80]})" if r.text.strip() else ""
                except Exception:
                    pass
                return False, f"HA Assist HTTP {r.status_code}{detail}"
            try:
                d = r.json() if r.content else {}
            except ValueError:
                return False, "HA Assist returned non-JSON response."
            resp_obj = d.get("service_response") if isinstance(d, dict) and isinstance(d.get("service_response"), dict) else d
            speech = (((resp_obj.get("response") or {}).get("speech") or {}).get("plain") or {}).get("speech") if isinstance(resp_obj, dict) else None
            return True, str(speech or "Done.")[:260]

        if backend == "assistant_relay":
            ep = url if url.endswith("/assistant") else f"{url}/assistant"
            body = {"command": query, "broadcast": bool(is_broadcast), "converse": not is_broadcast}
            if token:
                body["user"] = token
            r = requests.post(ep, json=body, timeout=8.0)
            if r.status_code >= 400:
                return False, f"Assistant Relay HTTP {r.status_code}"
            try:
                d = r.json() if r.content else {}
            except ValueError:
                d = {}
            reply = (d.get("response") if isinstance(d, dict) else None) or ("Broadcast sent." if is_broadcast else "Done.")
            return True, str(reply)[:260]

        # Generic JSON webhook
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        r = requests.post(
            url,
            json={"command": query, "broadcast": bool(is_broadcast), "language": lang},
            headers=headers,
            timeout=8.0,
        )
        if r.status_code >= 400:
            return False, f"Webhook HTTP {r.status_code}"
        try:
            d = r.json()
            reply = d.get("speech") or d.get("response") or d.get("message") or "OK"
            return True, str(reply)[:260]
        except Exception:
            return True, (r.text.strip() or "OK")[:260]
    except Exception as exc:
        return False, str(exc)[:140]


def _resolve_profile(profile_id: str) -> dict | None:
    _load_profiles()
    with _STATE_LOCK:
        if profile_id and profile_id in _PROFILES:
            return dict(_PROFILES[profile_id])
        if _PROFILES:
            return dict(next(iter(_PROFILES.values())))
    return None


# Lifecycle, dynamic options & setup commands
def on_load(ctx: dict):
    _ensure_data_dir(ctx)
    _load_profiles(force=True)


def on_unload():
    global _ROUTINE_GEN
    with _STATE_LOCK:
        _ROUTINE_GEN += 1
    _stop_tts()


def get_options(source: str) -> list:
    if source == "profiles":
        _load_profiles()
        with _STATE_LOCK:
            profs = list(_PROFILES.values())
        if not profs:
            return [{"value": "", "label": "No assistant profiles saved - add one in Setup"}]
        return [{"value": p["id"], "label": f"{p['name']} ({p['backend']})"} for p in profs]
    return []


def handle_command(command_id: str, payload: dict, ctx: dict) -> dict:
    _ensure_data_dir(ctx)
    _load_profiles()

    if command_id in ("save_profile", "test_profile"):
        name = (str(payload.get("profile_name") or "").strip() or "Primary Home")[:40]
        backend = str(payload.get("backend") or "ha_assist")
        if backend not in ("ha_assist", "assistant_relay", "webhook"):
            backend = "ha_assist"
        url, err = _validate_url(payload.get("endpoint_url", ""))
        if err:
            return {"ok": False, "message": err, "refresh_options": False}
        pid = _slugify(name)
        raw_tok = str(payload.get("auth_token") or "").strip()
        if raw_tok.lower().startswith("bearer "):
            raw_tok = raw_tok[7:].strip()
        with _STATE_LOCK:
            existing_tok = str((_PROFILES.get(pid) or {}).get("auth_token") or "")
        final_tok = (raw_tok or existing_tok)[:1024]
        rec = {
            "id": pid,
            "name": name,
            "backend": backend,
            "endpoint_url": url,
            "auth_token": final_tok,
            "agent_id": str(payload.get("agent_id") or "").strip()[:120],
            "language": str(payload.get("language") or "en-US")[:12],
        }
        with _STATE_LOCK:
            _PROFILES[pid] = rec
            _AGENT_CACHE.clear()
        _save_profiles()
        if command_id == "test_profile":
            ok, reply = _send_to_profile(rec, "Hello")
            base_origin = f"{urllib.parse.urlparse(url).scheme}://{urllib.parse.urlparse(url).netloc}"
            with _STATE_LOCK:
                cached_agent = _AGENT_CACHE.get(base_origin, "")
            used_agent = rec.get("agent_id") or cached_agent
            agent_note = f" [{used_agent}]" if used_agent else " [default local agent]"
            avail_note = ""
            if backend == "ha_assist":
                hdrs = {"Authorization": f"Bearer {final_tok}"} if final_tok else {}
                avail, _ = _list_ha_agents(base_origin, hdrs)
                if len(avail) > 1:
                    avail_note = f" | Available: {', '.join(avail)}"
            return {"ok": ok, "message": f"Saved '{name}'{agent_note}. Response: {reply}{avail_note}", "refresh_options": True}
        return {"ok": True, "message": f"Saved Voice Relay profile '{name}'.", "refresh_options": True}

    if command_id == "remove_profile":
        pid = str(payload.get("profile_id") or "")
        with _STATE_LOCK:
            removed = _PROFILES.pop(pid, None)
        _save_profiles()
        if not removed:
            return {"ok": False, "message": "Profile not found.", "refresh_options": False}
        return {"ok": True, "message": f"Removed profile '{removed['name']}'.", "refresh_options": True}

    return {"ok": False, "message": f"Unknown command '{command_id}'", "refresh_options": False}


# Actions & live widget
def execute(action_id: str, params: dict, ctx: dict):
    global _LAST_REPLY, _ROUTINE_GEN
    _ensure_data_dir(ctx)
    log = ctx.get("log", print)

    if action_id == "stop_speaking":
        with _STATE_LOCK:
            _ROUTINE_GEN += 1
        _stop_tts()
        log("[Voice Relay] Silenced voice output.")
        return

    # Press-again-to-silence when already speaking
    if action_id == "ask_command":
        if _stop_tts():
            log("[Voice Relay] Silenced active speech.")
            return

    profile = _resolve_profile(str(params.get("profile_id") or ""))
    if not profile:
        log("[Voice Relay] No profile configured yet. Open Voice Relay Setup.")
        return

    if action_id == "ask_command":
        query = str(params.get("query") or "").strip()[:240]
        if not query:
            return
        ok, reply = _send_to_profile(profile, query, is_broadcast=False)
        with _STATE_LOCK:
            _LAST_REPLY = reply if ok else "Err"
        log(f"[Voice Relay] '{query}' -> {reply}")
        if ok and bool(params.get("speak_reply", True)):
            _speak_text(reply)
        return

    if action_id == "broadcast":
        msg = str(params.get("message") or "").strip()[:240]
        if not msg:
            return
        ok, reply = _send_to_profile(profile, msg, is_broadcast=True)
        with _STATE_LOCK:
            _LAST_REPLY = "Broadcast" if ok else "Err"
        log(f"[Voice Relay] Broadcast '{msg}' -> {reply}")
        if bool(params.get("speak_local", False)):
            _speak_text(msg)
        return

    if action_id == "run_routine":
        raw = str(params.get("commands") or "")
        cmds = [c.strip() for c in raw.split(";") if c.strip()][:8]
        if not cmds:
            return
        with _STATE_LOCK:
            _ROUTINE_GEN += 1
            my_rgen = _ROUTINE_GEN
            _LAST_REPLY = f"0/{len(cmds)} cmds"

        def _routine_worker():
            global _LAST_REPLY
            completed = 0
            for idx, c in enumerate(cmds):
                with _STATE_LOCK:
                    if _ROUTINE_GEN != my_rgen:
                        log("[Voice Relay] Routine cancelled.")
                        return
                ok, reply = _send_to_profile(profile, c, is_broadcast=False)
                completed += 1
                log(f"[Voice Relay] Routine ({idx + 1}/{len(cmds)}) '{c}' -> {reply}")
                with _STATE_LOCK:
                    _LAST_REPLY = f"Ran {completed}/{len(cmds)}"
                if idx + 1 < len(cmds):
                    time.sleep(0.25)
            with _STATE_LOCK:
                if _ROUTINE_GEN == my_rgen:
                    _LAST_REPLY = f"Ran {completed} cmds"

        threading.Thread(target=_routine_worker, daemon=True).start()


def poll_widget(widget_id: str, params: dict, ctx: dict):
    with _TTS_LOCK:
        speaking = _SPEAKING
    with _STATE_LOCK:
        reply = _LAST_REPLY
    if speaking:
        return {"label": "Speaking\nTap to Mute", "color": "#1d4ed8"}
    return {"label": f"Assistant\n{reply[:12]}", "color": ""}


def on_widget_press(widget_id: str, params: dict, ctx: dict):
    _stop_tts()
