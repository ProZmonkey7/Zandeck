import asyncio
import copy
import glob
import importlib.util
import io
import json
import os
import py_compile
import struct
import sys
import tempfile
import unittest
import zipfile

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

import esp32_bridge
import main


class FakeUploadFile:
    def __init__(self, filename: str, data: bytes):
        self.filename = filename
        self._data = data

    async def read(self) -> bytes:
        return self._data


class ZandeckSmokeTests(unittest.TestCase):
    def test_core_python_files_compile(self):
        core_files = [
            "main.py",
            "esp32_bridge.py",
            "desktop_app.py",
            "audio_switch.py",
            "theme_shell.py",
            os.path.join("server", "bundles.py"),
            os.path.join("server", "discord_ipc.py"),
            os.path.join("server", "system_utils.py"),
        ]
        for rel in core_files:
            full = os.path.join(ROOT_DIR, rel)
            self.assertTrue(os.path.isfile(full), f"Missing {rel}")
            py_compile.compile(full, doraise=True)

    def test_bundled_addons_compile_and_have_manifests(self):
        addon_files = sorted(glob.glob(os.path.join(ROOT_DIR, "addons", "*.py")))
        self.assertGreater(len(addon_files), 0)
        for path in addon_files:
            py_compile.compile(path, doraise=True)
            base = os.path.basename(path)
            if base.startswith("_"):
                continue
            spec = importlib.util.spec_from_file_location(f"addon_check_{base[:-3]}", path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            manifest = getattr(mod, "ADDON", None)
            self.assertIsInstance(manifest, dict, f"{base} missing ADDON dict")
            for req in ("id", "name", "version", "description"):
                self.assertIn(req, manifest, f"{base} missing ADDON['{req}']")

    def test_dynamic_screen_geometry_fits_bounds(self):
        cases = [
            (480, 320),
            (480, 272),
            (320, 240),
            (800, 480),
            (1024, 600),
        ]
        for w, h in cases:
            g = esp32_bridge.get_screen_geometry({"w": w, "h": h})
            self.assertEqual(g["screen_w"], w)
            self.assertEqual(g["screen_h"], h)
            total_w = g["pad_x"] * 2 + g["tile_w"] * 5 + g["gap_x"] * 4
            total_h = g["pad_y"] * 2 + g["tile_h"] * 3 + g["gap_y"] * 2
            self.assertLessEqual(total_w, w, f"Width overflow for {w}x{h}: {total_w}")
            self.assertLessEqual(total_h, h, f"Height overflow for {w}x{h}: {total_h}")
            self.assertGreater(g["tile_w"], 20)
            self.assertGreater(g["tile_h"], 20)

    def test_version_tuple_comparison(self):
        self.assertGreater(main._parse_ver_tuple("1.1.0"), main._parse_ver_tuple("1.0.0"))
        self.assertGreater(main._parse_ver_tuple("1.10.0"), main._parse_ver_tuple("1.2.0"))
        self.assertEqual(main._parse_ver_tuple("v1.1.0"), main._parse_ver_tuple("1.1.0"))

    def test_diagnostics_redacts_secrets_and_data_uris(self):
        orig_data = copy.deepcopy(main.PAD_DATA)
        try:
            main.PAD_DATA["settings"]["_test_api_token"] = "super_secret_token_999"
            main.PAD_DATA["settings"]["_test_blob"] = "data:image/png;base64," + ("A" * 400)
            raw = main._build_diagnostics_zip_bytes()
            with zipfile.ZipFile(io.BytesIO(raw), "r") as zf:
                names = zf.namelist()
                self.assertIn("system_info.json", names)
                self.assertIn("sanitized_config.json", names)
                cfg_text = zf.read("sanitized_config.json").decode("utf-8")
                self.assertNotIn("super_secret_token_999", cfg_text)
                self.assertIn("[REDACTED]", cfg_text)
                self.assertNotIn("A" * 200, cfg_text)
                self.assertIn("<data:image/png;base64,", cfg_text)
        finally:
            main.PAD_DATA.clear()
            main.PAD_DATA.update(orig_data)

    def test_zandeck_bundle_roundtrip_and_invalid_archive(self):
        orig_save = main.save_config
        orig_sync = main._sync_active_device_snapshot
        orig_b_state = main.broadcast_state
        orig_b_dev = main.broadcast_devices
        orig_uploads = main.UPLOADS_DIR
        orig_profiles = copy.deepcopy(main.PAD_DATA.get("profiles", {}))
        orig_active = main.PAD_DATA.get("active_profile")

        async def _noop(*args, **kwargs):
            pass

        with tempfile.TemporaryDirectory() as tmp_uploads:
            main.UPLOADS_DIR = tmp_uploads
            main.save_config = lambda d: None
            main._sync_active_device_snapshot = lambda: None
            main.broadcast_state = _noop
            main.broadcast_devices = _noop
            try:
                asset_name = "smoke_icon.png"
                with open(os.path.join(tmp_uploads, asset_name), "wb") as f:
                    f.write(b"\x89PNG\r\n\x1a\nSMOKE")

                main.PAD_DATA["profiles"]["_SmokeDeck"] = {
                    "1": {
                        "label": "Copy",
                        "action": "hotkey",
                        "args": ["ctrl", "c"],
                        "image": f"/uploads/{asset_name}",
                    },
                    "2": {
                        "label": "Tools",
                        "action": "open_folder",
                        "args": ["__folder___smoke_sub"],
                    },
                    "3": {
                        "label": "Mode",
                        "action": "toggle",
                        "args": [
                            {"label": "A", "image": f"/uploads/{asset_name}"},
                            {"label": "B", "image": ""},
                        ],
                    },
                }
                main.PAD_DATA["profiles"]["__folder___smoke_sub"] = {
                    "1": {"label": "Back", "action": "folder_back", "args": []},
                    "2": {
                        "label": "Pad",
                        "action": "launch",
                        "args": ["notepad.exe"],
                        "bg_image": f"/uploads/{asset_name}",
                    },
                }

                bundle = main._build_zandeck_bundle_bytes("_SmokeDeck")
                self.assertIsNotNone(bundle)
                with zipfile.ZipFile(io.BytesIO(bundle), "r") as zf:
                    manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
                    self.assertEqual(manifest["format"], "zandeck_deck_v1")
                    self.assertEqual(manifest["deck_name"], "_SmokeDeck")
                    self.assertIn("__folder___smoke_sub", manifest["folders"])
                    self.assertEqual(manifest["slots"]["1"]["image"], f"zandeck-asset://{asset_name}")
                    self.assertIn(f"assets/{asset_name}", zf.namelist())

                res = asyncio.run(main.api_deck_import(FakeUploadFile("smoke.zandeck", bundle)))
                self.assertTrue(res.get("ok"))
                self.assertEqual(res.get("profile"), "_SmokeDeck (2)")
                self.assertEqual(res.get("folders_imported"), 1)
                self.assertEqual(res.get("assets_imported"), 1)

                imported = main.PAD_DATA["profiles"]["_SmokeDeck (2)"]
                new_img = imported["1"]["image"]
                self.assertTrue(new_img.startswith("/uploads/"))
                self.assertEqual(imported["3"]["args"][0]["image"], new_img)
                remapped_fk = imported["2"]["args"][0]
                self.assertTrue(remapped_fk.startswith("__folder__"))
                self.assertNotEqual(remapped_fk, "__folder___smoke_sub")
                self.assertEqual(main.PAD_DATA["profiles"][remapped_fk]["2"]["bg_image"], new_img)
                self.assertTrue(os.path.isfile(os.path.join(tmp_uploads, os.path.basename(new_img))))

                bad = asyncio.run(main.api_deck_import(FakeUploadFile("bad.zandeck", b"not-a-zip-archive-bytes")))
                self.assertEqual(getattr(bad, "status_code", 200), 400)
            finally:
                main.UPLOADS_DIR = orig_uploads
                main.PAD_DATA["profiles"] = orig_profiles
                main.PAD_DATA["active_profile"] = orig_active
                main.save_config = orig_save
                main._sync_active_device_snapshot = orig_sync
                main.broadcast_state = orig_b_state
                main.broadcast_devices = orig_b_dev

    def test_stl_models_and_frontend_hooks(self):
        stl_dir = os.path.join(ROOT_DIR, "static", "models")
        expected = [
            "rp2040-zero.stl",
            "esp32-wroom.stl",
            "esp32-s3.stl",
            "guition-43.stl",
            "esp32-cyd-28.stl",
        ]
        for fn in expected:
            p = os.path.join(stl_dir, fn)
            self.assertTrue(os.path.isfile(p), f"Missing STL {fn}")
            with open(p, "rb") as f:
                data = f.read()
            self.assertGreaterEqual(len(data), 84)
            tri_count = struct.unpack("<I", data[80:84])[0]
            self.assertGreater(tri_count, 100)
            self.assertEqual(len(data), 84 + tri_count * 50)

        frontend_files = [
            os.path.join(ROOT_DIR, "static", "config.html"),
            os.path.join(ROOT_DIR, "static", "css", "studio.css"),
            os.path.join(ROOT_DIR, "static", "js", "example_boards.js"),
            os.path.join(ROOT_DIR, "static", "js", "webgl_devices.js"),
            os.path.join(ROOT_DIR, "static", "js", "onboarding_dev.js"),
        ]
        combined_ui = ""
        for fp in frontend_files:
            self.assertTrue(os.path.isfile(fp), f"Missing frontend asset {fp}")
            with open(fp, "r", encoding="utf-8") as f:
                combined_ui += f.read() + "\n"
        for hook in ("import-zandeck-input", "importZandeckBundle", "renderDevicesGrid", "checkForAppUpdates", "renderLiveDeckScreenCanvas", "double-tap-details", "dev-set-grid", "openOnboardingWizard", "switchAddonsSubtab"):
            self.assertIn(hook, combined_ui)

    def test_firmware_platformio_envs_present(self):
        ini_path = os.path.join(ROOT_DIR, "firmware", "platformio.ini")
        self.assertTrue(os.path.isfile(ini_path))
        with open(ini_path, "r", encoding="utf-8") as f:
            ini_text = f.read()
        for env_name in ("rp2040-zero", "esp32-wroom", "esp32-s2", "esp32-s3", "esp32-cyd-28", "guition-43"):
            self.assertIn(f"[env:{env_name}]", ini_text)

    def test_primary_device_matching_uses_hardware_not_active_tab(self):
        devs = {
            "dev_wroom": {"id": "dev_wroom", "name": "Zandeck Pad", "model": "esp32-wroom", "port": "COM8"},
            "dev_rp": {"id": "dev_rp", "name": "RP2040-Zero #2", "model": "rp2040-zero", "port": "COM7"},
        }
        matched = main._match_primary_device_id(devs, "COM7", {"board": "RP2040-Zero"}, "dev_wroom")
        self.assertEqual(matched, "dev_rp")
        matched_swapped_port = main._match_primary_device_id(devs, "COM8", {"board": "RP2040-Zero"}, "dev_wroom")
        self.assertEqual(matched_swapped_port, "dev_rp")

    def test_double_tap_and_single_tap_dispatch(self):
        orig_profiles = copy.deepcopy(main.PAD_DATA.get("profiles", {}))
        orig_active = main.PAD_DATA.get("active_profile")
        orig_exec = main.execute_macro
        fired = []

        async def fake_exec(action, args, **kwargs):
            fired.append((action, list(args or [])))

        main.execute_macro = fake_exec
        try:
            main.PAD_DATA["profiles"]["_DtTest"] = {
                "1": {
                    "label": "Media",
                    "action": "hotkey",
                    "args": ["play/pause media"],
                    "double_tap": {
                        "action": "hotkey",
                        "args": ["next track"],
                        "window_ms": 180,
                    },
                }
            }
            main.PAD_DATA["active_profile"] = "_DtTest"

            async def _run():
                await main.handle_slot_press_down("1", "test_src", allow_repeat=False)
                await asyncio.sleep(0.05)
                await main.handle_slot_press_down("1", "test_src", allow_repeat=False)
                await asyncio.sleep(0.24)
                self.assertEqual(fired, [("hotkey", ["next track"])])

                fired.clear()
                await main.handle_slot_press_down("1", "test_src", allow_repeat=False)
                await asyncio.sleep(0.24)
                self.assertEqual(fired, [("hotkey", ["play/pause media"])])

            asyncio.run(_run())
        finally:
            main.execute_macro = orig_exec
            main.PAD_DATA["profiles"] = orig_profiles
            main.PAD_DATA["active_profile"] = orig_active
            for t in list(main._DT_TASKS.values()):
                t.cancel()
            main._DT_TASKS.clear()

    def test_custom_grid_sizes_geometry_bounds(self):
        for w, h in ((320, 240), (480, 320), (800, 480)):
            for cols, rows in ((3, 2), (4, 3), (5, 3), (6, 4)):
                g = esp32_bridge.get_screen_geometry({"w": w, "h": h}, cols=cols, rows=rows)
                self.assertEqual(g["cols"], cols)
                self.assertEqual(g["rows"], rows)
                self.assertEqual(g["slot_count"], cols * rows)
                total_w = g["pad_x"] * 2 + g["tile_w"] * cols + g["gap_x"] * (cols - 1)
                total_h = g["pad_y"] * 2 + g["tile_h"] * rows + g["gap_y"] * (rows - 1)
                self.assertLessEqual(total_w, w)
                self.assertLessEqual(total_h, h)
                self.assertGreaterEqual(g["tile_w"], 24)
                self.assertGreaterEqual(g["tile_h"], 24)

    def test_dev_sandbox_locked_when_frozen(self):
        orig_frozen = main.IS_FROZEN
        try:
            main.IS_FROZEN = True
            r_frozen = asyncio.run(main.api_dev_info())
            self.assertEqual(getattr(r_frozen, "status_code", 200), 404)

            main.IS_FROZEN = False
            r_dev = asyncio.run(main.api_dev_info())
            self.assertIsInstance(r_dev, dict)
            self.assertTrue(r_dev.get("dev_mode"))
        finally:
            main.IS_FROZEN = orig_frozen

    def test_marketplace_registry_valid_and_loads(self):
        reg_path = os.path.join(ROOT_DIR, "registry.json")
        self.assertTrue(os.path.isfile(reg_path))
        with open(reg_path, "r", encoding="utf-8") as f:
            reg = json.load(f)
        self.assertEqual(reg.get("schema_version"), 1)
        self.assertGreater(len(reg.get("addons") or []), 0)
        for item in reg["addons"]:
            for k in ("id", "name", "version", "filename", "download_url"):
                self.assertTrue(item.get(k), f"Missing {k} in registry entry {item}")
        payload = main._get_marketplace_payload_sync(force=False)
        self.assertTrue(payload.get("ok"))
        self.assertGreater(len(payload.get("addons") or []), 0)
        self.assertIn("installed", payload["addons"][0])


if __name__ == "__main__":
    unittest.main()
