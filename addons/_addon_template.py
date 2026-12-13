"""
Zandeck Starter Add-On Template (zandeck_addon_template.py)
===========================================================
Drop this file (renamed without a leading underscore, e.g. `my_app.py`) into
Zandeck's `addons/` folder, or install it via Add-Ons -> "+ Install .py Add-On",
then click "Reload Folder".

What this template demonstrates:
  1. Custom 32x32 SVG icons (`ADDON["icons"]`)
  2. Persistent settings stored safely in `ctx["data_dir"]` via `on_load(ctx)`
  3. Setup panels (`ADDON["setup"]` + `handle_command()`)
  4. Macro actions with static & dynamic dropdown fields (`ADDON["actions"]` + `execute()`)
  5. Live 1x1 widgets & multi-slot wide Touch Strips (`col_span: 2..5`, `ctx["theme"]`, `ctx["segment"]`)
  6. Clean resource shutdown on hot-reload (`on_unload()`)

Important SVG rule for live widgets:
  - Always return `data:image/svg+xml;utf8,` + `urllib.parse.quote(svg, safe="")` (NOT base64 SVG).
  - Avoid `<style>`, `<script>`, and `href` attributes (stripped by Zandeck's SVG sanitizer).
  - For wide strips (`col_span` 2..5), use `viewBox="0 0 {col_span * 86} 94" preserveAspectRatio="none"` with a transparent background.
"""

import json
import os
import threading
import urllib.parse
from datetime import datetime


# 1. OPTIONAL CUSTOM SVG ICONS (32x32 viewBox)
_SVG_STARTER = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<rect x="6" y="6" width="20" height="20" rx="5" fill="rgba(56,189,248,0.16)" '
    'stroke="#38bdf8" stroke-width="2.2"/>'
    '<path d="M16 10v12M10 16h12" stroke="#f3e5d8" stroke-width="2.2" stroke-linecap="round"/>'
    '</svg>'
)


# 2. PERSISTENT SETTINGS (stored in ctx["data_dir"] so updates keep your data)
_STATE_LOCK = threading.Lock()
_DATA_DIR = ""
_DEFAULT_SETTINGS = {"api_host": "http://127.0.0.1:8080", "greeting": "Hello"}


def _settings_path(ctx: dict = None) -> str:
    base = (ctx or {}).get("data_dir") or _DATA_DIR
    if not base:
        base = os.path.dirname(os.path.abspath(__file__))
    os.makedirs(base, exist_ok=True)
    return os.path.join(base, "settings.json")


def _load_settings(ctx: dict = None) -> dict:
    path = _settings_path(ctx)
    try:
        if os.path.isfile(path):
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    return {**_DEFAULT_SETTINGS, **data}
    except Exception:
        pass
    return dict(_DEFAULT_SETTINGS)


def _save_settings(data: dict, ctx: dict = None) -> None:
    path = _settings_path(ctx)
    with _STATE_LOCK:
        tmp = f"{path}.{threading.get_ident()}.tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            os.replace(tmp, path)
        except Exception:
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)
            except OSError:
                pass


def _svg_data_uri(svg: str) -> str:
    return "data:image/svg+xml;utf8," + urllib.parse.quote(svg, safe="")


def _esc(text: str) -> str:
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _render_wide_strip_svg(title: str, value: str, pct: int, span: int, theme: dict) -> str:
    """Render a theme-aware wide strip SVG (`span * 86` x `94`, transparent bg) for Studio & hardware pad."""
    span = max(2, min(5, int(span)))
    w = span * 86
    h = 94
    pct = max(0, min(100, int(pct)))

    accent = (theme or {}).get("accent") or "#38bdf8"
    text_col = (theme or {}).get("text") or "#f5f5f4"
    muted = (theme or {}).get("muted") or "#a8a29e"
    track = (theme or {}).get("border") or "rgba(255,255,255,0.16)"

    bar_w = w - 24
    fill_w = round((pct / 100.0) * bar_w, 1)
    fill_rect = (
        f'<rect x="12" y="54" width="{fill_w:.1f}" height="12" rx="6" fill="{accent}"/>'
        if fill_w > 0.5
        else ""
    )

    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" preserveAspectRatio="none">'
        f'<text x="12" y="28" fill="{muted}" font-family="Segoe UI, sans-serif" font-size="13" font-weight="700">{_esc(title)}</text>'
        f'<text x="{w - 12}" y="28" text-anchor="end" fill="{text_col}" font-family="Segoe UI, sans-serif" font-size="18" font-weight="800">{_esc(value)}</text>'
        f'<rect x="12" y="54" width="{bar_w}" height="12" rx="6" fill="{track}"/>'
        f'{fill_rect}'
        f'<text x="12" y="83" fill="{muted}" font-family="Segoe UI, sans-serif" font-size="10">Tap left/right segments to interact</text>'
        f'</svg>'
    )
    return _svg_data_uri(svg)


# 3. required add-on manifest
ADDON = {
    "id": "my_custom_app",          # Unique lowercase ID (letters, numbers, underscores)
    "name": "My Custom App",        # Display name in the Add-Ons tab & Action Shelf
    "version": "1.0.0",
    "author": "You",
    "description": "Starter add-on showcasing actions, live widgets, multi-slot Touch Strips, and theme sync.",
    "color": "#38bdf8",
    "icons": {
        "starter": _SVG_STARTER,
    },
    # Settings / Setup panel rendered inside the Add-Ons tab
    "setup": [
        {
            "id": "connection_settings",
            "title": "1. Configure My Custom App",
            "description": "Save reusable connection settings stored in your add-on's persistent data directory.",
            "fields": [
                {
                    "name": "api_host",
                    "label": "Host URL",
                    "type": "text",
                    "default": "http://127.0.0.1:8080",
                    "placeholder": "http://127.0.0.1:8080",
                },
                {
                    "name": "greeting",
                    "label": "Default Greeting",
                    "type": "text",
                    "default": "Hello",
                    "placeholder": "Hello",
                },
            ],
            "buttons": [
                {"id": "save_settings", "label": "Save Settings", "variant": "primary"},
            ],
        }
    ],
    # Macro actions that can be dragged onto any of the 15 keys
    "actions": [
        {
            "id": "say_hello",
            "label": "Hello App",
            "description": "Example action with text and dynamic dropdown fields.",
            "icon": "starter",
            "fields": [
                {
                    "name": "target",
                    "label": "Target",
                    "type": "text",            # text | number | select | dynamic_select | checkbox
                    "default": "World",
                    "placeholder": "Enter a value...",
                },
                {
                    "name": "choice",
                    "label": "Example Dropdown",
                    "type": "dynamic_select",
                    "source": "items",
                    "default": "alpha",
                },
            ],
        }
    ],
    # Live widgets that refresh automatically on Studio, Simulator & the 3.5" hardware display
    "widgets": [
        {
            "id": "status_badge",
            "label": "App Status",
            "description": "Example 1x1 live widget refreshed every 5 seconds.",
            "icon": "starter",
            "interval": 5,
            "fields": [
                {
                    "name": "tag",
                    "label": "Subtitle",
                    "type": "text",
                    "default": "Online",
                }
            ],
        },
        {
            "id": "demo_strip",
            "label": "Demo Touch Strip",
            "description": "Example multi-slot wide strip (2-5 keys) that auto-matches the active Zandeck theme.",
            "icon": "starter",
            "interval": 2,
            "col_span": 3,
            "fields": [
                {
                    "name": "span",
                    "label": "Width (Keys)",
                    "type": "select",
                    "default": "3",
                    "options": [
                        {"value": "2", "label": "2 Keys Wide"},
                        {"value": "3", "label": "3 Keys Wide"},
                        {"value": "4", "label": "4 Keys Wide"},
                        {"value": "5", "label": "5 Keys Wide (Full Row)"},
                    ],
                },
                {
                    "name": "title",
                    "label": "Title",
                    "type": "text",
                    "default": "Live Meter",
                },
            ],
        },
    ],
    # Optional: pre-built example boards shown in Zandeck's "+ Example Layout" menu when enabled
    "example_boards": [
        {
            "id": "starter_board",
            "name": "My Custom App Starter",
            "description": "Ready-to-use layout featuring actions, live status, and a 3-key Touch Strip.",
            "slots": {
                "1": {"label": "Hello\nWorld", "action": "addon", "args": ["my_custom_app", "say_hello", {"target": "World", "choice": "alpha"}], "color": "", "icon": "starter"},
                "5": {"label": "App\nStatus", "action": "widget", "args": ["addon:my_custom_app:status_badge", {"tag": "Online"}], "color": "", "icon": "starter"},
                "11": {"label": "", "action": "widget", "args": ["addon:my_custom_app:demo_strip", {"span": "3", "title": "Live Meter"}], "color": "", "col_span": 3},
            },
        }
    ],
}


# 4. lifecycle & runtime hooks called by zandeck
def on_load(ctx: dict):
    """Optional: called once when Zandeck loads or hot-reloads this add-on."""
    global _DATA_DIR
    _DATA_DIR = ctx.get("data_dir") or ""


def on_unload():
    """Optional: called before Zandeck reloads or shuts down this add-on. Clean up threads/sockets here."""
    pass


def get_options(source: str) -> list:
    """Populate `dynamic_select` dropdowns in the Key Inspector and Setup panel."""
    if source == "items":
        return [
            {"value": "alpha", "label": "Option Alpha"},
            {"value": "beta", "label": "Option Beta"},
        ]
    return []


def handle_command(command_id: str, params: dict, ctx: dict) -> dict:
    """Handle Setup panel button clicks (e.g. saving settings or testing a connection)."""
    if command_id == "save_settings":
        cfg = _load_settings(ctx)
        cfg["api_host"] = str(params.get("api_host") or "").strip() or "http://127.0.0.1:8080"
        cfg["greeting"] = str(params.get("greeting") or "").strip() or "Hello"
        _save_settings(cfg, ctx)
        return {"ok": True, "message": f"Saved settings (host={cfg['api_host']})"}
    return {"ok": False, "message": f"Unknown command: {command_id}"}


def execute(action_id: str, params: dict, ctx: dict):
    """Called when a macro key triggers an action from this add-on."""
    log = ctx.get("log", print)
    cfg = _load_settings(ctx)
    if action_id == "say_hello":
        greeting = cfg.get("greeting", "Hello")
        target = params.get("target", "World")
        choice = params.get("choice", "alpha")
        log(f"[My Custom App] {greeting}, {target}! (choice={choice}, host={cfg.get('api_host')})")


def poll_widget(widget_id: str, params: dict, ctx: dict):
    """
    Called periodically for live widgets.
    Return either:
      - a 1-2 line string ("Line 1\\nLine 2"), OR
      - a dict: {"label": "...", "color": "#rrggbb", "image": "data:image/svg+xml;utf8,...", "col_span": 3}

    Useful `ctx` keys:
      - ctx["theme"]        -> active Zandeck theme palette {bg, panel, surface, accent, text, muted, border}
      - ctx["theme_id"]     -> active theme name (e.g. "espresso", "nord", "paper")
      - ctx["data_dir"]     -> persistent per-addon folder in %APPDATA%\\Zandeck\\addons\\.data\\<id>
      - ctx["slot_id"]      -> current slot key ("1".."15")
      - ctx["profile_name"] -> active profile name
      - ctx["log"]          -> logging function
      - ctx["open_url"]     -> safe browser opener
      - ctx["set_clipboard"]-> copy text to clipboard
    """
    if widget_id == "status_badge":
        tag = str(params.get("tag") or "Online")[:12]
        now_str = datetime.now().strftime("%H:%M")
        return f"{now_str}\n{tag}"

    if widget_id == "demo_strip":
        try:
            span = max(2, min(5, int(params.get("span") or 3)))
        except (TypeError, ValueError):
            span = 3
        title = str(params.get("title") or "Live Meter")[:18]
        sec = datetime.now().second
        pct = int(sec * 100 / 59)
        img = _render_wide_strip_svg(title, f"{pct}%", pct, span, ctx.get("theme") or {})
        return {"label": "", "image": img, "color": "", "col_span": span}

    return "OK"


def on_widget_press(widget_id: str, params: dict, ctx: dict):
    """
    Optional: called when the user taps a live widget key on the pad.
    For multi-slot strips (`col_span > 1`), `ctx["segment"]` is the 0-based
    segment index that was tapped (0 = leftmost key, span-1 = rightmost key).
    """
    log = ctx.get("log", print)
    if widget_id == "status_badge":
        cfg = _load_settings(ctx)
        host = cfg.get("api_host") or "https://example.com"
        open_url = ctx.get("open_url")
        if callable(open_url) and host.startswith(("http://", "https://")):
            open_url(host)
    elif widget_id == "demo_strip":
        seg = ctx.get("segment")
        log(f"[My Custom App] Demo strip tapped on segment {seg}")
