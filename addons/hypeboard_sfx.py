"""
Zandeck Add-On: HypeBoard SFX (14-Sound Reactions & EDM Soundboard)
Drop this file into your Zandeck `addons/` folder and click "Reload Folder".

Comes ready out of the box with 14 punchy synthesized broadcast reactions & EDM
stingers (Airhorn, Bass Drop, Victory Fanfare, Sad Trombone, Ba-Dum-Tss, Plot Twist,
Crowd Cheer, Level Up, Synth Laser, Vine Boom, Record Scratch, Coin Bling, Hype Riser,
and Red Alert) — PLUS custom local WAV/MP3/OGG import, overlap/cut playback modes,
master volume/mute control, and an instant Stop All panic key.

Zero extra pip packages required — generates 16-bit PCM WAVs via Python stdlib and
plays natively on Windows, macOS, and Linux.
"""

import io
import json
import math
import os
import random
import re
import shutil
import signal
import struct
import subprocess
import sys
import threading
import time
import wave

if sys.platform == "win32":
    try:
        import winsound
    except ImportError:
        winsound = None
else:
    winsound = None


# CUSTOM HYPEBOARD SVGs (32x32, magenta/pink audio wave aesthetic)
_SVG_SOUNDBOARD = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<rect x="4" y="6" width="24" height="20" rx="4" fill="rgba(236,72,153,0.18)" stroke="#ec4899" stroke-width="2"/>'
    '<path d="M9 18v-4M13 21V11M17 19v-6M21 22V10M24 17v-2" stroke="#f3e5d8" stroke-width="2.2" stroke-linecap="round"/>'
    '</svg>'
)

_SVG_HORN = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<path d="M6 14h5l11-6v16l-11-6H6a1.5 1.5 0 0 1-1.5-1.5v-1A1.5 1.5 0 0 1 6 14Z" '
    'fill="rgba(236,72,153,0.22)" stroke="#f3e5d8" stroke-width="2" stroke-linejoin="round"/>'
    '<path d="M25 11.5a6.5 6.5 0 0 1 0 9" fill="none" stroke="#ec4899" stroke-width="2.2" stroke-linecap="round"/>'
    '</svg>'
)

_SVG_DICE = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<rect x="6" y="6" width="20" height="20" rx="4" fill="rgba(236,72,153,0.18)" stroke="#f3e5d8" stroke-width="2"/>'
    '<circle cx="11.5" cy="11.5" r="1.8" fill="#ec4899"/>'
    '<circle cx="20.5" cy="11.5" r="1.8" fill="#f3e5d8"/>'
    '<circle cx="16" cy="16" r="1.8" fill="#ec4899"/>'
    '<circle cx="11.5" cy="20.5" r="1.8" fill="#f3e5d8"/>'
    '<circle cx="20.5" cy="20.5" r="1.8" fill="#ec4899"/>'
    '</svg>'
)

_SVG_STOP = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<circle cx="16" cy="16" r="11" fill="rgba(239,68,68,0.18)" stroke="#f3e5d8" stroke-width="2"/>'
    '<rect x="11.5" y="11.5" width="9" height="9" rx="1.8" fill="#ef4444"/>'
    '</svg>'
)

_SVG_VOLUME = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<path d="M6 13h4.5L16 8.5v15L10.5 19H6a1 1 0 0 1-1-1v-4a1 1 0 0 1 1-1Z" '
    'fill="rgba(236,72,153,0.2)" stroke="#f3e5d8" stroke-width="2" stroke-linejoin="round"/>'
    '<path d="M20.5 12a5 5 0 0 1 0 8M23.5 9.5a8.5 8.5 0 0 1 0 13" fill="none" stroke="#ec4899" stroke-width="2.1" stroke-linecap="round"/>'
    '</svg>'
)


# 14 curated built-in reactions & edm stingers
_BUILTIN_SOUNDS = [
    {"id": "airhorn", "label": "Triple Airhorn", "group": "hype"},
    {"id": "bass_drop", "label": "EDM Bass Drop", "group": "edm"},
    {"id": "victory_fanfare", "label": "Victory Fanfare", "group": "hype"},
    {"id": "sad_trombone", "label": "Fail Trombone", "group": "fail"},
    {"id": "rimshot", "label": "Ba-Dum-Tss", "group": "comedy"},
    {"id": "plot_twist", "label": "Plot Twist Sting", "group": "drama"},
    {"id": "applause", "label": "Crowd Cheer", "group": "hype"},
    {"id": "level_up", "label": "Clutch Level Up", "group": "edm"},
    {"id": "laser_zap", "label": "Synth Laser", "group": "edm"},
    {"id": "bruh_boom", "label": "Sub Boom Impact", "group": "drama"},
    {"id": "record_scratch", "label": "Record Scratch", "group": "comedy"},
    {"id": "coin_bling", "label": "Reward Bling", "group": "hype"},
    {"id": "countdown_hype", "label": "EDM Hype Riser", "group": "edm"},
    {"id": "alarm_alert", "label": "Red Alert Klaxon", "group": "drama"},
]
_BUILTIN_IDS = {s["id"] for s in _BUILTIN_SOUNDS}
_ALLOWED_AUDIO_EXTS = {".wav", ".mp3", ".ogg", ".flac", ".m4a"}
_SAFE_SOUND_ID_RE = re.compile(r"^[a-z0-9_]{1,48}$")


# Add-on manifest
ADDON = {
    "id": "hypeboard_sfx",
    "name": "HypeBoard SFX",
    "version": "1.0.0",
    "author": "Zandeck",
    "description": (
        "14 ready-to-play reaction & EDM stinger sounds plus custom audio clip import, "
        "random reaction triggers, volume/mute control, and instant Stop All."
    ),
    "color": "#ec4899",
    "icons": {
        "board": _SVG_SOUNDBOARD,
        "horn": _SVG_HORN,
        "dice": _SVG_DICE,
        "stop": _SVG_STOP,
        "volume": _SVG_VOLUME,
    },
    "setup": [
        {
            "id": "import_sound",
            "title": "1. Import a Custom Sound Clip (Optional)",
            "description": (
                "All 14 built-in reaction & EDM sounds work immediately. You can also import "
                "your own .wav, .mp3, .ogg, .flac, or .m4a clips into HypeBoard."
            ),
            "fields": [
                {
                    "name": "clip_name",
                    "label": "Clip Display Name",
                    "type": "text",
                    "default": "",
                    "placeholder": "e.g. GG EZ or Intro Drop",
                },
                {
                    "name": "source_path",
                    "label": "Local Audio File Path",
                    "type": "text",
                    "default": "",
                    "placeholder": "C:\\Sounds\\clip.wav",
                },
            ],
            "buttons": [
                {"id": "add_clip", "label": "Import Sound Clip", "variant": "primary"},
                {"id": "rebuild_pack", "label": "Regenerate 14 Built-In SFX", "variant": "secondary"},
            ],
        },
        {
            "id": "manage_clips",
            "title": "2. Preview & Manage Sound Library",
            "description": "Test any sound right now or delete an imported custom clip.",
            "fields": [
                {
                    "name": "sound_id",
                    "label": "Sound Clip",
                    "type": "dynamic_select",
                    "source": "sounds",
                    "default": "airhorn",
                }
            ],
            "buttons": [
                {"id": "preview_sound", "label": "Play Preview", "variant": "primary"},
                {"id": "stop_all", "label": "Stop All", "variant": "secondary"},
                {"id": "remove_clip", "label": "Remove Custom Clip", "variant": "secondary"},
            ],
        },
    ],
    "actions": [
        {
            "id": "play_sfx",
            "label": "Play Reaction",
            "description": "Trigger any of the 14 built-in reactions/EDM hits or an imported custom clip.",
            "icon": "horn",
            "fields": [
                {
                    "name": "sound_id",
                    "label": "Reaction / Sound Clip",
                    "type": "dynamic_select",
                    "source": "sounds",
                    "default": "airhorn",
                },
                {
                    "name": "volume",
                    "label": "Clip Volume (%)",
                    "type": "number",
                    "default": 90,
                    "min": 10,
                    "max": 100,
                },
                {
                    "name": "play_mode",
                    "label": "Playback Mode",
                    "type": "select",
                    "default": "overlap",
                    "options": [
                        {"value": "overlap", "label": "Overlap (Layer sounds)"},
                        {"value": "cut", "label": "Cut Others (Solo hit)"},
                    ],
                },
            ],
        },
        {
            "id": "random_reaction",
            "label": "Random SFX",
            "description": "Play a surprise sound from Hype, EDM, Fail, Comedy, Drama, or All.",
            "icon": "dice",
            "fields": [
                {
                    "name": "mood",
                    "label": "Reaction Pack",
                    "type": "select",
                    "default": "all",
                    "options": [
                        {"value": "all", "label": "All Sounds"},
                        {"value": "hype", "label": "Hype & Wins"},
                        {"value": "edm", "label": "EDM & Drops"},
                        {"value": "fail", "label": "Fails"},
                        {"value": "comedy", "label": "Comedy & Timing"},
                        {"value": "drama", "label": "Plot Twist & Drama"},
                    ],
                },
                {
                    "name": "volume",
                    "label": "Volume (%)",
                    "type": "number",
                    "default": 90,
                    "min": 10,
                    "max": 100,
                },
            ],
        },
        {
            "id": "stop_all",
            "label": "Stop All SFX",
            "description": "Immediately silence every currently playing HypeBoard sound.",
            "icon": "stop",
            "fields": [],
        },
        {
            "id": "master_volume",
            "label": "SFX Volume",
            "description": "Adjust master HypeBoard volume or toggle soundboard mute.",
            "icon": "volume",
            "repeatable": True,
            "fields": [
                {
                    "name": "mode",
                    "label": "Control",
                    "type": "select",
                    "default": "mute_toggle",
                    "options": [
                        {"value": "mute_toggle", "label": "Toggle Soundboard Mute"},
                        {"value": "vol_up", "label": "Volume +10%"},
                        {"value": "vol_down", "label": "Volume -10%"},
                        {"value": "vol_set", "label": "Set Exact Volume"},
                    ],
                },
                {
                    "name": "level",
                    "label": "Target Volume (%)",
                    "type": "number",
                    "default": 85,
                    "min": 0,
                    "max": 100,
                },
            ],
        },
    ],
    "widgets": [
        {
            "id": "now_playing",
            "label": "HypeBoard Live",
            "description": "Shows the last triggered sound, master volume, and mute state. Tap to Stop All.",
            "icon": "board",
            "interval": 2,
            "fields": [],
        }
    ],
    "example_boards": [
        {
            "id": "hypeboard_soundboard",
            "name": "HypeBoard Soundboard",
            "description": "Ready-to-fire reaction & EDM stingers, mood randomizers, live status tile, volume controls, and instant Stop All.",
            "slots": {
                "1": {"label": "Airhorn", "type": "addon", "color": "", "icon": "horn", "data": {"addon_id": "hypeboard_sfx", "action_id": "play_sfx", "params": {"sound_id": "airhorn", "volume": 90, "play_mode": "overlap"}}},
                "2": {"label": "Bass Drop", "type": "addon", "color": "", "icon": "sound", "data": {"addon_id": "hypeboard_sfx", "action_id": "play_sfx", "params": {"sound_id": "bass_drop", "volume": 90, "play_mode": "overlap"}}},
                "3": {"label": "Victory", "type": "addon", "color": "", "icon": "sound", "data": {"addon_id": "hypeboard_sfx", "action_id": "play_sfx", "params": {"sound_id": "victory_fanfare", "volume": 90, "play_mode": "overlap"}}},
                "4": {"label": "Applause", "type": "addon", "color": "", "icon": "sound", "data": {"addon_id": "hypeboard_sfx", "action_id": "play_sfx", "params": {"sound_id": "applause", "volume": 90, "play_mode": "overlap"}}},
                "5": {"label": "STOP ALL", "type": "addon", "color": "#991b1b", "icon": "stop", "data": {"addon_id": "hypeboard_sfx", "action_id": "stop_all", "params": {}}},
                "6": {"label": "Rimshot", "type": "addon", "color": "", "icon": "sound", "data": {"addon_id": "hypeboard_sfx", "action_id": "play_sfx", "params": {"sound_id": "rimshot", "volume": 90, "play_mode": "overlap"}}},
                "7": {"label": "Sad Horn", "type": "addon", "color": "", "icon": "sound", "data": {"addon_id": "hypeboard_sfx", "action_id": "play_sfx", "params": {"sound_id": "sad_trombone", "volume": 90, "play_mode": "overlap"}}},
                "8": {"label": "Bruh Boom", "type": "addon", "color": "", "icon": "sound", "data": {"addon_id": "hypeboard_sfx", "action_id": "play_sfx", "params": {"sound_id": "bruh_boom", "volume": 90, "play_mode": "overlap"}}},
                "9": {"label": "Level Up", "type": "addon", "color": "", "icon": "sound", "data": {"addon_id": "hypeboard_sfx", "action_id": "play_sfx", "params": {"sound_id": "level_up", "volume": 90, "play_mode": "overlap"}}},
                "10": {"label": "Now Playing", "type": "addon_widget", "color": "", "data": {"addon_id": "hypeboard_sfx", "widget_id": "now_playing", "params": {}}},
                "11": {"label": "Rnd Hype", "type": "addon", "color": "", "icon": "dice", "data": {"addon_id": "hypeboard_sfx", "action_id": "random_reaction", "params": {"mood": "hype", "volume": 90}}},
                "12": {"label": "Rnd Fail", "type": "addon", "color": "", "icon": "dice", "data": {"addon_id": "hypeboard_sfx", "action_id": "random_reaction", "params": {"mood": "fail", "volume": 90}}},
                "13": {"label": "SFX Vol +", "type": "addon", "color": "", "icon": "vol_up", "data": {"addon_id": "hypeboard_sfx", "action_id": "master_volume", "params": {"mode": "vol_up", "level": 85}}},
                "14": {"label": "SFX Vol -", "type": "addon", "color": "", "icon": "vol_down", "data": {"addon_id": "hypeboard_sfx", "action_id": "master_volume", "params": {"mode": "vol_down", "level": 85}}},
                "15": {"label": "Next Deck", "type": "switch_profile", "color": "", "icon": "swap", "data": {"profile_id": "_next"}},
            },
        },
    ],
}


# Built-in 16-bit pcm wav synthesizer (14 distinct punchy SFX)
_SR = 22050


def _write_wav(path: str, samples: list[float]):
    clamped = [max(-1.0, min(1.0, s)) for s in samples]
    frames = struct.pack("<" + "h" * len(clamped), *(int(s * 30000) for s in clamped))
    tmp = path + ".tmp"
    try:
        with open(tmp, "wb") as raw_f:
            with wave.open(raw_f, "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(_SR)
                wf.writeframes(frames)
        os.replace(tmp, path)
    except Exception:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
        raise


def _saw(phase: float) -> float:
    return 2.0 * (phase - math.floor(phase + 0.5))


def _square(phase: float) -> float:
    return 1.0 if math.sin(2.0 * math.pi * phase) >= 0 else -1.0


def _synth_sound(sound_id: str) -> list[float]:
    rng = random.Random(hash(sound_id) & 0xFFFFFFFF)
    out: list[float] = []

    if sound_id == "airhorn":
        # Classic triple stadium airhorn burst
        bursts = [(0.0, 0.14), (0.17, 0.14), (0.35, 0.45)]
        total = int(0.85 * _SR)
        out = [0.0] * total
        freqs = (440.0, 554.37, 659.25, 880.0)
        for start, dur in bursts:
            s0 = int(start * _SR)
            n = int(dur * _SR)
            for i in range(n):
                idx = s0 + i
                if idx >= total:
                    break
                t = i / _SR
                env = min(1.0, i / 200.0) * min(1.0, (n - i) / 500.0)
                wobble = 1.0 + 0.015 * math.sin(2 * math.pi * 24 * t)
                v = sum(_saw(f * wobble * t) for f in freqs) / len(freqs)
                out[idx] += 0.78 * env * v
        return out

    if sound_id == "bass_drop":
        # EDM riser -> sub-bass drop boom
        n = int(1.35 * _SR)
        phase = 0.0
        for i in range(n):
            t = i / _SR
            if t < 0.42:
                f = 180.0 + (t / 0.42) * 900.0
                phase += f / _SR
                env = (t / 0.42) * 0.55
                out.append(env * _saw(phase))
            else:
                dt = t - 0.42
                f = 135.0 * math.exp(-dt * 4.5) + 42.0
                phase += f / _SR
                env = math.exp(-dt * 2.2)
                sub = math.sin(2 * math.pi * phase)
                punch = 0.35 * math.exp(-dt * 28.0) * rng.uniform(-1, 1)
                out.append(0.9 * env * math.tanh(sub * 1.8) + punch)
        return out

    if sound_id == "victory_fanfare":
        notes = [(523.25, 0.11), (659.25, 0.11), (783.99, 0.11), (1046.5, 0.42)]
        for freq, dur in notes:
            n = int(dur * _SR)
            for i in range(n):
                t = i / _SR
                env = min(1.0, i / 180.0) * math.exp(-t * (2.0 if dur > 0.2 else 4.0))
                v = 0.55 * math.sin(2 * math.pi * freq * t) + 0.3 * _saw(freq * t) + 0.15 * math.sin(4 * math.pi * freq * t)
                out.append(0.75 * env * v)
        return out

    if sound_id == "sad_trombone":
        notes = [(311.13, 0.28, 0.0), (293.66, 0.28, 0.0), (277.18, 0.28, 0.0), (261.63, 0.65, -28.0)]
        phase = 0.0
        for freq, dur, slide in notes:
            n = int(dur * _SR)
            for i in range(n):
                t = i / _SR
                f = freq + slide * (t / dur) + (4.5 * math.sin(2 * math.pi * 6 * t) if slide else 0.0)
                phase += f / _SR
                env = min(1.0, i / 300.0) * min(1.0, (n - i) / 600.0)
                v = 0.6 * _saw(phase) + 0.4 * math.sin(2 * math.pi * phase)
                out.append(0.65 * env * v)
        return out

    if sound_id == "rimshot":
        total = int(1.05 * _SR)
        out = [0.0] * total
        # Ba (kick), Dum (snare), Tss (cymbal)
        for i in range(int(0.18 * _SR)):
            t = i / _SR
            f = 150.0 * math.exp(-t * 22.0) + 52.0
            out[i] += 0.85 * math.exp(-t * 14.0) * math.sin(2 * math.pi * f * t)
        s1 = int(0.19 * _SR)
        for i in range(int(0.18 * _SR)):
            t = i / _SR
            tone = math.sin(2 * math.pi * 210 * t) * math.exp(-t * 20)
            noise = rng.uniform(-1, 1) * math.exp(-t * 16)
            out[s1 + i] += 0.7 * (0.45 * tone + 0.55 * noise)
        s2 = int(0.42 * _SR)
        prev = 0.0
        for i in range(int(0.60 * _SR)):
            t = i / _SR
            raw = rng.uniform(-1, 1)
            hp = raw - 0.85 * prev
            prev = raw
            out[s2 + i] += 0.55 * math.exp(-t * 5.2) * hp
        return out

    if sound_id == "plot_twist":
        n = int(1.15 * _SR)
        chord = (130.81, 155.56, 196.0, 246.94)  # dramatic C minor maj7
        for i in range(n):
            t = i / _SR
            env = min(1.0, i / 120.0) * math.exp(-t * 2.1)
            v = sum(math.sin(2 * math.pi * f * t) + 0.35 * _saw(f * t) for f in chord) / len(chord)
            boom = 0.5 * math.exp(-t * 9.0) * math.sin(2 * math.pi * 58 * t)
            out.append(0.75 * env * v + boom)
        return out

    if sound_id == "applause":
        n = int(1.35 * _SR)
        lp = 0.0
        for i in range(n):
            t = i / _SR
            env = min(1.0, t / 0.15) * min(1.0, max(0.0, (1.35 - t) / 0.35))
            clap_mod = 0.55 + 0.45 * math.sin(2 * math.pi * 11.5 * t) * math.sin(2 * math.pi * 17.3 * t)
            lp = 0.65 * lp + 0.35 * rng.uniform(-1, 1)
            out.append(0.7 * env * clap_mod * lp)
        return out

    if sound_id == "level_up":
        arp = [523.25, 659.25, 783.99, 1046.5, 1318.5, 1567.98]
        for idx, freq in enumerate(arp):
            dur = 0.075 if idx < len(arp) - 1 else 0.32
            n = int(dur * _SR)
            for i in range(n):
                t = i / _SR
                env = min(1.0, i / 100.0) * math.exp(-t * (3.0 if idx == len(arp) - 1 else 7.0))
                out.append(0.68 * env * (0.65 * math.sin(2 * math.pi * freq * t) + 0.35 * _square(freq * t)))
        return out

    if sound_id == "laser_zap":
        n = int(0.42 * _SR)
        phase = 0.0
        for i in range(n):
            t = i / _SR
            f = 1950.0 * math.exp(-t * 7.5) + 120.0
            phase += f / _SR
            env = min(1.0, i / 60.0) * math.exp(-t * 4.2)
            out.append(0.72 * env * (0.6 * _saw(phase) + 0.4 * math.sin(2 * math.pi * phase)))
        return out

    if sound_id == "bruh_boom":
        n = int(0.95 * _SR)
        phase = 0.0
        for i in range(n):
            t = i / _SR
            f = 125.0 * math.exp(-t * 10.0) + 38.0
            phase += f / _SR
            env = min(1.0, i / 80.0) * math.exp(-t * 2.8)
            thud = math.tanh(2.4 * math.sin(2 * math.pi * phase))
            click = 0.3 * math.exp(-t * 45.0) * rng.uniform(-1, 1)
            out.append(0.88 * env * thud + click)
        return out

    if sound_id == "record_scratch":
        n = int(0.48 * _SR)
        phase = 0.0
        for i in range(n):
            t = i / _SR
            f = 320.0 + 1150.0 * abs(math.sin(2 * math.pi * 6.5 * t)) * math.exp(-t * 1.4)
            phase += f / _SR
            env = min(1.0, i / 80.0) * min(1.0, (n - i) / 300.0)
            grit = 0.25 * rng.uniform(-1, 1)
            out.append(0.72 * env * (0.75 * _saw(phase) + grit))
        return out

    if sound_id == "coin_bling":
        for freq, dur in ((987.77, 0.09), (1318.51, 0.34)):
            n = int(dur * _SR)
            for i in range(n):
                t = i / _SR
                env = min(1.0, i / 60.0) * math.exp(-t * 6.5)
                out.append(0.65 * env * (0.75 * math.sin(2 * math.pi * freq * t) + 0.25 * math.sin(4 * math.pi * freq * t)))
        return out

    if sound_id == "countdown_hype":
        # 4 rising EDM pulses + hit
        total = int(1.25 * _SR)
        out = [0.0] * total
        phase = 0.0
        for i in range(total):
            t = i / _SR
            if t < 0.9:
                f = 220.0 * (2.0 ** (t * 2.1))
                phase += f / _SR
                pulse = 0.4 + 0.6 * abs(math.sin(2 * math.pi * (4.0 + t * 8.0) * t))
                out[i] = 0.6 * (0.3 + 0.7 * (t / 0.9)) * pulse * _saw(phase)
            else:
                dt = t - 0.9
                f = 110.0 * math.exp(-dt * 8.0) + 48.0
                phase += f / _SR
                out[i] = 0.88 * math.exp(-dt * 4.5) * math.tanh(2.0 * math.sin(2 * math.pi * phase))
        return out

    # alarm_alert
    n = int(0.85 * _SR)
    for i in range(n):
        t = i / _SR
        f = 880.0 if int(t * 6.0) % 2 == 0 else 660.0
        env = min(1.0, i / 120.0) * min(1.0, (n - i) / 300.0)
        out.append(0.62 * env * (0.55 * _square(f * t) + 0.45 * math.sin(2 * math.pi * f * t)))
    return out


# State, storage & cross-platform playback engine
_STATE_LOCK = threading.Lock()
_DATA_DIR = ""
_DIRS_READY = False
_LOADED = False
_LOADED_DIR = ""
_BUILTINS_READY = False
_CUSTOM_CLIPS: dict = {}      # clip_id -> {"id", "label", "filename"}
_MASTER_VOL = 90
_MUTED = False
_LAST_PLAYED = "Ready"
_LAST_PLAYED_TS = 0.0
_ACTIVE_PROCS: list = []
_WINSOUND_BUF = None          # Strong reference for winsound SND_MEMORY playback
_PLAY_GEN = 0
_UNLOADED = False


def _ensure_data_dir(ctx: dict | None = None) -> str:
    global _DATA_DIR, _DIRS_READY, _BUILTINS_READY
    new_dir = str(ctx["data_dir"]) if (ctx and ctx.get("data_dir")) else ""
    with _STATE_LOCK:
        if new_dir and new_dir != _DATA_DIR:
            _DATA_DIR = new_dir
            _DIRS_READY = False
            _BUILTINS_READY = False
        elif not _DATA_DIR:
            _DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".data", "hypeboard_sfx")
            _DIRS_READY = False
        cur_dir = _DATA_DIR
        ready = _DIRS_READY
    if not ready:
        os.makedirs(os.path.join(cur_dir, "sounds"), exist_ok=True)
        os.makedirs(os.path.join(cur_dir, "custom"), exist_ok=True)
        with _STATE_LOCK:
            if _DATA_DIR == cur_dir:
                _DIRS_READY = True
    return cur_dir


def _meta_file() -> str:
    return os.path.join(_ensure_data_dir(), "library.json")


def _ensure_builtin_wavs(force: bool = False):
    global _BUILTINS_READY
    with _STATE_LOCK:
        if _UNLOADED or (_BUILTINS_READY and not force):
            return
    sdir = os.path.join(_ensure_data_dir(), "sounds")
    all_ok = True
    for s in _BUILTIN_SOUNDS:
        with _STATE_LOCK:
            if _UNLOADED:
                return
        if not os.path.isdir(sdir):
            return
        p = os.path.join(sdir, f"{s['id']}.wav")
        if force or not os.path.isfile(p):
            try:
                _write_wav(p, _synth_sound(s["id"]))
            except Exception:
                all_ok = False
    if all_ok:
        with _STATE_LOCK:
            if not _UNLOADED:
                _BUILTINS_READY = True


def _load_library(force: bool = False):
    global _MASTER_VOL, _MUTED, _LOADED, _LOADED_DIR
    cur_dir = _ensure_data_dir()
    with _STATE_LOCK:
        if not force and _LOADED and _LOADED_DIR == cur_dir:
            return
    path = os.path.join(cur_dir, "library.json")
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
        clips = {}
        custom_dir = os.path.realpath(os.path.join(cur_dir, "custom"))
        for cid, rec in (raw.get("custom_clips") or {}).items():
            if not isinstance(rec, dict) or not _SAFE_SOUND_ID_RE.match(str(cid)):
                continue
            fname = os.path.basename(str(rec.get("filename") or ""))
            full = os.path.realpath(os.path.join(custom_dir, fname))
            if full.startswith(custom_dir + os.sep) and os.path.isfile(full):
                clips[str(cid)] = {
                    "id": str(cid),
                    "label": str(rec.get("label") or cid)[:40],
                    "filename": fname,
                }
        with _STATE_LOCK:
            _CUSTOM_CLIPS.clear()
            _CUSTOM_CLIPS.update(clips)
            _MASTER_VOL = max(0, min(100, int(raw.get("master_vol", 90))))
            _MUTED = bool(raw.get("muted", False))
            _LOADED = True
            _LOADED_DIR = cur_dir
    except Exception:
        pass


def _save_library(log=print) -> bool:
    path = _meta_file()
    with _STATE_LOCK:
        payload = {
            "master_vol": _MASTER_VOL,
            "muted": _MUTED,
            "custom_clips": dict(_CUSTOM_CLIPS),
        }
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
        os.replace(tmp, path)
        return True
    except Exception as exc:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
        log(f"[HypeBoard] Failed to save library.json: {exc}")
        return False


def _resolve_sound_file(sound_id: str) -> tuple[str, str]:
    """Return (confined_path, display_label) strictly inside data_dir."""
    sid = str(sound_id or "").strip()
    if not _SAFE_SOUND_ID_RE.match(sid):
        return "", ""
    base = os.path.realpath(_ensure_data_dir())
    if sid in _BUILTIN_IDS:
        _ensure_builtin_wavs(force=False)
        target = os.path.realpath(os.path.join(base, "sounds", f"{sid}.wav"))
        if target.startswith(base + os.sep) and os.path.isfile(target):
            lbl = next((s["label"] for s in _BUILTIN_SOUNDS if s["id"] == sid), sid)
            return target, lbl
        return "", ""
    with _STATE_LOCK:
        rec = _CUSTOM_CLIPS.get(sid)
    if rec:
        fname = os.path.basename(rec["filename"])
        target = os.path.realpath(os.path.join(base, "custom", fname))
        if target.startswith(base + os.sep) and os.path.isfile(target):
            return target, rec["label"]
    return "", ""


def _terminate_proc_tree(proc):
    """Terminate an audio playback process and any child processes it spawned."""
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
                    timeout=2.5,
                    shell=False,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                return
            except Exception:
                pass
        try:
            proc.terminate()
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
        return

    try:
        pgid = os.getpgid(proc.pid)
        os.killpg(pgid, signal.SIGTERM)
        proc.wait(timeout=0.6)
        return
    except ProcessLookupError:
        return
    except Exception:
        pass
    try:
        pgid = os.getpgid(proc.pid)
        os.killpg(pgid, signal.SIGKILL)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def _stop_all_playback():
    global _WINSOUND_BUF, _PLAY_GEN
    with _STATE_LOCK:
        _PLAY_GEN += 1
        procs = list(_ACTIVE_PROCS)
        _ACTIVE_PROCS.clear()
    if winsound is not None:
        try:
            winsound.PlaySound(None, winsound.SND_PURGE)
        except Exception:
            pass
    with _STATE_LOCK:
        _WINSOUND_BUF = None
    for p in procs:
        _terminate_proc_tree(p)


def _prune_procs():
    with _STATE_LOCK:
        _ACTIVE_PROCS[:] = [p for p in _ACTIVE_PROCS if p.poll() is None]


def _build_scaled_wav_bytes(filepath: str, vol: float) -> bytes | None:
    """Read an 8-bit or 16-bit PCM WAV file and return volume-scaled WAV bytes for winsound."""
    try:
        with wave.open(filepath, "rb") as rf:
            params = rf.getparams()
            if params.comptype != "NONE" or params.sampwidth not in (1, 2):
                return None
            raw = rf.readframes(params.nframes)
    except Exception:
        return None

    scale = max(0.0, min(1.0, float(vol)))
    if scale >= 0.995:
        scaled_frames = raw
    elif params.sampwidth == 2:
        count = len(raw) // 2
        samples = struct.unpack("<" + "h" * count, raw[: count * 2])
        scaled_frames = struct.pack(
            "<" + "h" * count,
            *(max(-32768, min(32767, int(round(s * scale)))) for s in samples),
        )
    else:
        # 8-bit PCM WAV is unsigned (silence = 128)
        scaled_frames = bytes(
            max(0, min(255, int(round(128 + (b - 128) * scale)))) for b in raw
        )

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(params.nchannels)
        wf.setsampwidth(params.sampwidth)
        wf.setframerate(params.framerate)
        wf.writeframes(scaled_frames)
    return buf.getvalue()


def _build_windows_media_script() -> str:
    """PowerShell MediaPlayer script reading path/volume from env vars safely."""
    return (
        "$p = $env:ZANDECK_SFX_PATH; "
        "$v = [double]$env:ZANDECK_SFX_VOL; "
        "if ([string]::IsNullOrWhiteSpace($p)) { exit 0 }; "
        "Add-Type -AssemblyName presentationCore; "
        "$m = New-Object System.Windows.Media.MediaPlayer; "
        "$m.Open([System.Uri]::new($p)); "
        "$m.Volume = $v; "
        "$m.Play(); "
        "$wait = 0; "
        "while (-not $m.NaturalDuration.HasTimeSpan -and $wait -lt 2000) { "
        "  Start-Sleep -Milliseconds 50; $wait += 50; "
        "} "
        "$maxMs = if ($m.NaturalDuration.HasTimeSpan) { "
        "  [Math]::Min(120000, [int]$m.NaturalDuration.TimeSpan.TotalMilliseconds + 150) "
        "} else { 5000 }; "
        "$elapsed = 0; "
        "while ($elapsed -lt $maxMs) { "
        "  if ($m.NaturalDuration.HasTimeSpan -and $m.Position -ge $m.NaturalDuration.TimeSpan) { break } "
        "  Start-Sleep -Milliseconds 50; $elapsed += 50; "
        "} "
        "$m.Stop(); $m.Close();"
    )


def _register_proc(proc, my_gen: int):
    with _STATE_LOCK:
        if _PLAY_GEN != my_gen:
            stale = True
        else:
            _ACTIVE_PROCS.append(proc)
            stale = False
    if stale:
        _terminate_proc_tree(proc)


def _spawn_audio_proc(cmd: list[str], my_gen: int, env: dict | None = None) -> bool:
    kw: dict = {
        "shell": False,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
    }
    if env is not None:
        kw["env"] = env
    if os.name == "nt":
        kw["creationflags"] = (
            getattr(subprocess, "CREATE_NO_WINDOW", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        )
    else:
        kw["start_new_session"] = True
    try:
        p = subprocess.Popen(cmd, **kw)
        _register_proc(p, my_gen)
        return True
    except Exception:
        return False


def _play_audio_file(filepath: str, volume_pct: int, cut_others: bool = False):
    global _WINSOUND_BUF
    if cut_others:
        _stop_all_playback()
    _prune_procs()

    with _STATE_LOCK:
        my_gen = _PLAY_GEN

    vol = max(0.05, min(1.0, float(volume_pct) / 100.0))
    ext = os.path.splitext(filepath)[1].lower()

    if sys.platform == "darwin":
        if shutil.which("afplay"):
            _spawn_audio_proc(["afplay", "-v", f"{vol:.2f}", filepath], my_gen)
            return

    if sys.platform == "win32":
        # Prefer ffplay when installed (supports overlap, all formats, and native volume)
        if shutil.which("ffplay"):
            if _spawn_audio_proc(
                ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", "-volume", str(int(vol * 100)), filepath],
                my_gen,
            ):
                return
        # Fast native WAV playback via winsound with software PCM volume scaling
        if ext == ".wav" and winsound is not None:
            scaled = _build_scaled_wav_bytes(filepath, vol)
            if scaled is not None:
                try:
                    with _STATE_LOCK:
                        if _PLAY_GEN != my_gen:
                            return
                        prev_buf = _WINSOUND_BUF
                        _WINSOUND_BUF = scaled
                    winsound.PlaySound(scaled, winsound.SND_MEMORY | winsound.SND_ASYNC)
                    del prev_buf
                    return
                except Exception:
                    pass
        # Fallback: Windows MediaPlayer via PowerShell waiting on NaturalDuration
        ps = shutil.which("powershell") or shutil.which("pwsh")
        if ps:
            sfx_env = os.environ.copy()
            sfx_env["ZANDECK_SFX_PATH"] = os.path.abspath(filepath)
            sfx_env["ZANDECK_SFX_VOL"] = f"{vol:.2f}"
            _spawn_audio_proc(
                [ps, "-NoProfile", "-WindowStyle", "Hidden", "-Command", _build_windows_media_script()],
                my_gen,
                env=sfx_env,
            )
            return

    # Linux / generic POSIX fallback
    for tool_cmd in (
        ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", "-volume", str(int(vol * 100)), filepath],
        ["paplay", f"--volume={int(vol * 65536)}", filepath],
        ["aplay", "-q", filepath],
    ):
        if shutil.which(tool_cmd[0]):
            if _spawn_audio_proc(tool_cmd, my_gen):
                return


# Lifecycle, dynamic options & setup commands
def on_load(ctx: dict):
    global _UNLOADED
    with _STATE_LOCK:
        _UNLOADED = False
    _ensure_data_dir(ctx)
    _load_library(force=True)
    threading.Thread(target=_ensure_builtin_wavs, daemon=True).start()


def on_unload():
    global _UNLOADED
    with _STATE_LOCK:
        _UNLOADED = True
    _stop_all_playback()


def get_options(source: str) -> list:
    if source == "sounds":
        _load_library()
        opts = [
            {"value": s["id"], "label": f"{s['label']} ({s['group'].upper()})"}
            for s in _BUILTIN_SOUNDS
        ]
        with _STATE_LOCK:
            for c in _CUSTOM_CLIPS.values():
                opts.append({"value": c["id"], "label": f"★ {c['label']} (Custom)"})
        return opts
    return []


def handle_command(command_id: str, payload: dict, ctx: dict) -> dict:
    _ensure_data_dir(ctx)
    _load_library()
    log = ctx.get("log", print)

    if command_id == "rebuild_pack":
        _ensure_builtin_wavs(force=True)
        return {"ok": True, "message": "Generated all 14 built-in reaction & EDM WAV files!", "refresh_options": True}

    if command_id == "add_clip":
        name = str(payload.get("clip_name") or "").strip()[:40]
        src = str(payload.get("source_path") or "").strip().strip('"').strip("'")
        if not src or not os.path.isfile(src):
            return {"ok": False, "message": "Enter a valid local audio file path (.wav, .mp3, .ogg, .flac, .m4a).", "refresh_options": False}
        ext = os.path.splitext(src)[1].lower()
        if ext not in _ALLOWED_AUDIO_EXTS:
            return {"ok": False, "message": f"Unsupported format '{ext}'. Use WAV, MP3, OGG, FLAC, or M4A.", "refresh_options": False}
        if not name:
            name = os.path.splitext(os.path.basename(src))[0][:40]
        cid = "custom_" + re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:34]
        if not _SAFE_SOUND_ID_RE.match(cid):
            cid = f"custom_{int(time.time()) % 100000}"
        dest_name = f"{cid}{ext}"
        custom_dir = os.path.realpath(os.path.join(_ensure_data_dir(), "custom"))
        dest_path = os.path.realpath(os.path.join(custom_dir, dest_name))
        if not dest_path.startswith(custom_dir + os.sep):
            return {"ok": False, "message": "Invalid clip filename.", "refresh_options": False}
        try:
            shutil.copy2(src, dest_path)
        except Exception as exc:
            return {"ok": False, "message": f"Could not copy clip: {exc}", "refresh_options": False}

        with _STATE_LOCK:
            _CUSTOM_CLIPS[cid] = {"id": cid, "label": name, "filename": dest_name}
        _save_library()
        log(f"[HypeBoard] Imported custom clip '{name}'")
        return {"ok": True, "message": f"Imported '{name}' into HypeBoard!", "refresh_options": True}

    if command_id == "preview_sound":
        sid = str(payload.get("sound_id") or "airhorn")
        with _STATE_LOCK:
            is_muted = _MUTED
            m_vol = _MASTER_VOL
        if is_muted or m_vol <= 0:
            return {
                "ok": False,
                "message": "Soundboard is muted or master volume is 0% — unmute/raise volume to preview.",
                "refresh_options": False,
            }
        execute("play_sfx", {"sound_id": sid, "volume": 90, "play_mode": "cut"}, ctx)
        return {"ok": True, "message": f"Playing preview: {sid}", "refresh_options": False}

    if command_id == "stop_all":
        _stop_all_playback()
        return {"ok": True, "message": "Stopped all playing sounds.", "refresh_options": False}

    if command_id == "remove_clip":
        sid = str(payload.get("sound_id") or "")
        if sid in _BUILTIN_IDS:
            return {"ok": False, "message": "Built-in pack sounds cannot be deleted — select a ★ Custom clip.", "refresh_options": False}
        with _STATE_LOCK:
            removed = _CUSTOM_CLIPS.pop(sid, None)
        if not removed:
            return {"ok": False, "message": "Custom clip not found.", "refresh_options": False}
        custom_dir = os.path.realpath(os.path.join(_ensure_data_dir(), "custom"))
        fpath = os.path.realpath(os.path.join(custom_dir, os.path.basename(removed["filename"])))
        if fpath.startswith(custom_dir + os.sep) and os.path.isfile(fpath):
            try:
                os.remove(fpath)
            except OSError:
                pass
        _save_library()
        return {"ok": True, "message": f"Removed custom clip '{removed['label']}'.", "refresh_options": True}

    return {"ok": False, "message": f"Unknown command '{command_id}'", "refresh_options": False}


# Actions & live widget
def execute(action_id: str, params: dict, ctx: dict):
    global _MASTER_VOL, _MUTED, _LAST_PLAYED, _LAST_PLAYED_TS
    _ensure_data_dir(ctx)
    _load_library()
    log = ctx.get("log", print)

    if action_id == "stop_all":
        _stop_all_playback()
        with _STATE_LOCK:
            _LAST_PLAYED = "Silenced"
            _LAST_PLAYED_TS = time.time()
        log("[HypeBoard] Stopped all sounds")
        return

    if action_id == "master_volume":
        mode = str(params.get("mode") or "mute_toggle")
        should_stop = False
        with _STATE_LOCK:
            if mode == "mute_toggle":
                _MUTED = not _MUTED
                should_stop = _MUTED
                status = "Muted" if _MUTED else f"Unmuted ({_MASTER_VOL}%)"
            elif mode == "vol_up":
                _MUTED = False
                _MASTER_VOL = min(100, _MASTER_VOL + 10)
                status = f"Volume {_MASTER_VOL}%"
            elif mode == "vol_down":
                _MUTED = False
                _MASTER_VOL = max(0, _MASTER_VOL - 10)
                status = f"Volume {_MASTER_VOL}%"
            else:
                try:
                    raw_lvl = params.get("level")
                    lvl = max(0, min(100, int(85 if raw_lvl is None or raw_lvl == "" else raw_lvl)))
                except (TypeError, ValueError):
                    lvl = 85
                _MUTED = lvl == 0
                should_stop = _MUTED
                _MASTER_VOL = lvl
                status = f"Volume {_MASTER_VOL}%"
        if should_stop:
            _stop_all_playback()
        _save_library(log=log)
        log(f"[HypeBoard] {status}")
        return

    if action_id == "random_reaction":
        mood = str(params.get("mood") or "all")
        pool = [s["id"] for s in _BUILTIN_SOUNDS if mood == "all" or s["group"] == mood]
        if mood == "all":
            with _STATE_LOCK:
                pool.extend(_CUSTOM_CLIPS.keys())
        chosen = random.choice(pool) if pool else "airhorn"
        execute("play_sfx", {"sound_id": chosen, "volume": params.get("volume", 90), "play_mode": "overlap"}, ctx)
        return

    if action_id == "play_sfx":
        with _STATE_LOCK:
            if _MUTED or _MASTER_VOL <= 0:
                log("[HypeBoard] Soundboard is muted.")
                return
            master = _MASTER_VOL
        sid = str(params.get("sound_id") or "airhorn")
        fpath, label = _resolve_sound_file(sid)
        if not fpath:
            log(f"[HypeBoard] Sound '{sid}' not found.")
            return
        try:
            clip_vol = max(10, min(100, int(params.get("volume") or 90)))
        except (TypeError, ValueError):
            clip_vol = 90
        effective_vol = max(5, int(round((clip_vol * master) / 100.0)))
        cut = str(params.get("play_mode") or "overlap") == "cut"
        _play_audio_file(fpath, effective_vol, cut_others=cut)
        with _STATE_LOCK:
            _LAST_PLAYED = label
            _LAST_PLAYED_TS = time.time()
        log(f"[HypeBoard] ▶ {label} ({effective_vol}%)")


def poll_widget(widget_id: str, params: dict, ctx: dict):
    _ensure_data_dir(ctx)
    _load_library()
    _prune_procs()
    with _STATE_LOCK:
        muted = _MUTED
        vol = _MASTER_VOL
        last = _LAST_PLAYED
        active = len(_ACTIVE_PROCS) > 0 or (time.time() - _LAST_PLAYED_TS) < 2.2

    if muted:
        return {"label": "SFX Muted\nTap Unmute", "color": "#7f1d1d"}
    if active and last and last not in ("Ready", "Silenced"):
        return {"label": f"> {last[:11]}\nVol {vol}%", "color": "#be185d"}
    return {"label": f"SFX {vol}%\n{last[:12]}", "color": ""}


def on_widget_press(widget_id: str, params: dict, ctx: dict):
    _ensure_data_dir(ctx)
    _load_library()
    with _STATE_LOCK:
        is_muted = _MUTED
    if is_muted:
        execute("master_volume", {"mode": "mute_toggle"}, ctx)
    else:
        execute("stop_all", {}, ctx)
