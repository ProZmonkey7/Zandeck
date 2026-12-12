"""Zandeck Add-On: Steam Hub
Seamless Steam library launcher, live status monitor, achievement tracker,
and multi-key Touch Bars built natively for Zandeck.

Drop this file into your Zandeck `addons/` folder (or install via Add-Ons ->
+ Install .py Add-On) and click "Reload Folder".

Uses only Python stdlib + Zandeck-bundled libraries (Pillow, requests, psutil).
Zero Steam Web API key required — reads Steam's local manifests, registry
app states, content log, collections, and binary achievement stat cache.
"""

from __future__ import annotations

import base64
import io
import json
import math
import os
import random
import re
import struct
import subprocess
import sys
import threading
import time
import urllib.parse
from xml.sax.saxutils import escape as _xe

try:
    from PIL import Image, ImageDraw, ImageFont, ImageOps
except ImportError:
    Image = ImageDraw = ImageFont = ImageOps = None

try:
    import requests
except ImportError:
    requests = None

try:
    import psutil
except ImportError:
    psutil = None


# ---------------------------------------------------------------------------
# Custom Brand SVG Icons (32x32 viewBox, strictly sanitized-safe)
# ---------------------------------------------------------------------------

_SVG_STEAM_HUB = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<circle cx="16" cy="16" r="11" fill="rgba(56,189,248,0.16)" stroke="#38bdf8" stroke-width="2"/>'
    '<circle cx="20.5" cy="12" r="3.2" fill="none" stroke="#f8fafc" stroke-width="2"/>'
    '<circle cx="20.5" cy="12" r="1.2" fill="#38bdf8"/>'
    '<circle cx="12" cy="19.5" r="2.6" fill="none" stroke="#f8fafc" stroke-width="2"/>'
    '<path d="M14.2 18.1L18.1 14.3M6.2 16.5L9.8 18.3" stroke="#f8fafc" stroke-width="2" stroke-linecap="round"/>'
    '</svg>'
)

_SVG_GAME_SLOT = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<rect x="5" y="9" width="22" height="14" rx="5" fill="rgba(56,189,248,0.14)" stroke="#f8fafc" stroke-width="2"/>'
    '<path d="M10.5 13.5v5M8 16h5" stroke="#38bdf8" stroke-width="2" stroke-linecap="round"/>'
    '<circle cx="20.5" cy="14.5" r="1.3" fill="#38bdf8"/>'
    '<circle cx="23" cy="17.2" r="1.3" fill="#f8fafc"/>'
    '</svg>'
)

_SVG_RANDOM = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<rect x="6" y="6" width="20" height="20" rx="4" fill="rgba(56,189,248,0.14)" stroke="#f8fafc" stroke-width="2"/>'
    '<circle cx="11.5" cy="11.5" r="1.7" fill="#38bdf8"/>'
    '<circle cx="20.5" cy="11.5" r="1.7" fill="#f8fafc"/>'
    '<circle cx="16" cy="16" r="1.7" fill="#38bdf8"/>'
    '<circle cx="11.5" cy="20.5" r="1.7" fill="#f8fafc"/>'
    '<circle cx="20.5" cy="20.5" r="1.7" fill="#38bdf8"/>'
    '</svg>'
)

_SVG_SHORTCUT = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<rect x="5" y="7" width="22" height="15" rx="2.5" fill="rgba(56,189,248,0.14)" stroke="#f8fafc" stroke-width="2"/>'
    '<path d="M12 25h8M16 22v3" stroke="#f8fafc" stroke-width="2" stroke-linecap="round"/>'
    '<path d="M14 11.5l5 3-5 3v-6z" fill="#38bdf8"/>'
    '</svg>'
)

_SVG_STATUS = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<circle cx="16" cy="12" r="4.5" fill="rgba(56,189,248,0.18)" stroke="#f8fafc" stroke-width="2"/>'
    '<path d="M8.5 24.5c1.4-4 4.2-6 7.5-6s6.1 2 7.5 6" fill="none" stroke="#f8fafc" stroke-width="2" stroke-linecap="round"/>'
    '<circle cx="23.5" cy="22.5" r="3.5" fill="#22c55e" stroke="#0f172a" stroke-width="1.5"/>'
    '</svg>'
)

_SVG_NOW_PLAYING = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<circle cx="16" cy="16" r="10.5" fill="rgba(34,197,94,0.15)" stroke="#22c55e" stroke-width="2"/>'
    '<path d="M13.5 11.2l8 4.8-8 4.8v-9.6z" fill="#f8fafc"/>'
    '</svg>'
)

_SVG_TIMER = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<circle cx="16" cy="17.5" r="9" fill="rgba(56,189,248,0.14)" stroke="#f8fafc" stroke-width="2"/>'
    '<path d="M13 5.5h6M16 17.5v-4.5M16 17.5l3.2 2.2" stroke="#38bdf8" stroke-width="2" stroke-linecap="round"/>'
    '</svg>'
)

_SVG_TROPHY = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<path d="M10 7h12v6.5a6 6 0 0 1-12 0V7z" fill="rgba(245,158,11,0.18)" stroke="#f59e0b" stroke-width="2"/>'
    '<path d="M10 9.5H6.5a3 3 0 0 0 3.5 4.2M22 9.5h3.5a3 3 0 0 1-3.5 4.2" fill="none" stroke="#f8fafc" stroke-width="1.8" stroke-linecap="round"/>'
    '<path d="M16 19.5v5M11.5 24.5h9" stroke="#f8fafc" stroke-width="2" stroke-linecap="round"/>'
    '</svg>'
)

_SVG_GAME_PAGE = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<rect x="6" y="6" width="20" height="20" rx="3" fill="rgba(56,189,248,0.14)" stroke="#f8fafc" stroke-width="2"/>'
    '<path d="M11 12h10M11 16.5h7M11 21h5" stroke="#38bdf8" stroke-width="2" stroke-linecap="round"/>'
    '</svg>'
)

_SVG_TOUCH_BAR = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<rect x="3" y="10" width="26" height="12" rx="3" fill="rgba(56,189,248,0.14)" stroke="#f8fafc" stroke-width="2"/>'
    '<path d="M9 13.5l-2.5 2.5L9 18.5M23 13.5l2.5 2.5L23 18.5" fill="none" stroke="#38bdf8" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>'
    '<path d="M13 16h6" stroke="#f8fafc" stroke-width="2" stroke-linecap="round"/>'
    '</svg>'
)

_SVG_PAGE_PREV = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<circle cx="16" cy="16" r="10.5" fill="rgba(56,189,248,0.12)" stroke="#f8fafc" stroke-width="2"/>'
    '<path d="M18.5 11.2L13 16l5.5 4.8" fill="none" stroke="#38bdf8" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>'
    '</svg>'
)

_SVG_PAGE_NEXT = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<circle cx="16" cy="16" r="10.5" fill="rgba(56,189,248,0.12)" stroke="#f8fafc" stroke-width="2"/>'
    '<path d="M13.5 11.2L19 16l-5.5 4.8" fill="none" stroke="#38bdf8" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>'
    '</svg>'
)


# ---------------------------------------------------------------------------
# Constants & Option Lists
# ---------------------------------------------------------------------------

_STEAM_SHORTCUTS = {
    "bigpicture": ("steam://open/bigpicture", "Big Picture"),
    "closebigpicture": ("steam://close/bigpicture", "Exit Big Pic"),
    "library": ("steam://open/games", "Library"),
    "downloads": ("steam://open/downloads", "Downloads"),
    "workshop": ("steam://open/workshop", "Workshop"),
    "addnonsteamgame": ("steam://open/addnonsteamgame", "Add Game"),
    "profile": ("steam://url/SteamIDMyProfile", "My Profile"),
    "friends": ("steam://open/friends", "Friends"),
    "inventory": ("steam://open/inventory", "Inventory"),
    "market": ("steam://openurl/https://steamcommunity.com/market/", "Market"),
    "screenshots": ("steam://open/screenshots", "Screenshots"),
    "media": ("steam://open/media", "Clips"),
    "recording": ("steam://open/recording", "Recording"),
    "servers": ("steam://open/servers", "Servers"),
    "store": ("steam://store", "Store"),
    "activateproduct": ("steam://open/activateproduct", "Activate Key"),
    "startvr": ("steam://startsteamvr", "Start VR"),
    "settings": ("steam://open/settings", "Settings"),
    "console": ("steam://open/console", "Console"),
    "changeuser": ("steam://changeuser", "Switch User"),
    "exit": ("steam://exit", "Quit Steam"),
    "music": ("steam://open/musicplayer", "Music"),
}

_SHORTCUT_OPTIONS = [
    {"value": k, "label": v[1]} for k, v in _STEAM_SHORTCUTS.items()
]

_SORT_OPTIONS = [
    {"value": "recent", "label": "Recently Played"},
    {"value": "name", "label": "Alphabetical (A-Z)"},
    {"value": "playtime", "label": "Most Played"},
    {"value": "updated", "label": "Recently Updated"},
    {"value": "size", "label": "Size on Disk"},
]

_EDGE_INFO_OPTIONS = [
    {"value": "none", "label": "Nothing"},
    {"value": "name", "label": "Game Name"},
    {"value": "hours", "label": "Hours Played"},
    {"value": "hours_2wks", "label": "Hours (Last 2 Weeks)"},
    {"value": "last_played", "label": "Last Played"},
    {"value": "last_updated", "label": "Last Updated"},
    {"value": "achievements", "label": "Achievements"},
    {"value": "size", "label": "Size on Disk"},
]

_ART_STYLE_OPTIONS = [
    {"value": "cover", "label": "Library Cover"},
    {"value": "header", "label": "Store Header"},
    {"value": "logo", "label": "Game Logo"},
    {"value": "icon", "label": "Game Icon"},
    {"value": "none", "label": "No Image (Text Only)"},
]

_STATUS_OPTIONS = [
    {"value": "online", "label": "Online"},
    {"value": "away", "label": "Away"},
    {"value": "invisible", "label": "Invisible"},
    {"value": "offline", "label": "Offline"},
]

_SPAN_OPTIONS = [
    {"value": "2", "label": "2 Keys"},
    {"value": "3", "label": "3 Keys"},
    {"value": "4", "label": "4 Keys"},
    {"value": "5", "label": "5 Keys"},
]

_GAME_PAGE_OPTIONS = [
    {"value": "store", "label": "Store Page"},
    {"value": "hub", "label": "Community Hub"},
    {"value": "uninstall", "label": "Uninstall Dialog"},
]

_NOT_A_GAME_RE = re.compile(
    r"^(?:proton|steam linux runtime|steam runtime|steamworks|steamvr\b)",
    re.IGNORECASE,
)
_APP_ID_RE = re.compile(r"^\d{1,10}$")
_STEAMID64_BASE = 76561197960265728

_STATUS_COLORS = {
    "ingame": "#22c55e",
    "online": "#38bdf8",
    "away": "#f59e0b",
    "invisible": "#94a3b8",
    "offline": "#64748b",
}

_STATUS_LABELS = {
    "ingame": "IN GAME",
    "online": "ONLINE",
    "away": "AWAY",
    "invisible": "INVISIBLE",
    "offline": "OFFLINE",
}


# ---------------------------------------------------------------------------
# Required Zandeck ADDON Manifest
# ---------------------------------------------------------------------------

ADDON = {
    "id": "steam_hub",
    "name": "Steam Hub",
    "version": "1.0.0",
    "author": "ProZmonkey7",
    "description": (
        "Seamless Steam integration for Zandeck: paginated game library slots, "
        "live running/updating borders & download rings, Now Playing, Play Timer, "
        "local Achievement tracker, Persona Status, Random Game, 22 Steam shortcuts, "
        "and interactive multi-key Touch Bars. Zero API key required."
    ),
    "color": "#38bdf8",
    "icons": {
        "steam_hub": _SVG_STEAM_HUB,
        "game_slot": _SVG_GAME_SLOT,
        "random": _SVG_RANDOM,
        "shortcut": _SVG_SHORTCUT,
        "status": _SVG_STATUS,
        "now_playing": _SVG_NOW_PLAYING,
        "timer": _SVG_TIMER,
        "trophy": _SVG_TROPHY,
        "game_page": _SVG_GAME_PAGE,
        "touch_bar": _SVG_TOUCH_BAR,
        "page_prev": _SVG_PAGE_PREV,
        "page_next": _SVG_PAGE_NEXT,
    },
    "setup": [
        {
            "id": "steam_config",
            "title": "1. Steam Installation & Library",
            "description": (
                "Steam is detected automatically from the Windows Registry or default "
                "install paths. Leave the path blank for auto-detection, or set a custom "
                "Steam root folder."
            ),
            "fields": [
                {
                    "name": "steam_path",
                    "label": "Custom Steam Folder (Optional)",
                    "type": "text",
                    "default": "",
                    "placeholder": "Auto-detect (e.g. C:\\Program Files (x86)\\Steam)",
                },
                {
                    "name": "default_sort",
                    "label": "Default Library Sort",
                    "type": "select",
                    "default": "recent",
                    "options": _SORT_OPTIONS,
                },
                {
                    "name": "default_collection",
                    "label": "Default Collection Filter",
                    "type": "dynamic_select",
                    "source": "collections",
                    "default": "",
                },
                {
                    "name": "allow_cdn_art",
                    "label": "Download Missing Art from Steam CDN",
                    "type": "checkbox",
                    "default": True,
                },
                {
                    "name": "achievement_flash_sec",
                    "label": "Achievement Takeover Duration (sec)",
                    "type": "number",
                    "default": 3,
                    "min": 0,
                    "max": 10,
                },
            ],
            "buttons": [
                {"id": "rescan_library", "label": "Detect & Rescan Library", "variant": "primary"},
                {"id": "save_settings", "label": "Save Settings", "variant": "secondary"},
                {"id": "clear_art_cache", "label": "Clear Art Cache", "variant": "secondary"},
            ],
        }
    ],
    "actions": [
        {
            "id": "launch_game",
            "label": "Launch Game",
            "description": "Launch any installed Steam game or custom App ID.",
            "icon": "game_slot",
            "repeatable": False,
            "fields": [
                {
                    "name": "app_id",
                    "label": "Installed Game",
                    "type": "dynamic_select",
                    "source": "games",
                    "default": "",
                },
                {
                    "name": "custom_app_id",
                    "label": "Custom App ID (Overrides Picker)",
                    "type": "text",
                    "default": "",
                    "placeholder": "e.g. 367520",
                },
            ],
        },
        {
            "id": "random_game",
            "label": "Random Game",
            "description": "Launch a random installed game (never repeats twice in a row).",
            "icon": "random",
            "repeatable": False,
            "fields": [
                {
                    "name": "collection",
                    "label": "Collection Filter",
                    "type": "dynamic_select",
                    "source": "collections",
                    "default": "",
                },
                {
                    "name": "remember_last",
                    "label": "Remember Last Pick",
                    "type": "checkbox",
                    "default": True,
                },
            ],
        },
        {
            "id": "steam_shortcut",
            "label": "Steam Shortcut",
            "description": "Jump straight to Big Picture, Library, Downloads, Friends, or Settings.",
            "icon": "shortcut",
            "repeatable": False,
            "fields": [
                {
                    "name": "destination",
                    "label": "Destination",
                    "type": "select",
                    "default": "bigpicture",
                    "options": _SHORTCUT_OPTIONS,
                }
            ],
        },
        {
            "id": "game_page",
            "label": "Game Page",
            "description": "Open a game's Store Page, Community Hub, or Uninstall dialog.",
            "icon": "game_page",
            "repeatable": False,
            "fields": [
                {
                    "name": "app_id",
                    "label": "Installed Game",
                    "type": "dynamic_select",
                    "source": "games",
                    "default": "",
                },
                {
                    "name": "custom_app_id",
                    "label": "Custom App ID (Optional)",
                    "type": "text",
                    "default": "",
                    "placeholder": "e.g. 292030",
                },
                {
                    "name": "page",
                    "label": "Page",
                    "type": "select",
                    "default": "store",
                    "options": _GAME_PAGE_OPTIONS,
                },
            ],
        },
        {
            "id": "library_page",
            "label": "Library Page",
            "description": "Step forward, backward, or jump to first/last page of Library Game Slots.",
            "icon": "page_next",
            "repeatable": False,
            "fields": [
                {
                    "name": "direction",
                    "label": "Direction",
                    "type": "select",
                    "default": "next",
                    "options": [
                        {"value": "next", "label": "Next Page"},
                        {"value": "prev", "label": "Previous Page"},
                        {"value": "first", "label": "Jump to First Page"},
                        {"value": "last", "label": "Jump to Last Page"},
                    ],
                },
                {
                    "name": "page_size",
                    "label": "Games Per Page",
                    "type": "number",
                    "default": 10,
                    "min": 1,
                    "max": 15,
                },
            ],
        },
        {
            "id": "set_status",
            "label": "Set Steam Status",
            "description": "Cycle, toggle, or directly set your Steam Friends persona status.",
            "icon": "status",
            "repeatable": False,
            "fields": [
                {
                    "name": "mode",
                    "label": "Press Mode",
                    "type": "select",
                    "default": "cycle",
                    "options": [
                        {"value": "cycle", "label": "Cycle Online / Away / Invisible"},
                        {"value": "toggle", "label": "Toggle Between Two Statuses"},
                        {"value": "fixed", "label": "Always Set One Status"},
                    ],
                },
                {
                    "name": "primary_status",
                    "label": "Primary / Target Status",
                    "type": "select",
                    "default": "online",
                    "options": _STATUS_OPTIONS,
                },
                {
                    "name": "secondary_status",
                    "label": "Secondary Toggle Status",
                    "type": "select",
                    "default": "invisible",
                    "options": _STATUS_OPTIONS,
                },
            ],
        },
    ],
    "widgets": [
        {
            "id": "game_slot",
            "label": "Library Game Slot",
            "description": (
                "Dynamic library key with cover art, live running/updating border, "
                "download progress ring, achievement takeover flash, and custom edge metrics."
            ),
            "icon": "game_slot",
            "interval": 3,
            "fields": [
                {
                    "name": "slot_index",
                    "label": "Library Slot (0 = Auto from Key Position)",
                    "type": "number",
                    "default": 0,
                    "min": 0,
                    "max": 15,
                },
                {
                    "name": "page_size",
                    "label": "Games Per Page",
                    "type": "number",
                    "default": 10,
                    "min": 1,
                    "max": 15,
                },
                {
                    "name": "collection",
                    "label": "Collection",
                    "type": "dynamic_select",
                    "source": "collections",
                    "default": "",
                },
                {
                    "name": "sort_by",
                    "label": "Sort Order",
                    "type": "select",
                    "default": "recent",
                    "options": _SORT_OPTIONS,
                },
                {
                    "name": "art_style",
                    "label": "Artwork Style",
                    "type": "select",
                    "default": "cover",
                    "options": _ART_STYLE_OPTIONS,
                },
                {
                    "name": "top_info",
                    "label": "Top Edge Info",
                    "type": "select",
                    "default": "none",
                    "options": _EDGE_INFO_OPTIONS,
                },
                {
                    "name": "bottom_info",
                    "label": "Bottom Edge Info",
                    "type": "select",
                    "default": "name",
                    "options": _EDGE_INFO_OPTIONS,
                },
                {
                    "name": "show_playtime_live",
                    "label": "Show Live Play Time While Running",
                    "type": "checkbox",
                    "default": True,
                },
                {
                    "name": "include_uninstalled",
                    "label": "Include Uninstalled (Collection Only)",
                    "type": "checkbox",
                    "default": False,
                },
            ],
        },
        {
            "id": "library_nav",
            "label": "Library Page Key",
            "description": "Live pagination key showing current page (e.g. 1 / 4); tap to turn pages.",
            "icon": "page_next",
            "interval": 3,
            "fields": [
                {
                    "name": "direction",
                    "label": "Direction",
                    "type": "select",
                    "default": "next",
                    "options": [
                        {"value": "next", "label": "Next Page"},
                        {"value": "prev", "label": "Previous Page"},
                    ],
                },
                {
                    "name": "page_size",
                    "label": "Games Per Page",
                    "type": "number",
                    "default": 10,
                    "min": 1,
                    "max": 15,
                },
                {
                    "name": "collection",
                    "label": "Collection",
                    "type": "dynamic_select",
                    "source": "collections",
                    "default": "",
                },
            ],
        },
        {
            "id": "steam_status",
            "label": "Steam Status",
            "description": "Shows your Steam avatar framed by live status color. Tap to cycle or toggle.",
            "icon": "status",
            "interval": 4,
            "fields": [
                {
                    "name": "mode",
                    "label": "On Press",
                    "type": "select",
                    "default": "cycle",
                    "options": [
                        {"value": "cycle", "label": "Cycle Online / Away / Invisible"},
                        {"value": "toggle", "label": "Toggle Two Statuses"},
                        {"value": "fixed", "label": "Always Set One Status"},
                    ],
                },
                {
                    "name": "primary_status",
                    "label": "Primary Status",
                    "type": "select",
                    "default": "online",
                    "options": _STATUS_OPTIONS,
                },
                {
                    "name": "secondary_status",
                    "label": "Secondary Status",
                    "type": "select",
                    "default": "invisible",
                    "options": _STATUS_OPTIONS,
                },
            ],
        },
        {
            "id": "now_playing",
            "label": "Now Playing",
            "description": "Automatically follows the running or updating Steam game. Tap opens Community Hub.",
            "icon": "now_playing",
            "interval": 3,
            "fields": [
                {
                    "name": "art_style",
                    "label": "Artwork Style",
                    "type": "select",
                    "default": "cover",
                    "options": _ART_STYLE_OPTIONS,
                }
            ],
        },
        {
            "id": "play_timer",
            "label": "Play Timer",
            "description": "Live session stopwatch while a Steam game is running. Tap opens Community Hub.",
            "icon": "timer",
            "interval": 2,
            "fields": [],
        },
        {
            "id": "last_achievement",
            "label": "Last Achievement",
            "description": "Tracks the newest unlocked achievement from Steam's local stat cache.",
            "icon": "trophy",
            "interval": 5,
            "fields": [],
        },
        {
            "id": "random_game_tile",
            "label": "Random Game Tile",
            "description": "Tap to launch a random game and keep showing the last pick's artwork.",
            "icon": "random",
            "interval": 5,
            "fields": [
                {
                    "name": "collection",
                    "label": "Collection Filter",
                    "type": "dynamic_select",
                    "source": "collections",
                    "default": "",
                },
                {
                    "name": "remember_last",
                    "label": "Remember Last Pick",
                    "type": "checkbox",
                    "default": True,
                },
            ],
        },
        {
            "id": "library_touch_bar",
            "label": "Steam Library Touch Bar",
            "description": (
                "Multi-key interactive Touch Bar (2-5 keys) replacing a hardware dial: "
                "tap left for Prev game, center to Launch, right for Next game."
            ),
            "icon": "touch_bar",
            "interval": 3,
            "fields": [
                {
                    "name": "span",
                    "label": "Width",
                    "type": "select",
                    "default": "4",
                    "options": _SPAN_OPTIONS,
                },
                {
                    "name": "collection",
                    "label": "Collection",
                    "type": "dynamic_select",
                    "source": "collections",
                    "default": "",
                },
                {
                    "name": "sort_by",
                    "label": "Sort Order",
                    "type": "select",
                    "default": "recent",
                    "options": _SORT_OPTIONS,
                },
                {
                    "name": "tap_action",
                    "label": "Center Tap Action",
                    "type": "select",
                    "default": "launch",
                    "options": [
                        {"value": "launch", "label": "Launch Game"},
                        {"value": "store", "label": "Open Store Page"},
                        {"value": "hub", "label": "Open Community Hub"},
                    ],
                },
            ],
        },
        {
            "id": "session_touch_bar",
            "label": "Now Playing & Status Bar",
            "description": (
                "Multi-key Touch Bar (2-5 keys) showing Now Playing, Play Timer, and "
                "Steam Status. Seg 0 cycles status, center opens Hub, right toggles Big Picture."
            ),
            "icon": "touch_bar",
            "interval": 2,
            "fields": [
                {
                    "name": "span",
                    "label": "Width",
                    "type": "select",
                    "default": "3",
                    "options": _SPAN_OPTIONS,
                }
            ],
        },
    ],
    "example_boards": [
        {
            "id": "steam_library_deck",
            "name": "Steam Library Deck",
            "description": "10 live game slots, Prev/Next page controls, and a 3-key Session Touch Bar.",
            "slots": {
                "1": {"label": "Game 1", "type": "addon_widget", "color": "", "data": {"addon_id": "steam_hub", "widget_id": "game_slot", "params": {"slot_index": 1, "page_size": 10, "sort_by": "recent", "bottom_info": "name"}}},
                "2": {"label": "Game 2", "type": "addon_widget", "color": "", "data": {"addon_id": "steam_hub", "widget_id": "game_slot", "params": {"slot_index": 2, "page_size": 10, "sort_by": "recent", "bottom_info": "name"}}},
                "3": {"label": "Game 3", "type": "addon_widget", "color": "", "data": {"addon_id": "steam_hub", "widget_id": "game_slot", "params": {"slot_index": 3, "page_size": 10, "sort_by": "recent", "bottom_info": "name"}}},
                "4": {"label": "Game 4", "type": "addon_widget", "color": "", "data": {"addon_id": "steam_hub", "widget_id": "game_slot", "params": {"slot_index": 4, "page_size": 10, "sort_by": "recent", "bottom_info": "name"}}},
                "5": {"label": "Game 5", "type": "addon_widget", "color": "", "data": {"addon_id": "steam_hub", "widget_id": "game_slot", "params": {"slot_index": 5, "page_size": 10, "sort_by": "recent", "bottom_info": "name"}}},
                "6": {"label": "Game 6", "type": "addon_widget", "color": "", "data": {"addon_id": "steam_hub", "widget_id": "game_slot", "params": {"slot_index": 6, "page_size": 10, "sort_by": "recent", "bottom_info": "name"}}},
                "7": {"label": "Game 7", "type": "addon_widget", "color": "", "data": {"addon_id": "steam_hub", "widget_id": "game_slot", "params": {"slot_index": 7, "page_size": 10, "sort_by": "recent", "bottom_info": "name"}}},
                "8": {"label": "Game 8", "type": "addon_widget", "color": "", "data": {"addon_id": "steam_hub", "widget_id": "game_slot", "params": {"slot_index": 8, "page_size": 10, "sort_by": "recent", "bottom_info": "name"}}},
                "9": {"label": "Game 9", "type": "addon_widget", "color": "", "data": {"addon_id": "steam_hub", "widget_id": "game_slot", "params": {"slot_index": 9, "page_size": 10, "sort_by": "recent", "bottom_info": "name"}}},
                "10": {"label": "Game 10", "type": "addon_widget", "color": "", "data": {"addon_id": "steam_hub", "widget_id": "game_slot", "params": {"slot_index": 10, "page_size": 10, "sort_by": "recent", "bottom_info": "name"}}},
                "11": {"label": "Prev Page", "type": "addon_widget", "color": "", "icon": "page_prev", "data": {"addon_id": "steam_hub", "widget_id": "library_nav", "params": {"direction": "prev", "page_size": 10}}},
                "12": {"label": "Session Bar", "type": "addon_widget", "color": "", "col_span": 3, "data": {"addon_id": "steam_hub", "widget_id": "session_touch_bar", "params": {"span": "3"}}},
                "15": {"label": "Next Page", "type": "addon_widget", "color": "", "icon": "page_next", "data": {"addon_id": "steam_hub", "widget_id": "library_nav", "params": {"direction": "next", "page_size": 10}}},
            },
        },
        {
            "id": "steam_command_center",
            "name": "Steam Command Center",
            "description": "Live session widgets, quick Steam shortcuts, and a 4-key Library Touch Bar.",
            "slots": {
                "1": {"label": "Now Playing", "type": "addon_widget", "color": "", "icon": "now_playing", "data": {"addon_id": "steam_hub", "widget_id": "now_playing", "params": {"art_style": "cover"}}},
                "2": {"label": "Play Timer", "type": "addon_widget", "color": "", "icon": "timer", "data": {"addon_id": "steam_hub", "widget_id": "play_timer", "params": {}}},
                "3": {"label": "Achievement", "type": "addon_widget", "color": "", "icon": "trophy", "data": {"addon_id": "steam_hub", "widget_id": "last_achievement", "params": {}}},
                "4": {"label": "Status", "type": "addon_widget", "color": "", "icon": "status", "data": {"addon_id": "steam_hub", "widget_id": "steam_status", "params": {"mode": "cycle"}}},
                "5": {"label": "Random Game", "type": "addon_widget", "color": "", "icon": "random", "data": {"addon_id": "steam_hub", "widget_id": "random_game_tile", "params": {"remember_last": True}}},
                "6": {"label": "Big Picture", "type": "addon", "color": "", "icon": "shortcut", "data": {"addon_id": "steam_hub", "action_id": "steam_shortcut", "params": {"destination": "bigpicture"}}},
                "7": {"label": "Library", "type": "addon", "color": "", "icon": "steam_hub", "data": {"addon_id": "steam_hub", "action_id": "steam_shortcut", "params": {"destination": "library"}}},
                "8": {"label": "Downloads", "type": "addon", "color": "", "icon": "network", "data": {"addon_id": "steam_hub", "action_id": "steam_shortcut", "params": {"destination": "downloads"}}},
                "9": {"label": "Friends", "type": "addon", "color": "", "icon": "status", "data": {"addon_id": "steam_hub", "action_id": "steam_shortcut", "params": {"destination": "friends"}}},
                "10": {"label": "Screenshots", "type": "addon", "color": "", "icon": "camera", "data": {"addon_id": "steam_hub", "action_id": "steam_shortcut", "params": {"destination": "screenshots"}}},
                "11": {"label": "Library Bar", "type": "addon_widget", "color": "", "col_span": 4, "data": {"addon_id": "steam_hub", "widget_id": "library_touch_bar", "params": {"span": "4", "sort_by": "recent", "tap_action": "launch"}}},
                "15": {"label": "Next Deck", "type": "switch_profile", "color": "", "icon": "swap", "data": {"profile_id": "_next"}},
            },
        },
        {
            "id": "steam_compact_hub",
            "name": "Compact Mini Hub",
            "description": "5-key top Library Touch Bar, live status row, and essential Steam controls.",
            "slots": {
                "1": {"label": "Library Bar", "type": "addon_widget", "color": "", "col_span": 5, "data": {"addon_id": "steam_hub", "widget_id": "library_touch_bar", "params": {"span": "5", "sort_by": "recent", "tap_action": "launch"}}},
                "6": {"label": "Now Playing", "type": "addon_widget", "color": "", "icon": "now_playing", "data": {"addon_id": "steam_hub", "widget_id": "now_playing", "params": {"art_style": "cover"}}},
                "7": {"label": "Play Timer", "type": "addon_widget", "color": "", "icon": "timer", "data": {"addon_id": "steam_hub", "widget_id": "play_timer", "params": {}}},
                "8": {"label": "Achievement", "type": "addon_widget", "color": "", "icon": "trophy", "data": {"addon_id": "steam_hub", "widget_id": "last_achievement", "params": {}}},
                "9": {"label": "Random Game", "type": "addon_widget", "color": "", "icon": "random", "data": {"addon_id": "steam_hub", "widget_id": "random_game_tile", "params": {"remember_last": True}}},
                "10": {"label": "Status", "type": "addon_widget", "color": "", "icon": "status", "data": {"addon_id": "steam_hub", "widget_id": "steam_status", "params": {"mode": "cycle"}}},
                "11": {"label": "Big Picture", "type": "addon", "color": "", "icon": "shortcut", "data": {"addon_id": "steam_hub", "action_id": "steam_shortcut", "params": {"destination": "bigpicture"}}},
                "12": {"label": "Downloads", "type": "addon", "color": "", "icon": "network", "data": {"addon_id": "steam_hub", "action_id": "steam_shortcut", "params": {"destination": "downloads"}}},
                "13": {"label": "Clips", "type": "addon", "color": "", "icon": "camera", "data": {"addon_id": "steam_hub", "action_id": "steam_shortcut", "params": {"destination": "media"}}},
                "14": {"label": "Quit Steam", "type": "addon", "color": "#991b1b", "icon": "power", "data": {"addon_id": "steam_hub", "action_id": "steam_shortcut", "params": {"destination": "exit"}}},
                "15": {"label": "Next Deck", "type": "switch_profile", "color": "", "icon": "swap", "data": {"profile_id": "_next"}},
            },
        },
    ],
}


# ---------------------------------------------------------------------------
# Thread-Safe Runtime State & Persistence
# ---------------------------------------------------------------------------

_LOCK = threading.RLock()
_UNLOADED = False
_DATA_DIR = ""

_CONFIG = {
    "steam_path": "",
    "default_sort": "recent",
    "default_collection": "",
    "allow_cdn_art": True,
    "achievement_flash_sec": 3,
}

_STATE = {
    "page_index": 0,
    "dial_index": {},          # key -> cursor index
    "last_random_app": "",
    "forced_status": "",       # tracks offline/manual status set by addon
    "forced_status_at": 0.0,
}

_CACHE = {
    "steam_root": None,
    "steam_root_at": 0.0,
    "account_id": None,
    "account_id_at": 0.0,
    "games": [],
    "games_at": 0.0,
    "collections": [],
    "collections_at": 0.0,
    "history": {"last_played": {}, "playtime": {}, "playtime_2wks": {}},
    "history_at": 0.0,
    "history_mtime": 0.0,
    "app_states": {},          # app_id -> {"running": bool, "updating": bool}
    "app_states_at": 0.0,
    "running_since": {},       # app_id -> epoch float
    "achievements": {},        # app_id -> {"at": float, "unlocked": int, "total": int, "latest": dict|None}
    "ach_baseline": {},        # app_id -> latest unlock ts already reported
    "ach_flash": {},           # app_id -> {"until": float, "name": str}
    "download_session": None,
    "download_log_offset": None,
    "art_b64": {},             # cache_key -> data URI
    "slot_bg_sig": {},         # (profile_name, slot_id) -> rendered signature
    "cdn_art_miss": set(),     # (app_id, art_style) pairs that failed CDN fetch
    "font_cache": {},          # (size, bold) -> PIL ImageFont
}


def _atomic_write_json(path: str, data: dict) -> None:
    if not path:
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
    os.replace(tmp, path)


def _state_path(ctx: dict | None = None) -> str:
    base = (ctx or {}).get("data_dir") or _DATA_DIR
    return os.path.join(base, "steam_hub_state.json") if base else ""


def _art_cache_dir(ctx: dict | None = None) -> str:
    base = (ctx or {}).get("data_dir") or _DATA_DIR
    if not base:
        return ""
    path = os.path.join(base, "art_cache")
    os.makedirs(path, exist_ok=True)
    return path


def _load_persisted(ctx: dict | None) -> None:
    p = _state_path(ctx)
    if not p or not os.path.isfile(p):
        return
    try:
        with open(p, "r", encoding="utf-8") as fh:
            raw = json.load(fh)
        if isinstance(raw.get("config"), dict):
            _CONFIG.update(raw["config"])
        if isinstance(raw.get("state"), dict):
            for k in ("page_index", "last_random_app", "forced_status", "forced_status_at"):
                if k in raw["state"]:
                    _STATE[k] = raw["state"][k]
            if isinstance(raw["state"].get("dial_index"), dict):
                _STATE["dial_index"] = dict(raw["state"]["dial_index"])
    except Exception:
        pass


def _save_persisted(ctx: dict | None = None) -> None:
    p = _state_path(ctx)
    if not p:
        return
    try:
        _atomic_write_json(p, {"config": dict(_CONFIG), "state": dict(_STATE)})
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Pure Parsers: Text VDF, Binary VDF, Collections, Content Log
# ---------------------------------------------------------------------------

def parse_vdf(text: str) -> dict:
    """Parse Valve KeyValues (text VDF / ACF) into a nested lowercase-key dict."""
    tokens = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch in " \t\r\n":
            i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            nl = text.find("\n", i)
            i = n if nl == -1 else nl + 1
            continue
        if ch in "{}":
            tokens.append(ch)
            i += 1
            continue
        if ch == '"':
            i += 1
            buf = []
            while i < n:
                c = text[i]
                if c == "\\" and i + 1 < n:
                    nxt = text[i + 1]
                    buf.append("\n" if nxt == "n" else "\t" if nxt == "t" else nxt)
                    i += 2
                elif c == '"':
                    i += 1
                    break
                else:
                    buf.append(c)
                    i += 1
            tokens.append("".join(buf))
            continue
        start = i
        while i < n and text[i] not in ' \t\r\n"{}':
            i += 1
        tokens.append(text[start:i])

    idx = 0
    total = len(tokens)

    def _read_obj(depth: int) -> dict:
        nonlocal idx
        if depth > 32:
            return {}
        obj = {}
        while idx < total:
            tok = tokens[idx]
            if tok == "}":
                idx += 1
                return obj
            key = tok.lower()
            idx += 1
            if idx >= total:
                break
            if tokens[idx] == "{":
                idx += 1
                obj[key] = _read_obj(depth + 1)
            else:
                obj[key] = tokens[idx]
                idx += 1
        return obj

    return _read_obj(0)


def parse_bin_vdf(data: bytes) -> dict:
    """Parse Steam binary VDF (used by appcache/stats UserGameStats*.bin)."""
    pos = 0
    n = len(data)

    def _read_cstr() -> str:
        nonlocal pos
        end = data.find(b"\x00", pos)
        if end == -1:
            val = data[pos:].decode("utf-8", errors="replace")
            pos = n
            return val
        val = data[pos:end].decode("utf-8", errors="replace")
        pos = end + 1
        return val

    def _read_obj(depth: int) -> dict:
        nonlocal pos
        if depth > 32:
            return {}
        out = {}
        while pos < n:
            t = data[pos]
            pos += 1
            if t == 0x08:
                return out
            key = _read_cstr()
            if t == 0x00:
                out[key] = _read_obj(depth + 1)
            elif t == 0x01:
                out[key] = _read_cstr()
            elif t == 0x02:
                if pos + 4 > n:
                    return out
                out[key] = struct.unpack_from("<i", data, pos)[0]
                pos += 4
            elif t == 0x03:
                if pos + 4 > n:
                    return out
                out[key] = struct.unpack_from("<f", data, pos)[0]
                pos += 4
            elif t == 0x07:
                if pos + 8 > n:
                    return out
                out[key] = struct.unpack_from("<Q", data, pos)[0]
                pos += 8
            else:
                return out
        return out

    return _read_obj(0)


def parse_collections_json(raw_text: str) -> list[dict]:
    """Parse Steam cloud-storage-namespace-1.json into static collections."""
    try:
        root = json.loads(raw_text)
    except Exception:
        return []
    if not isinstance(root, list):
        return []
    out = []
    for pair in root:
        if not isinstance(pair, list) or len(pair) < 2:
            continue
        key, entry = pair[0], pair[1]
        if not isinstance(key, str) or not key.startswith("user-collections."):
            continue
        if not isinstance(entry, dict) or entry.get("is_deleted") is True:
            continue
        val_raw = entry.get("value")
        if not isinstance(val_raw, str):
            continue
        try:
            val = json.loads(val_raw)
        except Exception:
            continue
        cid = val.get("id")
        added = val.get("added")
        if not isinstance(cid, str) or not isinstance(added, list):
            continue
        removed = {str(x) for x in (val.get("removed") or [])}
        app_ids = [str(x) for x in added if str(x) not in removed]
        name = str(val.get("name") or cid).strip() or cid
        out.append({"id": cid, "name": name, "app_ids": set(app_ids)})
    out.sort(key=lambda c: c["name"].lower())
    return out


def parse_download_log_lines(lines: list[str], current: dict | None = None) -> dict | None:
    """Update live download progress estimate from Steam content_log.txt lines."""
    session = dict(current) if current else None
    start_re = re.compile(r"AppID\s+(\d+)\s+update started\s*:\s*download\s+(\d+)/(\d+)", re.I)
    rate_re = re.compile(r"Current download rate:\s*([\d.]+)\s*Mbps", re.I)
    end_re = re.compile(r"AppID\s+(\d+)\s+(?:update canceled|state changed.*Fully Installed|finished update)", re.I)

    now = time.time()
    for line in lines:
        m = start_re.search(line)
        if m:
            session = {
                "app_id": m.group(1),
                "base": int(m.group(2)),
                "total": int(m.group(3)),
                "bits": 0.0,
                "rate": 0.0,
                "rate_at": now,
            }
            continue
        if session:
            em = end_re.search(line)
            if em and em.group(1) == session["app_id"]:
                session = None
                continue
            rm = rate_re.search(line)
            if rm:
                dt = max(0.0, min(90.0, now - session["rate_at"]))
                session["bits"] += session["rate"] * 1e6 * dt
                session["rate"] = float(rm.group(1))
                session["rate_at"] = now
    return session


# ---------------------------------------------------------------------------
# Steam Local Discovery & OS Integration (Zero API Key, shell=False)
# ---------------------------------------------------------------------------

def _run_reg_query(args: list[str], timeout: float = 5.0) -> str:
    if sys.platform != "win32":
        return ""
    try:
        proc = subprocess.run(
            ["reg", "query", *args],
            capture_output=True,
            text=True,
            timeout=timeout,
            shell=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return proc.stdout if proc.returncode == 0 else ""
    except Exception:
        return ""


def find_steam_root(force: bool = False) -> str | None:
    with _LOCK:
        now = time.time()
        if not force and _CACHE["steam_root"] is not None and (now - _CACHE["steam_root_at"] < 120):
            return _CACHE["steam_root"]

    candidates = []
    custom = str(_CONFIG.get("steam_path") or "").strip()
    if custom:
        candidates.append(custom)

    if sys.platform == "win32":
        out = _run_reg_query(["HKCU\\Software\\Valve\\Steam", "/v", "SteamPath"])
        m = re.search(r"REG_SZ\s+(.+)", out)
        if m:
            candidates.append(m.group(1).strip().replace("/", os.sep))
        candidates.extend([
            os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"), "Steam"),
            os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "Steam"),
        ])
    elif sys.platform == "darwin":
        candidates.append(os.path.expanduser("~/Library/Application Support/Steam"))
    else:
        candidates.extend([
            os.path.expanduser("~/.steam/steam"),
            os.path.expanduser("~/.local/share/Steam"),
        ])

    found = None
    for c in candidates:
        if c and os.path.isdir(os.path.join(c, "steamapps")):
            found = c
            break

    with _LOCK:
        _CACHE["steam_root"] = found
        _CACHE["steam_root_at"] = time.time()
    return found


def get_active_account_id(force: bool = False) -> str | None:
    with _LOCK:
        now = time.time()
        if not force and _CACHE["account_id"] is not None and (now - _CACHE["account_id_at"] < 120):
            return _CACHE["account_id"]

    acct = None
    if sys.platform == "win32":
        out = _run_reg_query(["HKCU\\Software\\Valve\\Steam\\ActiveProcess", "/v", "ActiveUser"])
        m = re.search(r"REG_DWORD\s+0x([0-9a-f]+)", out, re.I)
        if m:
            val = int(m.group(1), 16)
            if val > 0:
                acct = str(val)

    steam_root = find_steam_root()
    if not acct and steam_root:
        login_file = os.path.join(steam_root, "config", "loginusers.vdf")
        if os.path.isfile(login_file):
            try:
                with open(login_file, "r", encoding="utf-8", errors="replace") as fh:
                    parsed = parse_vdf(fh.read())
                users = parsed.get("users") or {}
                for sid64, info in users.items():
                    if isinstance(info, dict) and str(info.get("mostrecent")) == "1" and sid64.isdigit():
                        acct = str(int(sid64) - _STEAMID64_BASE)
                        break
            except Exception:
                pass

    if not acct and steam_root:
        ud = os.path.join(steam_root, "userdata")
        if os.path.isdir(ud):
            dirs = [d for d in os.listdir(ud) if d.isdigit() and os.path.isdir(os.path.join(ud, d))]
            if len(dirs) == 1:
                acct = dirs[0]

    with _LOCK:
        _CACHE["account_id"] = acct
        _CACHE["account_id_at"] = time.time()
    return acct


def get_app_states() -> dict[str, dict[str, bool]]:
    """Read live Running / Updating flags from HKCU\\Software\\Valve\\Steam\\Apps."""
    with _LOCK:
        now = time.time()
        if now - _CACHE["app_states_at"] < 2.0:
            return dict(_CACHE["app_states"])

    states: dict[str, dict[str, bool]] = {}
    if sys.platform == "win32":
        out = _run_reg_query(["HKCU\\Software\\Valve\\Steam\\Apps", "/s"], timeout=6.0)
        cur_id = None
        for line in out.splitlines():
            km = re.match(r"^HKEY_CURRENT_USER\\.*\\Apps\\(\d{1,10})\s*$", line.strip(), re.I)
            if km:
                cur_id = km.group(1)
                states[cur_id] = {"running": False, "updating": False}
                continue
            if cur_id:
                dm = re.match(r"^\s+(\S+)\s+REG_DWORD\s+0x([0-9a-f]+)", line, re.I)
                if dm:
                    name = dm.group(1).lower()
                    val = int(dm.group(2), 16) != 0
                    if name == "running":
                        states[cur_id]["running"] = val
                    elif name == "updating":
                        states[cur_id]["updating"] = val

    with _LOCK:
        now = time.time()
        # Update session stopwatch start times
        active_running = {aid for aid, st in states.items() if st.get("running")}
        for aid in list(_CACHE["running_since"].keys()):
            if aid not in active_running:
                del _CACHE["running_since"][aid]
        for aid in active_running:
            _CACHE["running_since"].setdefault(aid, now)
        _CACHE["app_states"] = states
        _CACHE["app_states_at"] = now
    return states


def get_live_download() -> dict | None:
    steam_root = find_steam_root()
    if not steam_root:
        return None
    log_path = os.path.join(steam_root, "logs", "content_log.txt")
    if not os.path.isfile(log_path):
        return None
    try:
        size = os.path.getsize(log_path)
        with _LOCK:
            off = _CACHE["download_log_offset"]
            if off is None or size < off:
                off = max(0, size - 262144)
            with open(log_path, "rb") as fh:
                fh.seek(off)
                chunk = fh.read()
                _CACHE["download_log_offset"] = fh.tell()
            if chunk:
                lines = chunk.decode("utf-8", errors="replace").splitlines()
                _CACHE["download_session"] = parse_download_log_lines(lines, _CACHE["download_session"])
            sess = _CACHE["download_session"]
            if not sess or sess["total"] <= 0:
                return None
            dt = max(0.0, min(90.0, time.time() - sess["rate_at"]))
            bits = sess["bits"] + sess["rate"] * 1e6 * dt
            dl = min(sess["total"], sess["base"] + bits / 8.0)
            return {"app_id": sess["app_id"], "fraction": max(0.0, min(1.0, dl / sess["total"]))}
    except Exception:
        return None


def get_play_history() -> dict:
    with _LOCK:
        if time.time() - _CACHE["history_at"] < 60.0:
            return _CACHE["history"]
    steam_root = find_steam_root()
    acct = get_active_account_id()
    if not steam_root or not acct:
        return _CACHE["history"]
    cfg_path = os.path.join(steam_root, "userdata", acct, "config", "localconfig.vdf")
    if not os.path.isfile(cfg_path):
        return _CACHE["history"]
    try:
        mtime = os.path.getmtime(cfg_path)
        with _LOCK:
            if mtime == _CACHE["history_mtime"]:
                _CACHE["history_at"] = time.time()
                return _CACHE["history"]
        with open(cfg_path, "r", encoding="utf-8", errors="replace") as fh:
            parsed = parse_vdf(fh.read())
        root = parsed.get("userlocalconfigstore") or parsed
        apps = (
            (root.get("software") or {})
            .get("valve", {})
            .get("steam", {})
            .get("apps", {})
        )
        last_played, playtime, playtime_2wks = {}, {}, {}
        if isinstance(apps, dict):
            for aid, info in apps.items():
                if not isinstance(info, dict) or not _APP_ID_RE.match(aid):
                    continue
                if str(info.get("lastplayed", "")).isdigit():
                    last_played[aid] = int(info["lastplayed"])
                if str(info.get("playtime", "")).isdigit():
                    playtime[aid] = int(info["playtime"])
                if str(info.get("playtime2wks", "")).isdigit():
                    playtime_2wks[aid] = int(info["playtime2wks"])
        result = {"last_played": last_played, "playtime": playtime, "playtime_2wks": playtime_2wks}
        with _LOCK:
            _CACHE["history"] = result
            _CACHE["history_mtime"] = mtime
            _CACHE["history_at"] = time.time()
        return result
    except Exception:
        return _CACHE["history"]


def get_collections(force: bool = False) -> list[dict]:
    with _LOCK:
        if not force and time.time() - _CACHE["collections_at"] < 60.0:
            return list(_CACHE["collections"])
    steam_root = find_steam_root()
    acct = get_active_account_id()
    if not steam_root or not acct:
        return []
    path = os.path.join(
        steam_root, "userdata", acct, "config", "cloudstorage", "cloud-storage-namespace-1.json"
    )
    if not os.path.isfile(path):
        return []
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            cols = parse_collections_json(fh.read())
        with _LOCK:
            _CACHE["collections"] = cols
            _CACHE["collections_at"] = time.time()
        return cols
    except Exception:
        return []


def get_installed_games(force: bool = False) -> list[dict]:
    with _LOCK:
        if not force and _CACHE["games"] and (time.time() - _CACHE["games_at"] < 60.0):
            return list(_CACHE["games"])

    steam_root = find_steam_root(force=force)
    if not steam_root:
        return []

    libs = [steam_root]
    lf_path = os.path.join(steam_root, "steamapps", "libraryfolders.vdf")
    if os.path.isfile(lf_path):
        try:
            with open(lf_path, "r", encoding="utf-8", errors="replace") as fh:
                parsed = parse_vdf(fh.read())
            folders = parsed.get("libraryfolders") or parsed
            if isinstance(folders, dict):
                for entry in folders.values():
                    p = entry.get("path") if isinstance(entry, dict) else (entry if isinstance(entry, str) else "")
                    if p:
                        norm = p.replace("\\\\", "\\")
                        if norm not in libs and os.path.isdir(os.path.join(norm, "steamapps")):
                            libs.append(norm)
        except Exception:
            pass

    history = get_play_history()
    seen = set()
    games = []
    for lib in libs:
        sa = os.path.join(lib, "steamapps")
        try:
            entries = os.listdir(sa)
        except Exception:
            continue
        for fname in entries:
            if not (fname.startswith("appmanifest_") and fname.endswith(".acf")):
                continue
            try:
                with open(os.path.join(sa, fname), "r", encoding="utf-8", errors="replace") as fh:
                    acf = parse_vdf(fh.read()).get("appstate") or {}
                aid = str(acf.get("appid") or "").strip()
                name = str(acf.get("name") or "").strip()
                flags = int(acf.get("stateflags") or 0)
                if not aid or not name or aid in seen:
                    continue
                if (flags & 4) == 0 or _NOT_A_GAME_RE.match(name):
                    continue
                seen.add(aid)
                lp = max(int(acf.get("lastplayed") or 0), history["last_played"].get(aid, 0))
                games.append({
                    "app_id": aid,
                    "name": name,
                    "library": lib,
                    "size_on_disk": int(acf.get("sizeondisk") or 0),
                    "last_played": lp,
                    "last_updated": int(acf.get("lastupdated") or 0),
                    "playtime_min": history["playtime"].get(aid, 0),
                    "playtime_2wks_min": history["playtime_2wks"].get(aid, 0),
                    "installed": True,
                })
            except Exception:
                continue

    games.sort(key=lambda g: g["name"].lower())
    with _LOCK:
        _CACHE["games"] = games
        _CACHE["games_at"] = time.time()
    return games


def get_game_achievements(app_id: str) -> dict:
    """Read achievement unlock counts & latest achievement from local binary VDF cache."""
    if not _APP_ID_RE.match(app_id):
        return {"unlocked": 0, "total": 0, "latest": None}
    with _LOCK:
        cached = _CACHE["achievements"].get(app_id)
        if cached and (time.time() - cached["at"] < 8.0):
            return cached

    steam_root = find_steam_root()
    acct = get_active_account_id()
    result = {"at": time.time(), "unlocked": 0, "total": 0, "latest": None}
    if not steam_root or not acct:
        return result

    stats_dir = os.path.join(steam_root, "appcache", "stats")
    schema_file = os.path.join(stats_dir, f"UserGameStatsSchema_{app_id}.bin")
    user_file = os.path.join(stats_dir, f"UserGameStats_{acct}_{app_id}.bin")
    if not (os.path.isfile(schema_file) and os.path.isfile(user_file)):
        with _LOCK:
            _CACHE["achievements"][app_id] = result
        return result

    try:
        with open(schema_file, "rb") as fh:
            schema = parse_bin_vdf(fh.read())
        with open(user_file, "rb") as fh:
            user = parse_bin_vdf(fh.read())

        root_s = schema.get(app_id) or next(iter(schema.values()), {})
        stats_s = root_s.get("stats") if isinstance(root_s, dict) else {}
        root_u = user.get("UserGameStats") or next(iter(user.values()), {})
        ach_u = root_u.get("AchievementTimes") or root_u.get("achievementtimes") or {}

        total = 0
        unlocked = 0
        latest = None
        if isinstance(stats_s, dict):
            for st_obj in stats_s.values():
                if not isinstance(st_obj, dict) or str(st_obj.get("type")) != "4":
                    continue
                bits = st_obj.get("bits") or {}
                if not isinstance(bits, dict):
                    continue
                for bit_id, meta in bits.items():
                    if not isinstance(meta, dict):
                        continue
                    total += 1
                    disp = meta.get("display") or {}
                    nm_obj = disp.get("name")
                    ach_name = nm_obj.get("english") if isinstance(nm_obj, dict) else str(nm_obj or meta.get("name") or "")
                    ts = ach_u.get(str(bit_id)) or ach_u.get(str(meta.get("name") or "")) or 0
                    if isinstance(ts, (int, float)) and ts > 0:
                        unlocked += 1
                        if latest is None or ts > latest["unlocked_at"]:
                            latest = {"name": ach_name or "Achievement", "unlocked_at": int(ts)}

        result = {"at": time.time(), "unlocked": unlocked, "total": total, "latest": latest}
        with _LOCK:
            prev_ts = _CACHE["ach_baseline"].get(app_id)
            cur_ts = latest["unlocked_at"] if latest else 0
            if prev_ts is None:
                _CACHE["ach_baseline"][app_id] = cur_ts
            elif cur_ts > prev_ts and latest:
                _CACHE["ach_baseline"][app_id] = cur_ts
                flash_sec = max(0, min(10, int(_CONFIG.get("achievement_flash_sec", 3))))
                if flash_sec > 0:
                    _CACHE["ach_flash"][app_id] = {
                        "until": time.time() + flash_sec,
                        "name": latest["name"],
                    }
            _CACHE["achievements"][app_id] = result
    except Exception:
        pass
    return result


def get_persona_status() -> str:
    """Resolve current Steam persona status: ingame, online, away, invisible, offline."""
    states = get_app_states()
    if any(st.get("running") for st in states.values()):
        return "ingame"

    steam_root = find_steam_root()
    acct = get_active_account_id()
    if steam_root and acct:
        cfg_path = os.path.join(steam_root, "userdata", acct, "config", "localconfig.vdf")
        if os.path.isfile(cfg_path):
            try:
                mtime = os.path.getmtime(cfg_path)
                with _LOCK:
                    if _STATE["forced_status"] == "offline" and _STATE["forced_status_at"] >= mtime:
                        return "offline"
                with open(cfg_path, "r", encoding="utf-8", errors="replace") as fh:
                    txt = fh.read()
                m = re.search(rf'"FriendStoreLocalPrefs_{re.escape(acct)}"\s+"([^"]*)"', txt)
                if m:
                    cm = re.search(r'ePersonaState\\?"\s*:\s*(\d+)', m.group(1))
                    if cm:
                        code = int(cm.group(1))
                        if code == 7:
                            return "invisible"
                        if code in (2, 3, 4):
                            return "away"
                        if code == 0:
                            return "offline"
                        return "online"
            except Exception:
                pass
    with _LOCK:
        return _STATE["forced_status"] or "online"


def open_steam_uri(uri: str, ctx: dict | None = None) -> bool:
    """Safely dispatch a validated steam:// URI without shell invocation."""
    clean = str(uri or "").strip()
    if not clean.startswith("steam://"):
        return False
    try:
        if sys.platform == "win32":
            os.startfile(clean)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.run(["open", clean], shell=False, check=False)
        else:
            subprocess.run(["xdg-open", clean], shell=False, check=False)
        if ctx and callable(ctx.get("log")):
            ctx["log"](f"[Steam Hub] Dispatched {clean}")
        return True
    except Exception as exc:
        if ctx and callable(ctx.get("log")):
            ctx["log"](f"[Steam Hub] Failed to open {clean}: {exc}")
        return False


# ---------------------------------------------------------------------------
# Library Filtering, Sorting & Formatting Helpers
# ---------------------------------------------------------------------------

def query_library(collection_id: str = "", sort_by: str = "recent", include_uninstalled: bool = False) -> list[dict]:
    games = get_installed_games()
    col_id = str(collection_id or _CONFIG.get("default_collection") or "").strip()
    if col_id:
        cols = get_collections()
        match = next((c for c in cols if c["id"] == col_id or c["name"].lower() == col_id.lower()), None)
        if match:
            allowed = match["app_ids"]
            games = [g for g in games if g["app_id"] in allowed]
            if include_uninstalled:
                present = {g["app_id"] for g in games}
                hist = get_play_history()
                for missing_id in sorted(allowed - present):
                    games.append({
                        "app_id": missing_id,
                        "name": f"App {missing_id}",
                        "library": "",
                        "size_on_disk": 0,
                        "last_played": hist["last_played"].get(missing_id, 0),
                        "last_updated": 0,
                        "playtime_min": hist["playtime"].get(missing_id, 0),
                        "playtime_2wks_min": hist["playtime_2wks"].get(missing_id, 0),
                        "installed": False,
                    })

    order = sort_by or _CONFIG.get("default_sort") or "recent"
    if order == "name":
        games.sort(key=lambda g: g["name"].lower())
    elif order == "playtime":
        games.sort(key=lambda g: (-g["playtime_min"], g["name"].lower()))
    elif order == "updated":
        games.sort(key=lambda g: (-g["last_updated"], g["name"].lower()))
    elif order == "size":
        games.sort(key=lambda g: (-g["size_on_disk"], g["name"].lower()))
    else:
        games.sort(key=lambda g: (-g["last_played"], -g["playtime_min"], g["name"].lower()))
    return games


def format_duration(seconds: float) -> str:
    s = max(0, int(seconds))
    hrs, rem = divmod(s, 3600)
    mins, secs = divmod(rem, 60)
    return f"{hrs}:{mins:02d}:{secs:02d}" if hrs > 0 else f"{mins:02d}:{secs:02d}"


def format_edge_info(mode: str, game: dict) -> str:
    if mode == "none" or not game:
        return ""
    if mode == "name":
        return game["name"][:18]
    if mode == "hours":
        mins = game.get("playtime_min", 0)
        if mins <= 0:
            return "Unplayed"
        if mins < 60:
            return f"{mins} min"
        hrs = mins / 60.0
        return f"{hrs:.0f} h" if hrs >= 10 else f"{hrs:.1f} h"
    if mode == "hours_2wks":
        mins = game.get("playtime_2wks_min", 0)
        return "" if mins <= 0 else f"{mins / 60.0:.1f} h"
    if mode == "last_played":
        ts = game.get("last_played", 0)
        if ts <= 0:
            return "Never"
        days = int((time.time() - ts) / 86400)
        if days <= 0:
            return "Today"
        if days == 1:
            return "Yesterday"
        if days < 30:
            return f"{days}d ago"
        return f"{max(1, days // 30)}mo ago"
    if mode == "last_updated":
        ts = game.get("last_updated", 0)
        if ts <= 0:
            return ""
        days = int((time.time() - ts) / 86400)
        return "Today" if days <= 0 else f"{days}d ago"
    if mode == "achievements":
        ach = get_game_achievements(game["app_id"])
        return f"{ach['unlocked']}/{ach['total']}" if ach["total"] > 0 else ""
    if mode == "size":
        sz = game.get("size_on_disk", 0)
        if sz <= 0:
            return ""
        gb = sz / (1024 ** 3)
        return f"{gb:.1f} GB" if gb >= 1.0 else f"{sz / (1024 ** 2):.0f} MB"
    return ""


# ---------------------------------------------------------------------------
# Key Artwork, Full-Bleed Slot Renderer & Multi-Key Touch Bar Renderers
# ---------------------------------------------------------------------------

def _load_font(size: int, bold: bool = True):
    """Load a crisp TrueType font for Pillow tiles with safe cross-platform fallbacks."""
    if ImageFont is None:
        return None
    key = (int(size), bool(bold))
    with _LOCK:
        cached = _CACHE["font_cache"].get(key)
    if cached is not None:
        return cached

    candidates = []
    if sys.platform == "win32":
        windir = os.environ.get("WINDIR", r"C:\Windows")
        fdir = os.path.join(windir, "Fonts")
        candidates = (
            [os.path.join(fdir, n) for n in ("segoeuib.ttf", "arialbd.ttf", "calibrib.ttf", "segoeui.ttf")]
            if bold
            else [os.path.join(fdir, n) for n in ("segoeui.ttf", "arial.ttf", "calibri.ttf")]
        )
    elif sys.platform == "darwin":
        candidates = (
            ["/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/System/Library/Fonts/SFNS.ttf"]
            if bold
            else ["/System/Library/Fonts/Supplemental/Arial.ttf", "/System/Library/Fonts/SFNS.ttf"]
        )
    else:
        candidates = (
            ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"]
            if bold
            else ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"]
        )

    font = None
    for path in candidates:
        if os.path.isfile(path):
            try:
                font = ImageFont.truetype(path, size=int(size))
                break
            except Exception:
                continue

    if font is None:
        try:
            font = ImageFont.load_default(size=int(size))
        except TypeError:
            font = ImageFont.load_default()

    with _LOCK:
        _CACHE["font_cache"][key] = font
    return font


def _draw_gradient_scrim(img, top: bool, height: int, max_alpha: int = 215) -> None:
    """Blend a smooth dark vertical scrim so crisp labels pop over bright game covers."""
    if Image is None:
        return
    w, h = img.size
    height = max(1, min(h, int(height)))
    scrim = Image.new("RGBA", (w, height), (0, 0, 0, 0))
    px = scrim.load()
    for y in range(height):
        t = (1.0 - y / max(1, height - 1)) if top else (y / max(1, height - 1))
        a = int(max_alpha * (t ** 1.35))
        for x in range(w):
            px[x, y] = (8, 12, 22, a)
    y0 = 0 if top else (h - height)
    img.alpha_composite(scrim, (0, y0))


def _fit_text_to_width(draw, text: str, font, max_width: int) -> str:
    txt = str(text or "").strip()
    if not txt:
        return ""
    try:
        if draw.textlength(txt, font=font) <= max_width:
            return txt
        while len(txt) > 2 and draw.textlength(txt + "...", font=font) > max_width:
            txt = txt[:-1]
        return txt.rstrip() + "..."
    except Exception:
        return txt[:15]


def _draw_centered_text(draw, cx: float, cy: float, text: str, font, fill: tuple, max_width: int) -> None:
    fitted = _fit_text_to_width(draw, text, font, max_width)
    if not fitted:
        return
    try:
        draw.text((cx, cy), fitted, font=font, fill=fill, anchor="mm")
    except Exception:
        draw.text((8, max(2, int(cy) - 8)), fitted, font=font, fill=fill)


def _fetch_cdn_art(app_id: str, art_style: str, ctx: dict | None = None) -> str | None:
    """Optionally download missing cover art from Steam's public CDN into data_dir/art_cache."""
    if not _CONFIG.get("allow_cdn_art", True) or requests is None or not _APP_ID_RE.match(app_id):
        return None
    miss_key = (app_id, art_style)
    with _LOCK:
        if miss_key in _CACHE["cdn_art_miss"]:
            return None

    art_dir = _art_cache_dir(ctx)
    if not art_dir:
        return None
    ext = "png" if art_style == "logo" else "jpg"
    dest = os.path.join(art_dir, f"{app_id}_{art_style}.{ext}")
    if os.path.isfile(dest) and os.path.getsize(dest) > 512:
        return dest

    cdn_map = {
        "cover": [
            f"https://cdn.cloudflare.steamstatic.com/steam/apps/{app_id}/library_600x900.jpg",
            f"https://cdn.cloudflare.steamstatic.com/steam/apps/{app_id}/header.jpg",
        ],
        "header": [
            f"https://cdn.cloudflare.steamstatic.com/steam/apps/{app_id}/header.jpg",
            f"https://cdn.cloudflare.steamstatic.com/steam/apps/{app_id}/library_600x900.jpg",
        ],
        "logo": [
            f"https://cdn.cloudflare.steamstatic.com/steam/apps/{app_id}/logo.png",
            f"https://cdn.cloudflare.steamstatic.com/steam/apps/{app_id}/header.jpg",
        ],
        "icon": [
            f"https://cdn.cloudflare.steamstatic.com/steam/apps/{app_id}/capsule_231x87.jpg",
            f"https://cdn.cloudflare.steamstatic.com/steam/apps/{app_id}/header.jpg",
        ],
    }

    for url in cdn_map.get(art_style, cdn_map["cover"]):
        try:
            resp = requests.get(url, timeout=3.0)
            if resp.status_code == 200 and len(resp.content) > 512:
                tmp = dest + ".tmp"
                with open(tmp, "wb") as fh:
                    fh.write(resp.content)
                os.replace(tmp, dest)
                return dest
        except Exception:
            continue

    with _LOCK:
        _CACHE["cdn_art_miss"].add(miss_key)
    return None


def _find_local_art(app_id: str, art_style: str, ctx: dict | None = None) -> str | None:
    if art_style == "none":
        return None
    steam_root = find_steam_root()
    if steam_root:
        lc = os.path.join(steam_root, "appcache", "librarycache")
        if os.path.isdir(lc):
            suffix_map = {
                "cover": [f"{app_id}_library_600x900.jpg", f"{app_id}_header.jpg", f"{app_id}_icon.jpg"],
                "header": [f"{app_id}_header.jpg", f"{app_id}_library_600x900.jpg"],
                "logo": [f"{app_id}_logo.png", f"{app_id}_icon.jpg"],
                "icon": [f"{app_id}_icon.jpg", f"{app_id}_logo.png"],
            }
            for name in suffix_map.get(art_style, suffix_map["cover"]):
                p = os.path.join(lc, name)
                if os.path.isfile(p):
                    return p
            sub = os.path.join(lc, app_id)
            if os.path.isdir(sub):
                sub_order = (
                    ("header.jpg", "library_600x900.jpg", "logo.png")
                    if art_style == "header"
                    else ("logo.png", "library_600x900.jpg", "header.jpg")
                    if art_style == "logo"
                    else ("library_600x900.jpg", "header.jpg", "logo.png")
                )
                for fname in sub_order:
                    p = os.path.join(sub, fname)
                    if os.path.isfile(p):
                        return p
    return _fetch_cdn_art(app_id, art_style, ctx)


_TILE_W = 172
_TILE_H = 188


def _truncate(text: str, limit: int) -> str:
    s = str(text or "").strip()
    if len(s) <= limit:
        return s
    return s[: max(1, limit - 3)].rstrip() + "..."


def _draw_inset_frame(draw, w: int, h: int, color: tuple, width: int = 6) -> None:
    """Draw a rounded active border inside the shared safe bounds of both ESP32 (86x94) and Studio (1:1)."""
    # Shared safe box: x in [5..166], y in [12..175] -> sits cleanly inside ESP32 TILE_R=12 and Studio 1:1 cover crop
    box = [5, 12, w - 6, h - 13]
    try:
        draw.rounded_rectangle(box, radius=22, outline=color, width=width)
    except Exception:
        draw.rectangle(box, outline=color, width=width)


def _render_game_tile_svg(
    game: dict,
    status: str,
    top_text: str,
    bottom_text: str,
    dl_fraction: float | None = None,
    flash_ach: str | None = None,
) -> str:
    """Sanitizer-safe full-bleed 172x188 vector fallback when Pillow is unavailable."""
    border = "#f59e0b" if (flash_ach or status == "updating") else "#22c55e" if status == "running" else ""
    title = _xe(_truncate(game.get("name") or f"App {game.get('app_id', '')}", 18))
    top_e = _xe(_truncate(top_text or "", 18))
    bot_e = _xe(_truncate(bottom_text or "", 18))

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {_TILE_W} {_TILE_H}" preserveAspectRatio="xMidYMid slice">',
        f'<rect x="0" y="0" width="{_TILE_W}" height="{_TILE_H}" fill="#0f172a"/>',
    ]
    if flash_ach:
        parts.append('<text x="86" y="78" text-anchor="middle" fill="#f59e0b" font-family="Segoe UI, sans-serif" font-size="14" font-weight="800">UNLOCKED</text>')
        parts.append(f'<text x="86" y="108" text-anchor="middle" fill="#f8fafc" font-family="Segoe UI, sans-serif" font-size="15" font-weight="700">{_xe(_truncate(flash_ach, 18))}</text>')
    else:
        if top_e:
            parts.append('<rect x="0" y="0" width="172" height="48" fill="rgba(8,12,22,0.78)"/>')
            parts.append(f'<text x="86" y="34" text-anchor="middle" fill="#f8fafc" font-family="Segoe UI, sans-serif" font-size="14" font-weight="700">{top_e}</text>')
        if dl_fraction is not None:
            pct = int(max(0.0, min(1.0, dl_fraction)) * 100)
            parts.append('<circle cx="86" cy="94" r="30" fill="rgba(15,23,42,0.88)" stroke="#f59e0b" stroke-width="5"/>')
            parts.append(f'<text x="86" y="100" text-anchor="middle" fill="#f8fafc" font-family="Segoe UI, sans-serif" font-size="18" font-weight="800">{pct}%</text>')
        else:
            parts.append(f'<text x="86" y="98" text-anchor="middle" fill="#e2e8f0" font-family="Segoe UI, sans-serif" font-size="16" font-weight="800">{title}</text>')
        if bot_e:
            parts.append('<rect x="0" y="136" width="172" height="52" fill="rgba(8,12,22,0.82)"/>')
            parts.append(f'<text x="86" y="162" text-anchor="middle" fill="#f8fafc" font-family="Segoe UI, sans-serif" font-size="14" font-weight="700">{bot_e}</text>')
    if border:
        parts.append(f'<rect x="5" y="12" width="162" height="164" rx="22" ry="22" fill="none" stroke="{border}" stroke-width="6"/>')
    parts.append("</svg>")
    return "data:image/svg+xml;utf8," + urllib.parse.quote("".join(parts), safe="")


def _render_game_tile_pil(
    game: dict,
    art_style: str,
    status: str,
    top_text: str,
    bottom_text: str,
    dl_fraction: float | None = None,
    flash_ach: str | None = None,
    ctx: dict | None = None,
) -> str:
    """Composite a crisp full-bleed 172x188 (2x ESP32 86x94) JPEG key tile for Zandeck bg_image."""
    if Image is None:
        return _render_game_tile_svg(game, status, top_text, bottom_text, dl_fraction, flash_ach)

    w, h = _TILE_W, _TILE_H
    img = Image.new("RGBA", (w, h), (15, 23, 42, 255))
    art_path = _find_local_art(game["app_id"], art_style, ctx)
    has_art = False
    if art_path:
        try:
            with Image.open(art_path) as src:
                src = src.convert("RGBA")
                fitted = ImageOps.fit(src, (w, h), method=Image.Resampling.LANCZOS)
                if not game.get("installed", True):
                    fitted = ImageOps.grayscale(fitted).convert("RGBA")
                img.paste(fitted, (0, 0))
                has_art = True
        except Exception:
            has_art = False

    draw = ImageDraw.Draw(img, "RGBA")
    font_sm = _load_font(15, bold=True)
    font_md = _load_font(17, bold=True)
    font_lg = _load_font(20, bold=True)
    safe_text_w = w - 26

    if not has_art:
        draw.rectangle([0, 0, w, h], fill=(18, 28, 48, 255))
        draw.rectangle([0, 0, w, h // 2], fill=(24, 38, 64, 160))
        if not flash_ach and dl_fraction is None:
            _draw_centered_text(draw, w / 2, h / 2, game.get("name") or f"App {game['app_id']}", font_md, (241, 245, 249, 255), safe_text_w)

    if flash_ach:
        draw.rectangle([0, 0, w, h], fill=(12, 18, 32, 218))
        _draw_inset_frame(draw, w, h, (245, 158, 11, 255), width=6)
        _draw_centered_text(draw, w / 2, 62, "ACHIEVEMENT", font_sm, (245, 158, 11, 255), safe_text_w)
        _draw_centered_text(draw, w / 2, 86, "UNLOCKED", font_sm, (253, 224, 71, 255), safe_text_w)
        _draw_centered_text(draw, w / 2, 122, flash_ach, font_md, (248, 250, 252, 255), safe_text_w)
    else:
        if top_text:
            _draw_gradient_scrim(img, top=True, height=62, max_alpha=215)
            draw = ImageDraw.Draw(img, "RGBA")
            _draw_centered_text(draw, w / 2, 30, top_text, font_sm, (248, 250, 252, 255), safe_text_w)
        if bottom_text:
            _draw_gradient_scrim(img, top=False, height=66, max_alpha=228)
            draw = ImageDraw.Draw(img, "RGBA")
            _draw_centered_text(draw, w / 2, h - 30, bottom_text, font_sm, (248, 250, 252, 255), safe_text_w)
        if status == "running":
            _draw_inset_frame(draw, w, h, (34, 197, 94, 255), width=6)
        elif status == "updating":
            _draw_inset_frame(draw, w, h, (245, 158, 11, 255), width=6)
            if dl_fraction is not None:
                cx, cy, r = w // 2, h // 2, 34
                draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(12, 18, 32, 215), outline=(71, 85, 105, 220), width=6)
                end_ang = -90 + int(360 * max(0.0, min(1.0, dl_fraction)))
                draw.arc([cx - r, cy - r, cx + r, cy + r], start=-90, end=end_ang, fill=(245, 158, 11, 255), width=6)
                _draw_centered_text(draw, cx, cy, f"{int(dl_fraction * 100)}%", font_lg, (248, 250, 252, 255), r * 2 - 8)

    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=88, optimize=True)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/jpeg;base64,{b64}"


def _find_local_avatar() -> str | None:
    steam_root = find_steam_root()
    acct = get_active_account_id()
    if not steam_root or not acct or not acct.isdigit():
        return None
    sid64 = str(int(acct) + _STEAMID64_BASE)
    for ext in ("png", "jpg"):
        p = os.path.join(steam_root, "config", "avatarcache", f"{sid64}.{ext}")
        if os.path.isfile(p):
            return p
    return None


def _hex_to_rgb(hx: str, fallback: tuple[int, int, int] = (56, 189, 248)) -> tuple[int, int, int]:
    s = str(hx or "").strip().lstrip("#")
    if len(s) == 6:
        try:
            return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
        except ValueError:
            pass
    return fallback


def _render_status_avatar_pil(status: str) -> str | None:
    """Render full-bleed 172x188 Steam avatar framed with persona status color."""
    if Image is None:
        return None
    avatar_path = _find_local_avatar()
    if not avatar_path:
        return None
    try:
        w, h = _TILE_W, _TILE_H
        ring_rgb = _hex_to_rgb(_STATUS_COLORS.get(status, "#38bdf8"))
        lbl = _STATUS_LABELS.get(status, "ONLINE")
        with Image.open(avatar_path) as src:
            img = ImageOps.fit(src.convert("RGBA"), (w, h), method=Image.Resampling.LANCZOS)
        _draw_gradient_scrim(img, top=False, height=68, max_alpha=225)
        draw = ImageDraw.Draw(img, "RGBA")
        _draw_inset_frame(draw, w, h, (*ring_rgb, 255), width=6)
        font_lbl = _load_font(17, bold=True)
        _draw_centered_text(draw, w / 2, h - 30, lbl, font_lbl, (*ring_rgb, 255), w - 28)
        buf = io.BytesIO()
        img.convert("RGB").save(buf, format="JPEG", quality=88, optimize=True)
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        return f"data:image/jpeg;base64,{b64}"
    except Exception:
        return None


def _render_status_tile_svg(status: str, theme: dict) -> str:
    txt = theme.get("text") or "#f8fafc"
    sub = theme.get("muted") or "#94a3b8"
    ring = _STATUS_COLORS.get(status, "#38bdf8")
    lbl = _STATUS_LABELS.get(status, "ONLINE")
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {_TILE_W} {_TILE_H}" preserveAspectRatio="xMidYMid slice">'
        f'<rect x="0" y="0" width="{_TILE_W}" height="{_TILE_H}" fill="#0f172a"/>'
        f'<rect x="5" y="12" width="162" height="164" rx="22" ry="22" fill="none" stroke="{ring}" stroke-width="6"/>'
        f'<circle cx="86" cy="76" r="32" fill="rgba(15,23,42,0.6)" stroke="{ring}" stroke-width="5"/>'
        f'<circle cx="86" cy="66" r="10.5" fill="none" stroke="{txt}" stroke-width="3.2"/>'
        f'<path d="M68 93c3.8-8.5 10.2-12.5 18-12.5s14.2 4 18 12.5" fill="none" stroke="{txt}" stroke-width="3.2" stroke-linecap="round"/>'
        f'<text x="86" y="138" text-anchor="middle" fill="{ring}" font-family="Segoe UI, sans-serif" font-size="18" font-weight="800">{_xe(lbl)}</text>'
        f'<text x="86" y="158" text-anchor="middle" fill="{sub}" font-family="Segoe UI, sans-serif" font-size="12" font-weight="600">STEAM STATUS</text>'
        '</svg>'
    )
    return "data:image/svg+xml;utf8," + urllib.parse.quote(svg, safe="")


def _slot_bg_key(ctx: dict) -> tuple[str, str]:
    return (str(ctx.get("profile_name") or ""), str(ctx.get("slot_id") or ""))


def _glass_settings_sig(ctx: dict) -> str:
    """Include global glass settings so slider changes immediately re-assert opacity=100."""
    get_st = ctx.get("get_settings")
    if callable(get_st):
        try:
            st = get_st() or {}
            return f"{st.get('button_opacity', '')}:{st.get('button_blur', '')}"
        except Exception:
            pass
    return ""


def _params_sig(params: dict) -> str:
    try:
        return json.dumps(params or {}, sort_keys=True, separators=(",", ":"))
    except Exception:
        return str(params)


def _apply_full_bleed_slot_bg(ctx: dict, sig: str, render_fn) -> dict | None:
    """Write full-bleed artwork to Zandeck per-button bg_image via ctx["set_slot_bg"].

    Deduplicates writes per (profile_name, slot_id) so unchanged poll ticks never
    trigger redundant config saves or WebSocket broadcasts. Omits the "image" key
    from the returned dict so Zandeck does not restore cmd["base_image"].
    """
    slot_id = str(ctx.get("slot_id") or "")
    set_bg = ctx.get("set_slot_bg")
    if not slot_id or not callable(set_bg):
        return None

    full_sig = f"{sig}|g={_glass_settings_sig(ctx)}"
    key = _slot_bg_key(ctx)
    with _LOCK:
        if _CACHE["slot_bg_sig"].get(key) == full_sig:
            return {"label": "", "color": ""}

    tile_uri = render_fn()
    if not tile_uri:
        return None

    set_img = ctx.get("set_slot_image")
    if callable(set_img):
        set_img(slot_id, "")
    set_bg(slot_id, tile_uri, 100)
    with _LOCK:
        _CACHE["slot_bg_sig"][key] = full_sig
    return {"label": "", "color": ""}


def _clear_full_bleed_slot_bg(ctx: dict, clear_icon: bool = False) -> None:
    """Clear full-bleed bg_image once when a dynamic slot returns to empty/idle."""
    slot_id = str(ctx.get("slot_id") or "")
    set_bg = ctx.get("set_slot_bg")
    if not slot_id or not callable(set_bg):
        return
    key = _slot_bg_key(ctx)
    marker = "__empty_no_icon__" if clear_icon else "__empty__"
    with _LOCK:
        if _CACHE["slot_bg_sig"].get(key) == marker:
            return
    if clear_icon:
        set_img = ctx.get("set_slot_image")
        if callable(set_img):
            set_img(slot_id, "")
    set_bg(slot_id, "", None)
    with _LOCK:
        _CACHE["slot_bg_sig"][key] = marker


def _render_library_touch_bar_svg(
    span: int,
    game: dict | None,
    idx: int,
    total: int,
    status: str,
    theme: dict,
) -> str:
    """Transparent, theme-aware, ASCII-safe Touch Bar SVG (86*span x 94)."""
    w = 86.0 * span
    h = 94.0
    txt = theme.get("text") or "#f8fafc"
    sub = theme.get("muted") or "#94a3b8"
    acc = theme.get("accent") or "#38bdf8"
    brd = theme.get("border") or "rgba(148,163,184,0.3)"

    state_col = "#22c55e" if status == "running" else "#f59e0b" if status == "updating" else acc
    state_tag = "RUNNING" if status == "running" else "UPDATING" if status == "updating" else "READY"
    title = _truncate(game["name"] if game else "No Steam Games Found", int(span * 7))
    pos_txt = f"{idx + 1} / {total}" if total > 0 else "0 / 0"
    hours_txt = format_edge_info("hours", game) if game else ""
    meta = f"{pos_txt}  |  {hours_txt}" if hours_txt else pos_txt

    left_x = 43.0
    right_x = w - 43.0
    mid_x = w / 2.0

    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.0f} {h:.0f}" preserveAspectRatio="none">'
        f'<line x1="86" y1="16" x2="86" y2="78" stroke="{brd}" stroke-width="1"/>'
        f'<line x1="{w - 86:.0f}" y1="16" x2="{w - 86:.0f}" y2="78" stroke="{brd}" stroke-width="1"/>'
        f'<path d="M{left_x + 7:.0f} 35L{left_x - 7:.0f} 47L{left_x + 7:.0f} 59" fill="none" stroke="{txt}" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>'
        f'<text x="{left_x:.0f}" y="77" text-anchor="middle" fill="{sub}" font-family="Segoe UI, sans-serif" font-size="9" font-weight="700">PREV</text>'
        f'<text x="{mid_x:.0f}" y="25" text-anchor="middle" fill="{state_col}" font-family="Segoe UI, sans-serif" font-size="10" font-weight="800">STEAM LIBRARY - {_xe(state_tag)}</text>'
        f'<text x="{mid_x:.0f}" y="53" text-anchor="middle" fill="{txt}" font-family="Segoe UI, sans-serif" font-size="17" font-weight="800">{_xe(title)}</text>'
        f'<text x="{mid_x:.0f}" y="76" text-anchor="middle" fill="{sub}" font-family="Segoe UI, sans-serif" font-size="10.5" font-weight="600">{_xe(meta)}</text>'
        f'<path d="M{right_x - 7:.0f} 35L{right_x + 7:.0f} 47L{right_x - 7:.0f} 59" fill="none" stroke="{txt}" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>'
        f'<text x="{right_x:.0f}" y="77" text-anchor="middle" fill="{sub}" font-family="Segoe UI, sans-serif" font-size="9" font-weight="700">NEXT</text>'
        '</svg>'
    )
    return "data:image/svg+xml;utf8," + urllib.parse.quote(svg, safe="")


def _render_session_touch_bar_svg(
    span: int,
    running_game: dict | None,
    elapsed_sec: float,
    persona: str,
    theme: dict,
) -> str:
    """Transparent, theme-aware, ASCII-safe Session Touch Bar (86*span x 94)."""
    w = 86.0 * span
    h = 94.0
    txt = theme.get("text") or "#f8fafc"
    sub = theme.get("muted") or "#94a3b8"
    acc = theme.get("accent") or "#38bdf8"
    brd = theme.get("border") or "rgba(148,163,184,0.3)"

    p_col = _STATUS_COLORS.get(persona, acc)
    p_lbl = _STATUS_LABELS.get(persona, "ONLINE")
    now_title = _truncate(running_game["name"] if running_game else "Idle - No Game", int(max(12, span * 6)))
    timer_txt = format_duration(elapsed_sec) if running_game else "00:00"
    mid_x = w / 2.0
    right_x = w - 43.0

    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.0f} {h:.0f}" preserveAspectRatio="none">'
        f'<line x1="86" y1="16" x2="86" y2="78" stroke="{brd}" stroke-width="1"/>'
        f'<line x1="{w - 86:.0f}" y1="16" x2="{w - 86:.0f}" y2="78" stroke="{brd}" stroke-width="1"/>'
        f'<circle cx="43" cy="36" r="12" fill="none" stroke="{p_col}" stroke-width="3"/>'
        f'<text x="43" y="65" text-anchor="middle" fill="{p_col}" font-family="Segoe UI, sans-serif" font-size="10" font-weight="800">{_xe(p_lbl)}</text>'
        f'<text x="43" y="79" text-anchor="middle" fill="{sub}" font-family="Segoe UI, sans-serif" font-size="8.5" font-weight="600">TAP CYCLE</text>'
        f'<text x="{mid_x:.0f}" y="27" text-anchor="middle" fill="{sub}" font-family="Segoe UI, sans-serif" font-size="9.5" font-weight="700">NOW PLAYING</text>'
        f'<text x="{mid_x:.0f}" y="52" text-anchor="middle" fill="{txt}" font-family="Segoe UI, sans-serif" font-size="15" font-weight="800">{_xe(now_title)}</text>'
        f'<text x="{mid_x:.0f}" y="76" text-anchor="middle" fill="{acc}" font-family="Segoe UI, sans-serif" font-size="13" font-weight="700">{_xe(timer_txt)}</text>'
        f'<rect x="{right_x - 16:.0f}" y="25" width="32" height="22" rx="3" fill="none" stroke="{txt}" stroke-width="2.2"/>'
        f'<path d="M{right_x - 4:.0f} 31L{right_x + 6:.0f} 36L{right_x - 4:.0f} 41Z" fill="{acc}"/>'
        f'<text x="{right_x:.0f}" y="68" text-anchor="middle" fill="{txt}" font-family="Segoe UI, sans-serif" font-size="9.5" font-weight="700">BIG PIC</text>'
        '</svg>'
    )
    return "data:image/svg+xml;utf8," + urllib.parse.quote(svg, safe="")


# ---------------------------------------------------------------------------
# Internal Helpers for Actions & Widgets
# ---------------------------------------------------------------------------

def _get_active_game() -> tuple[dict | None, str, float]:
    states = get_app_states()
    games = get_installed_games()
    by_id = {g["app_id"]: g for g in games}
    for aid, st in states.items():
        if st.get("running") or st.get("updating"):
            game = by_id.get(aid) or {"app_id": aid, "name": f"App {aid}", "installed": True}
            status = "updating" if st.get("updating") else "running"
            with _LOCK:
                started = _CACHE["running_since"].get(aid, time.time())
            return game, status, max(0.0, time.time() - started)
    return None, "idle", 0.0


def _apply_status_press(params: dict, ctx: dict) -> str:
    mode = str(params.get("mode") or "cycle")
    primary = str(params.get("primary_status") or "online")
    secondary = str(params.get("secondary_status") or "invisible")
    cur = get_persona_status()
    if cur == "ingame":
        cur = "online"

    if mode == "fixed":
        nxt = primary
    elif mode == "toggle":
        nxt = secondary if cur == primary else primary
    else:
        cycle = ["online", "away", "invisible"]
        idx = cycle.index(cur) if cur in cycle else -1
        nxt = cycle[(idx + 1) % len(cycle)]

    with _LOCK:
        _STATE["forced_status"] = nxt
        _STATE["forced_status_at"] = time.time()
        _save_persisted(ctx)
    open_steam_uri(f"steam://friends/status/{nxt}", ctx)
    return nxt


def _pick_random_game(params: dict, ctx: dict) -> dict | None:
    col = str(params.get("collection") or "")
    games = query_library(col, "name", include_uninstalled=False)
    if not games:
        return None
    with _LOCK:
        last_id = _STATE.get("last_random_app") or ""
    pool = [g for g in games if g["app_id"] != last_id] if len(games) > 1 else games
    pick = random.choice(pool)
    with _LOCK:
        _STATE["last_random_app"] = pick["app_id"] if params.get("remember_last", True) else ""
        _save_persisted(ctx)
    open_steam_uri(f"steam://rungameid/{pick['app_id']}", ctx)
    return pick


def _step_library_page(direction: str, page_size: int, collection: str, ctx: dict) -> tuple[int, int]:
    games = query_library(collection, _CONFIG.get("default_sort", "recent"))
    ps = max(1, min(15, int(page_size or 10)))
    total_pages = max(1, math.ceil(len(games) / ps))
    with _LOCK:
        cur = int(_STATE.get("page_index") or 0) % total_pages
        if direction == "prev":
            cur = (cur - 1) % total_pages
        elif direction == "first":
            cur = 0
        elif direction == "last":
            cur = total_pages - 1
        else:
            cur = (cur + 1) % total_pages
        _STATE["page_index"] = cur
        _save_persisted(ctx)
    return cur, total_pages


# ---------------------------------------------------------------------------
# Zandeck Lifecycle Hooks
# ---------------------------------------------------------------------------

def on_load(ctx: dict) -> None:
    global _UNLOADED, _DATA_DIR
    with _LOCK:
        _UNLOADED = False
        _DATA_DIR = str(ctx.get("data_dir") or "")
        _CACHE["slot_bg_sig"].clear()
        _load_persisted(ctx)
    if callable(ctx.get("log")):
        ctx["log"]("[Steam Hub] Loaded. Discovering local Steam library...")


def on_unload() -> None:
    global _UNLOADED
    with _LOCK:
        _UNLOADED = True
        _CACHE["slot_bg_sig"].clear()


def get_options(source: str) -> list[dict]:
    if source == "collections":
        opts = [{"value": "", "label": "All Installed Games"}]
        for c in get_collections():
            opts.append({"value": c["id"], "label": f"{c['name']} ({len(c['app_ids'])})"})
        return opts
    if source == "games":
        games = get_installed_games()
        recent = sorted([g for g in games if g["last_played"] > 0], key=lambda g: -g["last_played"])[:8]
        recent_ids = {g["app_id"] for g in recent}
        opts = []
        for g in recent:
            opts.append({"value": g["app_id"], "label": f"[Recent] {g['name']}"})
        for g in games:
            if g["app_id"] not in recent_ids:
                opts.append({"value": g["app_id"], "label": g["name"]})
        return opts or [{"value": "", "label": "No installed Steam games detected"}]
    return []


def handle_command(command_id: str, payload: dict, ctx: dict) -> dict:
    payload = payload or {}
    if command_id in ("save_settings", "rescan_library"):
        with _LOCK:
            if "steam_path" in payload:
                _CONFIG["steam_path"] = str(payload.get("steam_path") or "").strip()
            if "default_sort" in payload:
                _CONFIG["default_sort"] = str(payload.get("default_sort") or "recent")
            if "default_collection" in payload:
                _CONFIG["default_collection"] = str(payload.get("default_collection") or "")
            if "allow_cdn_art" in payload:
                _CONFIG["allow_cdn_art"] = bool(payload.get("allow_cdn_art"))
            if "achievement_flash_sec" in payload:
                try:
                    _CONFIG["achievement_flash_sec"] = max(0, min(10, int(payload["achievement_flash_sec"])))
                except (TypeError, ValueError):
                    pass
            _save_persisted(ctx)

        if command_id == "rescan_library":
            with _LOCK:
                _CACHE["slot_bg_sig"].clear()
                _CACHE["cdn_art_miss"].clear()
            root = find_steam_root(force=True)
            games = get_installed_games(force=True)
            cols = get_collections(force=True)
            if not root:
                return {
                    "ok": False,
                    "message": "Steam folder not found. Enter your Steam path above and retry.",
                    "refresh_options": True,
                }
            return {
                "ok": True,
                "message": f"Found {len(games)} installed games and {len(cols)} collections in {root}.",
                "refresh_options": True,
            }
        return {"ok": True, "message": "Steam Hub settings saved.", "refresh_options": True}

    if command_id == "clear_art_cache":
        art_dir = _art_cache_dir(ctx)
        removed = 0
        if art_dir and os.path.isdir(art_dir):
            for fname in os.listdir(art_dir):
                try:
                    os.remove(os.path.join(art_dir, fname))
                    removed += 1
                except OSError:
                    pass
        with _LOCK:
            _CACHE["art_b64"].clear()
            _CACHE["slot_bg_sig"].clear()
            _CACHE["cdn_art_miss"].clear()
        return {"ok": True, "message": f"Cleared {removed} cached artwork file(s).", "refresh_options": False}

    return {"ok": False, "message": f"Unknown command: {command_id}", "refresh_options": False}


def execute(action_id: str, params: dict, ctx: dict) -> None:
    params = params or {}
    if action_id == "launch_game":
        raw_id = str(params.get("custom_app_id") or params.get("app_id") or "").strip()
        if _APP_ID_RE.match(raw_id):
            open_steam_uri(f"steam://rungameid/{raw_id}", ctx)
    elif action_id == "random_game":
        _pick_random_game(params, ctx)
    elif action_id == "steam_shortcut":
        dest = str(params.get("destination") or "bigpicture")
        entry = _STEAM_SHORTCUTS.get(dest)
        if entry:
            open_steam_uri(entry[0], ctx)
    elif action_id == "game_page":
        raw_id = str(params.get("custom_app_id") or params.get("app_id") or "").strip()
        page = str(params.get("page") or "store")
        if _APP_ID_RE.match(raw_id):
            if page == "hub":
                open_steam_uri(f"steam://url/GameHub/{raw_id}", ctx)
            elif page == "uninstall":
                open_steam_uri(f"steam://uninstall/{raw_id}", ctx)
            else:
                open_steam_uri(f"steam://store/{raw_id}", ctx)
    elif action_id == "library_page":
        _step_library_page(
            str(params.get("direction") or "next"),
            int(params.get("page_size") or 10),
            str(params.get("collection") or ""),
            ctx,
        )
    elif action_id == "set_status":
        _apply_status_press(params, ctx)


def on_widget_press(widget_id: str, params: dict, ctx: dict) -> None:
    params = params or {}
    seg = ctx.get("segment") if isinstance(ctx.get("segment"), int) else 0
    if widget_id in ("game_slot", "now_playing", "random_game_tile", "steam_status"):
        with _LOCK:
            _CACHE["slot_bg_sig"].pop(_slot_bg_key(ctx), None)

    if widget_id == "game_slot":
        slot_num = int(params.get("slot_index") or 0)
        if slot_num <= 0:
            raw_slot = str(ctx.get("slot_id") or "1")
            slot_num = int(raw_slot) if raw_slot.isdigit() else 1
        page_size = max(1, min(15, int(params.get("page_size") or 10)))
        games = query_library(
            str(params.get("collection") or ""),
            str(params.get("sort_by") or "recent"),
            bool(params.get("include_uninstalled")),
        )
        with _LOCK:
            page = int(_STATE.get("page_index") or 0)
        idx = page * page_size + (slot_num - 1)
        if 0 <= idx < len(games):
            g = games[idx]
            uri = f"steam://rungameid/{g['app_id']}" if g.get("installed", True) else f"steam://install/{g['app_id']}"
            open_steam_uri(uri, ctx)

    elif widget_id == "library_nav":
        _step_library_page(
            str(params.get("direction") or "next"),
            int(params.get("page_size") or 10),
            str(params.get("collection") or ""),
            ctx,
        )

    elif widget_id == "steam_status":
        _apply_status_press(params, ctx)

    elif widget_id in ("now_playing", "play_timer", "last_achievement"):
        game, _, _ = _get_active_game()
        if game:
            open_steam_uri(f"steam://url/GameHub/{game['app_id']}", ctx)
        else:
            open_steam_uri("steam://open/games", ctx)

    elif widget_id == "random_game_tile":
        _pick_random_game(params, ctx)

    elif widget_id == "library_touch_bar":
        span = max(2, min(5, int(params.get("span") or 4)))
        key = str(ctx.get("slot_id") or "bar")
        games = query_library(str(params.get("collection") or ""), str(params.get("sort_by") or "recent"))
        if not games:
            return
        with _LOCK:
            cur = int(_STATE["dial_index"].get(key, 0)) % len(games)
            if seg == 0:
                _STATE["dial_index"][key] = (cur - 1) % len(games)
                _save_persisted(ctx)
                return
            if seg >= span - 1:
                _STATE["dial_index"][key] = (cur + 1) % len(games)
                _save_persisted(ctx)
                return
        g = games[cur]
        tap_act = str(params.get("tap_action") or "launch")
        if tap_act == "store":
            open_steam_uri(f"steam://store/{g['app_id']}", ctx)
        elif tap_act == "hub":
            open_steam_uri(f"steam://url/GameHub/{g['app_id']}", ctx)
        else:
            open_steam_uri(f"steam://rungameid/{g['app_id']}", ctx)

    elif widget_id == "session_touch_bar":
        span = max(2, min(5, int(params.get("span") or 3)))
        if seg == 0:
            _apply_status_press({"mode": "cycle"}, ctx)
        elif seg >= span - 1:
            open_steam_uri("steam://open/bigpicture", ctx)
        else:
            game, _, _ = _get_active_game()
            if game:
                open_steam_uri(f"steam://url/GameHub/{game['app_id']}", ctx)
            else:
                open_steam_uri("steam://open/games", ctx)


def poll_widget(widget_id: str, params: dict, ctx: dict) -> dict | str:
    params = params or {}
    theme = ctx.get("theme") or {}

    if widget_id == "game_slot":
        slot_num = int(params.get("slot_index") or 0)
        if slot_num <= 0:
            raw_slot = str(ctx.get("slot_id") or "1")
            slot_num = int(raw_slot) if raw_slot.isdigit() else 1
        page_size = max(1, min(15, int(params.get("page_size") or 10)))
        games = query_library(
            str(params.get("collection") or ""),
            str(params.get("sort_by") or "recent"),
            bool(params.get("include_uninstalled")),
        )
        total_pages = max(1, math.ceil(len(games) / page_size))
        with _LOCK:
            page = int(_STATE.get("page_index") or 0) % total_pages
        idx = page * page_size + (slot_num - 1)
        if idx >= len(games):
            if callable(ctx.get("set_slot_bg")) and ctx.get("slot_id"):
                _clear_full_bleed_slot_bg(ctx, clear_icon=True)
                return {"label": "", "color": ""}
            return {"label": "", "color": "", "image": ""}

        game = games[idx]
        states = get_app_states()
        st_entry = states.get(game["app_id"], {})
        status = "updating" if st_entry.get("updating") else "running" if st_entry.get("running") else "idle"

        dl_frac = None
        if status == "updating":
            dl = get_live_download()
            if dl and dl["app_id"] == game["app_id"]:
                dl_frac = dl["fraction"]

        # Trigger achievement cache check while running
        flash_name = None
        if status == "running":
            get_game_achievements(game["app_id"])
            with _LOCK:
                fl = _CACHE["ach_flash"].get(game["app_id"])
                if fl and time.time() < fl["until"]:
                    flash_name = fl["name"]

        art_style = str(params.get("art_style") or "cover")
        top_txt = format_edge_info(str(params.get("top_info") or "none"), game)
        bot_txt = format_edge_info(str(params.get("bottom_info") or "name"), game)
        if status == "running" and params.get("show_playtime_live", True):
            with _LOCK:
                started = _CACHE["running_since"].get(game["app_id"], time.time())
            top_txt = format_duration(time.time() - started)

        dl_pct = int(dl_frac * 100) if dl_frac is not None else -1
        sig = f"gs|{game['app_id']}|{int(bool(game.get('installed', True)))}|{art_style}|{status}|{top_txt}|{bot_txt}|{dl_pct}|{flash_name or ''}|{_params_sig(params)}"
        fb = _apply_full_bleed_slot_bg(
            ctx,
            sig,
            lambda: _render_game_tile_pil(game, art_style, status, top_txt, bot_txt, dl_frac, flash_name, ctx),
        )
        if fb is not None:
            return fb

        tile = _render_game_tile_pil(game, art_style, status, top_txt, bot_txt, dl_frac, flash_name, ctx)
        if tile:
            return {"label": "", "image": tile, "color": ""}
        fallback_lbl = f"{top_txt}\n{game['name'][:14]}" if top_txt else game["name"][:16]
        col = "#166534" if status == "running" else "#92400e" if status == "updating" else ""
        return {"label": fallback_lbl, "color": col}

    if widget_id == "library_nav":
        direction = str(params.get("direction") or "next")
        page_size = max(1, min(15, int(params.get("page_size") or 10)))
        games = query_library(str(params.get("collection") or ""), _CONFIG.get("default_sort", "recent"))
        total_pages = max(1, math.ceil(len(games) / page_size))
        with _LOCK:
            page = int(_STATE.get("page_index") or 0) % total_pages
        arrow = "Prev" if direction == "prev" else "Next"
        return {"label": f"{arrow}\n{page + 1} / {total_pages}", "color": ""}

    if widget_id == "steam_status":
        persona = get_persona_status()
        has_avatar = bool(_find_local_avatar()) and Image is not None
        sig = f"st|{persona}|{int(has_avatar)}|{theme.get('text', '')}|{theme.get('muted', '')}|{_params_sig(params)}"
        fb = _apply_full_bleed_slot_bg(
            ctx,
            sig,
            lambda: _render_status_avatar_pil(persona) or _render_status_tile_svg(persona, theme),
        )
        if fb is not None:
            return fb
        return {"label": "", "image": _render_status_tile_svg(persona, theme), "color": ""}

    if widget_id == "now_playing":
        game, status, _ = _get_active_game()
        if not game:
            _clear_full_bleed_slot_bg(ctx)
            return {"label": "Now Playing\nIdle", "color": ""}
        art_style = str(params.get("art_style") or "cover")
        top_lbl = "RUNNING" if status == "running" else "UPDATING"
        bot_lbl = game["name"]
        sig = f"np|{game['app_id']}|{art_style}|{status}|{bot_lbl}|{_params_sig(params)}"
        fb = _apply_full_bleed_slot_bg(
            ctx,
            sig,
            lambda: _render_game_tile_pil(game, art_style, status, top_lbl, bot_lbl, None, None, ctx),
        )
        if fb is not None:
            return fb
        tile = _render_game_tile_pil(game, art_style, status, top_lbl, bot_lbl, None, None, ctx)
        if tile:
            return {"label": "", "image": tile, "color": ""}
        return {"label": f"Playing\n{game['name'][:14]}", "color": "#166534"}

    if widget_id == "play_timer":
        game, _, elapsed = _get_active_game()
        if not game:
            return {"label": "Play Timer\n00:00", "color": ""}
        return {"label": f"{format_duration(elapsed)}\n{game['name'][:13]}", "color": "#166534"}

    if widget_id == "last_achievement":
        game, _, _ = _get_active_game()
        if not game:
            return {"label": "Achievement\nIdle", "color": ""}
        ach = get_game_achievements(game["app_id"])
        latest = ach.get("latest")
        if not latest:
            return {"label": f"Ach {ach['unlocked']}/{ach['total']}\nWaiting", "color": ""}
        return {"label": f"{latest['name'][:15]}\n{ach['unlocked']}/{ach['total']}", "color": ""}

    if widget_id == "random_game_tile":
        with _LOCK:
            last_id = _STATE.get("last_random_app") or ""
        if params.get("remember_last", True) and last_id:
            game = next((g for g in get_installed_games() if g["app_id"] == last_id), None)
            if game:
                bot_lbl = game["name"]
                sig = f"rnd|{game['app_id']}|{bot_lbl}|{_params_sig(params)}"
                fb = _apply_full_bleed_slot_bg(
                    ctx,
                    sig,
                    lambda: _render_game_tile_pil(game, "cover", "idle", "RANDOM", bot_lbl, None, None, ctx),
                )
                if fb is not None:
                    return fb
                tile = _render_game_tile_pil(game, "cover", "idle", "RANDOM", bot_lbl, None, None, ctx)
                if tile:
                    return {"label": "", "image": tile, "color": ""}
                return {"label": f"Random\n{game['name'][:14]}", "color": ""}
        _clear_full_bleed_slot_bg(ctx)
        return {"label": "Random\nGame", "color": ""}

    if widget_id == "library_touch_bar":
        span = max(2, min(5, int(params.get("span") or 4)))
        key = str(ctx.get("slot_id") or "bar")
        games = query_library(str(params.get("collection") or ""), str(params.get("sort_by") or "recent"))
        with _LOCK:
            idx = int(_STATE["dial_index"].get(key, 0)) % len(games) if games else 0
        game = games[idx] if games else None
        status = "idle"
        if game:
            st = get_app_states().get(game["app_id"], {})
            status = "updating" if st.get("updating") else "running" if st.get("running") else "idle"
        uri = _render_library_touch_bar_svg(span, game, idx, len(games), status, theme)
        return {"label": "", "image": uri, "color": "", "col_span": span}

    if widget_id == "session_touch_bar":
        span = max(2, min(5, int(params.get("span") or 3)))
        game, _, elapsed = _get_active_game()
        persona = get_persona_status()
        uri = _render_session_touch_bar_svg(span, game, elapsed, persona, theme)
        return {"label": "", "image": uri, "color": "", "col_span": span}

    return {"label": widget_id, "color": ""}
