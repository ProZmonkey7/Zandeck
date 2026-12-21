import copy
import io
import json
import os
import platform
import re
import sys
import threading
import time
import zipfile
from datetime import datetime

import requests

SECRET_KEY_PARTS = ("token", "secret", "password", "passwd", "api_key", "apikey", "auth", "webhook")
ZANDECK_ASSET_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}

_UPDATE_CACHE = {"ts": 0.0, "data": None}
_UPDATE_CACHE_LOCK = threading.Lock()
_MARKETPLACE_CACHE = {"ts": 0.0, "data": None, "source": ""}
_MARKETPLACE_LOCK = threading.Lock()


def parse_ver_tuple(v: str) -> tuple[int, ...]:
    nums = [int(x) for x in re.findall(r"\d+", str(v or ""))]
    return tuple(nums) if nums else (0,)


def redact_for_diagnostics(obj):
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            kl = str(k).lower()
            if any(p in kl for p in SECRET_KEY_PARTS):
                out[k] = "[REDACTED]" if v else ""
            else:
                out[k] = redact_for_diagnostics(v)
        return out
    if isinstance(obj, list):
        return [redact_for_diagnostics(x) for x in obj]
    if isinstance(obj, str) and obj.startswith("data:image/") and len(obj) > 200:
        return f"<{obj.split(',', 1)[0]}, {len(obj)} chars>"
    return obj


def build_diagnostics_zip_bytes(
    *,
    log_file: str,
    app_version: str,
    latest_fw_version: str,
    is_frozen: bool,
    com_ports: list,
    devices: list,
    loaded_addons: list,
    addon_errors: list,
    pad_data: dict,
) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for suffix in ("", ".1", ".2", ".3"):
            lp = log_file + suffix
            if os.path.isfile(lp):
                try:
                    zf.write(lp, os.path.basename(lp))
                except OSError:
                    pass
        sys_info = {
            "app_version": app_version,
            "latest_fw_version": latest_fw_version,
            "frozen": is_frozen,
            "python": sys.version,
            "platform": platform.platform(),
            "com_ports": com_ports,
            "devices": devices,
            "loaded_addons": loaded_addons,
            "addon_errors": addon_errors,
            "generated_at": datetime.now().isoformat(),
        }
        zf.writestr("system_info.json", json.dumps(sys_info, indent=2))
        safe_cfg = redact_for_diagnostics(copy.deepcopy(pad_data))
        zf.writestr("sanitized_config.json", json.dumps(safe_cfg, indent=2))
    return buf.getvalue()


def build_zandeck_bundle_bytes(
    profiles: dict,
    settings: dict,
    profile_name: str,
    uploads_dir: str,
    app_version: str,
) -> bytes | None:
    if profile_name not in profiles or not isinstance(profiles[profile_name], dict):
        return None
    root_slots = copy.deepcopy(profiles[profile_name])
    folders: dict[str, dict] = {}
    queue_f: list[dict] = [root_slots]
    seen_f: set[str] = set()
    while queue_f:
        cur_slots = queue_f.pop(0)
        for s in cur_slots.values():
            if not isinstance(s, dict):
                continue
            if s.get("action") == "open_folder":
                f_args = s.get("args") or []
                fid = str(f_args[0]) if f_args else ""
                fkey = fid if fid.startswith("__folder__") else (f"__folder__{fid}" if fid else "")
                if fkey and fkey not in seen_f and isinstance(profiles.get(fkey), dict):
                    seen_f.add(fkey)
                    folders[fkey] = copy.deepcopy(profiles[fkey])
                    queue_f.append(folders[fkey])

    assets_to_pack: dict[str, str] = {}

    def _rewrite_asset_ref(val: str) -> str:
        s = str(val or "").strip()
        if s.startswith("/uploads/"):
            fn = os.path.basename(s[len("/uploads/"):])
            full = os.path.realpath(os.path.join(uploads_dir, fn))
            if full.startswith(os.path.realpath(uploads_dir) + os.sep) and os.path.isfile(full):
                assets_to_pack[fn] = full
                return f"zandeck-asset://{fn}"
        return s

    def _rewrite_slots(slots_dict: dict):
        for s in slots_dict.values():
            if not isinstance(s, dict):
                continue
            for k in ("image", "bg_image"):
                if s.get(k):
                    s[k] = _rewrite_asset_ref(s[k])
            if s.get("action") == "toggle" and isinstance(s.get("args"), list):
                for st in s["args"]:
                    if isinstance(st, dict) and st.get("image"):
                        st["image"] = _rewrite_asset_ref(st["image"])

    _rewrite_slots(root_slots)
    for fslots in folders.values():
        _rewrite_slots(fslots)

    manifest = {
        "format": "zandeck_deck_v1",
        "app_version": app_version,
        "deck_name": profile_name,
        "exported_at": datetime.now().isoformat(),
        "slots": root_slots,
        "folders": folders,
        "appearance": {
            "theme": (settings or {}).get("theme", "espresso"),
            "icon_set": (settings or {}).get("icon_set", "default"),
        },
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", json.dumps(manifest, indent=2))
        for fn, full in assets_to_pack.items():
            try:
                zf.write(full, f"assets/{fn}")
            except OSError:
                pass
    return buf.getvalue()


def clear_update_cache():
    with _UPDATE_CACHE_LOCK:
        _UPDATE_CACHE["ts"] = 0.0
        _UPDATE_CACHE["data"] = None


def check_github_updates_sync(
    *,
    app_version: str,
    repo_slug: str,
    force: bool = False,
    sim_update: bool = False,
    logger=None,
) -> dict:
    if sim_update:
        return {
            "current_version": app_version,
            "latest_version": "9.9.9",
            "update_available": True,
            "release_url": f"https://github.com/{repo_slug}/releases",
            "release_name": "v9.9.9 (Dev Simulated Release)",
            "checked": True,
        }
    now = time.time()
    with _UPDATE_CACHE_LOCK:
        if not force and _UPDATE_CACHE["data"] is not None and (now - _UPDATE_CACHE["ts"]) < 21600:
            return dict(_UPDATE_CACHE["data"])
    result = {
        "current_version": app_version,
        "latest_version": app_version,
        "update_available": False,
        "release_url": f"https://github.com/{repo_slug}/releases",
        "release_name": "",
        "checked": False,
    }
    try:
        r = requests.get(
            f"https://api.github.com/repos/{repo_slug}/releases/latest",
            headers={"Accept": "application/vnd.github+json", "User-Agent": f"ZandeckStudio/{app_version}"},
            timeout=4.0,
        )
        if r.status_code == 200:
            d = r.json()
            tag = str(d.get("tag_name") or "").strip()
            clean_ver = tag.lstrip("vV") if tag else app_version
            result["latest_version"] = clean_ver
            result["release_url"] = str(d.get("html_url") or result["release_url"])
            result["release_name"] = str(d.get("name") or tag)[:80]
            result["update_available"] = parse_ver_tuple(clean_ver) > parse_ver_tuple(app_version)
            result["checked"] = True
    except Exception as exc:
        if logger:
            logger.warning("Update check skipped: %s", exc)
    with _UPDATE_CACHE_LOCK:
        _UPDATE_CACHE["ts"] = now
        _UPDATE_CACHE["data"] = dict(result)
    return result


def load_raw_marketplace_registry(
    *,
    repo_slug: str,
    app_version: str,
    base_dir: str,
    force: bool = False,
) -> tuple[dict, str]:
    now = time.time()
    with _MARKETPLACE_LOCK:
        if not force and _MARKETPLACE_CACHE["data"] is not None and (now - _MARKETPLACE_CACHE["ts"]) < 600:
            return copy.deepcopy(_MARKETPLACE_CACHE["data"]), _MARKETPLACE_CACHE["source"]
    reg_data = None
    source = "local"
    try:
        url = f"https://raw.githubusercontent.com/{repo_slug}/main/registry.json"
        r = requests.get(url, headers={"User-Agent": f"ZandeckStudio/{app_version}"}, timeout=4.0)
        if r.status_code == 200:
            parsed = r.json()
            if isinstance(parsed, dict) and isinstance(parsed.get("addons"), list):
                reg_data = parsed
                source = "github"
    except Exception:
        pass
    if reg_data is None:
        local_path = os.path.join(base_dir, "registry.json")
        if os.path.isfile(local_path):
            try:
                with open(local_path, "r", encoding="utf-8") as f:
                    parsed = json.load(f)
                if isinstance(parsed, dict) and isinstance(parsed.get("addons"), list):
                    reg_data = parsed
                    source = "local"
            except Exception:
                pass
    if reg_data is None:
        reg_data = {"schema_version": 1, "addons": []}
        source = "empty"
    with _MARKETPLACE_LOCK:
        _MARKETPLACE_CACHE["ts"] = now
        _MARKETPLACE_CACHE["data"] = copy.deepcopy(reg_data)
        _MARKETPLACE_CACHE["source"] = source
    return reg_data, source


def build_marketplace_payload(
    *,
    repo_slug: str,
    app_version: str,
    base_dir: str,
    loaded_addons: dict,
    force: bool = False,
) -> dict:
    reg_data, source = load_raw_marketplace_registry(
        repo_slug=repo_slug,
        app_version=app_version,
        base_dir=base_dir,
        force=force,
    )
    enriched = []
    for item in reg_data.get("addons") or []:
        if not isinstance(item, dict) or not item.get("id"):
            continue
        aid = str(item["id"]).strip().lower()
        ver = str(item.get("version") or "1.0.0").strip()
        loaded = loaded_addons.get(aid)
        inst_ver = str((loaded or {}).get("manifest", {}).get("version") or "").strip() if loaded else ""
        installed = loaded is not None
        update_avail = bool(installed and inst_ver and parse_ver_tuple(ver) > parse_ver_tuple(inst_ver))
        entry = dict(item)
        entry["id"] = aid
        entry["version"] = ver
        entry["installed"] = installed
        entry["installed_version"] = inst_ver
        entry["update_available"] = update_avail
        enriched.append(entry)
    return {
        "ok": True,
        "source": source,
        "addons": enriched,
    }
