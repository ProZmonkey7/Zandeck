"""
Zandeck Add-On: Remote for Roku Pro
Drop this file into your Zandeck `addons/` folder and click "Reload Folder".

Zero extra pip packages required — uses Python's standard library (SSDP UDP + XML)
and `requests` already included with Zandeck.

Tip: On each Roku device, ensure Settings -> System -> Advanced system settings ->
Control by mobile apps is set to "Enabled" (or "Permissive").
Everything stays 100% on your home network — no account, no cloud.
"""

import base64
from collections import OrderedDict
import io
import ipaddress
import json
import os
import re
import socket
import threading
import time
import urllib.parse
import xml.etree.ElementTree as ET

try:
    import requests
except ImportError:
    requests = None

try:
    from PIL import Image as _PILImage
except ImportError:
    _PILImage = None


# CUSTOM ROKU BRAND SVGs (32x32, sanitized automatically by Zandeck)
_SVG_ROKU = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<rect x="4" y="6" width="24" height="20" rx="4" fill="rgba(168,85,247,0.18)" stroke="#a855f7" stroke-width="2"/>'
    '<path d="M11 21V11h5.2a3.3 3.3 0 0 1 0 6.6H11M15.8 17.6L20.5 21" fill="none" stroke="#f3e5d8" '
    'stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"/>'
    '</svg>'
)

_SVG_DPAD = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<circle cx="16" cy="16" r="11" fill="rgba(168,85,247,0.16)" stroke="#f3e5d8" stroke-width="2"/>'
    '<path d="M16 8l2.5 3h-5L16 8ZM16 24l-2.5-3h5L16 24ZM8 16l3-2.5v5L8 16ZM24 16l-3 2.5v-5L24 16Z" fill="#f3e5d8"/>'
    '<circle cx="16" cy="16" r="2.7" fill="#a855f7"/>'
    '</svg>'
)

_SVG_PLAY = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<circle cx="16" cy="16" r="11" fill="rgba(168,85,247,0.16)" stroke="#f3e5d8" stroke-width="2"/>'
    '<path d="M13 11.5l8 4.5-8 4.5v-9Z" fill="#a855f7"/>'
    '</svg>'
)

_SVG_VOLUME = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<path d="M6 13h4.5L16 8.5v15L10.5 19H6a1 1 0 0 1-1-1v-4a1 1 0 0 1 1-1Z" '
    'fill="rgba(168,85,247,0.18)" stroke="#f3e5d8" stroke-width="2" stroke-linejoin="round"/>'
    '<path d="M20.5 12a5 5 0 0 1 0 8M23.5 9.5a8.5 8.5 0 0 1 0 13" fill="none" stroke="#a855f7" stroke-width="2.1" stroke-linecap="round"/>'
    '</svg>'
)

_SVG_KEYBOARD = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<rect x="4" y="8" width="24" height="16" rx="3" fill="rgba(168,85,247,0.16)" stroke="#f3e5d8" stroke-width="2"/>'
    '<path d="M8.5 13h2M13 13h2M17.5 13h2M22 13h1.5M8.5 17h2M13 17h2M17.5 17h2M10.5 20.5h11" '
    'stroke="#a855f7" stroke-width="2" stroke-linecap="round"/>'
    '</svg>'
)

_SVG_HDMI = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<path d="M5 11h22v7l-3 4H8l-3-4v-7Z" fill="rgba(168,85,247,0.16)" stroke="#f3e5d8" stroke-width="2" stroke-linejoin="round"/>'
    '<path d="M9 15.5h14" stroke="#a855f7" stroke-width="2.4" stroke-linecap="round"/>'
    '</svg>'
)

_SVG_APPS = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<rect x="6" y="6" width="8" height="8" rx="2" fill="#a855f7"/>'
    '<rect x="18" y="6" width="8" height="8" rx="2" fill="#f3e5d8"/>'
    '<rect x="6" y="18" width="8" height="8" rx="2" fill="#f3e5d8"/>'
    '<rect x="18" y="18" width="8" height="8" rx="2" fill="#a855f7"/>'
    '</svg>'
)

_SVG_POWER = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<path d="M11.2 9.4a9 9 0 1 0 9.6 0" fill="none" stroke="#f3e5d8" stroke-width="2.2" stroke-linecap="round"/>'
    '<path d="M16 6v9" stroke="#a855f7" stroke-width="2.4" stroke-linecap="round"/>'
    '</svg>'
)

_SVG_DIAL = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<circle cx="16" cy="16" r="10.5" fill="rgba(168,85,247,0.16)" stroke="#f3e5d8" stroke-width="2"/>'
    '<path d="M16 16l5-5" stroke="#a855f7" stroke-width="2.4" stroke-linecap="round"/>'
    '<circle cx="16" cy="16" r="2.2" fill="#f3e5d8"/>'
    '</svg>'
)


# Allowlisted roku ecp keys & popular channel presets
_ALLOWED_ECP_KEYS = {
    "Up", "Down", "Left", "Right", "Select",
    "Back", "Home", "InstantReplay", "Info",
    "Play", "Rev", "Fwd",
    "VolumeUp", "VolumeDown", "VolumeMute",
    "Power", "PowerOn", "PowerOff",
    "FindRemote", "Backspace", "Enter", "Search",
    "ChannelUp", "ChannelDown",
    "InputHDMI1", "InputHDMI2", "InputHDMI3", "InputHDMI4",
    "InputTuner", "InputAV1",
}

_POPULAR_ROKU_APPS = [
    {"value": "12", "label": "Netflix (12)"},
    {"value": "837", "label": "YouTube (837)"},
    {"value": "13", "label": "Prime Video (13)"},
    {"value": "291097", "label": "Disney+ (291097)"},
    {"value": "2285", "label": "Hulu (2285)"},
    {"value": "61322", "label": "Max (61322)"},
    {"value": "13535", "label": "Plex (13535)"},
    {"value": "592369", "label": "Jellyfin (592369)"},
    {"value": "22297", "label": "Spotify (22297)"},
    {"value": "551012", "label": "Apple TV (551012)"},
    {"value": "593099", "label": "Peacock (593099)"},
    {"value": "31440", "label": "Paramount+ (31440)"},
    {"value": "151908", "label": "The Roku Channel (151908)"},
    {"value": "41468", "label": "Tubi (41468)"},
    {"value": "2595", "label": "Crunchyroll (2595)"},
]


# Add-on manifest
ADDON = {
    "id": "roku",
    "name": "Roku Pro",
    "version": "1.0.0",
    "author": "Zandeck",
    "description": (
        "Multi-device LAN remote for Roku TVs and streaming boxes. Auto-discovers Rokus via SSDP, "
        "fetches installed apps and real channel icons, sends fast keyboard text, switches HDMI inputs, "
        "controls volume/power/Find Remote, and supports repeatable dial scrubbing."
    ),
    "color": "#a855f7",
    "icons": {
        "roku": _SVG_ROKU,
        "dpad": _SVG_DPAD,
        "play": _SVG_PLAY,
        "volume": _SVG_VOLUME,
        "keyboard": _SVG_KEYBOARD,
        "hdmi": _SVG_HDMI,
        "apps": _SVG_APPS,
        "power": _SVG_POWER,
        "dial": _SVG_DIAL,
    },
    "setup": [
        {
            "id": "discover",
            "title": "1. Auto-Discover Roku Devices",
            "description": (
                "Automatically finds every Roku TV and player on your home network via SSDP (no manual IP needed). "
                "Make sure 'Control by mobile apps' is enabled in Roku Settings -> System -> Advanced."
            ),
            "fields": [
                {
                    "name": "discovered_ip",
                    "label": "Discovered Rokus",
                    "type": "dynamic_select",
                    "source": "discovered_devices",
                }
            ],
            "buttons": [
                {"id": "search_auto_add", "label": "Search & Auto-Add All", "variant": "primary"},
                {"id": "search_devices", "label": "Search Only", "variant": "secondary"},
                {"id": "add_discovered", "label": "Add Selected", "variant": "secondary"},
            ],
        },
        {
            "id": "manual_add",
            "title": "2. Optional: Add Roku by IP",
            "description": "Use only if your router blocks local SSDP discovery.",
            "fields": [
                {"name": "ip", "label": "Roku Local IP Address", "type": "text", "placeholder": "192.168.1.60"},
                {"name": "name", "label": "Friendly Name (optional)", "type": "text", "placeholder": "Living Room Roku"},
            ],
            "buttons": [
                {"id": "add_manual", "label": "Add Roku", "variant": "primary"},
            ],
        },
        {
            "id": "manage",
            "title": "3. Manage Rokus & Installed Apps",
            "description": "Sync installed apps from your Rokus so any channel can be launched with one key.",
            "fields": [
                {
                    "name": "device_id",
                    "label": "Saved Roku Device",
                    "type": "dynamic_select",
                    "source": "devices",
                }
            ],
            "buttons": [
                {"id": "refresh_apps", "label": "Sync Installed Apps", "variant": "primary"},
                {"id": "remove_device", "label": "Remove Roku", "variant": "secondary"},
            ],
        },
    ],
    "actions": [
        {
            "id": "navigation",
            "label": "Roku Nav",
            "description": "D-pad arrows (repeat while held), OK/Select, Back, Home, Instant Replay, Info, and Channels.",
            "icon": "dpad",
            "repeatable": True,
            "fields": [
                {"name": "device", "label": "Roku Device", "type": "dynamic_select", "source": "devices"},
                {
                    "name": "button",
                    "label": "Navigation Key",
                    "type": "select",
                    "default": "Select",
                    "options": [
                        {"value": "Up", "label": "Arrow Up ↑ (Repeats)"},
                        {"value": "Down", "label": "Arrow Down ↓ (Repeats)"},
                        {"value": "Left", "label": "Arrow Left ← (Repeats)"},
                        {"value": "Right", "label": "Arrow Right → (Repeats)"},
                        {"value": "Select", "label": "OK / Select"},
                        {"value": "Back", "label": "Back"},
                        {"value": "Home", "label": "Home"},
                        {"value": "InstantReplay", "label": "Instant Replay"},
                        {"value": "Info", "label": "Options / Info (*)"},
                        {"value": "ChannelUp", "label": "Channel + (Roku TV)"},
                        {"value": "ChannelDown", "label": "Channel − (Roku TV)"},
                    ],
                },
            ],
        },
        {
            "id": "playback",
            "label": "Roku Play",
            "description": "Play / Pause, Rewind, Fast Forward, or Instant Replay.",
            "icon": "play",
            "repeatable": True,
            "fields": [
                {"name": "device", "label": "Roku Device", "type": "dynamic_select", "source": "devices"},
                {
                    "name": "command",
                    "label": "Playback Action",
                    "type": "select",
                    "default": "Play",
                    "options": [
                        {"value": "Play", "label": "Play / Pause"},
                        {"value": "Rev", "label": "Rewind"},
                        {"value": "Fwd", "label": "Fast Forward"},
                        {"value": "InstantReplay", "label": "Instant Replay"},
                    ],
                },
            ],
        },
        {
            "id": "volume",
            "label": "Roku Vol",
            "description": "Volume Up/Down (repeats while held) or Mute (availability depends on Roku/TV model).",
            "icon": "volume",
            "repeatable": True,
            "fields": [
                {"name": "device", "label": "Roku Device", "type": "dynamic_select", "source": "devices"},
                {
                    "name": "mode",
                    "label": "Volume Action",
                    "type": "select",
                    "default": "VolumeUp",
                    "options": [
                        {"value": "VolumeUp", "label": "Volume Up (Repeats)"},
                        {"value": "VolumeDown", "label": "Volume Down (Repeats)"},
                        {"value": "VolumeMute", "label": "Mute / Unmute"},
                    ],
                },
                {
                    "name": "steps",
                    "label": "Steps per Press",
                    "type": "number",
                    "default": 1,
                    "min": 1,
                    "max": 10,
                },
            ],
        },
        {
            "id": "keyboard",
            "label": "Roku Type",
            "description": "Fast direct text entry, search shortcut, Backspace, or Enter directly on your Roku.",
            "icon": "keyboard",
            "fields": [
                {"name": "device", "label": "Roku Device", "type": "dynamic_select", "source": "devices"},
                {
                    "name": "mode",
                    "label": "Keyboard Action",
                    "type": "select",
                    "default": "type_text",
                    "options": [
                        {"value": "type_text", "label": "Send Text to Field"},
                        {"value": "search_and_type", "label": "Open Search + Type Text"},
                        {"value": "backspace", "label": "Backspace"},
                        {"value": "clear_field", "label": "Clear Field (12x Backspace)"},
                        {"value": "enter", "label": "Press Enter / Submit"},
                    ],
                },
                {
                    "name": "text",
                    "label": "Text to Send",
                    "type": "text",
                    "placeholder": "e.g. Stranger Things",
                },
                {
                    "name": "press_enter",
                    "label": "Press Enter after typing",
                    "type": "checkbox",
                    "default": False,
                },
            ],
        },
        {
            "id": "tv_input",
            "label": "Roku Input",
            "description": "Switch HDMI 1-4, Live TV Tuner, or AV input (requires a Roku TV).",
            "icon": "hdmi",
            "fields": [
                {"name": "device", "label": "Roku TV", "type": "dynamic_select", "source": "devices"},
                {
                    "name": "input_source",
                    "label": "TV Input Source",
                    "type": "select",
                    "default": "InputHDMI1",
                    "options": [
                        {"value": "InputHDMI1", "label": "HDMI 1"},
                        {"value": "InputHDMI2", "label": "HDMI 2"},
                        {"value": "InputHDMI3", "label": "HDMI 3"},
                        {"value": "InputHDMI4", "label": "HDMI 4"},
                        {"value": "InputTuner", "label": "Live TV / Antenna Tuner"},
                        {"value": "InputAV1", "label": "AV Input"},
                    ],
                },
            ],
        },
        {
            "id": "launch_app",
            "label": "Roku App",
            "description": "Launch any installed Roku app with a single key press.",
            "icon": "apps",
            "fields": [
                {"name": "device", "label": "Roku Device", "type": "dynamic_select", "source": "devices"},
                {"name": "app_id", "label": "Installed Roku App", "type": "dynamic_select", "source": "apps"},
                {
                    "name": "custom_app_id",
                    "label": "Or Custom Channel ID (optional)",
                    "type": "text",
                    "placeholder": "e.g. 12 for Netflix, 837 for YouTube",
                },
            ],
        },
        {
            "id": "system_util",
            "label": "Roku Power",
            "description": "Power On/Off/Toggle, Find Remote chime, or Options/Info.",
            "icon": "power",
            "fields": [
                {"name": "device", "label": "Roku Device", "type": "dynamic_select", "source": "devices"},
                {
                    "name": "utility",
                    "label": "System Utility",
                    "type": "select",
                    "default": "Power",
                    "options": [
                        {"value": "Power", "label": "Power Toggle"},
                        {"value": "PowerOn", "label": "Power On"},
                        {"value": "PowerOff", "label": "Power Off"},
                        {"value": "FindRemote", "label": "Find Remote (Chime)"},
                        {"value": "Info", "label": "Options / Info (*)"},
                    ],
                },
            ],
        },
        {
            "id": "dial_control",
            "label": "Roku Dial",
            "description": "Dial & encoder actions: volume up/down/mute, scrub/seek media, or scroll menus.",
            "icon": "dial",
            "repeatable": True,
            "fields": [
                {"name": "device", "label": "Roku Device", "type": "dynamic_select", "source": "devices"},
                {
                    "name": "dial_mode",
                    "label": "Dial Action",
                    "type": "select",
                    "default": "volume_up",
                    "options": [
                        {"value": "volume_up", "label": "Volume Dial +"},
                        {"value": "volume_down", "label": "Volume Dial −"},
                        {"value": "volume_mute", "label": "Dial Press: Mute / Unmute"},
                        {"value": "scrub_fwd", "label": "Scrub / Seek Forward"},
                        {"value": "scrub_rev", "label": "Scrub / Seek Back"},
                        {"value": "play_pause", "label": "Dial Press: Play / Pause"},
                        {"value": "nav_up", "label": "Scroll Menu Up"},
                        {"value": "nav_down", "label": "Scroll Menu Down"},
                    ],
                },
                {
                    "name": "steps",
                    "label": "Steps per Turn",
                    "type": "number",
                    "default": 1,
                    "min": 1,
                    "max": 8,
                },
            ],
        },
    ],
    "widgets": [
        {
            "id": "active_app",
            "label": "Roku Playing",
            "description": "Shows the active Roku app icon, app name, and playback timer. Press to Play/Pause.",
            "icon": "roku",
            "interval": 3,
            "fields": [
                {"name": "device", "label": "Roku Device", "type": "dynamic_select", "source": "devices"},
            ],
        },
        {
            "id": "app_key",
            "label": "Roku App Live",
            "description": "Displays the Roku channel icon and highlights while that app is on screen. Press to launch.",
            "icon": "apps",
            "interval": 4,
            "fields": [
                {"name": "device", "label": "Roku Device", "type": "dynamic_select", "source": "devices"},
                {"name": "app_id", "label": "Installed Roku App", "type": "dynamic_select", "source": "apps"},
                {
                    "name": "custom_app_id",
                    "label": "Or Custom Channel ID (optional)",
                    "type": "text",
                    "placeholder": "e.g. 12",
                },
            ],
        },
        {
            "id": "power_status",
            "label": "Roku Power Live",
            "description": "Shows whether your Roku is On or in Standby. Press to toggle power.",
            "icon": "power",
            "interval": 5,
            "fields": [
                {"name": "device", "label": "Roku Device", "type": "dynamic_select", "source": "devices"},
            ],
        },
    ],
    "example_boards": [
        {
            "id": "roku_pro_remote",
            "name": "Roku Pro Remote",
            "description": "Full Roku D-pad, live Active App & Power tiles, playback scrubbers, volume, and quick streaming controls.",
            "slots": {
                "1": {"label": "Power", "type": "addon_widget", "color": "#991b1b", "icon": "power", "data": {"addon_id": "roku", "widget_id": "power_status", "params": {"device": ""}}},
                "2": {"label": "Up", "type": "addon", "color": "", "icon": "hotkey", "data": {"addon_id": "roku", "action_id": "navigation", "params": {"device": "", "button": "Up"}}},
                "3": {"label": "Home", "type": "addon", "color": "", "icon": "window", "data": {"addon_id": "roku", "action_id": "navigation", "params": {"device": "", "button": "Home"}}},
                "4": {"label": "Vol +", "type": "addon", "color": "", "icon": "vol_up", "data": {"addon_id": "roku", "action_id": "volume", "params": {"device": "", "mode": "VolumeUp", "steps": 2}}},
                "5": {"label": "Active App", "type": "addon_widget", "color": "", "data": {"addon_id": "roku", "widget_id": "active_app", "params": {"device": ""}}},
                "6": {"label": "Left", "type": "addon", "color": "", "icon": "prev_track", "data": {"addon_id": "roku", "action_id": "navigation", "params": {"device": "", "button": "Left"}}},
                "7": {"label": "OK", "type": "addon", "color": "#6d28d9", "icon": "clicker", "data": {"addon_id": "roku", "action_id": "navigation", "params": {"device": "", "button": "Select"}}},
                "8": {"label": "Right", "type": "addon", "color": "", "icon": "next_track", "data": {"addon_id": "roku", "action_id": "navigation", "params": {"device": "", "button": "Right"}}},
                "9": {"label": "Vol -", "type": "addon", "color": "", "icon": "vol_down", "data": {"addon_id": "roku", "action_id": "volume", "params": {"device": "", "mode": "VolumeDown", "steps": 2}}},
                "10": {"label": "Mute", "type": "addon", "color": "", "icon": "vol_mute", "data": {"addon_id": "roku", "action_id": "volume", "params": {"device": "", "mode": "VolumeMute", "steps": 1}}},
                "11": {"label": "Back", "type": "addon", "color": "", "icon": "prev_track", "data": {"addon_id": "roku", "action_id": "navigation", "params": {"device": "", "button": "Back"}}},
                "12": {"label": "Down", "type": "addon", "color": "", "icon": "hotkey", "data": {"addon_id": "roku", "action_id": "navigation", "params": {"device": "", "button": "Down"}}},
                "13": {"label": "Play/Pause", "type": "addon", "color": "#166534", "icon": "media", "data": {"addon_id": "roku", "action_id": "playback", "params": {"device": "", "command": "Play"}}},
                "14": {"label": "Replay", "type": "addon", "color": "", "icon": "swap", "data": {"addon_id": "roku", "action_id": "playback", "params": {"device": "", "command": "InstantReplay"}}},
                "15": {"label": "Next Deck", "type": "switch_profile", "color": "", "icon": "swap", "data": {"profile_id": "_next"}},
            },
        },
    ],
}


# Runtime state, LAN validation & safe xml parsing
_SAFE_APP_ID_RE = re.compile(r"^[a-zA-Z0-9._-]{1,48}$")
_SAFE_DEV_ID_RE = re.compile(r"^[a-z0-9_]{2,48}$")
_ECP_PORT = 8060

_STATE_LOCK = threading.RLock()
_DATA_DIR = ""
_DEVICES = {}      # dev_id -> dict(id, name, ip, model, is_tv, serial, apps)
_DISCOVERED = {}   # ip -> dict(ip, name, model, is_tv, serial)
_ICON_CACHE = OrderedDict()  # (ip, app_id) -> data_uri (LRU max 32)
_ICON_INFLIGHT = set()
_HTTP_LOCAL = threading.local()
_TYPE_GEN: dict = {}


def _get_http_session():
    if not requests:
        return None
    sess = getattr(_HTTP_LOCAL, "session", None)
    if sess is None:
        sess = requests.Session()
        _HTTP_LOCAL.session = sess
    return sess


def _is_private_lan_ip(raw_ip: str) -> str:
    """Strictly allow RFC1918 private home-network IPv4 addresses only."""
    text = str(raw_ip or "").strip()
    try:
        addr = ipaddress.IPv4Address(text)
    except ValueError:
        return ""
    if addr.is_loopback or addr.is_link_local or addr.is_multicast or addr.is_unspecified:
        return ""
    if not addr.is_private:
        return ""
    return str(addr)


def _safe_parse_xml(raw_text: str):
    """Parse small Roku ECP XML safely while rejecting DTD/entity declarations."""
    text = str(raw_text or "").strip()
    if not text or len(text) > 524288:
        return None
    upper = text[:512].upper()
    if "<!DOCTYPE" in upper or "<!ENTITY" in upper:
        return None
    try:
        return ET.fromstring(text)
    except ET.ParseError:
        return None


def _ensure_data_dir(ctx=None) -> str:
    global _DATA_DIR
    if isinstance(ctx, dict) and ctx.get("data_dir"):
        _DATA_DIR = str(ctx["data_dir"])
    if not _DATA_DIR:
        base = os.path.realpath(os.path.dirname(os.path.abspath(__file__)))
        _DATA_DIR = os.path.realpath(os.path.join(base, ".data", "roku"))
    os.makedirs(_DATA_DIR, exist_ok=True)
    return _DATA_DIR


def _devices_file_path() -> str:
    return os.path.join(_ensure_data_dir(), "devices.json")


def _load_devices():
    path = _devices_file_path()
    if not os.path.isfile(path):
        return
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        if isinstance(raw, dict):
            with _STATE_LOCK:
                _DEVICES.clear()
                for k, v in raw.items():
                    if isinstance(v, dict) and _is_private_lan_ip(v.get("ip", "")):
                        dev_id = str(k)
                        _DEVICES[dev_id] = {
                            "id": dev_id,
                            "name": str(v.get("name") or v["ip"])[:48],
                            "ip": _is_private_lan_ip(v["ip"]),
                            "model": str(v.get("model") or "Roku")[:48],
                            "is_tv": bool(v.get("is_tv", False)),
                            "serial": str(v.get("serial") or "")[:32],
                            "apps": v.get("apps") if isinstance(v.get("apps"), list) else [],
                        }
    except Exception:
        pass


def _save_devices():
    path = _devices_file_path()
    with _STATE_LOCK:
        snap = dict(_DEVICES)
        tmp = f"{path}.{threading.get_ident()}.tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(snap, f, indent=2)
            os.replace(tmp, path)
        except Exception:
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)
            except OSError:
                pass


def _make_device_id(ip: str) -> str:
    return "roku_" + ip.replace(".", "_")


def _resolve_device(device_param: str):
    with _STATE_LOCK:
        if not _DEVICES:
            _load_devices()
        if device_param and device_param in _DEVICES:
            return dict(_DEVICES[device_param])
        if _DEVICES:
            first_key = next(iter(_DEVICES))
            return dict(_DEVICES[first_key])
    return None


# Roku ecp HTTP helpers (strictly port 8060 on validated LAN IP)
def _ecp_get(ip: str, path: str, timeout: float = 2.5):
    clean_ip = _is_private_lan_ip(ip)
    if not clean_ip or not requests:
        return None
    url = f"http://{clean_ip}:{_ECP_PORT}{path}"
    sess = _get_http_session()
    if sess is None:
        return None
    try:
        r = sess.get(url, timeout=timeout, allow_redirects=False)
        if r.status_code == 200:
            return r
    except Exception:
        return None
    return None


def _ecp_post(ip: str, path: str, timeout: float = 2.0) -> bool:
    clean_ip = _is_private_lan_ip(ip)
    if not clean_ip or not requests:
        return False
    url = f"http://{clean_ip}:{_ECP_PORT}{path}"
    sess = _get_http_session()
    if sess is None:
        return False
    try:
        r = sess.post(url, timeout=timeout, allow_redirects=False)
        return 200 <= r.status_code < 300
    except Exception:
        return False


def _query_device_info(ip: str) -> dict:
    r = _ecp_get(ip, "/query/device-info", timeout=2.2)
    if not r:
        return {}
    root = _safe_parse_xml(r.text)
    if root is None:
        return {}
    def _txt(tag, default=""):
        el = root.find(tag)
        return (el.text or "").strip() if el is not None and el.text else default

    friendly = _txt("user-device-name") or _txt("friendly-device-name") or _txt("model-name") or f"Roku ({ip})"
    model = _txt("model-name") or "Roku"
    is_tv = _txt("is-tv").lower() == "true"
    power_mode = _txt("power-mode")
    serial = _txt("serial-number")
    return {
        "name": friendly[:48],
        "model": model[:48],
        "is_tv": is_tv,
        "power_mode": power_mode,
        "serial": serial[:32],
    }


def _query_installed_apps(ip: str) -> list:
    r = _ecp_get(ip, "/query/apps", timeout=3.0)
    if not r:
        return []
    root = _safe_parse_xml(r.text)
    if root is None:
        return []
    apps = []
    for el in root.findall("app"):
        app_id = str(el.attrib.get("id") or "").strip()
        app_name = (el.text or "").strip()
        if app_id and _SAFE_APP_ID_RE.match(app_id) and app_name:
            apps.append({"id": app_id, "name": app_name[:40]})
    apps.sort(key=lambda a: a["name"].lower())
    return apps


def _fetch_app_icon_uri(ip: str, app_id: str, allow_block: bool = False) -> str:
    clean_ip = _is_private_lan_ip(ip)
    if not clean_ip or not _SAFE_APP_ID_RE.match(app_id):
        return ""
    cache_key = (clean_ip, app_id)
    with _STATE_LOCK:
        if cache_key in _ICON_CACHE:
            _ICON_CACHE.move_to_end(cache_key)
            return _ICON_CACHE[cache_key]
        if not allow_block:
            if cache_key not in _ICON_INFLIGHT:
                _ICON_INFLIGHT.add(cache_key)
                threading.Thread(
                    target=_fetch_app_icon_worker,
                    args=(clean_ip, app_id),
                    name="zandeck-roku-icon",
                    daemon=True,
                ).start()
            return ""
    return _fetch_app_icon_worker(clean_ip, app_id)


def _fetch_app_icon_worker(clean_ip: str, app_id: str) -> str:
    cache_key = (clean_ip, app_id)
    try:
        r = _ecp_get(clean_ip, f"/query/icon/{urllib.parse.quote(app_id, safe='')}", timeout=2.5)
        if not r:
            return ""
        ct = (r.headers.get("content-type") or "").split(";")[0].strip().lower()
        if ct not in ("image/png", "image/jpeg", "image/jpg", "image/webp"):
            return ""
        raw = r.content or b""
        if not raw or len(raw) > 524288:
            return ""
        mime = "image/jpeg" if ct == "image/jpg" else ct
        if _PILImage is not None:
            try:
                img = _PILImage.open(io.BytesIO(raw)).convert("RGBA")
                img.thumbnail((144, 144))
                buf = io.BytesIO()
                img.save(buf, format="PNG", optimize=True)
                raw = buf.getvalue()
                mime = "image/png"
            except Exception:
                pass
        if len(raw) > 300000:
            return ""
        uri = f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}"
        with _STATE_LOCK:
            _ICON_CACHE[cache_key] = uri
            while len(_ICON_CACHE) > 32:
                _ICON_CACHE.popitem(last=False)
        return uri
    finally:
        with _STATE_LOCK:
            _ICON_INFLIGHT.discard(cache_key)


def _query_active_app(ip: str) -> dict:
    r = _ecp_get(ip, "/query/active-app", timeout=2.0)
    if not r:
        return {}
    root = _safe_parse_xml(r.text)
    if root is None:
        return {}
    app_el = root.find("app")
    if app_el is None:
        return {}
    return {
        "id": str(app_el.attrib.get("id") or "").strip(),
        "name": (app_el.text or "").strip(),
    }


def _query_media_player(ip: str) -> dict:
    r = _ecp_get(ip, "/query/media-player", timeout=2.0)
    if not r:
        return {}
    root = _safe_parse_xml(r.text)
    if root is None:
        return {}
    state = str(root.attrib.get("state") or "close").lower()
    pos_el = root.find("position")
    dur_el = root.find("duration")
    def _ms(el):
        if el is None or not el.text:
            return 0
        m = re.search(r"(\d+)", el.text)
        return int(m.group(1)) if m else 0
    return {
        "state": state,
        "position_ms": _ms(pos_el),
        "duration_ms": _ms(dur_el),
    }


def _format_ms(ms: int) -> str:
    sec = max(0, int(ms // 1000))
    hrs, rem = divmod(sec, 3600)
    mins, secs = divmod(rem, 60)
    return f"{hrs}:{mins:02d}:{secs:02d}" if hrs > 0 else f"{mins}:{secs:02d}"


# SSDP LAN AUTO-DISCOVERY (STDLIB UDP MULTICAST - ZERO PIP NEEDED)
def _discover_roku_devices(timeout_sec: float = 2.4) -> list:
    msg = (
        "M-SEARCH * HTTP/1.1\r\n"
        "Host: 239.255.255.250:1900\r\n"
        "Man: \"ssdp:discover\"\r\n"
        "ST: roku:ecp\r\n"
        "MX: 2\r\n\r\n"
    ).encode("ascii")

    ips = set()
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    try:
        sock.settimeout(0.25)
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
        try:
            probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                probe.connect(("192.168.1.1", 80))
                local_ip = probe.getsockname()[0]
            finally:
                probe.close()
            if _is_private_lan_ip(local_ip):
                sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(local_ip))
        except Exception:
            pass
        sock.sendto(msg, ("239.255.255.250", 1900))
        now = time.time()
        deadline = now + min(5.0, max(0.6, timeout_sec))
        last_found_ts = 0.0
        while time.time() < deadline:
            if ips and last_found_ts and (time.time() - last_found_ts) >= 0.45:
                break
            try:
                data, addr = sock.recvfrom(2048)
            except socket.timeout:
                continue
            except OSError:
                break
            text = data.decode("utf-8", errors="ignore")
            cand_ip = _is_private_lan_ip(addr[0])
            loc_match = re.search(r"(?im)^LOCATION:\s*http://([0-9.]+):8060", text)
            if loc_match:
                loc_ip = _is_private_lan_ip(loc_match.group(1))
                if loc_ip:
                    cand_ip = loc_ip
            if cand_ip and ("roku:ecp" in text.lower() or loc_match):
                if cand_ip not in ips:
                    ips.add(cand_ip)
                    last_found_ts = time.time()
    except Exception:
        pass
    finally:
        try:
            sock.close()
        except Exception:
            pass

    results = {}
    for ip in sorted(ips):
        info = _query_device_info(ip)
        results[ip] = {
            "ip": ip,
            "name": info.get("name") or f"Roku ({ip})",
            "model": info.get("model") or "Roku",
            "is_tv": bool(info.get("is_tv", False)),
            "serial": info.get("serial", ""),
        }

    with _STATE_LOCK:
        _DISCOVERED.clear()
        _DISCOVERED.update(results)
    return list(results.values())


# Add-on lifecycle, dynamic options & setup commands
def on_load(ctx: dict):
    _ensure_data_dir(ctx)
    _load_devices()


def on_unload():
    with _STATE_LOCK:
        for ip_k in list(_TYPE_GEN.keys()):
            _TYPE_GEN[ip_k] = _TYPE_GEN.get(ip_k, 0) + 1
        _ICON_CACHE.clear()
        _ICON_INFLIGHT.clear()


def get_options(source: str) -> list:
    if source == "devices":
        with _STATE_LOCK:
            if not _DEVICES:
                _load_devices()
            if not _DEVICES:
                return [{"value": "", "label": "No Rokus saved — click Search & Auto-Add below"}]
            return [
                {
                    "value": d["id"],
                    "label": f"{d['name']} ({d['ip']} · {'Roku TV' if d.get('is_tv') else d.get('model', 'Roku')})",
                }
                for d in _DEVICES.values()
            ]

    if source == "discovered_devices":
        with _STATE_LOCK:
            if not _DISCOVERED:
                return [{"value": "", "label": "Click 'Search & Auto-Add All' to scan LAN"}]
            return [
                {
                    "value": ip,
                    "label": f"{d['name']} ({ip} · {'Roku TV' if d.get('is_tv') else d.get('model', 'Roku')})",
                }
                for ip, d in _DISCOVERED.items()
            ]

    if source == "apps":
        with _STATE_LOCK:
            if not _DEVICES:
                _load_devices()
            seen = {}
            for d in _DEVICES.values():
                for app in d.get("apps") or []:
                    aid = str(app.get("id") or "")
                    aname = str(app.get("name") or "")
                    if aid and aname and aid not in seen:
                        seen[aid] = f"{aname} ({aid})"
        if seen:
            return [{"value": k, "label": v} for k, v in sorted(seen.items(), key=lambda kv: kv[1].lower())]
        return list(_POPULAR_ROKU_APPS)

    return []


def _upsert_roku(ip: str, name_override: str = "") -> dict:
    info = _query_device_info(ip)
    apps = _query_installed_apps(ip)
    dev_id = _make_device_id(ip)
    rec = {
        "id": dev_id,
        "name": (name_override.strip()[:48] if name_override.strip() else info.get("name")) or f"Roku ({ip})",
        "ip": ip,
        "model": info.get("model") or "Roku",
        "is_tv": bool(info.get("is_tv", False)),
        "serial": info.get("serial", ""),
        "apps": apps,
    }
    with _STATE_LOCK:
        _DEVICES[dev_id] = rec
    _save_devices()
    return rec


def handle_command(command_id: str, payload: dict, ctx: dict) -> dict:
    _ensure_data_dir(ctx)
    _load_devices()
    log = ctx.get("log", print)

    if command_id == "search_auto_add":
        found = _discover_roku_devices(timeout_sec=2.4)
        if not found:
            return {
                "ok": True,
                "message": "No Rokus replied to SSDP. Ensure 'Control by mobile apps' is Enabled on your Roku, or add by IP.",
                "refresh_options": True,
            }
        added = []
        for item in found:
            rec = _upsert_roku(item["ip"], item.get("name", ""))
            added.append(rec["name"])
        log(f"[Roku Pro] Auto-added {len(added)} Roku device(s): {', '.join(added)}")
        return {
            "ok": True,
            "message": f"Found and added {len(added)} Roku device(s): {', '.join(added)}. Installed apps synced!",
            "refresh_options": True,
        }

    if command_id == "search_devices":
        found = _discover_roku_devices(timeout_sec=2.4)
        if not found:
            return {
                "ok": True,
                "message": "No Rokus found via SSDP. Check Wi-Fi network & 'Control by mobile apps', or add by IP.",
                "refresh_options": True,
            }
        return {
            "ok": True,
            "message": f"Found {len(found)} Roku(s) on your network. Select one above and click Add Selected.",
            "refresh_options": True,
        }

    if command_id == "add_discovered":
        ip = _is_private_lan_ip(payload.get("discovered_ip", ""))
        if not ip:
            return {"ok": False, "message": "Run Search first and pick a Roku device.", "refresh_options": False}
        with _STATE_LOCK:
            d = _DISCOVERED.get(ip) or {}
        rec = _upsert_roku(ip, d.get("name", ""))
        return {
            "ok": True,
            "message": f"Added {rec['name']} ({ip}) with {len(rec['apps'])} installed app(s).",
            "refresh_options": True,
        }

    if command_id == "add_manual":
        ip = _is_private_lan_ip(payload.get("ip", ""))
        if not ip:
            return {
                "ok": False,
                "message": "Enter a valid home-network IPv4 address (e.g. 192.168.1.60).",
                "refresh_options": False,
            }
        rec = _upsert_roku(ip, str(payload.get("name") or ""))
        return {
            "ok": True,
            "message": f"Saved {rec['name']} ({ip}) — {len(rec['apps'])} app(s) detected.",
            "refresh_options": True,
        }

    if command_id == "refresh_apps":
        with _STATE_LOCK:
            ids = list(_DEVICES.keys())
        if not ids:
            return {"ok": False, "message": "Add at least one Roku device first.", "refresh_options": False}
        total_apps = 0
        for did in ids:
            with _STATE_LOCK:
                d = _DEVICES.get(did)
            if not d:
                continue
            info = _query_device_info(d["ip"])
            apps = _query_installed_apps(d["ip"])
            with _STATE_LOCK:
                if did in _DEVICES:
                    if info:
                        _DEVICES[did]["is_tv"] = bool(info.get("is_tv", _DEVICES[did].get("is_tv", False)))
                        if info.get("model"):
                            _DEVICES[did]["model"] = info["model"]
                    if apps:
                        _DEVICES[did]["apps"] = apps
            if apps:
                total_apps += len(apps)
        _save_devices()
        return {
            "ok": True,
            "message": f"Synced {total_apps} installed app(s) across {len(ids)} Roku device(s).",
            "refresh_options": True,
        }

    if command_id == "remove_device":
        dev_id = str(payload.get("device_id") or "").strip()
        if not _SAFE_DEV_ID_RE.match(dev_id):
            return {"ok": False, "message": "Select a saved Roku device to remove.", "refresh_options": False}
        with _STATE_LOCK:
            removed = _DEVICES.pop(dev_id, None)
        _save_devices()
        if not removed:
            return {"ok": False, "message": "Roku device not found.", "refresh_options": False}
        return {"ok": True, "message": f"Removed {removed['name']}.", "refresh_options": True}

    return {"ok": False, "message": f"Unknown command '{command_id}'", "refresh_options": False}


# Action execution
def _send_key(ip: str, key: str, count: int = 1) -> bool:
    if key not in _ALLOWED_ECP_KEYS:
        return False
    n = max(1, min(12, int(count)))
    ok = False
    for i in range(n):
        if _ecp_post(ip, f"/keypress/{key}"):
            ok = True
        if i + 1 < n:
            time.sleep(0.06)
    return ok


def _send_text(ip: str, text: str, press_enter: bool = False, open_search: bool = False):
    """Send text asynchronously using keep-alive HTTP so long queries never block the macro thread."""
    clean = str(text or "")[:160]
    with _STATE_LOCK:
        my_gen = _TYPE_GEN.get(ip, 0) + 1
        _TYPE_GEN[ip] = my_gen

    def _worker():
        if open_search:
            _send_key(ip, "Search")
            time.sleep(0.35)
        for ch in clean:
            with _STATE_LOCK:
                if _TYPE_GEN.get(ip) != my_gen:
                    return
            enc = urllib.parse.quote(ch, safe="")
            _ecp_post(ip, f"/keypress/Lit_{enc}")
            time.sleep(0.01)
        if press_enter:
            with _STATE_LOCK:
                if _TYPE_GEN.get(ip) != my_gen:
                    return
            time.sleep(0.1)
            _send_key(ip, "Enter")

    threading.Thread(target=_worker, name="zandeck-roku-type", daemon=True).start()


def execute(action_id: str, params: dict, ctx: dict):
    _ensure_data_dir(ctx)
    log = ctx.get("log", print)
    dev = _resolve_device(str(params.get("device") or ""))
    if not dev:
        log("[Roku Pro] No Roku configured yet. Open Remote for Roku Pro Setup to auto-discover.")
        return

    ip = dev["ip"]

    if action_id == "navigation":
        btn = str(params.get("button") or "Select")
        if _send_key(ip, btn):
            log(f"[Roku Pro] {btn} -> {dev['name']}")
        return

    if action_id == "playback":
        cmd = str(params.get("command") or "Play")
        if _send_key(ip, cmd):
            log(f"[Roku Pro] {cmd} -> {dev['name']}")
        return

    if action_id == "volume":
        mode = str(params.get("mode") or "VolumeUp")
        try:
            steps = max(1, min(10, int(params.get("steps") or 1)))
        except (TypeError, ValueError):
            steps = 1
        count = 1 if mode == "VolumeMute" else steps
        if _send_key(ip, mode, count=count):
            log(f"[Roku Pro] {mode} x{count} -> {dev['name']}")
        return

    if action_id == "keyboard":
        mode = str(params.get("mode") or "type_text")
        text = str(params.get("text") or "")
        press_enter = bool(params.get("press_enter", False))
        if mode == "backspace":
            _send_key(ip, "Backspace")
        elif mode == "clear_field":
            _send_key(ip, "Backspace", count=12)
        elif mode == "enter":
            _send_key(ip, "Enter")
        elif mode == "search_and_type":
            if text:
                _send_text(ip, text, press_enter=press_enter, open_search=True)
            else:
                _send_key(ip, "Search")
        else:
            if text:
                _send_text(ip, text, press_enter=press_enter, open_search=False)
        log(f"[Roku Pro] Keyboard ({mode}) -> {dev['name']}")
        return

    if action_id == "tv_input":
        src = str(params.get("input_source") or "InputHDMI1")
        if not dev.get("is_tv"):
            sid = ctx.get("slot_id")
            set_lbl = ctx.get("set_slot_label")
            if sid and callable(set_lbl):
                set_lbl(sid, "Needs\nRoku TV")
            log(f"[Roku Pro] {src} requires a Roku TV ({dev['name']} is a streaming player)")
            return
        if _send_key(ip, src):
            log(f"[Roku Pro] Switched {dev['name']} to {src}")
        return

    if action_id == "launch_app":
        custom_id = str(params.get("custom_app_id") or "").strip()
        app_id = custom_id or str(params.get("app_id") or "").strip()
        if not _SAFE_APP_ID_RE.match(app_id):
            log("[Roku Pro] Select a Roku app or enter a valid Channel ID")
            return
        if _ecp_post(ip, f"/launch/{urllib.parse.quote(app_id, safe='')}"):
            log(f"[Roku Pro] Launched app {app_id} on {dev['name']}")
        return

    if action_id == "system_util":
        util = str(params.get("utility") or "Power")
        if _send_key(ip, util):
            log(f"[Roku Pro] {util} -> {dev['name']}")
        return

    if action_id == "dial_control":
        dmode = str(params.get("dial_mode") or "volume_up")
        try:
            steps = max(1, min(8, int(params.get("steps") or 1)))
        except (TypeError, ValueError):
            steps = 1
        key_map = {
            "volume_up": ("VolumeUp", steps),
            "volume_down": ("VolumeDown", steps),
            "volume_mute": ("VolumeMute", 1),
            "scrub_fwd": ("Fwd", steps),
            "scrub_rev": ("Rev", steps),
            "play_pause": ("Play", 1),
            "nav_up": ("Up", steps),
            "nav_down": ("Down", steps),
        }
        key_name, count = key_map.get(dmode, ("Play", 1))
        if _send_key(ip, key_name, count=count):
            log(f"[Roku Pro] Dial {dmode} -> {dev['name']}")
        return


# Live widget polling & widget press handler
def poll_widget(widget_id: str, params: dict, ctx: dict):
    _ensure_data_dir(ctx)
    dev = _resolve_device(str(params.get("device") or ""))
    if not dev:
        return {"label": "Find Roku\nin Setup", "image": "", "color": ""}

    ip = dev["ip"]

    if widget_id == "active_app":
        active = _query_active_app(ip)
        if not active:
            return {"label": f"Offline\n{dev['name'][:11]}", "image": "", "color": ""}
        app_id = active.get("id", "")
        app_name = active.get("name") or "Home"
        icon_uri = _fetch_app_icon_uri(ip, app_id, allow_block=False) if app_id else ""
        # Skip media-player HTTP request when on Roku Home screen (saves extra RTTs)
        if app_id:
            mp = _query_media_player(ip)
            st = mp.get("state", "close")
            if st in ("play", "pause") and mp.get("duration_ms", 0) > 0:
                sym = "||" if st == "play" else ">"
                pos = _format_ms(mp["position_ms"])
                return {"label": f"{sym} {pos}\n{app_name[:12]}", "image": icon_uri}
        return {"label": f"{app_name[:13]}\n{dev['name'][:11]}", "image": icon_uri}

    if widget_id == "app_key":
        custom_id = str(params.get("custom_app_id") or "").strip()
        target_id = custom_id or str(params.get("app_id") or "12").strip()
        app_name = target_id
        for a in (dev.get("apps") or []):
            if str(a.get("id")) == target_id:
                app_name = str(a.get("name"))
                break
        if app_name == target_id:
            for p in _POPULAR_ROKU_APPS:
                if p["value"] == target_id:
                    app_name = p["label"].split(" (")[0]
                    break
        active = _query_active_app(ip)
        icon_uri = _fetch_app_icon_uri(ip, target_id, allow_block=False)
        is_active = bool(active and active.get("id") == target_id)
        if is_active:
            return {"label": f"• {app_name[:11]}", "image": icon_uri, "color": "#662d91"}
        return {"label": app_name[:12], "image": icon_uri, "color": ""}

    if widget_id == "power_status":
        info = _query_device_info(ip)
        if not info:
            return {"label": f"Offline\n{dev['name'][:11]}", "color": ""}
        pm = (info.get("power_mode") or "").lower()
        if pm == "poweron":
            return {"label": f"Roku On\n{dev['name'][:11]}", "color": "#662d91"}
        if pm:
            return {"label": f"Standby\n{dev['name'][:11]}", "color": ""}
        return {"label": f"Ready\n{dev['name'][:11]}", "color": "#662d91"}

    return {"label": dev["name"][:12]}


def on_widget_press(widget_id: str, params: dict, ctx: dict):
    dev_id = str(params.get("device") or "")
    if widget_id == "active_app":
        execute("playback", {"device": dev_id, "command": "Play"}, ctx)
    elif widget_id == "app_key":
        execute(
            "launch_app",
            {
                "device": dev_id,
                "app_id": params.get("app_id") or "12",
                "custom_app_id": params.get("custom_app_id", ""),
            },
            ctx,
        )
    elif widget_id == "power_status":
        execute("system_util", {"device": dev_id, "utility": "Power"}, ctx)
