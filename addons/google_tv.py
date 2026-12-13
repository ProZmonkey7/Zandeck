"""
Zandeck Add-On: Remote for Google TV, Android TV & Chromecast
Drop this file into your Zandeck `addons/` folder and click "Reload Folder".

Optional LAN protocol packages (one-time install on Windows or macOS):
    pip install androidtvremote2 pychromecast zeroconf

Everything stays 100% on your home network — no account, no cloud.
"""

import asyncio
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

try:
    import requests
except ImportError:
    requests = None

try:
    from PIL import Image as _PILImage
except ImportError:
    _PILImage = None

try:
    from zeroconf import ServiceBrowser, ServiceListener, Zeroconf
except ImportError:
    ServiceBrowser = None
    ServiceListener = object
    Zeroconf = None

try:
    from androidtvremote2 import AndroidTVRemote
except ImportError:
    AndroidTVRemote = None

try:
    import pychromecast
except ImportError:
    pychromecast = None


# CUSTOM BRAND SVGs (32x32, sanitized automatically by Zandeck)
_SVG_TV = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<rect x="4" y="6" width="24" height="16" rx="3" fill="rgba(66,133,244,0.16)" stroke="#f3e5d8" stroke-width="2"/>'
    '<path d="M11 26h10M16 22v4" stroke="#4285f4" stroke-width="2.2" stroke-linecap="round"/>'
    '<circle cx="12" cy="14" r="1.6" fill="#4285f4"/>'
    '<circle cx="16" cy="14" r="1.6" fill="#ea4335"/>'
    '<circle cx="20" cy="14" r="1.6" fill="#34a853"/>'
    '</svg>'
)

_SVG_DPAD = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<circle cx="16" cy="16" r="11" fill="rgba(66,133,244,0.14)" stroke="#f3e5d8" stroke-width="2"/>'
    '<path d="M16 8l2.5 3h-5L16 8ZM16 24l-2.5-3h5L16 24ZM8 16l3-2.5v5L8 16ZM24 16l-3 2.5v-5L24 16Z" fill="#f3e5d8"/>'
    '<circle cx="16" cy="16" r="2.6" fill="#4285f4"/>'
    '</svg>'
)

_SVG_POWER = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<path d="M11.2 9.4a9 9 0 1 0 9.6 0" fill="none" stroke="#f3e5d8" stroke-width="2.2" stroke-linecap="round"/>'
    '<path d="M16 6v9" stroke="#ea4335" stroke-width="2.4" stroke-linecap="round"/>'
    '</svg>'
)

_SVG_PLAY = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<circle cx="16" cy="16" r="11" fill="rgba(52,168,83,0.16)" stroke="#f3e5d8" stroke-width="2"/>'
    '<path d="M13 11.5l8 4.5-8 4.5v-9Z" fill="#34a853"/>'
    '</svg>'
)

_SVG_NOW_PLAYING = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<rect x="5" y="7" width="22" height="15" rx="2.5" fill="rgba(66,133,244,0.16)" stroke="#f3e5d8" stroke-width="2"/>'
    '<path d="M14 11.5l5.5 3-5.5 3v-6Z" fill="#4285f4"/>'
    '<path d="M7 26h18" stroke="#fbbc05" stroke-width="2.2" stroke-linecap="round"/>'
    '</svg>'
)

_SVG_VOLUME = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<path d="M6 13h4.5L16 8.5v15L10.5 19H6a1 1 0 0 1-1-1v-4a1 1 0 0 1 1-1Z" '
    'fill="rgba(251,188,5,0.16)" stroke="#f3e5d8" stroke-width="2" stroke-linejoin="round"/>'
    '<path d="M20.5 12a5 5 0 0 1 0 8M23.5 9.5a8.5 8.5 0 0 1 0 13" fill="none" stroke="#fbbc05" stroke-width="2.1" stroke-linecap="round"/>'
    '</svg>'
)

_SVG_APPS = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<rect x="6" y="6" width="8" height="8" rx="2" fill="#4285f4"/>'
    '<rect x="18" y="6" width="8" height="8" rx="2" fill="#ea4335"/>'
    '<rect x="6" y="18" width="8" height="8" rx="2" fill="#fbbc05"/>'
    '<rect x="18" y="18" width="8" height="8" rx="2" fill="#34a853"/>'
    '</svg>'
)

_SVG_DIAL = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<circle cx="16" cy="16" r="10.5" fill="rgba(251,188,5,0.14)" stroke="#f3e5d8" stroke-width="2"/>'
    '<path d="M16 16l5-5" stroke="#4285f4" stroke-width="2.4" stroke-linecap="round"/>'
    '<circle cx="16" cy="16" r="2.2" fill="#f3e5d8"/>'
    '</svg>'
)

_SVG_CAST = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<path d="M5 11V9a2 2 0 0 1 2-2h18a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-6" fill="none" stroke="#f3e5d8" stroke-width="2" stroke-linecap="round"/>'
    '<path d="M5 21a4 4 0 0 1 4 4M5 16.5A8.5 8.5 0 0 1 13.5 25" fill="none" stroke="#4285f4" stroke-width="2.2" stroke-linecap="round"/>'
    '<circle cx="6" cy="24" r="1.5" fill="#34a853"/>'
    '</svg>'
)


# Curated app catalog & android TV keycodes
_APP_CATALOG = {
    "youtube": {
        "label": "YouTube",
        "android_pkg": "com.google.android.youtube.tv",
        "android_url": "https://www.youtube.com",
        "cast_app_id": "233637DE",
        "match": ["youtube.tv", "youtube"],
    },
    "netflix": {
        "label": "Netflix",
        "android_pkg": "com.netflix.ninja",
        "android_url": "https://www.netflix.com",
        "cast_app_id": "CA5E8412",
        "match": ["netflix"],
    },
    "prime_video": {
        "label": "Prime Video",
        "android_pkg": "com.amazon.amazonvideo.livingroom",
        "android_url": "https://app.primevideo.com",
        "cast_app_id": "10AAD887",
        "match": ["amazonvideo", "prime video"],
    },
    "disney_plus": {
        "label": "Disney+",
        "android_pkg": "com.disney.disneyplus",
        "android_url": "https://www.disneyplus.com",
        "cast_app_id": "C3DE6BC2",
        "match": ["disneyplus", "disney+"],
    },
    "hbo_max": {
        "label": "Max / HBO Max",
        "android_pkg": "com.wbd.stream",
        "android_url": "https://play.max.com",
        "cast_app_id": "936F0B7C",
        "match": ["wbd.stream", "hbo", "max"],
    },
    "hulu": {
        "label": "Hulu",
        "android_pkg": "com.hulu.livingroomplus",
        "android_url": "https://www.hulu.com",
        "cast_app_id": "228687F6",
        "match": ["hulu"],
    },
    "plex": {
        "label": "Plex",
        "android_pkg": "com.plexapp.android",
        "android_url": "plex://",
        "cast_app_id": "9AC194DC",
        "match": ["plex"],
    },
    "jellyfin": {
        "label": "Jellyfin",
        "android_pkg": "org.jellyfin.androidtv",
        "android_url": "org.jellyfin.androidtv",
        "cast_app_id": "F007D354",
        "match": ["jellyfin"],
    },
    "twitch": {
        "label": "Twitch",
        "android_pkg": "tv.twitch.android.app",
        "android_url": "https://www.twitch.tv",
        "cast_app_id": "4450FF56",
        "match": ["twitch"],
    },
    "spotify": {
        "label": "Spotify",
        "android_pkg": "com.spotify.tv.android",
        "android_url": "spotify://",
        "cast_app_id": "CC32E753",
        "match": ["spotify"],
    },
    "youtube_music": {
        "label": "YouTube Music",
        "android_pkg": "com.google.android.youtube.tvmusic",
        "android_url": "https://music.youtube.com",
        "cast_app_id": "2DB7CC49",
        "match": ["tvmusic", "youtube music"],
    },
    "apple_tv": {
        "label": "Apple TV+",
        "android_pkg": "com.apple.atve.androidtv.appletv",
        "android_url": "https://tv.apple.com",
        "cast_app_id": "",
        "match": ["appletv", "apple tv"],
    },
    "peacock": {
        "label": "Peacock",
        "android_pkg": "com.peacocktv.peacockandroid",
        "android_url": "https://www.peacocktv.com",
        "cast_app_id": "1F0373F6",
        "match": ["peacock"],
    },
    "paramount_plus": {
        "label": "Paramount+",
        "android_pkg": "com.cbs.ott",
        "android_url": "https://www.paramountplus.com",
        "cast_app_id": "",
        "match": ["paramount", "cbs.ott"],
    },
    "crunchyroll": {
        "label": "Crunchyroll",
        "android_pkg": "com.crunchyroll.crunchyroid",
        "android_url": "https://www.crunchyroll.com",
        "cast_app_id": "12A82339",
        "match": ["crunchyroll"],
    },
    "tubi": {
        "label": "Tubi",
        "android_pkg": "com.tubitv",
        "android_url": "https://tubitv.com",
        "cast_app_id": "5201D352",
        "match": ["tubi"],
    },
}

_APP_SELECT_OPTIONS = [{"value": k, "label": v["label"]} for k, v in _APP_CATALOG.items()] + [
    {"value": "custom", "label": "Custom Package / App ID"}
]

_REMOTE_BUTTON_OPTIONS = [
    {"value": "DPAD_UP", "label": "Arrow Up ↑ (Repeats)"},
    {"value": "DPAD_DOWN", "label": "Arrow Down ↓ (Repeats)"},
    {"value": "DPAD_LEFT", "label": "Arrow Left ← (Repeats)"},
    {"value": "DPAD_RIGHT", "label": "Arrow Right → (Repeats)"},
    {"value": "DPAD_CENTER", "label": "OK / Select"},
    {"value": "BACK", "label": "Back"},
    {"value": "HOME", "label": "Home"},
    {"value": "MENU", "label": "Menu"},
    {"value": "SETTINGS", "label": "Settings"},
    {"value": "SEARCH", "label": "Search"},
    {"value": "ASSIST", "label": "Google Assistant"},
    {"value": "TV_INPUT", "label": "Input / Source"},
    {"value": "CHANNEL_UP", "label": "Channel + (Repeats)"},
    {"value": "CHANNEL_DOWN", "label": "Channel − (Repeats)"},
    {"value": "GUIDE", "label": "TV Guide"},
    {"value": "CAPTIONS", "label": "Captions / Subtitles"},
    {"value": "PROG_RED", "label": "Colour: Red"},
    {"value": "PROG_GREEN", "label": "Colour: Green"},
    {"value": "PROG_YELLOW", "label": "Colour: Yellow"},
    {"value": "PROG_BLUE", "label": "Colour: Blue"},
    {"value": "0", "label": "Number 0"},
    {"value": "1", "label": "Number 1"},
    {"value": "2", "label": "Number 2"},
    {"value": "3", "label": "Number 3"},
    {"value": "4", "label": "Number 4"},
    {"value": "5", "label": "Number 5"},
    {"value": "6", "label": "Number 6"},
    {"value": "7", "label": "Number 7"},
    {"value": "8", "label": "Number 8"},
    {"value": "9", "label": "Number 9"},
]

_KEYCODE_MAP = {
    "DPAD_UP": "DPAD_UP",
    "DPAD_DOWN": "DPAD_DOWN",
    "DPAD_LEFT": "DPAD_LEFT",
    "DPAD_RIGHT": "DPAD_RIGHT",
    "DPAD_CENTER": "DPAD_CENTER",
    "BACK": "BACK",
    "HOME": "HOME",
    "MENU": "MENU",
    "SETTINGS": "SETTINGS",
    "SEARCH": "SEARCH",
    "ASSIST": "ASSIST",
    "TV_INPUT": "TV_INPUT",
    "CHANNEL_UP": "CHANNEL_UP",
    "CHANNEL_DOWN": "CHANNEL_DOWN",
    "GUIDE": "GUIDE",
    "CAPTIONS": "CAPTIONS",
    "PROG_RED": "PROG_RED",
    "PROG_GREEN": "PROG_GREEN",
    "PROG_YELLOW": "PROG_YELLOW",
    "PROG_BLUE": "PROG_BLUE",
    "0": "0", "1": "1", "2": "2", "3": "3", "4": "4",
    "5": "5", "6": "6", "7": "7", "8": "8", "9": "9",
}


# Add-on manifest
ADDON = {
    "id": "google_tv",
    "name": "Google TV",
    "version": "1.0.0",
    "author": "Zandeck",
    "description": (
        "LAN remote for Google TV, Android TV, Chromecast, and Chromecast built-in TVs & speakers. "
        "Live artwork, Now Playing, volume, active app indicators, power, and every remote button — "
        "private on your home network."
    ),
    "color": "#4285f4",
    "icons": {
        "tv": _SVG_TV,
        "dpad": _SVG_DPAD,
        "power": _SVG_POWER,
        "play": _SVG_PLAY,
        "now_playing": _SVG_NOW_PLAYING,
        "volume": _SVG_VOLUME,
        "apps": _SVG_APPS,
        "dial": _SVG_DIAL,
        "cast": _SVG_CAST,
    },
    "setup": [
        {
            "id": "discover",
            "title": "1. Search Home Network",
            "description": (
                "Find Google TV, Android TV, Chromecast, and Cast-enabled TVs/speakers on your Wi-Fi/LAN. "
                "Requires: pip install androidtvremote2 pychromecast zeroconf"
            ),
            "fields": [
                {
                    "name": "discovered_id",
                    "label": "Discovered Devices",
                    "type": "dynamic_select",
                    "source": "discovered_devices",
                }
            ],
            "buttons": [
                {"id": "search_devices", "label": "Search Network", "variant": "primary"},
                {"id": "add_discovered", "label": "Add Selected", "variant": "secondary"},
            ],
        },
        {
            "id": "manual_add",
            "title": "2. Or Add Device by IP Address",
            "description": "Enter your TV or Chromecast's local IP address (e.g. 192.168.1.45).",
            "fields": [
                {"name": "ip", "label": "Local IP Address", "type": "text", "placeholder": "192.168.1.45"},
                {"name": "name", "label": "Friendly Name", "type": "text", "placeholder": "Living Room TV"},
                {
                    "name": "device_type",
                    "label": "Device Type",
                    "type": "select",
                    "default": "google_tv",
                    "options": [
                        {"value": "google_tv", "label": "Google TV / Android TV"},
                        {"value": "chromecast", "label": "Chromecast / Cast Built-In"},
                    ],
                },
            ],
            "buttons": [
                {"id": "add_manual", "label": "Add Device", "variant": "primary"},
            ],
        },
        {
            "id": "pair_manage",
            "title": "3. Pair Google TV / Manage Devices",
            "description": (
                "For Google TV or Android TV, choose your TV, click Start Pairing to show a 6-character code on screen, "
                "then enter the code and click Pair."
            ),
            "fields": [
                {
                    "name": "device_id",
                    "label": "Saved Device",
                    "type": "dynamic_select",
                    "source": "devices",
                },
                {
                    "name": "code",
                    "label": "6-Character TV Pairing Code",
                    "type": "text",
                    "placeholder": "A1B2C3",
                },
            ],
            "buttons": [
                {"id": "start_pair", "label": "Start Pairing", "variant": "secondary"},
                {"id": "finish_pair", "label": "Pair", "variant": "primary"},
                {"id": "remove_device", "label": "Remove Device", "variant": "secondary"},
            ],
        },
    ],
    "actions": [
        {
            "id": "remote_button",
            "label": "TV Remote Button",
            "description": (
                "Send any Google TV / Android TV remote button (arrows, OK, Back, Home, Menu, Settings, Search, "
                "Assistant, Input, channels, colour keys, numbers). Arrows & channels repeat while held."
            ),
            "icon": "dpad",
            "repeatable": True,
            "fields": [
                {"name": "device", "label": "Device", "type": "dynamic_select", "source": "devices"},
                {
                    "name": "button",
                    "label": "Remote Button",
                    "type": "select",
                    "default": "DPAD_CENTER",
                    "options": _REMOTE_BUTTON_OPTIONS,
                },
            ],
        },
        {
            "id": "playback",
            "label": "TV Playback",
            "description": "Control casting or TV playback: Play/Pause, Stop, Next, Previous, or Skip ± seconds.",
            "icon": "play",
            "fields": [
                {"name": "device", "label": "Device", "type": "dynamic_select", "source": "devices"},
                {
                    "name": "command",
                    "label": "Playback Command",
                    "type": "select",
                    "default": "play_pause",
                    "options": [
                        {"value": "play_pause", "label": "Play / Pause"},
                        {"value": "play", "label": "Play"},
                        {"value": "pause", "label": "Pause"},
                        {"value": "stop", "label": "Stop Casting"},
                        {"value": "next", "label": "Next Track / Video"},
                        {"value": "previous", "label": "Previous Track / Video"},
                        {"value": "skip_forward", "label": "Skip Forward"},
                        {"value": "skip_back", "label": "Skip Back"},
                    ],
                },
                {
                    "name": "skip_seconds",
                    "label": "Skip Amount (seconds)",
                    "type": "number",
                    "default": 15,
                    "min": 5,
                    "max": 300,
                },
            ],
        },
        {
            "id": "volume",
            "label": "TV Volume",
            "description": "Adjust volume up/down (repeats while held), toggle mute, or jump straight to a level %.",
            "icon": "volume",
            "repeatable": True,
            "fields": [
                {"name": "device", "label": "Device", "type": "dynamic_select", "source": "devices"},
                {
                    "name": "mode",
                    "label": "Volume Action",
                    "type": "select",
                    "default": "up",
                    "options": [
                        {"value": "up", "label": "Volume Up (Repeats)"},
                        {"value": "down", "label": "Volume Down (Repeats)"},
                        {"value": "mute", "label": "Toggle Mute"},
                        {"value": "set", "label": "Jump to Exact Level (%)"},
                    ],
                },
                {
                    "name": "amount",
                    "label": "Step % or Target Level (0-100)",
                    "type": "number",
                    "default": 5,
                    "min": 0,
                    "max": 100,
                },
            ],
        },
        {
            "id": "launch_app",
            "label": "Open TV App",
            "description": "Launch YouTube, Netflix, Prime Video, Disney+, Plex, Jellyfin, Spotify, or any package name.",
            "icon": "apps",
            "fields": [
                {"name": "device", "label": "Device", "type": "dynamic_select", "source": "devices"},
                {
                    "name": "app",
                    "label": "App",
                    "type": "select",
                    "default": "youtube",
                    "options": _APP_SELECT_OPTIONS,
                },
                {
                    "name": "custom_package",
                    "label": "Custom Android Package or Cast App ID",
                    "type": "text",
                    "placeholder": "com.plexapp.android",
                },
            ],
        },
        {
            "id": "power",
            "label": "TV Power",
            "description": "Turn a Google TV / Android TV on, off, or toggle power over your LAN.",
            "icon": "power",
            "fields": [
                {"name": "device", "label": "Device", "type": "dynamic_select", "source": "devices"},
                {
                    "name": "mode",
                    "label": "Power Mode",
                    "type": "select",
                    "default": "toggle",
                    "options": [
                        {"value": "toggle", "label": "Toggle Power"},
                        {"value": "on", "label": "Turn On"},
                        {"value": "off", "label": "Turn Off"},
                    ],
                },
            ],
        },
        {
            "id": "dial_step",
            "label": "Dial / Step Control",
            "description": "Repeatable step control for volume, seeking through what's playing, or scrolling TV menus.",
            "icon": "dial",
            "repeatable": True,
            "fields": [
                {"name": "device", "label": "Device", "type": "dynamic_select", "source": "devices"},
                {
                    "name": "dial_mode",
                    "label": "Step Mode",
                    "type": "select",
                    "default": "seek_step",
                    "options": [
                        {"value": "volume_step", "label": "Volume Step (%)"},
                        {"value": "seek_step", "label": "Seek Casting Media (seconds)"},
                        {"value": "menu_vertical", "label": "Menu Scroll Up / Down"},
                        {"value": "menu_horizontal", "label": "Menu Scroll Left / Right"},
                    ],
                },
                {
                    "name": "delta",
                    "label": "Step Delta (+ forward/up, - back/down)",
                    "type": "number",
                    "default": 10,
                    "min": -120,
                    "max": 120,
                },
            ],
        },
    ],
    "widgets": [
        {
            "id": "now_playing",
            "label": "TV Now Playing",
            "description": "Live thumbnail, title, channel/artist, time played, time left, or active app. Press to Play/Pause.",
            "icon": "now_playing",
            "interval": 3,
            "fields": [
                {"name": "device", "label": "Device", "type": "dynamic_select", "source": "devices"},
                {
                    "name": "display",
                    "label": "Display Mode",
                    "type": "select",
                    "default": "thumb_title",
                    "options": [
                        {"value": "thumb_title", "label": "Thumbnail + Title"},
                        {"value": "thumb_only", "label": "Thumbnail Only"},
                        {"value": "title_artist", "label": "Title + Artist / Channel"},
                        {"value": "time_played", "label": "Time Played"},
                        {"value": "time_left", "label": "Time Left"},
                        {"value": "app_name", "label": "App on Screen"},
                    ],
                },
            ],
        },
        {
            "id": "playback_key",
            "label": "TV Play/Pause + Art",
            "description": "Shows casting artwork, Play/Pause icon, and live progress. Press to Play/Pause.",
            "icon": "play",
            "interval": 3,
            "fields": [
                {"name": "device", "label": "Device", "type": "dynamic_select", "source": "devices"},
            ],
        },
        {
            "id": "media_bar",
            "label": "TV Now Playing Bar",
            "description": "Wide multi-slot bar showing full title, artist/app, and live progress bar. Tap left/mid/right for Prev / Play-Pause / Next!",
            "icon": "now_playing",
            "interval": 3,
            "fields": [
                {"name": "device", "label": "Device", "type": "dynamic_select", "source": "devices"},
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
            ],
        },
        {
            "id": "power_status",
            "label": "TV Power Status",
            "description": "Shows whether the TV screen is On or Off. Press to toggle or set power.",
            "icon": "power",
            "interval": 4,
            "fields": [
                {"name": "device", "label": "Device", "type": "dynamic_select", "source": "devices"},
                {
                    "name": "mode",
                    "label": "On Key Press",
                    "type": "select",
                    "default": "toggle",
                    "options": [
                        {"value": "toggle", "label": "Toggle Power"},
                        {"value": "on", "label": "Turn On"},
                        {"value": "off", "label": "Turn Off"},
                    ],
                },
            ],
        },
        {
            "id": "app_key",
            "label": "TV App (Live Active)",
            "description": "Marks the key while its app is on screen. Press to open the app.",
            "icon": "apps",
            "interval": 4,
            "fields": [
                {"name": "device", "label": "Device", "type": "dynamic_select", "source": "devices"},
                {
                    "name": "app",
                    "label": "App",
                    "type": "select",
                    "default": "youtube",
                    "options": _APP_SELECT_OPTIONS,
                },
                {
                    "name": "custom_package",
                    "label": "Custom Android Package or Cast App ID",
                    "type": "text",
                    "placeholder": "com.plexapp.android",
                },
            ],
        },
        {
            "id": "volume_status",
            "label": "TV Volume Live",
            "description": "Shows live TV/Chromecast volume % or Mute state. Press to mute, nudge, or jump to a level.",
            "icon": "volume",
            "interval": 3,
            "fields": [
                {"name": "device", "label": "Device", "type": "dynamic_select", "source": "devices"},
                {
                    "name": "press_mode",
                    "label": "On Key Press",
                    "type": "select",
                    "default": "mute",
                    "options": [
                        {"value": "mute", "label": "Toggle Mute"},
                        {"value": "up", "label": "Volume Up"},
                        {"value": "down", "label": "Volume Down"},
                        {"value": "set", "label": "Jump to Exact Level (%)"},
                    ],
                },
                {
                    "name": "amount",
                    "label": "Step % or Target Level (0-100)",
                    "type": "number",
                    "default": 5,
                    "min": 0,
                    "max": 100,
                },
            ],
        },
    ],
    "example_boards": [
        {
            "id": "google_tv_living_room",
            "name": "Google TV Living Room",
            "description": "D-pad navigation, volume, YouTube & Netflix launchers, plus a 4-key live Now Playing touchbar.",
            "slots": {
                "1": {"label": "TV Power", "type": "addon_widget", "color": "#991b1b", "icon": "power", "data": {"addon_id": "google_tv", "widget_id": "power_status", "params": {"device": "", "mode": "toggle"}}},
                "2": {"label": "Up", "type": "addon", "color": "", "icon": "hotkey", "data": {"addon_id": "google_tv", "action_id": "remote_button", "params": {"device": "", "button": "DPAD_UP"}}},
                "3": {"label": "Home", "type": "addon", "color": "", "icon": "window", "data": {"addon_id": "google_tv", "action_id": "remote_button", "params": {"device": "", "button": "HOME"}}},
                "4": {"label": "Vol +", "type": "addon", "color": "", "icon": "vol_up", "data": {"addon_id": "google_tv", "action_id": "volume", "params": {"device": "", "mode": "up", "amount": 5}}},
                "5": {"label": "YouTube", "type": "addon_widget", "color": "", "icon": "media", "data": {"addon_id": "google_tv", "widget_id": "app_key", "params": {"device": "", "app": "youtube", "custom_package": ""}}},
                "6": {"label": "Left", "type": "addon", "color": "", "icon": "prev_track", "data": {"addon_id": "google_tv", "action_id": "remote_button", "params": {"device": "", "button": "DPAD_LEFT"}}},
                "7": {"label": "OK", "type": "addon", "color": "#1d4ed8", "icon": "clicker", "data": {"addon_id": "google_tv", "action_id": "remote_button", "params": {"device": "", "button": "DPAD_CENTER"}}},
                "8": {"label": "Right", "type": "addon", "color": "", "icon": "next_track", "data": {"addon_id": "google_tv", "action_id": "remote_button", "params": {"device": "", "button": "DPAD_RIGHT"}}},
                "9": {"label": "Vol -", "type": "addon", "color": "", "icon": "vol_down", "data": {"addon_id": "google_tv", "action_id": "volume", "params": {"device": "", "mode": "down", "amount": 5}}},
                "10": {"label": "Netflix", "type": "addon_widget", "color": "", "icon": "media", "data": {"addon_id": "google_tv", "widget_id": "app_key", "params": {"device": "", "app": "netflix", "custom_package": ""}}},
                "11": {"label": "Now Playing", "type": "addon_widget", "color": "", "col_span": 4, "data": {"addon_id": "google_tv", "widget_id": "media_bar", "params": {"device": "", "span": "4"}}},
                "15": {"label": "Back", "type": "addon", "color": "", "icon": "prev_track", "data": {"addon_id": "google_tv", "action_id": "remote_button", "params": {"device": "", "button": "BACK"}}},
            },
        },
    ],
}


# Runtime state, storage & strict LAN validation
_SAFE_PKG_RE = re.compile(r"^[a-zA-Z0-9._:-]{2,128}$")
_SAFE_PIN_RE = re.compile(r"^[0-9A-Fa-f]{6}$")
_SAFE_DEV_ID_RE = re.compile(r"^[a-z0-9_]{2,48}$")

_STATE_LOCK = threading.RLock()
_DATA_DIR = ""
_DEVICES = {}          # dev_id -> dict(id, name, ip, device_type, paired, model)
_DISCOVERED = {}       # ip -> dict(ip, name, device_type, model)
_ATV_CLIENTS = {}      # dev_id -> AndroidTVRemote
_PENDING_PAIRS = {}    # dev_id -> AndroidTVRemote (mid-pairing)
_CAST_CLIENTS = {}     # dev_id -> pychromecast.Chromecast
_THUMB_CACHE = OrderedDict()  # url -> data_uri (LRU max 24)
_THUMB_INFLIGHT = set()       # url currently being fetched asynchronously


class _AsyncRunner:
    """Dedicated background event loop for Android TV Remote v2 TLS connections."""

    def __init__(self):
        self._loop = None
        self._thread = None
        self._lock = threading.Lock()

    def ensure_loop(self):
        with self._lock:
            if self._loop and self._loop.is_running():
                return self._loop
            self._loop = asyncio.new_event_loop()
            ready = threading.Event()

            def _run():
                asyncio.set_event_loop(self._loop)
                ready.set()
                try:
                    self._loop.run_forever()
                finally:
                    try:
                        pending = asyncio.all_tasks(self._loop)
                        for task in pending:
                            task.cancel()
                        if pending:
                            self._loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
                        self._loop.run_until_complete(self._loop.shutdown_asyncgens())
                    except Exception:
                        pass
                    try:
                        self._loop.close()
                    except Exception:
                        pass

            self._thread = threading.Thread(target=_run, name="zandeck-gtv-loop", daemon=True)
            self._thread.start()
            ready.wait(timeout=3.0)
            return self._loop

    def run(self, coro, timeout=10.0):
        loop = self.ensure_loop()
        fut = asyncio.run_coroutine_threadsafe(coro, loop)
        return fut.result(timeout=timeout)

    def stop(self):
        with self._lock:
            loop = self._loop
            thread = self._thread
            self._loop = None
            self._thread = None
        if loop and loop.is_running():
            try:
                loop.call_soon_threadsafe(loop.stop)
            except Exception:
                pass
        if thread and thread.is_alive():
            thread.join(timeout=2.5)


_ASYNC = _AsyncRunner()


def _is_private_lan_ip(raw_ip: str) -> str:
    """Strictly allow RFC1918 private LAN IPv4 addresses only (no loopback, metadata, or public IPs)."""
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


def _is_safe_thumbnail_url(url: str) -> bool:
    """Allow http/https media thumbnail URLs while blocking loopback and link-local/metadata endpoints."""
    try:
        parsed = urllib.parse.urlparse(str(url or "").strip())
    except Exception:
        return False
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False
    host = parsed.hostname.strip().lower()
    if host in ("localhost", "ip6-localhost", "metadata.google.internal"):
        return False
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), proto=socket.IPPROTO_TCP)
    except Exception:
        return False
    for info in infos:
        ip_str = info[4][0]
        try:
            ip_obj = ipaddress.ip_address(ip_str)
        except ValueError:
            return False
        if ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_multicast or ip_obj.is_unspecified:
            return False
    return True


def _fetch_thumbnail_data_uri(url: str, allow_block: bool = False) -> str:
    """Return cached casting thumbnail immediately; on miss, fetch asynchronously off the poll thread."""
    clean_url = str(url or "").strip()
    if not clean_url or not requests:
        return ""
    with _STATE_LOCK:
        if clean_url in _THUMB_CACHE:
            _THUMB_CACHE.move_to_end(clean_url)
            return _THUMB_CACHE[clean_url]
        if not allow_block:
            if clean_url not in _THUMB_INFLIGHT:
                _THUMB_INFLIGHT.add(clean_url)
                threading.Thread(
                    target=_fetch_thumbnail_worker,
                    args=(clean_url,),
                    name="zandeck-gtv-thumb",
                    daemon=True,
                ).start()
            return ""
    return _fetch_thumbnail_worker(clean_url)


def _fetch_thumbnail_worker(clean_url: str) -> str:
    try:
        if not _is_safe_thumbnail_url(clean_url):
            return ""
        r = requests.get(
            clean_url,
            timeout=3.0,
            allow_redirects=False,
            stream=True,
            headers={"User-Agent": "Zandeck/1.0"},
        )
        if r.status_code != 200:
            return ""
        ct = (r.headers.get("content-type") or "").split(";")[0].strip().lower()
        if ct not in ("image/jpeg", "image/jpg", "image/png", "image/webp"):
            return ""
        chunks = []
        total = 0
        for chunk in r.iter_content(chunk_size=16384):
            if not chunk:
                continue
            total += len(chunk)
            if total > 1500000:
                return ""
            chunks.append(chunk)
        raw = b"".join(chunks)
        if not raw:
            return ""
        mime = "image/jpeg" if ct == "image/jpg" else ct
        if _PILImage is not None:
            try:
                img = _PILImage.open(io.BytesIO(raw)).convert("RGB")
                img.thumbnail((160, 160))
                buf = io.BytesIO()
                img.save(buf, format="JPEG", quality=82, optimize=True)
                raw = buf.getvalue()
                mime = "image/jpeg"
            except Exception:
                pass
        if len(raw) > 320000:
            return ""
        uri = f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}"
        with _STATE_LOCK:
            _THUMB_CACHE[clean_url] = uri
            while len(_THUMB_CACHE) > 24:
                _THUMB_CACHE.popitem(last=False)
        return uri
    except Exception:
        return ""
    finally:
        with _STATE_LOCK:
            _THUMB_INFLIGHT.discard(clean_url)


def _ensure_data_dir(ctx=None) -> str:
    global _DATA_DIR
    if isinstance(ctx, dict) and ctx.get("data_dir"):
        _DATA_DIR = str(ctx["data_dir"])
    if not _DATA_DIR:
        base = os.path.realpath(os.path.dirname(os.path.abspath(__file__)))
        _DATA_DIR = os.path.realpath(os.path.join(base, ".data", "google_tv"))
    os.makedirs(_DATA_DIR, exist_ok=True)
    return _DATA_DIR


def _devices_file_path() -> str:
    return os.path.join(_ensure_data_dir(), "devices.json")


def _cert_paths() -> tuple:
    d = _ensure_data_dir()
    return os.path.join(d, "client_cert.pem"), os.path.join(d, "client_key.pem")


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
                            "device_type": "chromecast" if v.get("device_type") == "chromecast" else "google_tv",
                            "paired": bool(v.get("paired", False)),
                            "model": str(v.get("model") or "")[:48],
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


def _make_device_id(ip: str) -> str:
    return "dev_" + ip.replace(".", "_")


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


# LAN DISCOVERY (mDNS: Android TV Remote v2 + Google Cast)
def _discover_lan_devices(timeout_sec: float = 2.8) -> list:
    if Zeroconf is None or ServiceBrowser is None:
        return []
    found = {}

    class _Listener(ServiceListener):
        def add_service(self, zc, svc_type, name):
            try:
                info = zc.get_service_info(svc_type, name, timeout=1200)
                if not info:
                    return
                addrs = info.parsed_scoped_addresses() if hasattr(info, "parsed_scoped_addresses") else []
                lan_ip = ""
                for a in addrs:
                    clean = _is_private_lan_ip(a)
                    if clean:
                        lan_ip = clean
                        break
                if not lan_ip:
                    return
                props = {}
                for k, v in (info.properties or {}).items():
                    ks = k.decode("utf-8", errors="ignore") if isinstance(k, bytes) else str(k)
                    vs = v.decode("utf-8", errors="ignore") if isinstance(v, bytes) else str(v)
                    props[ks] = vs
                friendly = (
                    props.get("fn")
                    or props.get("n")
                    or name.split(".")[0].replace("-", " ").strip()
                    or lan_ip
                )
                model = props.get("md") or ("Android TV" if "androidtvremote" in svc_type else "Chromecast")
                is_gtv = "androidtvremote" in svc_type
                prev = found.get(lan_ip)
                if prev:
                    if is_gtv:
                        prev["device_type"] = "google_tv"
                    if props.get("fn"):
                        prev["name"] = props["fn"][:48]
                    if props.get("md"):
                        prev["model"] = props["md"][:48]
                else:
                    found[lan_ip] = {
                        "ip": lan_ip,
                        "name": str(friendly)[:48],
                        "model": str(model)[:48],
                        "device_type": "google_tv" if is_gtv else "chromecast",
                    }
            except Exception:
                pass

        def update_service(self, zc, svc_type, name):
            self.add_service(zc, svc_type, name)

        def remove_service(self, zc, svc_type, name):
            pass

    zc = Zeroconf()
    try:
        listener = _Listener()
        ServiceBrowser(zc, "_androidtvremote2._tcp.local.", listener)
        ServiceBrowser(zc, "_googlecast._tcp.local.", listener)
        time.sleep(timeout_sec)
    finally:
        try:
            zc.close()
        except Exception:
            pass

    with _STATE_LOCK:
        _DISCOVERED.clear()
        _DISCOVERED.update(found)
    return list(found.values())


# ANDROID TV REMOTE v2 + CHROMECAST CLIENTS
_ATV_FAIL_UNTIL: dict = {}
_CAST_FAIL_UNTIL: dict = {}
_CONNECT_BACKOFF_SEC = 15.0


def _disconnect_atv_safe(client):
    if client is None:
        return
    if _ASYNC._loop and _ASYNC._loop.is_running():
        async def _disc():
            try:
                res = client.disconnect()
                if asyncio.iscoroutine(res):
                    await res
            except Exception:
                pass
        try:
            _ASYNC.run(_disc(), timeout=1.5)
            return
        except Exception:
            pass
    try:
        client.disconnect()
    except Exception:
        pass


def _evict_atv_client(dev_id: str):
    with _STATE_LOCK:
        old = _ATV_CLIENTS.pop(dev_id, None)
    if old is not None:
        _disconnect_atv_safe(old)


def _evict_cast_client(dev_id: str):
    with _STATE_LOCK:
        old = _CAST_CLIENTS.pop(dev_id, None)
    if old is not None:
        try:
            old.disconnect(timeout=1.0)
        except Exception:
            pass


def _is_atv_healthy(client) -> bool:
    if client is None:
        return False
    # Check androidtvremote2 transport / connection health where exposed
    remote_proto = getattr(client, "_remote_message_interface", None)
    if remote_proto is not None:
        transport = getattr(remote_proto, "transport", None)
        if transport is not None and hasattr(transport, "is_closing") and transport.is_closing():
            return False
    is_conn = getattr(client, "is_connected", None)
    if isinstance(is_conn, bool) and not is_conn:
        return False
    return True


def _get_atv_client(dev: dict, force_reconnect: bool = False):
    if AndroidTVRemote is None or not dev or dev.get("device_type") != "google_tv" or not dev.get("paired"):
        return None
    dev_id = dev["id"]
    now = time.time()
    if force_reconnect:
        _evict_atv_client(dev_id)
        with _STATE_LOCK:
            _ATV_FAIL_UNTIL.pop(dev_id, None)
    else:
        with _STATE_LOCK:
            client = _ATV_CLIENTS.get(dev_id)
            fail_until = _ATV_FAIL_UNTIL.get(dev_id, 0.0)
        if client is not None:
            if _is_atv_healthy(client):
                return client
            _evict_atv_client(dev_id)
        if now < fail_until:
            return None
    cert_file, key_file = _cert_paths()
    if not (os.path.isfile(cert_file) and os.path.isfile(key_file)):
        return None

    async def _connect():
        remote = AndroidTVRemote(
            client_name="Zandeck",
            certfile=cert_file,
            keyfile=key_file,
            host=dev["ip"],
        )
        await remote.async_connect()
        remote.keep_reconnecting()
        return remote

    try:
        client = _ASYNC.run(_connect(), timeout=6.0)
        with _STATE_LOCK:
            _ATV_CLIENTS[dev_id] = client
            _ATV_FAIL_UNTIL.pop(dev_id, None)
        return client
    except Exception:
        with _STATE_LOCK:
            _ATV_FAIL_UNTIL[dev_id] = time.time() + _CONNECT_BACKOFF_SEC
        return None


def _atv_send(dev: dict, method_name: str, arg: str) -> bool:
    """Send a command to AndroidTVRemote on the asyncio loop thread, reconnecting once if stale."""
    for attempt in range(2):
        atv = _get_atv_client(dev, force_reconnect=(attempt == 1))
        if not atv:
            return False
        try:
            async def _do_send(client=atv, mname=method_name, val=arg):
                res = getattr(client, mname)(val)
                if asyncio.iscoroutine(res):
                    await res
            _ASYNC.run(_do_send(), timeout=3.0)
            return True
        except Exception:
            _evict_atv_client(dev["id"])
    return False


def _get_cast_client(dev: dict, allow_backoff: bool = True):
    if pychromecast is None or not dev:
        return None
    dev_id = dev["id"]
    now = time.time()
    with _STATE_LOCK:
        cast = _CAST_CLIENTS.get(dev_id)
        fail_until = _CAST_FAIL_UNTIL.get(dev_id, 0.0)
    if cast is not None:
        try:
            if getattr(cast, "socket_client", None) and cast.socket_client.is_connected:
                return cast
        except Exception:
            pass
        _evict_cast_client(dev_id)
    if allow_backoff and now < fail_until:
        return None
    try:
        cast = None
        if hasattr(pychromecast, "get_chromecast_from_cast_info"):
            from pychromecast.models import CastInfo, HostServiceInfo
            info = CastInfo(
                services={HostServiceInfo(dev["ip"], 8009)},
                uuid=None,
                model_name=dev.get("model") or "Google TV",
                friendly_name=dev.get("name") or dev["ip"],
                host=dev["ip"],
                port=8009,
                cast_type="cast",
                manufacturer="Google",
            )
            cast = pychromecast.get_chromecast_from_cast_info(info, None)
        elif hasattr(pychromecast, "get_chromecast_from_host"):
            cast = pychromecast.get_chromecast_from_host((dev["ip"], 8009, None, None, dev["name"]))
        if cast is not None:
            cast.wait(timeout=4.0)
            with _STATE_LOCK:
                _CAST_CLIENTS[dev_id] = cast
                _CAST_FAIL_UNTIL.pop(dev_id, None)
            return cast
    except Exception:
        with _STATE_LOCK:
            _CAST_FAIL_UNTIL[dev_id] = time.time() + _CONNECT_BACKOFF_SEC
        return None
    return None


def _format_mmss(seconds) -> str:
    try:
        sec = max(0, int(float(seconds)))
    except (TypeError, ValueError):
        return "0:00"
    hrs, rem = divmod(sec, 3600)
    mins, secs = divmod(rem, 60)
    if hrs > 0:
        return f"{hrs}:{mins:02d}:{secs:02d}"
    return f"{mins}:{secs:02d}"


def _read_media_snapshot(dev: dict) -> dict:
    """Gather combined live state from Chromecast (media/artwork/volume) and Android TV Remote v2."""
    snap = {
        "is_on": None,
        "current_app": "",
        "app_id": "",
        "title": "",
        "artist": "",
        "thumbnail_url": "",
        "player_state": "IDLE",
        "current_time": 0.0,
        "duration": 0.0,
        "volume_pct": None,
        "muted": False,
        "connected": False,
    }

    atv = _get_atv_client(dev)
    if atv is not None:
        snap["connected"] = True
        try:
            snap["is_on"] = bool(atv.is_on)
            if atv.current_app:
                snap["current_app"] = str(atv.current_app)
            vinfo = getattr(atv, "volume_info", None) or {}
            if isinstance(vinfo, dict) and vinfo.get("max"):
                snap["volume_pct"] = int(round((float(vinfo.get("level", 0)) / float(vinfo["max"])) * 100))
                snap["muted"] = bool(vinfo.get("muted", False))
        except Exception:
            pass

    cast = _get_cast_client(dev)
    if cast is not None:
        snap["connected"] = True
        try:
            st = cast.status
            if st is not None:
                is_cast_idle = bool(getattr(cast, "is_idle", False)) or str(getattr(st, "display_name", "") or "").lower() in ("", "backdrop")
                if getattr(st, "display_name", None) and (not is_cast_idle or not snap["current_app"]):
                    snap["current_app"] = str(st.display_name)
                if getattr(st, "app_id", None):
                    snap["app_id"] = str(st.app_id)
                if getattr(st, "volume_level", None) is not None:
                    snap["volume_pct"] = int(round(float(st.volume_level) * 100))
                if getattr(st, "volume_muted", None) is not None:
                    snap["muted"] = bool(st.volume_muted)
            mc = getattr(cast, "media_controller", None)
            ms = getattr(mc, "status", None) if mc else None
            if ms is not None:
                snap["player_state"] = str(getattr(ms, "player_state", "IDLE") or "IDLE").upper()
                snap["title"] = str(getattr(ms, "title", "") or "")
                snap["artist"] = str(
                    getattr(ms, "artist", "")
                    or getattr(ms, "series_title", "")
                    or getattr(ms, "subtitle", "")
                    or getattr(ms, "album_name", "")
                    or ""
                )
                imgs = getattr(ms, "images", None) or []
                if imgs and getattr(imgs[0], "url", None):
                    snap["thumbnail_url"] = str(imgs[0].url)
                snap["current_time"] = float(getattr(ms, "adjusted_current_time", None) or getattr(ms, "current_time", 0.0) or 0.0)
                snap["duration"] = float(getattr(ms, "duration", 0.0) or 0.0)
        except Exception:
            pass

    return snap


# Add-on lifecycle, options & setup commands
def on_load(ctx: dict):
    _ensure_data_dir(ctx)
    _load_devices()


def on_unload():
    with _STATE_LOCK:
        atv_clients = list(_ATV_CLIENTS.values()) + list(_PENDING_PAIRS.values())
        _ATV_CLIENTS.clear()
        _PENDING_PAIRS.clear()
        cast_clients = list(_CAST_CLIENTS.values())
        _CAST_CLIENTS.clear()
        _ATV_FAIL_UNTIL.clear()
        _CAST_FAIL_UNTIL.clear()
        _THUMB_INFLIGHT.clear()

    # Disconnect Android TV clients on the background loop BEFORE stopping it
    if atv_clients and _ASYNC._loop and _ASYNC._loop.is_running():
        async def _disconnect_all():
            for client in atv_clients:
                try:
                    res = client.disconnect()
                    if asyncio.iscoroutine(res):
                        await res
                except Exception:
                    pass
        try:
            _ASYNC.run(_disconnect_all(), timeout=2.5)
        except Exception:
            pass
    else:
        for client in atv_clients:
            try:
                client.disconnect()
            except Exception:
                pass

    for cast in cast_clients:
        try:
            cast.disconnect(timeout=1.5)
        except Exception:
            pass
    _ASYNC.stop()


def get_options(source: str) -> list:
    if source == "devices":
        with _STATE_LOCK:
            if not _DEVICES:
                _load_devices()
            if not _DEVICES:
                return [{"value": "", "label": "No devices added yet — open Setup below"}]
            opts = []
            for d in _DEVICES.values():
                kind = "Google TV" if d["device_type"] == "google_tv" else "Chromecast"
                pair_tag = " · Paired" if (d["device_type"] == "google_tv" and d.get("paired")) else (
                    " · Needs Pairing" if d["device_type"] == "google_tv" else ""
                )
                opts.append({
                    "value": d["id"],
                    "label": f"{d['name']} ({d['ip']} · {kind}{pair_tag})",
                })
            return opts

    if source == "discovered_devices":
        with _STATE_LOCK:
            if not _DISCOVERED:
                return [{"value": "", "label": "Click 'Search Network' to scan your LAN"}]
            return [
                {
                    "value": ip,
                    "label": f"{d['name']} ({ip} · {'Google TV' if d['device_type'] == 'google_tv' else 'Chromecast'})",
                }
                for ip, d in _DISCOVERED.items()
            ]
    return []


def handle_command(command_id: str, payload: dict, ctx: dict) -> dict:
    _ensure_data_dir(ctx)
    _load_devices()
    log = ctx.get("log", print)

    if command_id == "search_devices":
        if Zeroconf is None:
            return {
                "ok": False,
                "message": "Install zeroconf first: pip install androidtvremote2 pychromecast zeroconf",
                "refresh_options": False,
            }
        found = _discover_lan_devices(timeout_sec=2.6)
        log(f"[Google TV] Discovered {len(found)} LAN device(s)")
        if not found:
            return {
                "ok": True,
                "message": "No devices found via mDNS. Check your TV is on the same Wi-Fi, or add it by IP below.",
                "refresh_options": True,
            }
        return {
            "ok": True,
            "message": f"Found {len(found)} device(s) on your network. Choose one above and click Add Selected.",
            "refresh_options": True,
        }

    if command_id == "add_discovered":
        ip = _is_private_lan_ip(payload.get("discovered_id", ""))
        if not ip:
            return {"ok": False, "message": "Select a discovered device first (click Search Network).", "refresh_options": False}
        with _STATE_LOCK:
            info = _DISCOVERED.get(ip)
            if not info:
                return {"ok": False, "message": "Device not in recent scan. Click Search Network again.", "refresh_options": False}
            dev_id = _make_device_id(ip)
            prev_paired = bool(_DEVICES.get(dev_id, {}).get("paired", False))
            _DEVICES[dev_id] = {
                "id": dev_id,
                "name": info["name"],
                "ip": ip,
                "device_type": info["device_type"],
                "paired": prev_paired,
                "model": info.get("model", ""),
            }
        _save_devices()
        next_step = " Now click Start Pairing in Step 3." if info["device_type"] == "google_tv" else " Ready for playback, volume & Now Playing!"
        return {"ok": True, "message": f"Added {info['name']} ({ip}).{next_step}", "refresh_options": True}

    if command_id == "add_manual":
        ip = _is_private_lan_ip(payload.get("ip", ""))
        if not ip:
            return {
                "ok": False,
                "message": "Enter a valid home-network IPv4 address (e.g. 192.168.1.45 or 10.0.0.25).",
                "refresh_options": False,
            }
        name = str(payload.get("name") or "").strip()[:48] or f"TV ({ip})"
        dtype = "chromecast" if payload.get("device_type") == "chromecast" else "google_tv"
        dev_id = _make_device_id(ip)
        with _STATE_LOCK:
            prev_paired = bool(_DEVICES.get(dev_id, {}).get("paired", False))
            _DEVICES[dev_id] = {
                "id": dev_id,
                "name": name,
                "ip": ip,
                "device_type": dtype,
                "paired": prev_paired,
                "model": "Google TV" if dtype == "google_tv" else "Chromecast",
            }
        _save_devices()
        return {"ok": True, "message": f"Saved {name} ({ip}).", "refresh_options": True}

    if command_id == "start_pair":
        if AndroidTVRemote is None:
            return {
                "ok": False,
                "message": "Install androidtvremote2 first: pip install androidtvremote2 pychromecast zeroconf",
                "refresh_options": False,
            }
        dev_id = str(payload.get("device_id") or "").strip()
        with _STATE_LOCK:
            dev = dict(_DEVICES[dev_id]) if dev_id in _DEVICES else None
        if not dev:
            return {"ok": False, "message": "Select a saved Google TV or Android TV device first.", "refresh_options": False}
        if dev["device_type"] != "google_tv":
            return {"ok": False, "message": "Chromecast devices don't need pairing — only Google TV / Android TV.", "refresh_options": False}
        cert_file, key_file = _cert_paths()

        async def _begin():
            remote = AndroidTVRemote(
                client_name="Zandeck",
                certfile=cert_file,
                keyfile=key_file,
                host=dev["ip"],
            )
            await remote.async_generate_cert_if_missing()
            if os.name != "nt" and os.path.isfile(key_file):
                try:
                    os.chmod(key_file, 0o600)
                except Exception:
                    pass
            await remote.async_start_pairing()
            return remote

        try:
            remote = _ASYNC.run(_begin(), timeout=10.0)
            with _STATE_LOCK:
                old_pending = _PENDING_PAIRS.pop(dev["id"], None)
                _PENDING_PAIRS[dev["id"]] = remote
            if old_pending is not None:
                _disconnect_atv_safe(old_pending)
            return {
                "ok": True,
                "message": f"Look at {dev['name']} — type the 6-character code shown on screen and click Pair.",
                "refresh_options": False,
            }
        except Exception as e:
            return {"ok": False, "message": f"Could not start pairing with {dev['ip']}: {e}", "refresh_options": False}

    if command_id == "finish_pair":
        dev_id = str(payload.get("device_id") or "").strip()
        with _STATE_LOCK:
            dev = dict(_DEVICES[dev_id]) if dev_id in _DEVICES else None
        code = str(payload.get("code") or "").strip().upper()
        if not dev:
            return {"ok": False, "message": "Select a saved Google TV device first.", "refresh_options": False}
        if not _SAFE_PIN_RE.match(code):
            return {"ok": False, "message": "Enter the exact 6-character hex code shown on your TV.", "refresh_options": False}
        with _STATE_LOCK:
            remote = _PENDING_PAIRS.get(dev["id"])
        if remote is None:
            return {"ok": False, "message": "Click Start Pairing first so the TV shows a new 6-character code.", "refresh_options": False}

        async def _finish():
            await remote.async_finish_pairing(code)
            await remote.async_connect()
            remote.keep_reconnecting()
            return remote

        try:
            connected = _ASYNC.run(_finish(), timeout=10.0)
            with _STATE_LOCK:
                _PENDING_PAIRS.pop(dev["id"], None)
                old_client = _ATV_CLIENTS.pop(dev["id"], None)
                _ATV_CLIENTS[dev["id"]] = connected
                if dev["id"] in _DEVICES:
                    _DEVICES[dev["id"]]["paired"] = True
            if old_client is not None and old_client is not connected:
                _disconnect_atv_safe(old_client)
            _save_devices()
            return {"ok": True, "message": f"Paired with {dev['name']}! All remote & power keys are ready.", "refresh_options": True}
        except Exception as e:
            with _STATE_LOCK:
                failed = _PENDING_PAIRS.pop(dev["id"], None)
            if failed is not None:
                _disconnect_atv_safe(failed)
            return {"ok": False, "message": f"Pairing failed ({e}). Click Start Pairing and try the new code.", "refresh_options": False}

    if command_id == "remove_device":
        dev_id = str(payload.get("device_id") or "").strip()
        if not _SAFE_DEV_ID_RE.match(dev_id):
            return {"ok": False, "message": "Select a saved device to remove.", "refresh_options": False}
        with _STATE_LOCK:
            removed = _DEVICES.pop(dev_id, None)
            c1 = _ATV_CLIENTS.pop(dev_id, None)
            c2 = _CAST_CLIENTS.pop(dev_id, None)
            c3 = _PENDING_PAIRS.pop(dev_id, None)
            _ATV_FAIL_UNTIL.pop(dev_id, None)
            _CAST_FAIL_UNTIL.pop(dev_id, None)
        if c1:
            _disconnect_atv_safe(c1)
        if c3:
            _disconnect_atv_safe(c3)
        if c2:
            try:
                c2.disconnect(timeout=1.0)
            except Exception:
                pass
        _save_devices()
        if not removed:
            return {"ok": False, "message": "Device not found.", "refresh_options": False}
        return {"ok": True, "message": f"Removed {removed['name']}.", "refresh_options": True}

    return {"ok": False, "message": f"Unknown command '{command_id}'", "refresh_options": False}


# Action execution
def _notify_needs_gtv(ctx: dict, dev: dict, action_name: str):
    log = ctx.get("log", print)
    log(f"[Google TV] {action_name} requires Google TV / Android TV ({dev['name']} is Chromecast-only)")
    sid = ctx.get("slot_id")
    set_lbl = ctx.get("set_slot_label")
    if sid and callable(set_lbl):
        set_lbl(sid, "Needs\nGoogle TV")


def execute(action_id: str, params: dict, ctx: dict):
    _ensure_data_dir(ctx)
    log = ctx.get("log", print)
    dev = _resolve_device(str(params.get("device") or ""))
    if not dev:
        log("[Google TV] No TV/Chromecast configured yet. Open Setup & Devices in the inspector.")
        return

    # 1. Remote Button (Google TV / Android TV)
    if action_id == "remote_button":
        if dev["device_type"] != "google_tv":
            _notify_needs_gtv(ctx, dev, "Remote button")
            return
        btn = str(params.get("button") or "DPAD_CENTER").upper()
        keycode = _KEYCODE_MAP.get(btn)
        if not keycode:
            return
        if not _atv_send(dev, "send_key_command", keycode):
            log(f"[Google TV] {dev['name']} is not paired or unreachable.")
            return
        log(f"[Google TV] Sent {keycode} to {dev['name']}")
        return

    # 2. Power (Google TV / Android TV)
    if action_id == "power":
        if dev["device_type"] != "google_tv":
            _notify_needs_gtv(ctx, dev, "Power control")
            return
        atv = _get_atv_client(dev)
        if not atv:
            log(f"[Google TV] {dev['name']} is not paired or unreachable.")
            return
        mode = str(params.get("mode") or "toggle")
        raw_state = getattr(atv, "is_on", None)
        is_on = raw_state if isinstance(raw_state, bool) else None
        if mode == "on":
            if is_on is True:
                log(f"[Google TV] {dev['name']} is already On — skipped.")
                return
            # Use discrete WAKEUP when uncertain or off so we never accidentally power off
            _atv_send(dev, "send_key_command", "WAKEUP" if is_on is None else "POWER")
        elif mode == "off":
            if is_on is False:
                log(f"[Google TV] {dev['name']} is already Off — skipped.")
                return
            # Use discrete SLEEP when uncertain so we never accidentally power on
            _atv_send(dev, "send_key_command", "SLEEP" if is_on is None else "POWER")
        else:
            _atv_send(dev, "send_key_command", "POWER")
        log(f"[Google TV] Power ({mode}) -> {dev['name']}")
        return

    # 3. Playback (Chromecast + Google TV)
    if action_id == "playback":
        cmd = str(params.get("command") or "play_pause")
        try:
            skip_sec = max(5, min(300, int(params.get("skip_seconds") or 15)))
        except (TypeError, ValueError):
            skip_sec = 15

        cast = _get_cast_client(dev)
        mc = getattr(cast, "media_controller", None) if cast else None
        ms = getattr(mc, "status", None) if mc else None
        cast_active = bool(mc and ms and str(getattr(ms, "player_state", "IDLE")).upper() not in ("IDLE", "UNKNOWN", ""))

        if cast_active:
            try:
                if cmd == "play_pause":
                    if str(ms.player_state).upper() == "PLAYING":
                        mc.pause()
                    else:
                        mc.play()
                elif cmd == "play":
                    mc.play()
                elif cmd == "pause":
                    mc.pause()
                elif cmd == "stop":
                    mc.stop()
                elif cmd == "next":
                    mc.queue_next()
                elif cmd == "previous":
                    mc.queue_prev()
                elif cmd in ("skip_forward", "skip_back"):
                    cur = float(getattr(ms, "adjusted_current_time", None) or getattr(ms, "current_time", 0.0) or 0.0)
                    delta = skip_sec if cmd == "skip_forward" else -skip_sec
                    target = max(0.0, cur + delta)
                    if getattr(ms, "duration", None):
                        target = min(float(ms.duration), target)
                    mc.seek(target)
                log(f"[Google TV] Cast playback '{cmd}' -> {dev['name']}")
                return
            except Exception as e:
                log(f"[Google TV] Cast playback fallback ({e})")

        if dev["device_type"] == "google_tv":
            kc = {
                "play_pause": "MEDIA_PLAY_PAUSE",
                "play": "MEDIA_PLAY",
                "pause": "MEDIA_PAUSE",
                "stop": "MEDIA_STOP",
                "next": "MEDIA_NEXT",
                "previous": "MEDIA_PREVIOUS",
                "skip_forward": "MEDIA_FAST_FORWARD",
                "skip_back": "MEDIA_REWIND",
            }.get(cmd, "MEDIA_PLAY_PAUSE")
            if _atv_send(dev, "send_key_command", kc):
                log(f"[Google TV] Remote playback {kc} -> {dev['name']}")
        return

    # 4. Volume (Chromecast + Google TV)
    if action_id == "volume":
        mode = str(params.get("mode") or "up")
        try:
            raw_amt = params.get("amount")
            amt = max(0, min(100, int(5 if raw_amt is None or raw_amt == "" else raw_amt)))
        except (TypeError, ValueError):
            amt = 5

        cast = _get_cast_client(dev, allow_backoff=False)
        if mode == "set" and cast is not None:
            try:
                cast.set_volume(amt / 100.0)
                log(f"[Google TV] Volume set to {amt}% -> {dev['name']}")
                return
            except Exception as exc:
                _evict_cast_client(dev["id"])
                log(f"[Google TV] Cast set_volume failed: {exc}")
                return
        if mode == "mute" and cast is not None and dev["device_type"] == "chromecast":
            try:
                cur_mute = bool(getattr(cast.status, "volume_muted", False)) if cast.status else False
                cast.set_volume_muted(not cur_mute)
                log(f"[Google TV] Mute toggled -> {dev['name']}")
                return
            except Exception as exc:
                _evict_cast_client(dev["id"])
                log(f"[Google TV] Cast mute failed: {exc}")
                return

        if dev["device_type"] == "google_tv" and mode in ("up", "down", "mute"):
            kc = {"up": "VOLUME_UP", "down": "VOLUME_DOWN", "mute": "VOLUME_MUTE"}[mode]
            if _atv_send(dev, "send_key_command", kc):
                log(f"[Google TV] Volume ({mode}) -> {dev['name']}")
                return

        if cast is not None and cast.status is not None:
            try:
                cur = float(getattr(cast.status, "volume_level", 0.5) or 0.5)
                step = max(0.01, amt / 100.0)
                if mode == "up":
                    cast.set_volume(min(1.0, cur + step))
                elif mode == "down":
                    cast.set_volume(max(0.0, cur - step))
                elif mode == "mute":
                    cast.set_volume_muted(not bool(getattr(cast.status, "volume_muted", False)))
                log(f"[Google TV] Cast volume ({mode}) -> {dev['name']}")
            except Exception as exc:
                _evict_cast_client(dev["id"])
                log(f"[Google TV] Cast volume failed: {exc}")
        return

    # 5. Launch App (Google TV package/URL or Chromecast App ID)
    if action_id == "launch_app":
        app_key = str(params.get("app") or "youtube")
        custom_pkg = str(params.get("custom_package") or "").strip()
        if app_key == "custom":
            if not _SAFE_PKG_RE.match(custom_pkg):
                log("[Google TV] Invalid custom app package name or Cast App ID")
                return
            android_target = custom_pkg
            cast_app_id = custom_pkg if len(custom_pkg) <= 12 and "." not in custom_pkg else ""
            label = custom_pkg
        else:
            meta = _APP_CATALOG.get(app_key, _APP_CATALOG["youtube"])
            android_target = meta["android_url"] or meta["android_pkg"]
            cast_app_id = meta.get("cast_app_id", "")
            label = meta["label"]

        if dev["device_type"] == "google_tv" and _atv_send(dev, "send_launch_app_command", android_target):
            log(f"[Google TV] Launched {label} on {dev['name']}")
            return

        cast = _get_cast_client(dev, allow_backoff=False)
        if cast and cast_app_id:
            try:
                cast.start_app(cast_app_id)
                log(f"[Google TV] Started Cast app {label} on {dev['name']}")
            except Exception as exc:
                _evict_cast_client(dev["id"])
                log(f"[Google TV] Failed to start Cast app {label}: {exc}")
        else:
            log(f"[Google TV] Could not launch {label} on {dev['name']}")
        return

    # 6. Dial / Step Control
    if action_id == "dial_step":
        dmode = str(params.get("dial_mode") or "seek_step")
        try:
            raw_delta = params.get("delta")
            delta = max(-120, min(120, int(10 if raw_delta is None or raw_delta == "" else raw_delta)))
        except (TypeError, ValueError):
            delta = 10
        if dmode == "volume_step":
            execute("volume", {"device": dev["id"], "mode": "up" if delta >= 0 else "down", "amount": abs(delta)}, ctx)
        elif dmode == "seek_step":
            execute("playback", {"device": dev["id"], "command": "skip_forward" if delta >= 0 else "skip_back", "skip_seconds": abs(delta)}, ctx)
        elif dmode == "menu_vertical":
            execute("remote_button", {"device": dev["id"], "button": "DPAD_DOWN" if delta >= 0 else "DPAD_UP"}, ctx)
        elif dmode == "menu_horizontal":
            execute("remote_button", {"device": dev["id"], "button": "DPAD_RIGHT" if delta >= 0 else "DPAD_LEFT"}, ctx)
        return


# Live widget polling & widget press handler
def poll_widget(widget_id: str, params: dict, ctx: dict):
    _ensure_data_dir(ctx)
    dev = _resolve_device(str(params.get("device") or ""))
    if not dev:
        if widget_id == "media_bar":
            import urllib.parse as _up
            try:
                span = max(2, min(5, int(params.get("span") or 3)))
            except (TypeError, ValueError):
                span = 3
            t = ctx.get("theme") if isinstance(ctx.get("theme"), dict) else {}
            track = t.get("border") or "rgba(255,255,255,0.16)"
            txt = t.get("text") or "#f8fafc"
            sub = t.get("muted") or "#cbd5e1"
            w = 86.0 * span
            h = 94.0
            bw = w - 24.0
            svg = (
                f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.0f} {h:.0f}" preserveAspectRatio="none">'
                f'<text x="12" y="29" fill="{txt}" font-family="Segoe UI, sans-serif" font-size="15" font-weight="700">Google TV</text>'
                f'<text x="12" y="51" fill="{sub}" font-family="Segoe UI, sans-serif" font-size="11.5" font-weight="600">Add TV in Setup</text>'
                f'<rect x="12" y="68" width="{bw:.1f}" height="10" rx="5" fill="{track}"/>'
                '</svg>'
            )
            return {"label": "", "image": "data:image/svg+xml;utf8," + _up.quote(svg, safe=""), "color": "", "col_span": span}
        return {"label": "Add TV\nin Setup", "image": "", "color": ""}

    if widget_id == "power_status":
        if dev["device_type"] != "google_tv":
            return {"label": "Needs\nGoogle TV", "color": ""}
        if not dev.get("paired"):
            return {"label": "Pair TV\nFirst", "color": ""}
        snap = _read_media_snapshot(dev)
        if snap["is_on"] is True:
            return {"label": f"TV On\n{dev['name'][:11]}", "color": "#14532d"}
        if snap["is_on"] is False:
            return {"label": f"TV Off\n{dev['name'][:11]}", "color": ""}
        return {"label": f"Offline\n{dev['name'][:11]}", "color": ""}

    if widget_id == "volume_status":
        snap = _read_media_snapshot(dev)
        if snap["muted"]:
            return {"label": f"Muted\n{dev['name'][:11]}", "color": "#7f1d1d"}
        if snap["volume_pct"] is not None:
            return {"label": f"Vol {snap['volume_pct']}%\n{dev['name'][:11]}", "color": ""}
        return {"label": f"Vol --\n{dev['name'][:11]}", "color": ""}

    if widget_id == "app_key":
        app_key = str(params.get("app") or "youtube")
        custom_pkg = str(params.get("custom_package") or "").strip()
        meta = _APP_CATALOG.get(app_key)
        app_label = custom_pkg if app_key == "custom" else (meta["label"] if meta else app_key)
        snap = _read_media_snapshot(dev)
        cur_app = (snap["current_app"] or "").lower()
        cur_id = (snap["app_id"] or "").lower()
        is_active = False
        if app_key == "custom" and custom_pkg:
            needle = custom_pkg.lower()
            is_active = bool(needle and (needle in cur_app or needle == cur_id))
        elif meta:
            if meta.get("cast_app_id") and cur_id == meta["cast_app_id"].lower():
                is_active = True
            elif any(tok in cur_app for tok in meta.get("match", [])):
                is_active = True
        if is_active:
            return {"label": f"• {app_label[:11]}", "color": "#1d4ed8"}
        return {"label": app_label[:12], "color": ""}

    if widget_id == "playback_key":
        snap = _read_media_snapshot(dev)
        art_uri = _fetch_thumbnail_data_uri(snap["thumbnail_url"]) if snap["thumbnail_url"] else ""
        st = snap["player_state"]
        icon = "||" if st == "PLAYING" else ">"
        if snap["duration"] > 0:
            prog = f"{_format_mmss(snap['current_time'])}/{_format_mmss(snap['duration'])}"
            return {"label": f"{icon} {prog}\n{(snap['title'] or snap['current_app'] or dev['name'])[:13]}", "image": art_uri}
        if snap["title"]:
            return {"label": f"{icon} {snap['title'][:12]}", "image": art_uri}
        return {"label": f"> Idle\n{dev['name'][:11]}", "image": ""}

    if widget_id == "media_bar":
        from xml.sax.saxutils import escape as _xe
        import urllib.parse as _up
        try:
            span = max(2, min(5, int(params.get("span") or 3)))
        except (TypeError, ValueError):
            span = 3
        snap = _read_media_snapshot(dev)
        t = ctx.get("theme") if isinstance(ctx.get("theme"), dict) else {}
        track = t.get("border") or "rgba(255,255,255,0.16)"
        txt = t.get("text") or "#f8fafc"
        sub = t.get("muted") or "#cbd5e1"
        accent = t.get("accent") or "#4285f4"
        seg_w = 86.0
        w = seg_w * span
        h = 94.0
        title = _xe((snap["title"] or snap["current_app"] or "Nothing Playing")[: span * 9])
        artist = _xe((snap["artist"] or snap["current_app"] or dev["name"])[: span * 10])
        playing = snap["player_state"] == "PLAYING"
        sym = "II" if playing else ">"
        dur = float(snap["duration"] or 0.0)
        cur = float(snap["current_time"] or 0.0)
        pct = min(100.0, (cur / dur) * 100.0) if dur > 0 else 0.0
        time_txt = f"{_format_mmss(cur)} / {_format_mmss(dur)}" if dur > 0 else ("PLAYING" if playing else "IDLE")
        bw = w - 24.0
        fw = round((pct / 100.0) * bw, 1)
        svg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.0f} {h:.0f}" preserveAspectRatio="none">'
            f'<text x="12" y="27" fill="{txt}" font-family="Segoe UI, sans-serif" font-size="15" font-weight="700">{sym} {title}</text>'
            f'<text x="12" y="49" fill="{sub}" font-family="Segoe UI, sans-serif" font-size="11.5" font-weight="600">{artist}</text>'
            f'<text x="{w - 12:.0f}" y="49" text-anchor="end" fill="{accent}" font-family="Segoe UI, sans-serif" font-size="11.5" font-weight="700">{_xe(time_txt)}</text>'
            f'<rect x="12" y="68" width="{bw:.1f}" height="10" rx="5" fill="{track}"/>'
            + (f'<rect x="12" y="68" width="{fw:.1f}" height="10" rx="5" fill="{accent}"/>' if fw > 0.5 else "")
            + '</svg>'
        )
        return {"label": "", "image": "data:image/svg+xml;utf8," + _up.quote(svg, safe=""), "color": "", "col_span": span}

    if widget_id == "now_playing":
        snap = _read_media_snapshot(dev)
        display = str(params.get("display") or "thumb_title")
        art_uri = _fetch_thumbnail_data_uri(snap["thumbnail_url"]) if snap["thumbnail_url"] else ""
        title = snap["title"] or snap["current_app"] or "Nothing Casting"

        if display == "thumb_only":
            return {"label": "" if art_uri else title[:12], "image": art_uri}
        if display == "title_artist":
            sub = snap["artist"] or snap["current_app"] or dev["name"]
            return {"label": f"{title[:13]}\n{sub[:13]}", "image": art_uri}
        if display == "time_played":
            t_str = _format_mmss(snap["current_time"]) if snap["current_time"] > 0 else "0:00"
            return {"label": f"{t_str}\n{title[:12]}", "image": art_uri}
        if display == "time_left":
            rem = max(0.0, snap["duration"] - snap["current_time"]) if snap["duration"] > 0 else 0.0
            t_str = f"-{_format_mmss(rem)}" if snap["duration"] > 0 else "--:--"
            return {"label": f"{t_str}\n{title[:12]}", "image": art_uri}
        if display == "app_name":
            app_txt = snap["current_app"] or "Home"
            return {"label": f"{app_txt[:13]}\n{dev['name'][:11]}", "image": ""}
        # Default: thumb_title
        return {"label": title[:14], "image": art_uri}

    return {"label": dev["name"][:12]}


def on_widget_press(widget_id: str, params: dict, ctx: dict):
    dev_id = str(params.get("device") or "")
    if widget_id == "media_bar":
        try:
            span = max(2, min(5, int(params.get("span") or 3)))
        except (TypeError, ValueError):
            span = 3
        seg = ctx.get("segment")
        if isinstance(seg, int) and span >= 3:
            if seg == 0:
                execute("playback", {"device": dev_id, "command": "previous"}, ctx)
                return
            if seg >= span - 1:
                execute("playback", {"device": dev_id, "command": "next"}, ctx)
                return
        elif isinstance(seg, int) and span == 2 and seg == 1:
            execute("playback", {"device": dev_id, "command": "next"}, ctx)
            return
        execute("playback", {"device": dev_id, "command": "play_pause"}, ctx)
    elif widget_id in ("now_playing", "playback_key"):
        execute("playback", {"device": dev_id, "command": "play_pause"}, ctx)
    elif widget_id == "power_status":
        execute("power", {"device": dev_id, "mode": params.get("mode", "toggle")}, ctx)
    elif widget_id == "app_key":
        execute(
            "launch_app",
            {
                "device": dev_id,
                "app": params.get("app", "youtube"),
                "custom_package": params.get("custom_package", ""),
            },
            ctx,
        )
    elif widget_id == "volume_status":
        execute(
            "volume",
            {
                "device": dev_id,
                "mode": params.get("press_mode", "mute"),
                "amount": params.get("amount", 5),
            },
            ctx,
        )
