# Add-On Development Guide

Zandeck add-ons are single Python files dropped into the `addons/` folder. Each file declares an `ADDON` manifest dictionary and implements whichever lifecycle hooks it needs - actions, live widgets, multi-key Touch Bars, setup forms, or starter example boards.

---

## Quickstart

1. Copy [`addons/_addon_template.py`](../addons/_addon_template.py) (or click **Download Template** in the **Add-Ons** tab) to a new file like `addons/my_tool.py`.
   - Files starting with `_` or `.` are ignored by the loader.
2. Edit `ADDON["id"]`, `ADDON["name"]`, and your actions/widgets.
3. Click **Reload Folder** in the **Add-Ons** tab (or install via **+ Install .py Add-On** to copy a `.py` file directly into the installed add-ons folder and hot-reload it).

### Bundled Python Libraries
When running the packaged Windows build (`Zandeck.exe`), the following third-party libraries are already bundled alongside the Python standard library:
- `requests`, `Pillow` (`PIL`), `psutil`, `pycaw`, `comtypes`, `paramiko`, `zeroconf`, `pychromecast`, `androidtvremote2`, `keyboard`, `pyserial`

If you need something outside that list when running from source, install it in your `venv`; for community add-ons meant to work in the Windows installer build, stick to stdlib + bundled packages.

---

## `ADDON` Manifest Reference

Every add-on must expose a top-level `ADDON = {...}` dictionary.

| Key | Required | Constraints / Details |
| --- | --- | --- |
| `id` | Yes | Lowercase `a-z`, `0-9`, `_` (1–32 chars, must start with a letter). Must be unique across loaded add-ons. |
| `name` | No | Display name (max 48 chars, defaults to `id`). |
| `version` | No | Version string (max 24 chars, defaults to `"1.0.0"`). |
| `author` | No | Author name (max 48 chars, defaults to `"Community"`). |
| `description` | No | Short summary shown in the Add-Ons tab (max 320 chars). |
| `color` | No | Hex accent color (e.g. `"#38bdf8"`) used for badges and Action Library pills. |
| `icons` | No | Dict mapping short icon keys to inline `<svg ...>...</svg>` strings (sanitized on load). |
| `setup` | No | List of setup card sections rendered inside the Add-Ons tab (credentials, device pairing, test buttons). |
| `actions` | No | List of button actions that appear in the Action Library. |
| `widgets` | No | List of live polling widgets (single-key or multi-key Touch Bars). |
| `example_boards` | No | List of up to 6 starter board layouts exposed under **+ Example Layout → Add-On Layouts**. |

### `actions` Entry Schema
```python
{
    "id": "send_ping",            # unique within this add-on
    "label": "Send Ping",         # Action Library & button default label
    "description": "Pings host.", # tooltip / helper text
    "icon": "my_icon",            # key in ADDON["icons"] (optional)
    "repeatable": False,          # True to repeat while key is held down
    "fields": [ ... ],            # form fields shown in the key inspector
}
```

### `widgets` Entry Schema
```python
{
    "id": "status_strip",
    "label": "Status Strip",
    "description": "Live 3-key status bar.",
    "icon": "my_icon",
    "interval": 2,                # poll interval in seconds (clamped by host)
    "fields": [ ... ],
}
```

### `setup` Section Schema
```python
{
    "id": "connect",
    "title": "1. Connect Device",
    "description": "Enter your device IP and token.",
    "fields": [ ... ],
    "buttons": [
        {"id": "save", "label": "Save", "variant": "primary"},
        {"id": "test", "label": "Save & Test", "variant": "secondary"},
    ],
}
```
Clicking a setup button calls `handle_command(button_id, payload, ctx)` with all field values from that section.

---

## Supported Field Types

Used in `actions[].fields`, `widgets[].fields`, and `setup[].fields` (normalized by `_normalize_addon_fields()` in `main.py`):

| `type` | Extra Keys | Notes |
| --- | --- | --- |
| `"text"` | `default`, `placeholder` | Single-line text input (default if `type` is omitted or unrecognized). |
| `"number"` | `default`, `min`, `max` | Numeric input with optional bounds. |
| `"select"` | `default`, `options` | Static dropdown. `options` is a list of `{"value": "...", "label": "..."}`. |
| `"dynamic_select"` | `default`, `source` | Populated dynamically via `get_options(source)`. |
| `"checkbox"` | `default` (`True`/`False`) | Boolean toggle. |

Every field requires `"name"` (max 48 chars) and accepts `"label"` (max 64 chars).

---

## Lifecycle Hooks & Context (`ctx`)

All hooks are optional - implement only the ones your add-on uses.

| Function | When It Runs | Return Value |
| --- | --- | --- |
| `on_load(ctx)` | Once after the add-on is loaded or reloaded. | Ignored |
| `on_unload()` | Before reload or shutdown. Stop background threads/processes here. | Ignored |
| `get_options(source)` | When Studio loads or refreshes a `dynamic_select` field. | `[{"value": "...", "label": "..."}, ...]` |
| `handle_command(command_id, payload, ctx)` | When a user clicks a button in a `setup` section. | `{"ok": bool, "message": str, "refresh_options": bool}` |
| `execute(action_id, params, ctx)` | When a macro key bound to one of your `actions` is pressed. | Ignored |
| `poll_widget(widget_id, params, ctx)` | Periodically (every `interval` seconds) and immediately after widget taps. | `str` (label) or `dict` (`label`, `color`, `image`, `col_span`) |
| `on_widget_press(widget_id, params, ctx)` | When a user taps a key bound to one of your `widgets`. | Ignored (host triggers an immediate widget refresh afterward) |

### What's Inside `ctx`
Built by `_build_addon_ctx()` in `main.py`:

| Key | Type / Signature | Description |
| --- | --- | --- |
| `log` | `Callable[[str], None]` | Logs a message to the Zandeck console. |
| `set_clipboard` | `Callable[[str], None]` | Copies text to the Windows clipboard. |
| `open_url` | `Callable[[str], None]` | Opens an `http://` or `https://` URL in the default browser. |
| `slot_id` | `str` | Active key slot (`"1"`–`"15"`, or `""` outside a slot context). |
| `segment` | `int \| None` | Zero-based segment index (`0..span-1`) tapped on a multi-key Touch Bar. |
| `profile_name` | `str` | Currently active deck/profile name. |
| `theme_id` | `str` | Active theme ID (e.g. `"espresso"`, `"ocean"`, `"cyber"`). |
| `theme` | `dict` | Active theme palette: `bg`, `panel`, `surface`, `accent`, `text`, `muted`, `border`. |
| `data_dir` | `str` | Persistent per-add-on folder at `addons/.data/<addon_id>/` (created automatically). |
| `set_slot_label` | `Callable[[slot_id, str], None]` | Updates a key's label immediately. |
| `set_slot_color` | `Callable[[slot_id, hex_or_empty], None]` | Updates a key's `#RRGGBB` color (or `""` for theme default). |
| `set_slot_image` | `Callable[[slot_id, data_uri], None]` | Updates a key's icon/artwork URI (sanitized). |
| `set_slot_bg` | `Callable[[slot_id, bg_uri, opacity?], None]` | Updates a key's per-button background image and optional opacity (`0–100`). |
| `get_settings` | `Callable[[], dict]` | Returns a shallow copy of current app settings. |
| `update_settings` | `Callable[[dict], None]` | Updates supported glass settings (`deck_wallpaper`, `button_opacity`, `button_blur`). |

---

## Multi-Key Touch Bars (`col_span` 2–5)

A widget becomes a full-bleed Touch Bar simply by returning an inline SVG `image` and `"col_span": span` (an integer from `2` to `5`) from `poll_widget()`. Reference implementation: [`addons/touch_strip.py`](../addons/touch_strip.py).

```python
return {
    "label": "",
    "image": "data:image/svg+xml;utf8," + urllib.parse.quote(svg, safe=""),
    "color": "",
    "col_span": span,
}
```

### Rules for Studio + Physical Pad Parity
Follow these conventions so your Touch Bar looks identical in Studio, the Web Simulator, and on the 480×320 touchscreen (including Glass Mode, deck wallpapers, and per-button backgrounds):

1. **Exact segment geometry (`86 × 94` per key):**
   Set `seg_w = 86.0`, `w = seg_w * span`, `h = 94.0`, and include `preserveAspectRatio="none"` on `<svg>`:
   ```xml
   <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 344 94" preserveAspectRatio="none">
   ```
   `86×94` matches the physical pad's tile dimensions (`TILE_W × TILE_H`). `esp32_bridge.py` automatically slices the `viewBox` horizontally into `span` segments and joins them cleanly on the pad.
2. **Transparent background - no inner card boxes:**
   Do **not** draw an opaque `<rect fill="..."/>` background, outer `rx="10"` border, or shaded header box inside the SVG. Studio (`.grid-slot`), `pad.html`, and `esp32_bridge.py` supply the rounded tile surface, theme color, glass blur/opacity, deck wallpaper, and per-button background behind your SVG.
3. **Use `ctx["theme"]` for text and accents:**
   Read `text`, `muted`, `accent`, and `border` from `ctx.get("theme", {})` with sensible fallbacks so your bar adapts to light and dark themes automatically.
4. **Keep `<text>` ASCII-safe:**
   The physical pad rasterizes SVGs with Pillow/system fonts where emojis and certain Unicode symbols (`⚡`, `⏸`, `▶`) can render as blank boxes. Use clean ASCII glyphs (`+`, `II`, `>`, `|<`, `>|`) or vector `<path>` shapes instead.
5. **Handle per-segment taps with `ctx["segment"]`:**
   When a user taps segment `0..span-1` on either Studio or the physical pad, `on_widget_press(widget_id, params, ctx)` receives `ctx["segment"]` as an `int`. Always guard against `None` (e.g. `seg = ctx.get("segment") if isinstance(ctx.get("segment"), int) else 0`).

---

## Registering Example Boards (`example_boards`)

Add-ons can ship up to 6 starter boards in `ADDON["example_boards"]`. Enabled add-ons automatically appear in the **+ Example Layout** dropdown under **Add-On Layouts**, badged with the add-on's name and accent color. If an add-on is disabled or removed, its boards disappear cleanly without affecting user profiles, and adding a board always creates a new profile (auto-suffixed if a name already exists) so user boards are never overwritten.

### Supported Slot Format
Slot keys are `"1"` through `"15"` (5 columns × 3 rows: Row 1 = `1–5`, Row 2 = `6–10`, Row 3 = `11–15`). `main.py` clamps `col_span` to the end of the row automatically, and accepts either the shorthand `type`/`data` format below or native `action`/`args`:

```python
"example_boards": [
    {
        "id": "my_tool_starter",
        "name": "My Tool Starter",
        "description": "One-line summary shown in the Example Layout menu.",
        "slots": {
            # Add-on action key
            "1": {
                "label": "Ping",
                "type": "addon",
                "color": "",
                "icon": "my_icon",   # resolves from ADDON["icons"], or falls back to built-in iconKey
                "data": {"addon_id": "my_tool", "action_id": "send_ping", "params": {"host": "1.1.1.1"}},
            },
            # Multi-key Touch Bar widget (occupies slots 11, 12, 13)
            "11": {
                "label": "Status",
                "type": "addon_widget",
                "color": "",
                "col_span": 3,
                "data": {"addon_id": "my_tool", "widget_id": "status_strip", "params": {"span": "3"}},
            },
            # Built-in deck switcher
            "15": {
                "label": "Next Deck",
                "type": "switch_profile",
                "color": "",
                "icon": "swap",
                "data": {"profile_id": "_next"},
            },
        },
    }
]
```

**Icon resolution order:**
1. If `"icon"` matches a key in `ADDON["icons"]`, its sanitized SVG data URI is used.
2. Otherwise, if `"image"` is provided, it is sanitized and used.
3. Otherwise, `"iconKey"` (or `"icon"` as fallback) is treated as a built-in icon pack key (such as `audio`, `battery`, `camera`, `clipboard`, `clock`, `cpu`, `disk`, `folder`, `globe_ext`, `gpu`, `hotkey`, `launch`, `media`, `network`, `next_track`, `power`, `prev_track`, `ptt`, `ram`, `service`, `sound`, `swap`, `text`, `timer`, `toggle`, `vol_down`, `vol_mute`, `vol_up`, `webhook`, `website`, `window`), which updates automatically when the user changes icon packs.

Leave `"color": ""` on neutral and widget keys so they inherit the user's theme and glass settings; reserve hex colors for high-signal states (e.g. `#991b1b` for Stop/Power/Mute, `#166534` for Start/Go).

---

## Persistent Data & Security Rules

- **Storage (`ctx["data_dir"]`):** Always store credentials, device lists, or caches inside `ctx["data_dir"]` (strictly confined to `addons/.data/<addon_id>/`). Write atomically via a `.tmp` file + `os.replace()`.
- **SVG & image sanitization (`_sanitize_addon_svg` / `_sanitize_addon_image_uri`):**
  - Allowed image URIs: `data:image/png;base64,...`, `data:image/jpeg;base64,...`, `data:image/webp;base64,...`, and `data:image/svg+xml;utf8,...` (max 450 KB).
  - `<script>`, `<foreignObject>`, `<iframe>`, `<object>`, `<embed>`, `<style>`, `<image>`, `on*=` event handlers, `href=`/`xlink:href=`, and `javascript:` URLs are stripped from all SVGs.
- **No shell injection & thread safety:** Use `subprocess.run([...], shell=False)` and protect shared state with a `threading.Lock` or `threading.RLock`, since `poll_widget`, `execute`, and `handle_command` run on background worker threads.
- **Windows COM / audio (`pycaw`):** If your add-on calls `comtypes.CoInitialize()`, initialize once per worker thread via `threading.local()` and do **not** call `CoUninitialize()` at the end of each call (releasing `pycaw` COM pointers after `CoUninitialize()` triggers access violations).

---

## Minimal Complete Example

```python
import json, os, urllib.parse
from xml.sax.saxutils import escape as _xe

ADDON = {
    "id": "hello_bar",
    "name": "Hello Bar",
    "version": "1.0.0",
    "author": "You",
    "description": "Minimal counter action and 3-key Touch Bar.",
    "color": "#38bdf8",
    "actions": [
        {
            "id": "bump",
            "label": "Bump Counter",
            "fields": [{"name": "step", "label": "Step", "type": "number", "default": 1, "min": 1, "max": 10}],
        }
    ],
    "widgets": [
        {
            "id": "counter_bar",
            "label": "Counter Bar",
            "interval": 2,
            "fields": [
                {
                    "name": "span",
                    "label": "Width",
                    "type": "select",
                    "default": "3",
                    "options": [{"value": "2", "label": "2 Keys"}, {"value": "3", "label": "3 Keys"}],
                }
            ],
        }
    ],
    "example_boards": [
        {
            "id": "hello_bar_demo",
            "name": "Hello Bar Demo",
            "description": "Counter action + 3-key Touch Bar.",
            "slots": {
                "1": {"label": "+1", "type": "addon", "color": "", "icon": "clicker", "data": {"addon_id": "hello_bar", "action_id": "bump", "params": {"step": 1}}},
                "11": {"label": "Counter", "type": "addon_widget", "color": "", "col_span": 3, "data": {"addon_id": "hello_bar", "widget_id": "counter_bar", "params": {"span": "3"}}},
            },
        }
    ],
}

_COUNT = 0


def _state_file(ctx):
    return os.path.join(ctx["data_dir"], "count.json")


def on_load(ctx):
    global _COUNT
    try:
        with open(_state_file(ctx), "r", encoding="utf-8") as f:
            _COUNT = int(json.load(f).get("count", 0))
    except Exception:
        _COUNT = 0


def _save(ctx):
    p = _state_file(ctx)
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump({"count": _COUNT}, f)
    os.replace(p + ".tmp", p)


def execute(action_id, params, ctx):
    global _COUNT
    if action_id == "bump":
        _COUNT += int(params.get("step") or 1)
        _save(ctx)


def on_widget_press(widget_id, params, ctx):
    global _COUNT
    if widget_id == "counter_bar":
        seg = ctx.get("segment")
        _COUNT = 0 if seg == 0 else _COUNT + 1
        _save(ctx)


def poll_widget(widget_id, params, ctx):
    span = max(2, min(3, int(params.get("span") or 3)))
    t = ctx.get("theme") or {}
    w, h = 86.0 * span, 94.0
    txt = t.get("text") or "#f8fafc"
    sub = t.get("muted") or "#94a3b8"
    acc = t.get("accent") or "#38bdf8"
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.0f} {h:.0f}" preserveAspectRatio="none">'
        f'<text x="12" y="28" fill="{sub}" font-family="Segoe UI, sans-serif" font-size="12" font-weight="700">COUNTER (TAP LEFT TO RESET)</text>'
        f'<text x="12" y="68" fill="{acc}" font-family="Segoe UI, sans-serif" font-size="30" font-weight="800">{_xe(str(_COUNT))}</text>'
        f'</svg>'
    )
    return {"label": "", "image": "data:image/svg+xml;utf8," + urllib.parse.quote(svg, safe=""), "color": "", "col_span": span}
```

---

## Publishing to the In-App Marketplace (`registry.json`)

Zandeck's **Add-Ons -> Marketplace** tab pulls [`registry.json`](../registry.json) from the `main` branch on GitHub. Your `.py` file doesn't have to live in the main Zandeck repo - it can live in your own GitHub repo as long as `download_url` points to `https://raw.githubusercontent.com/...`.

```json
{
  "id": "my_tool",
  "name": "My Tool",
  "version": "1.0.0",
  "author": "YourName",
  "description": "Short summary shown in the Marketplace card.",
  "color": "#38bdf8",
  "filename": "my_tool.py",
  "download_url": "https://raw.githubusercontent.com/YourUser/YourRepo/main/my_tool.py",
  "tags": ["community"]
}
```

Whenever you bump `version` in both your `.py` file's `ADDON["version"]` and `registry.json`, anyone who already installed it automatically sees an **Update to vX.Y.Z** button right inside Zandeck.
