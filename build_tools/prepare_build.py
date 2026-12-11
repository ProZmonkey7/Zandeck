"""
build_tools/prepare_build.py - Pre-build helper for Zandeck Windows Installer

1. Generates crisp multi-resolution static/zandeck.ico and static/icon.png if missing.
2. With --prebuilt-firmware: compiles all 5 ESP32 firmware variants via PlatformIO and
   merges bootloader + partition table + app into single flashable 0x0 binaries inside
   firmware/prebuilt/ so Zandeck-Setup.exe can flash any board out of the box without
   requiring Python or PlatformIO on the end user's PC.
"""
import argparse
import os
import shutil
import subprocess
import sys

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATIC_DIR = os.path.join(ROOT_DIR, "static")
FIRMWARE_DIR = os.path.join(ROOT_DIR, "firmware")
PREBUILT_DIR = os.path.join(FIRMWARE_DIR, "prebuilt")

# (pio_env, chip, bootloader_offset)
FIRMWARE_TARGETS = [
    ("esp32-s3", "esp32s3", "0x0"),
    ("esp32-s3-uart", "esp32s3", "0x0"),
    ("esp32-s2", "esp32s2", "0x1000"),
    ("esp32-s2-uart", "esp32s2", "0x1000"),
    ("esp32-wroom", "esp32", "0x1000"),
]


def ensure_app_icons() -> None:
    os.makedirs(STATIC_DIR, exist_ok=True)
    ico_path = os.path.join(STATIC_DIR, "zandeck.ico")
    png_path = os.path.join(STATIC_DIR, "icon.png")

    try:
        from PIL import Image, ImageDraw
    except ImportError:
        print("[prepare_build] Pillow not installed; skipping automatic icon generation.")
        return

    if os.path.isfile(png_path) and not os.path.isfile(ico_path):
        im = Image.open(png_path).convert("RGBA")
        im.save(ico_path, format="ICO", sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)])
        print(f"[prepare_build] Converted existing static/icon.png -> {ico_path}")
        return

    if os.path.isfile(ico_path) and os.path.isfile(png_path):
        print("[prepare_build] Using existing static/icon.png and static/zandeck.ico")
        return

    # Render a 512x512 Zandeck 3x3 crimson-on-espresso pad glyph
    sz = 512
    im = Image.new("RGBA", (sz, sz), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)
    draw.rounded_rectangle([24, 24, sz - 24, sz - 24], radius=96, fill=(24, 16, 12, 255), outline=(66, 44, 32, 255), width=12)

    pad = 86
    gap = 26
    cell = (sz - pad * 2 - gap * 2) // 3
    for r in range(3):
        for c in range(3):
            x0 = pad + c * (cell + gap)
            y0 = pad + r * (cell + gap)
            is_accent = (r == 0 and c == 0) or (r == 1 and c == 1) or (r == 2 and c == 2)
            fill = (217, 32, 32, 255) if is_accent else (44, 31, 24, 255)
            outline = (255, 86, 86, 255) if is_accent else (82, 58, 44, 255)
            draw.rounded_rectangle([x0, y0, x0 + cell, y0 + cell], radius=22, fill=fill, outline=outline, width=6)

    if not os.path.isfile(png_path):
        im.resize((256, 256), Image.Resampling.LANCZOS).save(png_path, format="PNG")
        print(f"[prepare_build] Generated {png_path}")
    if not os.path.isfile(ico_path):
        im.save(ico_path, format="ICO", sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)])
        print(f"[prepare_build] Generated {ico_path}")


def _find_pio() -> list[str] | None:
    w = shutil.which("pio") or shutil.which("platformio")
    if w:
        return [w]
    home = os.path.expanduser("~")
    for cand in (
        os.path.join(home, ".platformio", "penv", "Scripts", "pio.exe"),
        os.path.join(home, ".platformio", "penv", "bin", "pio"),
    ):
        if os.path.isfile(cand):
            return [cand]
    try:
        r = subprocess.run([sys.executable, "-m", "platformio", "--version"], capture_output=True)
        if r.returncode == 0:
            return [sys.executable, "-m", "platformio"]
    except Exception:
        pass
    return None


def build_prebuilt_firmware() -> None:
    pio = _find_pio()
    if not pio:
        print("[prepare_build] ERROR: PlatformIO not found. Install with: pip install platformio esptool")
        sys.exit(1)
    if not os.path.isfile(os.path.join(FIRMWARE_DIR, "platformio.ini")):
        print("[prepare_build] ERROR: firmware/platformio.ini not found.")
        sys.exit(1)

    os.makedirs(PREBUILT_DIR, exist_ok=True)

    for env_name, chip, boot_offset in FIRMWARE_TARGETS:
        print(f"\n[prepare_build] Building firmware for {env_name} ({chip})...")
        rc = subprocess.call(pio + ["run", "-d", FIRMWARE_DIR, "-e", env_name])
        if rc != 0:
            print(f"[prepare_build] ERROR: PlatformIO build failed for {env_name}")
            sys.exit(rc)

        build_dir = os.path.join(FIRMWARE_DIR, ".pio", "build", env_name)
        bootloader = os.path.join(build_dir, "bootloader.bin")
        partitions = os.path.join(build_dir, "partitions.bin")
        firmware = os.path.join(build_dir, "firmware.bin")
        out_bin = os.path.join(PREBUILT_DIR, f"{env_name}.bin")

        for req in (bootloader, partitions, firmware):
            if not os.path.isfile(req):
                print(f"[prepare_build] ERROR: Missing build artifact {req}")
                sys.exit(1)

        merge_cmd = [
            sys.executable, "-m", "esptool",
            "--chip", chip,
            "merge_bin",
            "-o", out_bin,
            "--flash_mode", "dio",
            "--flash_size", "4MB",
            boot_offset, bootloader,
            "0x8000", partitions,
            "0x10000", firmware,
        ]
        rc = subprocess.call(merge_cmd)
        if rc != 0:
            print(f"[prepare_build] ERROR: esptool merge_bin failed for {env_name}")
            sys.exit(rc)
        print(f"[prepare_build] Created merged firmware: {out_bin}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--prebuilt-firmware", action="store_true", help="Pre-compile all ESP32 merged .bin files")
    args = parser.parse_args()

    ensure_app_icons()
    if args.prebuilt_firmware:
        build_prebuilt_firmware()


if __name__ == "__main__":
    main()
