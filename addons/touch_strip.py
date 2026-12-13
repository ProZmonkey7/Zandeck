"""
Zandeck Add-On: Touch Strip Pro (touch_strip.py)
================================================
Wide multi-slot LCD Touch Strips for your Zandeck macro pad! Drop any Touch
Strip widget onto the left-most key of a row (e.g. Slot 1, 6, or 11) and
choose a width of 2, 3, 4, or 5 keys.

Features:
  - Audio Mixer Strip: Live Windows Master + pickable running app volume meters
    (Discord, Spotify, Browser, Games). Tap any segment to Mute/Unmute!
  - System Telemetry Strip: Side-by-side CPU, RAM, Disk, Network & Battery
    bars in one continuous full-height bar.
  - Clock & Status Banner: Wide digital clock, date, and live system summary.
  - Custom Touch Strip: Pick any combination of up to 5 gauges or running apps.
  - Works in Studio Editor, Web Pad Simulator, AND slices automatically
    across physical touchscreen tiles!
"""

import ctypes
import os
import subprocess
import sys
import threading
import time
import urllib.parse
from datetime import datetime
from xml.sax.saxutils import escape as _xml_escape

try:
    import psutil
except Exception:
    psutil = None


# CUSTOM 32x32 ADD-ON SVG ICONS
_SVG_STRIP = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<rect x="2" y="9" width="28" height="14" rx="3.5" fill="rgba(56,189,248,0.16)" '
    'stroke="#38bdf8" stroke-width="2"/>'
    '<rect x="5.5" y="17.5" width="6" height="2.4" rx="1.2" fill="#38bdf8"/>'
    '<rect x="13" y="17.5" width="6" height="2.4" rx="1.2" fill="#a855f7"/>'
    '<rect x="20.5" y="17.5" width="6" height="2.4" rx="1.2" fill="#f59e0b"/>'
    '<line x1="5.5" y1="13.5" x2="10.5" y2="13.5" stroke="#f3e5d8" stroke-width="1.8" stroke-linecap="round"/>'
    '<line x1="13" y1="13.5" x2="18" y2="13.5" stroke="#f3e5d8" stroke-width="1.8" stroke-linecap="round"/>'
    '<line x1="20.5" y1="13.5" x2="25.5" y2="13.5" stroke="#f3e5d8" stroke-width="1.8" stroke-linecap="round"/>'
    '</svg>'
)

_SVG_MIXER = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<rect x="3" y="6" width="26" height="20" rx="4" fill="rgba(168,85,247,0.16)" stroke="#a855f7" stroke-width="2"/>'
    '<line x1="9" y1="10" x2="9" y2="22" stroke="#94a3b8" stroke-width="2" stroke-linecap="round"/>'
    '<circle cx="9" cy="14" r="2.2" fill="#38bdf8"/>'
    '<line x1="16" y1="10" x2="16" y2="22" stroke="#94a3b8" stroke-width="2" stroke-linecap="round"/>'
    '<circle cx="16" cy="18" r="2.2" fill="#a855f7"/>'
    '<line x1="23" y1="10" x2="23" y2="22" stroke="#94a3b8" stroke-width="2" stroke-linecap="round"/>'
    '<circle cx="23" cy="13" r="2.2" fill="#22c55e"/>'
    '</svg>'
)

_SVG_GAUGE = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<rect x="3" y="7" width="26" height="18" rx="4" fill="rgba(34,197,94,0.15)" stroke="#22c55e" stroke-width="2"/>'
    '<path d="M8 20a8 8 0 0 1 16 0" fill="none" stroke="#94a3b8" stroke-width="2.2" stroke-linecap="round"/>'
    '<path d="M16 20l4.5-6" stroke="#22c55e" stroke-width="2.2" stroke-linecap="round"/>'
    '<circle cx="16" cy="20" r="2" fill="#f3e5d8"/>'
    '</svg>'
)

_SPAN_OPTIONS = [
    {"value": "2", "label": "2 Keys Wide"},
    {"value": "3", "label": "3 Keys Wide"},
    {"value": "4", "label": "4 Keys Wide"},
    {"value": "5", "label": "5 Keys Wide (Full Row)"},
]

_ACCENT_OPTIONS = [
    {"value": "auto", "label": "Follow App Theme (Default)"},
    {"value": "cyber", "label": "Cyber Cyan / White"},
    {"value": "crimson", "label": "Zandeck Crimson"},
    {"value": "emerald", "label": "Matrix Emerald"},
    {"value": "amber", "label": "Studio Amber"},
    {"value": "purple", "label": "Synthwave Violet"},
]

_TAP_MODE_OPTIONS = [
    {"value": "mute", "label": "Toggle Mute (Default)"},
    {"value": "cycle", "label": "Cycle Volume (100% / 50% / 20% / Mute)"},
    {"value": "step_down", "label": "Step Down -15% (Wraps to 100%)"},
]

_METRIC_OPTIONS = [
    {"value": "master_vol", "label": "Master Volume"},
    {"value": "mic_vol", "label": "Microphone Volume / Mute"},
    {"value": "app_1", "label": "Active App #1 Volume"},
    {"value": "app_2", "label": "Active App #2 Volume"},
    {"value": "app_3", "label": "Active App #3 Volume"},
    {"value": "cpu", "label": "CPU Usage %"},
    {"value": "gpu", "label": "GPU Usage %"},
    {"value": "ram", "label": "RAM Usage %"},
    {"value": "disk", "label": "Disk C: Usage %"},
    {"value": "net", "label": "Network Speed"},
    {"value": "battery", "label": "Battery / Power"},
    {"value": "uptime", "label": "System Uptime"},
    {"value": "clock", "label": "Clock & Date"},
]


# Add-on manifest
ADDON = {
    "id": "touch_strip",
    "name": "Touch Strip Pro",
    "version": "1.0.0",
    "author": "Zandeck",
    "description": (
        "Multi-slot wide display strips spanning 2–5 keys across a row. "
        "Live Windows audio mixer bars, system telemetry gauges, clock banners, and custom strips — "
        "tap any segment to interact!"
    ),
    "color": "#38bdf8",
    "icons": {
        "strip": _SVG_STRIP,
        "mixer": _SVG_MIXER,
        "gauge": _SVG_GAUGE,
    },
    "setup": [
        {
            "id": "running_apps",
            "title": "Running Audio Apps",
            "description": "Scan currently open Windows audio apps so you can pick any of them by name in Custom Touch Strip or Strip Channel Step.",
            "fields": [],
            "buttons": [
                {"id": "refresh_apps", "label": "Refresh Running Apps", "variant": "primary"},
            ],
        }
    ],
    "actions": [
        {
            "id": "strip_vol_step",
            "label": "Channel Vol Step",
            "description": "Optional single-key helper: Volume Up, Down, or Mute for Master or one running app (if you want dedicated +/- buttons under a strip).",
            "icon": "mixer",
            "repeatable": True,
            "fields": [
                {
                    "name": "target",
                    "label": "Audio Channel",
                    "type": "dynamic_select",
                    "source": "audio_channels",
                    "default": "master",
                },
                {
                    "name": "mode",
                    "label": "Action",
                    "type": "select",
                    "default": "up",
                    "options": [
                        {"value": "up", "label": "Volume Up"},
                        {"value": "down", "label": "Volume Down"},
                        {"value": "mute", "label": "Toggle Mute"},
                    ],
                },
                {
                    "name": "step",
                    "label": "Step %",
                    "type": "number",
                    "default": 5,
                    "min": 1,
                    "max": 25,
                },
            ],
        },
    ],
    "widgets": [
        {
            "id": "audio_mixer_strip",
            "label": "Audio Mixer Strip",
            "description": "Wide audio bar showing Master + your chosen running Windows app volumes. Tap any segment to Mute/Unmute!",
            "icon": "mixer",
            "interval": 2,
            "fields": [
                {
                    "name": "span",
                    "label": "Strip Width",
                    "type": "select",
                    "default": "4",
                    "options": _SPAN_OPTIONS,
                },
                {
                    "name": "accent",
                    "label": "Color Style",
                    "type": "select",
                    "default": "auto",
                    "options": _ACCENT_OPTIONS,
                },
                {
                    "name": "tap_mode",
                    "label": "Tap Action",
                    "type": "select",
                    "default": "mute",
                    "options": _TAP_MODE_OPTIONS,
                },
                {"name": "ch_1", "label": "Channel 1", "type": "dynamic_select", "source": "mixer_channels", "default": "master"},
                {"name": "ch_2", "label": "Channel 2", "type": "dynamic_select", "source": "mixer_channels", "default": "auto"},
                {"name": "ch_3", "label": "Channel 3", "type": "dynamic_select", "source": "mixer_channels", "default": "auto"},
                {"name": "ch_4", "label": "Channel 4", "type": "dynamic_select", "source": "mixer_channels", "default": "auto"},
                {"name": "ch_5", "label": "Channel 5", "type": "dynamic_select", "source": "mixer_channels", "default": "auto"},
            ],
        },
        {
            "id": "media_strip",
            "label": "Media Control Bar",
            "description": "Wide Windows media bar (Prev / Play-Pause / Next / Vol- / Vol+). Tap any segment directly.",
            "icon": "strip",
            "interval": 3,
            "fields": [
                {
                    "name": "span",
                    "label": "Strip Width",
                    "type": "select",
                    "default": "4",
                    "options": [
                        {"value": "3", "label": "3 Keys (Prev / Play / Next)"},
                        {"value": "4", "label": "4 Keys (Prev / Play / Next / Mute)"},
                        {"value": "5", "label": "5 Keys (Prev / Play / Next / Vol- / Vol+)"},
                    ],
                },
                {
                    "name": "accent",
                    "label": "Color Style",
                    "type": "select",
                    "default": "auto",
                    "options": _ACCENT_OPTIONS,
                },
            ],
        },
        {
            "id": "telemetry_strip",
            "label": "System Telemetry Strip",
            "description": "Wide hardware monitor showing CPU, RAM, Disk, Net & Battery bars side-by-side.",
            "icon": "gauge",
            "interval": 2,
            "fields": [
                {
                    "name": "span",
                    "label": "Strip Width",
                    "type": "select",
                    "default": "4",
                    "options": _SPAN_OPTIONS,
                },
                {
                    "name": "accent",
                    "label": "Color Style",
                    "type": "select",
                    "default": "auto",
                    "options": _ACCENT_OPTIONS,
                },
            ],
        },
        {
            "id": "status_banner",
            "label": "Clock & Status Banner",
            "description": "Wide panoramic digital clock, date, and live Master Volume + CPU/RAM summary.",
            "icon": "strip",
            "interval": 2,
            "fields": [
                {
                    "name": "span",
                    "label": "Strip Width",
                    "type": "select",
                    "default": "4",
                    "options": _SPAN_OPTIONS,
                },
                {
                    "name": "accent",
                    "label": "Color Style",
                    "type": "select",
                    "default": "auto",
                    "options": _ACCENT_OPTIONS,
                },
                {
                    "name": "use_24h",
                    "label": "24-Hour Clock",
                    "type": "checkbox",
                    "default": False,
                },
            ],
        },
        {
            "id": "custom_strip",
            "label": "Custom Touch Strip",
            "description": "Build your own 2–5 segment Touch Strip by picking any running app or system gauge.",
            "icon": "strip",
            "interval": 2,
            "fields": [
                {
                    "name": "span",
                    "label": "Strip Width",
                    "type": "select",
                    "default": "4",
                    "options": _SPAN_OPTIONS,
                },
                {
                    "name": "accent",
                    "label": "Color Style",
                    "type": "select",
                    "default": "auto",
                    "options": _ACCENT_OPTIONS,
                },
                {
                    "name": "tap_mode",
                    "label": "Audio Tap Action",
                    "type": "select",
                    "default": "mute",
                    "options": _TAP_MODE_OPTIONS,
                },
                {"name": "seg_1", "label": "Segment 1", "type": "dynamic_select", "source": "strip_metrics", "default": "master_vol"},
                {"name": "seg_2", "label": "Segment 2", "type": "dynamic_select", "source": "strip_metrics", "default": "app_1"},
                {"name": "seg_3", "label": "Segment 3", "type": "dynamic_select", "source": "strip_metrics", "default": "cpu"},
                {"name": "seg_4", "label": "Segment 4", "type": "dynamic_select", "source": "strip_metrics", "default": "ram"},
                {"name": "seg_5", "label": "Segment 5", "type": "dynamic_select", "source": "strip_metrics", "default": "clock"},
            ],
        },
    ],
    "example_boards": [
        {
            "id": "touch_strip_studio",
            "name": "Touch Strip Control Center",
            "description": "4-key live Audio Mixer, Media Deck, and System Telemetry touchbars with quick master volume keys.",
            "slots": {
                "1": {"label": "Audio Mixer", "type": "addon_widget", "color": "", "col_span": 4, "data": {"addon_id": "touch_strip", "widget_id": "audio_mixer_strip", "params": {"span": "4", "accent": "auto", "tap_mode": "mute", "ch_1": "master", "ch_2": "auto", "ch_3": "auto", "ch_4": "auto"}}},
                "5": {"label": "Mute All", "type": "addon", "color": "#991b1b", "icon": "vol_mute", "data": {"addon_id": "touch_strip", "action_id": "strip_vol_step", "params": {"target": "master", "mode": "mute", "step": 5}}},
                "6": {"label": "Media Bar", "type": "addon_widget", "color": "", "col_span": 4, "data": {"addon_id": "touch_strip", "widget_id": "media_strip", "params": {"span": "4", "accent": "auto"}}},
                "10": {"label": "Vol +5%", "type": "addon", "color": "", "icon": "vol_up", "data": {"addon_id": "touch_strip", "action_id": "strip_vol_step", "params": {"target": "master", "mode": "up", "step": 5}}},
                "11": {"label": "Telemetry", "type": "addon_widget", "color": "", "col_span": 4, "data": {"addon_id": "touch_strip", "widget_id": "telemetry_strip", "params": {"span": "4", "accent": "auto"}}},
                "15": {"label": "Vol -5%", "type": "addon", "color": "", "icon": "vol_down", "data": {"addon_id": "touch_strip", "action_id": "strip_vol_step", "params": {"target": "master", "mode": "down", "step": 5}}},
            },
        },
    ],
}


# Internal state & windows audio helpers
_LOCK = threading.RLock()
_NET_PREV = {"sent": 0, "recv": 0, "ts": 0.0}
_GPU_CACHE = {"val": 0.0, "ts": 0.0, "ok": False}
_LAST_MIXER_CHANNELS: dict[str, list[dict]] = {}  # slot_id -> list of channel descriptors

_PALETTES = {
    "cyber":   {"bar": "#e2e8f0", "accent": "#38bdf8", "muted": "#ef4444", "bg": "#090a0f", "track": "#272a36", "text": "#f8fafc", "sub": "#cbd5e1", "border": "rgba(255,255,255,0.16)", "divider": "rgba(255,255,255,0.10)"},
    "crimson": {"bar": "#f8fafc", "accent": "#ef4444", "muted": "#ef4444", "bg": "#110b09", "track": "#2c1e1a", "text": "#f8fafc", "sub": "#cbd5e1", "border": "rgba(255,255,255,0.16)", "divider": "rgba(255,255,255,0.10)"},
    "emerald": {"bar": "#f0fdf4", "accent": "#22c55e", "muted": "#ef4444", "bg": "#08110c", "track": "#1a2e22", "text": "#ecfdf5", "sub": "#a7f3d0", "border": "rgba(255,255,255,0.16)", "divider": "rgba(255,255,255,0.10)"},
    "amber":   {"bar": "#fffbeb", "accent": "#f59e0b", "muted": "#ef4444", "bg": "#120e08", "track": "#2d2417", "text": "#fef3c7", "sub": "#fde68a", "border": "rgba(255,255,255,0.16)", "divider": "rgba(255,255,255,0.10)"},
    "purple":  {"bar": "#faf5ff", "accent": "#a855f7", "muted": "#ef4444", "bg": "#0e0914", "track": "#281d36", "text": "#f3e8ff", "sub": "#d8b4fe", "border": "rgba(255,255,255,0.16)", "divider": "rgba(255,255,255,0.10)"},
}


def _resolve_palette(palette_key: str, ctx: dict | None = None) -> dict:
    if palette_key and palette_key != "auto" and palette_key in _PALETTES:
        return _PALETTES[palette_key]
    theme = (ctx or {}).get("theme")
    if isinstance(theme, dict) and theme.get("bg") and theme.get("accent"):
        return {
            "bar": theme.get("accent", "#38bdf8"),
            "accent": theme.get("accent", "#38bdf8"),
            "muted": "#ef4444",
            "bg": theme.get("surface", theme.get("panel", theme.get("bg", "#120c09"))),
            "track": theme.get("border", "#31313b"),
            "text": theme.get("text", "#f8fafc"),
            "sub": theme.get("muted", "#cbd5e1"),
            "border": theme.get("border", "rgba(255,255,255,0.16)"),
            "divider": theme.get("border", "rgba(255,255,255,0.14)"),
        }
    return _PALETTES["cyber"]


_COM_TLS = threading.local()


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


class _ComGuard:
    # COM stays initialised for the life of the thread; uninitialising while
    # pycaw pointers are still alive causes access violations on Release().
    def __enter__(self):
        if sys.platform == "win32" and not getattr(_COM_TLS, "ready", False):
            try:
                import comtypes
                comtypes.CoInitialize()
            except Exception:
                pass
            _COM_TLS.ready = True
        return self

    def __exit__(self, *exc):
        return False


def _friendly_app_name(exe_name: str) -> str:
    base = os.path.splitext(os.path.basename(exe_name or ""))[0]
    if not base:
        return "App"
    pretty = {
        "discord": "Discord",
        "spotify": "Spotify",
        "chrome": "Chrome",
        "msedge": "Edge",
        "firefox": "Firefox",
        "brave": "Brave",
        "opera": "Opera",
        "obs64": "OBS",
        "vlc": "VLC",
        "steamwebhelper": "Steam",
        "javaw": "Minecraft",
    }
    return pretty.get(base.lower(), base[:12].title())


_IGNORED_AUDIO_EXES = {
    "system",
    "audiodg.exe",
    "svchost.exe",
    "explorer.exe",
    "shellexperiencehost.exe",
    "searchhost.exe",
    "runtimebroker.exe",
    "qtwebengineprocess.exe",
    "wallpaper32.exe",
    "wallpaper64.exe",
    "webwallpaper32.exe",
    "ui32.exe",
    "zandeck.exe",
    "streamdock.exe",
    "streamdeck.exe",
}

_IGNORED_AUDIO_SUBSTRINGS = (
    "wallpaper",
    "streamdock",
    "streamdeck",
    "zandeck",
)


def _is_ignored_audio_exe(exe_lower: str) -> bool:
    if exe_lower in _IGNORED_AUDIO_EXES:
        return True
    return any(tok in exe_lower for tok in _IGNORED_AUDIO_SUBSTRINGS)


def _get_windows_audio_state() -> tuple[dict, list[dict]]:
    """Return (master_info, app_sessions_list) safely using pycaw on Windows."""
    master = {"id": "master", "title": "Master", "pct": 0, "muted": False, "icon": "speaker", "available": False}
    apps: list[dict] = []
    if sys.platform != "win32":
        return master, apps
    try:
        import comtypes
        from ctypes import cast, POINTER
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume, ISimpleAudioVolume

        with _ComGuard():
            # Master endpoint
            try:
                spk = AudioUtilities.GetSpeakers()
                ep = _endpoint_volume(spk)
                master["pct"] = max(0, min(100, int(round(ep.GetMasterVolumeLevelScalar() * 100))))
                master["muted"] = bool(ep.GetMute())
                master["available"] = True
            except Exception:
                pass

            # Per-app audio sessions (deduplicated by exe name, excluding background/utility apps)
            seen: dict[str, dict] = {}
            try:
                for sess in AudioUtilities.GetAllSessions():
                    proc = sess.Process
                    if not proc:
                        continue
                    try:
                        exe = proc.name()
                    except Exception:
                        continue
                    if not exe:
                        continue
                    key = exe.lower()
                    if _is_ignored_audio_exe(key):
                        continue
                    try:
                        vol = sess._ctl.QueryInterface(ISimpleAudioVolume)
                        pct = max(0, min(100, int(round(vol.GetMasterVolume() * 100))))
                        muted = bool(vol.GetMute())
                    except Exception:
                        continue
                    icon = "mic" if "discord" in key or "teams" in key or "zoom" in key else (
                        "music" if "spotify" in key or "music" in key or "vlc" in key else "headphones"
                    )
                    if key not in seen:
                        seen[key] = {
                            "id": key,
                            "title": _friendly_app_name(exe),
                            "pct": pct,
                            "muted": muted,
                            "icon": icon,
                        }
            except Exception:
                pass
            apps = list(seen.values())
    except Exception:
        pass
    return master, apps


def _get_mic_state() -> dict:
    mic = {"id": "mic", "title": "Mic", "pct": 0, "muted": False, "icon": "mic", "available": False}
    if sys.platform != "win32":
        return mic
    try:
        import comtypes
        from ctypes import cast, POINTER
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

        with _ComGuard():
            dev = AudioUtilities.GetMicrophone()
            if dev:
                ep = _endpoint_volume(dev)
                mic["pct"] = max(0, min(100, int(round(ep.GetMasterVolumeLevelScalar() * 100))))
                mic["muted"] = bool(ep.GetMute())
                mic["available"] = True
    except Exception:
        pass
    return mic


def _get_gpu_percent() -> float:
    now = time.time()
    with _LOCK:
        if now < _GPU_CACHE["ts"]:
            return _GPU_CACHE["val"]
    val = 0.0
    next_ts = now + 4.0
    try:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        res = subprocess.run(
            ["nvidia-smi", "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=1.5,
            creationflags=flags,
        )
        if res.returncode == 0 and res.stdout.strip():
            val = float(res.stdout.strip().splitlines()[0].strip())
    except FileNotFoundError:
        next_ts = now + 300.0
    except Exception:
        pass
    with _LOCK:
        _GPU_CACHE["val"] = max(0.0, min(100.0, val))
        _GPU_CACHE["ts"] = next_ts
    return _GPU_CACHE["val"]


def _send_media_vk(vk_code: int):
    if sys.platform != "win32":
        return
    try:
        user32 = ctypes.windll.user32
        user32.keybd_event(vk_code, 0, 0, 0)
        user32.keybd_event(vk_code, 0, 0x0002, 0)
    except Exception:
        pass


def _apply_endpoint_mode(ep, mode: str, delta: float):
    if mode == "mute":
        ep.SetMute(0 if ep.GetMute() else 1, None)
    elif mode == "up":
        ep.SetMute(0, None)
        ep.SetMasterVolumeLevelScalar(min(1.0, ep.GetMasterVolumeLevelScalar() + delta), None)
    elif mode == "down":
        ep.SetMasterVolumeLevelScalar(max(0.0, ep.GetMasterVolumeLevelScalar() - delta), None)
    elif mode == "cycle":
        cur = int(round(ep.GetMasterVolumeLevelScalar() * 100))
        muted = bool(ep.GetMute())
        if muted or cur <= 5:
            ep.SetMute(0, None)
            ep.SetMasterVolumeLevelScalar(1.0, None)
        elif cur > 65:
            ep.SetMasterVolumeLevelScalar(0.50, None)
        elif cur > 30:
            ep.SetMasterVolumeLevelScalar(0.20, None)
        else:
            ep.SetMute(1, None)
    elif mode == "step_down":
        cur = ep.GetMasterVolumeLevelScalar()
        if bool(ep.GetMute()) or cur <= 0.05:
            ep.SetMute(0, None)
            ep.SetMasterVolumeLevelScalar(1.0, None)
        else:
            ep.SetMasterVolumeLevelScalar(max(0.0, cur - 0.15), None)


def _apply_session_mode(vol, mode: str, delta: float):
    if mode == "mute":
        vol.SetMute(0 if vol.GetMute() else 1, None)
    elif mode == "up":
        vol.SetMute(0, None)
        vol.SetMasterVolume(min(1.0, vol.GetMasterVolume() + delta), None)
    elif mode == "down":
        vol.SetMasterVolume(max(0.0, vol.GetMasterVolume() - delta), None)
    elif mode == "cycle":
        cur = int(round(vol.GetMasterVolume() * 100))
        muted = bool(vol.GetMute())
        if muted or cur <= 5:
            vol.SetMute(0, None)
            vol.SetMasterVolume(1.0, None)
        elif cur > 65:
            vol.SetMasterVolume(0.50, None)
        elif cur > 30:
            vol.SetMasterVolume(0.20, None)
        else:
            vol.SetMute(1, None)
    elif mode == "step_down":
        cur = vol.GetMasterVolume()
        if bool(vol.GetMute()) or cur <= 0.05:
            vol.SetMute(0, None)
            vol.SetMasterVolume(1.0, None)
        else:
            vol.SetMasterVolume(max(0.0, cur - 0.15), None)


def _adjust_channel(target: str, mode: str = "mute", step: int = 5):
    if sys.platform != "win32":
        return
    tgt = str(target or "master").strip().lower()
    delta = max(1, min(25, int(step or 5))) / 100.0
    try:
        import comtypes
        from ctypes import cast, POINTER
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume, ISimpleAudioVolume

        with _ComGuard():
            if tgt == "master":
                spk = AudioUtilities.GetSpeakers()
                ep = _endpoint_volume(spk)
                _apply_endpoint_mode(ep, mode, delta)
                return

            if tgt == "mic":
                dev = AudioUtilities.GetMicrophone()
                if dev:
                    ep = _endpoint_volume(dev)
                    _apply_endpoint_mode(ep, mode, delta)
                return

            for sess in AudioUtilities.GetAllSessions():
                proc = sess.Process
                if not proc:
                    continue
                try:
                    pname = proc.name().lower()
                except Exception:
                    continue
                if pname != tgt and os.path.splitext(pname)[0] != tgt:
                    continue
                vol = sess._ctl.QueryInterface(ISimpleAudioVolume)
                _apply_session_mode(vol, mode, delta)
    except Exception:
        pass


# Touch strip full-bleed SVG renderer
def _mini_icon_svg(kind: str, x: float, y: float, col: str, scale: float = 1.3) -> str:
    """Crisp vector icon positioned at (x, y) inside the Touch Strip."""
    tf = f"translate({x:.1f},{y:.1f}) scale({scale:.2f})"
    if kind == "speaker":
        return (
            f'<g transform="{tf}">'
            f'<path d="M2 6h3.5L10 2.5v13L5.5 12H2z" fill="none" stroke="{col}" stroke-width="1.7" stroke-linejoin="round"/>'
            f'<path d="M13 6a4 4 0 0 1 0 6M15.3 3.8a7.2 7.2 0 0 1 0 10.4" fill="none" stroke="{col}" stroke-width="1.6" stroke-linecap="round"/>'
            '</g>'
        )
    if kind == "muted":
        return (
            f'<g transform="{tf}">'
            f'<path d="M2 6h3.5L10 2.5v13L5.5 12H2z" fill="none" stroke="{col}" stroke-width="1.7" stroke-linejoin="round"/>'
            f'<path d="M13 6l5 6M18 6l-5 6" stroke="{col}" stroke-width="1.9" stroke-linecap="round"/>'
            '</g>'
        )
    if kind == "mic":
        return (
            f'<g transform="{tf}">'
            f'<rect x="6" y="2" width="6" height="9" rx="3" fill="none" stroke="{col}" stroke-width="1.7"/>'
            f'<path d="M3.5 8.5a5.5 5.5 0 0 0 11 0M9 14v3M6 17h6" fill="none" stroke="{col}" stroke-width="1.6" stroke-linecap="round"/>'
            '</g>'
        )
    if kind == "headphones":
        return (
            f'<g transform="{tf}">'
            f'<path d="M3 11v-1a6 6 0 0 1 12 0v1" fill="none" stroke="{col}" stroke-width="1.7"/>'
            f'<rect x="2" y="10" width="3.5" height="6" rx="1.5" fill="none" stroke="{col}" stroke-width="1.6"/>'
            f'<rect x="12.5" y="10" width="3.5" height="6" rx="1.5" fill="none" stroke="{col}" stroke-width="1.6"/>'
            '</g>'
        )
    if kind == "music":
        return (
            f'<g transform="{tf}">'
            f'<path d="M7 14V4l9-1.8V12" fill="none" stroke="{col}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/>'
            f'<circle cx="5" cy="14" r="2.2" fill="none" stroke="{col}" stroke-width="1.6"/>'
            f'<circle cx="14" cy="12" r="2.2" fill="none" stroke="{col}" stroke-width="1.6"/>'
            '</g>'
        )
    if kind == "cpu":
        return (
            f'<g transform="{tf}">'
            f'<rect x="4" y="4" width="10" height="10" rx="2" fill="none" stroke="{col}" stroke-width="1.7"/>'
            f'<rect x="7" y="7" width="4" height="4" rx="0.8" fill="{col}"/>'
            f'<path d="M7 1v3M11 1v3M7 14v3M11 14v3M1 7h3M1 11h3M14 7h3M14 11h3" stroke="{col}" stroke-width="1.5" stroke-linecap="round"/>'
            '</g>'
        )
    if kind == "ram":
        return (
            f'<g transform="{tf}">'
            f'<rect x="2" y="5" width="14" height="8" rx="1.8" fill="none" stroke="{col}" stroke-width="1.7"/>'
            f'<rect x="4.5" y="7.5" width="2.5" height="3" fill="{col}"/>'
            f'<rect x="8.5" y="7.5" width="2.5" height="3" fill="{col}"/>'
            f'<path d="M5 13v3M9 13v3M13 13v3" stroke="{col}" stroke-width="1.6" stroke-linecap="round"/>'
            '</g>'
        )
    if kind == "disk":
        return (
            f'<g transform="{tf}">'
            f'<rect x="3" y="3" width="12" height="12" rx="2.5" fill="none" stroke="{col}" stroke-width="1.7"/>'
            f'<line x1="3" y1="11" x2="15" y2="11" stroke="{col}" stroke-width="1.5"/>'
            f'<circle cx="12" cy="13" r="1" fill="{col}"/>'
            '</g>'
        )
    if kind == "net":
        return (
            f'<g transform="{tf}">'
            f'<path d="M6 3v12M3 6l3-3 3 3M12 15V3M9 12l3 3 3-3" fill="none" stroke="{col}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/>'
            '</g>'
        )
    if kind == "battery":
        return (
            f'<g transform="{tf}">'
            f'<rect x="2" y="5" width="13" height="8" rx="1.8" fill="none" stroke="{col}" stroke-width="1.7"/>'
            f'<rect x="15.5" y="7.2" width="1.8" height="3.6" rx="0.6" fill="{col}"/>'
            f'<rect x="4" y="7" width="7" height="4" rx="0.8" fill="{col}"/>'
            '</g>'
        )
    # clock
    return (
        f'<g transform="{tf}">'
        f'<circle cx="9" cy="9" r="7" fill="none" stroke="{col}" stroke-width="1.7"/>'
        f'<path d="M9 5v4l3 2" fill="none" stroke="{col}" stroke-width="1.7" stroke-linecap="round"/>'
        '</g>'
    )


def _strip_bg_rect(total_w: float, h: float, pal: dict, palette_key: str) -> str:
    """Leave Touch Bar background transparent so Studio/Pad glass, wallpaper, key color & bezel show through."""
    return ""


def _render_strip_svg(segments: list[dict], span: int, palette_key: str = "auto", ctx: dict | None = None) -> str:
    pal = _resolve_palette(palette_key, ctx)
    seg_w = 86.0
    eff_span = max(1, min(5, int(span)))
    total_w = seg_w * eff_span
    h = 94.0

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total_w:.0f} {h:.0f}" preserveAspectRatio="none">',
        _strip_bg_rect(total_w, h, pal, palette_key),
    ]

    for idx, seg in enumerate(segments[:span]):
        x0 = idx * seg_w
        if idx > 0:
            parts.append(
                f'<line x1="{x0:.1f}" y1="12" x2="{x0:.1f}" y2="{h - 12:.1f}" '
                f'stroke="{pal["divider"]}" stroke-width="1"/>'
            )

        title = _xml_escape(str(seg.get("title") or "")[:11])
        val_txt = _xml_escape(str(seg.get("value_text") or "")[:8])
        pct = max(0.0, min(100.0, float(seg.get("pct") or 0.0)))
        muted = bool(seg.get("muted", False))
        icon_kind = "muted" if muted else str(seg.get("icon") or "speaker")
        bar_col = pal["muted"] if muted else (seg.get("bar_color") or pal["bar"])
        icon_col = pal["muted"] if muted else pal["text"]
        val_col = pal["muted"] if muted else pal["text"]

        parts.append(
            f'<text x="{x0 + 7:.1f}" y="22" fill="{pal["sub"]}" font-family="Segoe UI, sans-serif" '
            f'font-size="12" font-weight="700">{title}</text>'
        )
        parts.append(_mini_icon_svg(icon_kind, x0 + 6, 35, icon_col, scale=1.15))
        val_size = "15" if len(val_txt) >= 6 else ("17" if len(val_txt) >= 5 else "19.5")
        parts.append(
            f'<text x="{x0 + seg_w - 7:.1f}" y="53" text-anchor="end" fill="{val_col}" '
            f'font-family="Segoe UI, sans-serif" font-size="{val_size}" font-weight="800">{val_txt}</text>'
        )
        bar_x = x0 + 7.0
        bar_w = seg_w - 14.0
        fill_w = max(0.0, round((pct / 100.0) * bar_w, 1))
        parts.append(
            f'<rect x="{bar_x:.1f}" y="72" width="{bar_w:.1f}" height="10" rx="5" fill="{pal["track"]}"/>'
        )
        if fill_w > 0.5:
            parts.append(
                f'<rect x="{bar_x:.1f}" y="72" width="{fill_w:.1f}" height="10" rx="5" fill="{bar_col}"/>'
            )

    parts.append("</svg>")
    svg = "".join(parts)
    return "data:image/svg+xml;utf8," + urllib.parse.quote(svg, safe="")


def _render_media_strip_svg(span: int, vol_pct: int, muted: bool, palette_key: str = "auto", ctx: dict | None = None) -> str:
    pal = _resolve_palette(palette_key, ctx)
    seg_w = 86.0
    eff_span = max(1, min(5, int(span)))
    total_w = seg_w * eff_span
    h = 94.0
    if eff_span == 1:
        btns = [("Play/Pause", "Play", pal["accent"])]
    elif eff_span == 2:
        btns = [
            ("Play/Pause", "Play", pal["accent"]),
            ("Next", ">|", pal["sub"]),
        ]
    else:
        btns = [
            ("Prev", "|<", pal["sub"]),
            ("Play/Pause", "Play", pal["accent"]),
            ("Next", ">|", pal["sub"]),
        ]
        if eff_span == 4:
            btns.append(("Mute" if not muted else "MUTED", f"{vol_pct}%", pal["muted"] if muted else pal["bar"]))
        elif eff_span >= 5:
            btns.append(("Vol -", f"{vol_pct}%", pal["bar"]))
            btns.append(("Vol +", "+", pal["accent"]))

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total_w:.0f} {h:.0f}" preserveAspectRatio="none">',
        _strip_bg_rect(total_w, h, pal, palette_key),
    ]
    for idx, (lbl, glyph, col) in enumerate(btns[:eff_span]):
        x0 = idx * seg_w
        cx = x0 + seg_w / 2.0
        if idx > 0:
            parts.append(f'<line x1="{x0:.1f}" y1="12" x2="{x0:.1f}" y2="{h - 12:.1f}" stroke="{pal["divider"]}" stroke-width="1"/>')
        parts.append(f'<text x="{cx:.1f}" y="24" text-anchor="middle" fill="{pal["sub"]}" font-family="Segoe UI, sans-serif" font-size="11.5" font-weight="700">{_xml_escape(lbl)}</text>')
        parts.append(f'<text x="{cx:.1f}" y="64" text-anchor="middle" fill="{col}" font-family="Segoe UI, sans-serif" font-size="21" font-weight="800">{_xml_escape(glyph)}</text>')
    parts.append("</svg>")
    return "data:image/svg+xml;utf8," + urllib.parse.quote("".join(parts), safe="")


def _render_banner_svg(time_str: str, date_str: str, right_items: list[tuple[str, str, float]], span: int, palette_key: str, ctx: dict | None = None) -> str:
    pal = _resolve_palette(palette_key, ctx)
    seg_w = 86.0
    eff_span = max(1, min(5, int(span)))
    total_w = seg_w * eff_span
    h = 94.0

    # Align clock & each stat strictly inside its own 86px tile so no text or bar crosses an 8px physical gap
    time_parts = time_str.split()
    main_time = time_parts[0] if time_parts else time_str
    ampm = time_parts[1] if len(time_parts) > 1 else ""
    date_parts = [p.strip() for p in date_str.split(",", 1)]
    day_name = date_parts[0][:9] if date_parts else date_str[:9]
    md_str = date_parts[1][:8] if len(date_parts) > 1 else ""

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total_w:.0f} {h:.0f}" preserveAspectRatio="none">',
        _strip_bg_rect(total_w, h, pal, palette_key),
        f'<text x="43" y="48" text-anchor="middle" fill="{pal["text"]}" font-family="Segoe UI, sans-serif" font-size="25" font-weight="800">{_xml_escape(main_time)}</text>',
        f'<text x="43" y="74" text-anchor="middle" fill="{pal["accent"]}" font-family="Segoe UI, sans-serif" font-size="11.5" font-weight="700">{_xml_escape(day_name)}</text>',
    ]
    if eff_span >= 2:
        parts.append(f'<text x="129" y="48" text-anchor="middle" fill="{pal["text"]}" font-family="Segoe UI, sans-serif" font-size="22" font-weight="800">{_xml_escape(ampm or md_str)}</text>')
        parts.append(f'<text x="129" y="74" text-anchor="middle" fill="{pal["sub"]}" font-family="Segoe UI, sans-serif" font-size="12" font-weight="700">{_xml_escape(md_str if ampm else "")}</text>')

    if eff_span >= 3 and right_items:
        for idx, (lbl, val, pct) in enumerate(right_items[: eff_span - 2]):
            x0 = (idx + 2) * seg_w
            parts.append(
                f'<line x1="{x0:.1f}" y1="12" x2="{x0:.1f}" y2="{h - 12:.1f}" stroke="{pal["divider"]}" stroke-width="1"/>'
            )
            parts.append(
                f'<text x="{x0 + 7:.1f}" y="22" fill="{pal["sub"]}" font-family="Segoe UI, sans-serif" font-size="12" font-weight="700">{_xml_escape(lbl)}</text>'
            )
            parts.append(
                f'<text x="{x0 + seg_w - 7:.1f}" y="53" text-anchor="end" fill="{pal["text"]}" font-family="Segoe UI, sans-serif" font-size="19.5" font-weight="800">{_xml_escape(val)}</text>'
            )
            bw = seg_w - 14.0
            fw = round((max(0.0, min(100.0, pct)) / 100.0) * bw, 1)
            parts.append(f'<rect x="{x0 + 7:.1f}" y="72" width="{bw:.1f}" height="10" rx="5" fill="{pal["track"]}"/>')
            if fw > 0.5:
                parts.append(f'<rect x="{x0 + 7:.1f}" y="72" width="{fw:.1f}" height="10" rx="5" fill="{pal["accent"]}"/>')

    parts.append("</svg>")
    svg = "".join(parts)
    return "data:image/svg+xml;utf8," + urllib.parse.quote(svg, safe="")


def _clamp_span(raw_span, slot_id: str) -> int:
    try:
        req = max(2, min(5, int(raw_span or 4)))
    except (TypeError, ValueError):
        req = 4
    try:
        sid = int(slot_id)
        if 1 <= sid <= 15:
            max_row_span = 5 - ((sid - 1) % 5)
            return max(1, min(req, max_row_span))
    except (TypeError, ValueError):
        pass
    return req


def _metric_segment(kind: str, master: dict, apps: list[dict]) -> dict:
    if kind == "master_vol":
        return {
            "id": "master",
            "title": "Master",
            "value_text": "MUTED" if master["muted"] else f"{master['pct']}%",
            "pct": 0 if master["muted"] else master["pct"],
            "muted": master["muted"],
            "icon": "speaker",
        }
    if kind == "mic_vol":
        mic = _get_mic_state()
        return {
            "id": "mic",
            "title": "Mic",
            "value_text": "MUTED" if mic["muted"] else f"{mic['pct']}%",
            "pct": 0 if mic["muted"] else mic["pct"],
            "muted": mic["muted"],
            "icon": "mic",
        }
    if kind.startswith("app_exe:"):
        exe_key = kind[len("app_exe:"):].strip().lower()
        for a in apps:
            if a["id"] == exe_key or os.path.splitext(a["id"])[0] == os.path.splitext(exe_key)[0]:
                return {
                    "id": a["id"],
                    "title": a["title"],
                    "value_text": "MUTED" if a["muted"] else f"{a['pct']}%",
                    "pct": 0 if a["muted"] else a["pct"],
                    "muted": a["muted"],
                    "icon": a["icon"],
                }
        return {
            "id": exe_key,
            "title": _friendly_app_name(exe_key),
            "value_text": "Closed",
            "pct": 0,
            "muted": False,
            "icon": "headphones",
        }
    if kind.startswith("app_"):
        try:
            idx = int(kind.split("_")[1]) - 1
        except (IndexError, ValueError):
            idx = 0
        if 0 <= idx < len(apps):
            a = apps[idx]
            return {
                "id": a["id"],
                "title": a["title"],
                "value_text": "MUTED" if a["muted"] else f"{a['pct']}%",
                "pct": 0 if a["muted"] else a["pct"],
                "muted": a["muted"],
                "icon": a["icon"],
            }
        return {"id": "", "title": f"Audio #{idx + 1}", "value_text": "--", "pct": 0, "muted": False, "icon": "headphones"}
    if kind == "cpu":
        val = psutil.cpu_percent() if psutil else 0.0
        col = "#ef4444" if val >= 85 else ("#f59e0b" if val >= 65 else "#38bdf8")
        return {"title": "CPU Load", "value_text": f"{int(round(val))}%", "pct": val, "icon": "cpu", "bar_color": col}
    if kind == "gpu":
        val = _get_gpu_percent()
        col = "#ef4444" if val >= 88 else ("#f59e0b" if val >= 70 else "#22c55e")
        return {"title": "GPU Load", "value_text": f"{int(round(val))}%", "pct": val, "icon": "cpu", "bar_color": col}
    if kind == "uptime":
        secs = int(max(0, time.time() - psutil.boot_time())) if psutil else 0
        days, rem = divmod(secs, 86400)
        hrs, mins = divmod(rem, 3600)
        mins //= 60
        txt = f"{days}d {hrs}h" if days > 0 else f"{hrs}h {mins}m"
        return {"title": "Uptime", "value_text": txt, "pct": min(100.0, (hrs / 24.0) * 100.0), "icon": "clock", "bar_color": "#38bdf8"}
    if kind == "ram":
        val = psutil.virtual_memory().percent if psutil else 0.0
        col = "#ef4444" if val >= 88 else ("#f59e0b" if val >= 72 else "#a855f7")
        return {"title": "Memory", "value_text": f"{int(round(val))}%", "pct": val, "icon": "ram", "bar_color": col}
    if kind == "disk":
        try:
            val = psutil.disk_usage("C:\\" if os.name == "nt" else "/").percent if psutil else 0.0
        except Exception:
            val = 0.0
        col = "#ef4444" if val >= 90 else ("#f59e0b" if val >= 75 else "#22c55e")
        disk_lbl = "Disk C:" if os.name == "nt" else "Disk /"
        return {"title": disk_lbl, "value_text": f"{int(round(val))}%", "pct": val, "icon": "disk", "bar_color": col}
    if kind == "net":
        mb_s = 0.0
        if psutil:
            io = psutil.net_io_counters()
            if io is not None:
                now = time.time()
                with _LOCK:
                    if _NET_PREV["ts"] > 0 and now > _NET_PREV["ts"]:
                        dt = now - _NET_PREV["ts"]
                        mb_s = max(0.0, ((io.bytes_recv - _NET_PREV["recv"]) + (io.bytes_sent - _NET_PREV["sent"])) / dt / (1024 * 1024))
                    _NET_PREV["sent"], _NET_PREV["recv"], _NET_PREV["ts"] = io.bytes_sent, io.bytes_recv, now
        return {"title": "Network", "value_text": f"{mb_s:.1f}MB", "pct": min(100.0, mb_s * 5.0), "icon": "net", "bar_color": "#38bdf8"}
    if kind == "battery":
        batt = psutil.sensors_battery() if psutil else None
        if batt is None:
            return {"title": "Power", "value_text": "AC", "pct": 100, "icon": "battery", "bar_color": "#22c55e"}
        pct = int(round(batt.percent))
        col = "#ef4444" if pct <= 20 and not batt.power_plugged else "#22c55e"
        return {"title": "Battery", "value_text": f"{pct}%", "pct": pct, "icon": "battery", "bar_color": col}
    now = datetime.now()
    return {"title": now.strftime("%a %b %d"), "value_text": now.strftime("%I:%M"), "pct": (now.minute / 60.0) * 100.0, "icon": "clock"}


# Zandeck hooks
def get_options(source: str) -> list:
    _, apps = _get_windows_audio_state()
    if source == "audio_channels":
        opts = [
            {"value": "master", "label": "Master Volume"},
            {"value": "mic", "label": "Microphone"},
        ]
        for a in apps:
            opts.append({"value": a["id"], "label": f"App: {a['title']} ({a['id']})"})
        return opts

    if source == "mixer_channels":
        opts = [
            {"value": "master", "label": "Master Volume"},
            {"value": "mic", "label": "Microphone"},
            {"value": "auto", "label": "Auto (Next Active App)"},
        ]
        for a in apps:
            opts.append({"value": f"app_exe:{a['id']}", "label": f"App: {a['title']} ({a['id']})"})
        return opts

    if source == "strip_metrics":
        opts = [
            {"value": "master_vol", "label": "Master Volume"},
            {"value": "mic_vol", "label": "Microphone Volume / Mute"},
        ]
        for a in apps:
            opts.append({"value": f"app_exe:{a['id']}", "label": f"App: {a['title']} ({a['id']})"})
        opts.extend([
            {"value": "app_1", "label": "Active App #1 (Auto)"},
            {"value": "app_2", "label": "Active App #2 (Auto)"},
            {"value": "app_3", "label": "Active App #3 (Auto)"},
            {"value": "cpu", "label": "CPU Usage %"},
            {"value": "gpu", "label": "GPU Usage %"},
            {"value": "ram", "label": "RAM Usage %"},
            {"value": "disk", "label": "Disk C: Usage %"},
            {"value": "net", "label": "Network Speed"},
            {"value": "battery", "label": "Battery / Power"},
            {"value": "uptime", "label": "System Uptime"},
            {"value": "clock", "label": "Clock & Date"},
        ])
        return opts
    return []


def handle_command(command_id: str, params: dict, ctx: dict) -> dict:
    if command_id == "refresh_apps":
        _, apps = _get_windows_audio_state()
        names = ", ".join(a["title"] for a in apps[:8])
        if apps:
            return {"ok": True, "message": f"Found {len(apps)} running audio app(s): {names}", "refresh_options": True}
        return {"ok": True, "message": "No active audio apps detected right now.", "refresh_options": True}
    return {"ok": False, "message": f"Unknown command: {command_id}", "refresh_options": False}


def execute(action_id: str, params: dict, ctx: dict):
    log = ctx.get("log", print)
    if action_id == "strip_vol_step":
        target = str(params.get("target") or "master").strip()
        mode = str(params.get("mode") or "up")
        try:
            step = max(1, min(25, int(params.get("step") or 5)))
        except (TypeError, ValueError):
            step = 5
        _adjust_channel(target, mode=mode, step=step)
        log(f"[Touch Strip] {target} -> {mode} ({step}%)")


def poll_widget(widget_id: str, params: dict, ctx: dict):
    sid = str(ctx.get("slot_id") or "")
    span = _clamp_span(params.get("span"), sid)
    accent = str(params.get("accent") or "auto")

    if widget_id == "audio_mixer_strip":
        master, apps = _get_windows_audio_state()
        by_key = {a["id"]: a for a in apps}
        used_ids: set[str] = set()
        defaults = ["master", "auto", "auto", "auto", "auto"]
        ch_specs = [str(params.get(f"ch_{i + 1}") or defaults[i]).strip().lower() for i in range(span)]

        # Backward compatibility with legacy comma-separated pinned_apps
        pinned_raw = str(params.get("pinned_apps") or "").strip()
        if pinned_raw and all(s == "auto" for s in ch_specs[1:]):
            pins = [p.strip().lower() for p in pinned_raw.split(",") if p.strip()]
            for idx, p in enumerate(pins[: max(0, span - 1)]):
                ch_specs[idx + 1] = f"app_exe:{p if p.endswith('.exe') else p + '.exe'}"

        # Reserve explicitly picked app IDs so "auto" slots don't duplicate them
        for spec in ch_specs:
            if spec.startswith("app_exe:"):
                used_ids.add(spec[len("app_exe:"):])

        auto_pool = [a for a in apps if a["id"] not in used_ids]
        auto_idx = 0
        channels = []
        for idx, spec in enumerate(ch_specs):
            if spec == "master":
                channels.append(master)
            elif spec == "mic":
                channels.append(_get_mic_state())
            elif spec.startswith("app_exe:"):
                exe_key = spec[len("app_exe:"):]
                match = by_key.get(exe_key) or next(
                    (a for a in apps if os.path.splitext(a["id"])[0] == os.path.splitext(exe_key)[0]),
                    None,
                )
                if match:
                    channels.append(match)
                else:
                    channels.append({
                        "id": exe_key,
                        "title": _friendly_app_name(exe_key),
                        "pct": 0,
                        "muted": False,
                        "icon": "headphones",
                        "closed": True,
                    })
            else:
                if auto_idx < len(auto_pool):
                    channels.append(auto_pool[auto_idx])
                    auto_idx += 1
                else:
                    channels.append({"id": "", "title": f"Ch {idx + 1}", "pct": 0, "muted": False, "icon": "headphones"})

        segs = []
        for ch in channels[:span]:
            if ch.get("closed"):
                val_txt = "Closed"
            elif ch.get("muted"):
                val_txt = "MUTED"
            elif ch.get("id"):
                val_txt = f"{ch['pct']}%"
            else:
                val_txt = "--"
            segs.append({
                "id": ch.get("id", ""),
                "title": ch["title"],
                "value_text": val_txt,
                "pct": 0 if (ch.get("muted") or ch.get("closed")) else ch.get("pct", 0),
                "muted": bool(ch.get("muted")),
                "icon": ch.get("icon", "speaker"),
            })
        with _LOCK:
            _LAST_MIXER_CHANNELS[sid] = segs
        return {"label": "", "image": _render_strip_svg(segs, span, accent, ctx), "color": "", "col_span": span}

    if widget_id == "media_strip":
        master, _ = _get_windows_audio_state()
        uri = _render_media_strip_svg(span, master["pct"], master["muted"], accent, ctx)
        return {"label": "", "image": uri, "color": "", "col_span": span}

    if widget_id == "telemetry_strip":
        order = ["cpu", "ram", "disk", "net", "battery"][:span]
        segs = [_metric_segment(k, {}, []) for k in order]
        return {"label": "", "image": _render_strip_svg(segs, span, accent, ctx), "color": "", "col_span": span}

    if widget_id == "status_banner":
        now = datetime.now()
        time_str = now.strftime("%H:%M") if bool(params.get("use_24h", False)) else now.strftime("%I:%M %p").lstrip("0")
        date_str = now.strftime("%A, %b %d")
        master, _ = _get_windows_audio_state()
        cpu = psutil.cpu_percent() if psutil else 0.0
        ram = psutil.virtual_memory().percent if psutil else 0.0
        right = [
            ("VOLUME", "MUTE" if master["muted"] else f"{master['pct']}%", 0 if master["muted"] else master["pct"]),
            ("CPU", f"{int(round(cpu))}%", cpu),
            ("RAM", f"{int(round(ram))}%", ram),
        ]
        max_right = 1 if span == 3 else (2 if span == 4 else 3)
        uri = _render_banner_svg(time_str, date_str, right[:max_right], span, accent, ctx)
        return {"label": "", "image": uri, "color": "", "col_span": span}

    if widget_id == "custom_strip":
        master, apps = _get_windows_audio_state()
        defaults = ["master_vol", "app_1", "cpu", "ram", "clock"]
        segs = []
        for idx in range(span):
            k = str(params.get(f"seg_{idx + 1}") or defaults[idx])
            segs.append(_metric_segment(k, master, apps))
        with _LOCK:
            _LAST_MIXER_CHANNELS[sid] = segs
        return {"label": "", "image": _render_strip_svg(segs, span, accent, ctx), "color": "", "col_span": span}

    return {"label": "Touch Strip", "col_span": span}


def on_widget_press(widget_id: str, params: dict, ctx: dict):
    sid = str(ctx.get("slot_id") or "")
    seg = ctx.get("segment")
    seg_idx = int(seg) if isinstance(seg, int) and seg >= 0 else 0
    log = ctx.get("log", print)

    if widget_id == "media_strip":
        span = _clamp_span(params.get("span"), sid)
        if span == 1:
            _send_media_vk(0xB3)  # VK_MEDIA_PLAY_PAUSE
        elif span == 2:
            _send_media_vk(0xB3 if seg_idx == 0 else 0xB0)
        elif seg_idx == 0:
            _send_media_vk(0xB1)  # VK_MEDIA_PREV_TRACK
        elif seg_idx == 1:
            _send_media_vk(0xB3)  # VK_MEDIA_PLAY_PAUSE
        elif seg_idx == 2:
            _send_media_vk(0xB0)  # VK_MEDIA_NEXT_TRACK
        elif seg_idx == 3:
            if span == 4:
                _adjust_channel("master", mode="mute")
            else:
                _adjust_channel("master", mode="down", step=8)
        elif seg_idx >= 4:
            _adjust_channel("master", mode="up", step=8)
        log(f"[Touch Strip] Media bar segment {seg_idx}")
        return

    if widget_id in ("audio_mixer_strip", "custom_strip"):
        tap_mode = str(params.get("tap_mode") or "mute")
        if tap_mode not in ("mute", "cycle", "step_down"):
            tap_mode = "mute"
        with _LOCK:
            segs = list(_LAST_MIXER_CHANNELS.get(sid) or [])
        if 0 <= seg_idx < len(segs):
            ch_id = segs[seg_idx].get("id")
            if ch_id:
                _adjust_channel(ch_id, mode=tap_mode)
                log(f"[Touch Strip] {tap_mode} on {segs[seg_idx].get('title', ch_id)}")
            return
        if widget_id == "audio_mixer_strip":
            _adjust_channel("master", mode=tap_mode)
            log(f"[Touch Strip] {tap_mode} on Master")
    elif widget_id == "status_banner":
        _adjust_channel("master", mode="mute")
        log("[Touch Strip] Toggled Master mute")
