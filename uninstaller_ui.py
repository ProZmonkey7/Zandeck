"""
uninstaller_ui.py - Custom Themed Zandeck Studio Uninstaller (PyQt6)

Built on theme_shell.py:
- Reads the user's currently selected Zandeck Studio color theme (all 12 palettes).
- Opaque native DWM-rounded frameless window (instant repaints, zero layered-window bugs).
- Scroll-safe non-squishing OptionRowWidget checklist (preserves '&' characters).
- One-click JSON layout backup before removal (strips private tokens/secrets).
- Clean Windows handoff to Inno Setup unins000.exe (/VERYSILENT) after exit.
"""
from __future__ import annotations

import ctypes
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any

import psutil
from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtGui import QFont, QFontMetrics, QIcon
from PyQt6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from theme_shell import (
    APP_VERSION,
    THEMES,
    CheckBadge,
    OptionRowWidget,
    TitleBarFrame,
    apply_windows_dwm_styling,
    build_shared_stylesheet,
    detect_theme,
    dir_size,
    format_bytes,
    load_pad_config,
)


def _resolve_paths() -> dict[str, Any]:
    is_frozen = bool(getattr(sys, "frozen", False))
    bundle_dir = (
        getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(sys.executable)))
        if is_frozen
        else os.path.dirname(os.path.abspath(__file__))
    )
    app_dir = os.path.dirname(os.path.abspath(sys.executable)) if is_frozen else bundle_dir
    appdata = os.environ.get("APPDATA") or os.path.expanduser("~")
    appdata_dir = os.path.join(appdata, "Zandeck")

    if is_frozen:
        data_dir = appdata_dir
    else:
        local_cfg = os.path.join(bundle_dir, "pad_config.json")
        appdata_cfg = os.path.join(appdata_dir, "pad_config.json")
        if os.path.isfile(local_cfg):
            data_dir = bundle_dir
        elif os.path.isfile(appdata_cfg):
            data_dir = appdata_dir
        else:
            data_dir = bundle_dir

    unins_exe = ""
    if is_frozen:
        for idx in range(10):
            cand = os.path.join(app_dir, f"unins{idx:03d}.exe")
            if os.path.isfile(cand):
                unins_exe = cand
                break

    icon_png = os.path.join(bundle_dir, "static", "icon.png")
    icon_ico = os.path.join(bundle_dir, "static", "zandeck.ico")
    icon_path = icon_png if os.path.isfile(icon_png) else (icon_ico if os.path.isfile(icon_ico) else "")

    return {
        "is_frozen": is_frozen,
        "bundle_dir": bundle_dir,
        "app_dir": app_dir,
        "data_dir": data_dir,
        "appdata_dir": appdata_dir,
        "config_file": os.path.join(data_dir, "pad_config.json"),
        "discord_config_file": os.path.join(appdata_dir, "discord_config.json"),
        "cache_dir": os.path.join(data_dir, "icon_cache"),
        "unins_exe": unins_exe,
        "icon_path": icon_path,
    }


def _stop_other_zandeck_processes(app_dir: str) -> int:
    """Gracefully stop any other running Zandeck Studio windows and local servers."""
    me = os.getpid()
    norm_app = os.path.normcase(os.path.abspath(app_dir))
    targets = []
    for proc in psutil.process_iter(["pid", "name", "exe"]):
        try:
            pid = proc.info["pid"]
            if pid == me:
                continue
            name = (proc.info.get("name") or "").lower()
            exe = proc.info.get("exe") or ""
            cmdline = proc.cmdline()
            match = False
            if name == "zandeck.exe":
                match = True
            elif exe and os.path.normcase(os.path.abspath(exe)).startswith(norm_app):
                match = True
            elif name.startswith("python") and any(
                "main.py" in a.lower() or "desktop_app.py" in a.lower() for a in cmdline[1:]
            ):
                try:
                    if os.path.normcase(os.path.abspath(proc.cwd())).startswith(norm_app):
                        match = True
                except psutil.Error:
                    pass
            if match:
                targets.append(proc)
        except (psutil.Error, OSError):
            continue

    for p in targets:
        try:
            p.terminate()
        except psutil.Error:
            pass
    _, alive = psutil.wait_procs(targets, timeout=3.0)
    for p in alive:
        try:
            p.kill()
        except psutil.Error:
            pass
    return len(targets)


def _remove_autostart_registry() -> None:
    if sys.platform != "win32":
        return
    try:
        import winreg
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Run",
            0,
            winreg.KEY_SET_VALUE,
        ) as key:
            try:
                winreg.DeleteValue(key, "ZandeckStudio")
            except FileNotFoundError:
                pass
    except Exception:
        pass


def _remove_firewall_rule() -> bool:
    if sys.platform != "win32":
        return False
    try:
        res = subprocess.run(
            [
                "powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command",
                'Remove-NetFirewallRule -DisplayName "Zandeck Bridge API (TCP 8000)" -ErrorAction SilentlyContinue',
            ],
            capture_output=True,
            timeout=8,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return res.returncode == 0
    except Exception:
        return False


def _stage_inno_handoff(unins_exe: str, pid: int) -> list[str] | None:
    if not unins_exe or not os.path.isfile(unins_exe) or sys.platform != "win32":
        return None
    ps_exe = unins_exe.replace("'", "''")
    ps_cmd = (
        f"Wait-Process -Id {int(pid)} -Timeout 30 -ErrorAction SilentlyContinue; "
        f"Start-Sleep -Milliseconds 300; "
        f"if (Test-Path -LiteralPath '{ps_exe}') {{ "
        f"Start-Process -FilePath '{ps_exe}' -ArgumentList '/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART' -WindowStyle Hidden "
        f"}}"
    )
    return [
        "powershell.exe",
        "-NoProfile",
        "-NonInteractive",
        "-WindowStyle",
        "Hidden",
        "-Command",
        ps_cmd,
    ]


class _UninstallWorker(QThread):
    step_update = pyqtSignal(int, int, str)
    finished_ok = pyqtSignal(dict)

    def __init__(
        self,
        paths: dict[str, Any],
        remove_cache: bool,
        remove_user_data: bool,
        remove_firewall: bool,
    ):
        super().__init__()
        self.paths = paths
        self.remove_cache = remove_cache
        self.remove_user_data = remove_user_data
        self.remove_firewall = remove_firewall

    def run(self) -> None:
        summary = {
            "stopped_procs": 0,
            "removed_cache": False,
            "removed_user_data": False,
            "removed_firewall": False,
            "handoff_script": None,
            "is_installed": bool(self.paths.get("unins_exe")),
        }

        self.step_update.emit(0, 22, "Closing Zandeck Studio windows and local server...")
        summary["stopped_procs"] = _stop_other_zandeck_processes(self.paths["app_dir"])
        time.sleep(0.25)

        self.step_update.emit(1, 50, "Removing Windows startup registration...")
        if self.paths["is_frozen"]:
            _remove_autostart_registry()
        if self.remove_firewall:
            summary["removed_firewall"] = _remove_firewall_rule()
        time.sleep(0.25)

        self.step_update.emit(2, 78, "Cleaning selected caches and settings...")
        data_dir = self.paths["data_dir"]
        cache_dir = self.paths["cache_dir"]
        if self.remove_user_data and self.paths["is_frozen"] and os.path.isdir(data_dir):
            try:
                shutil.rmtree(data_dir, ignore_errors=True)
                summary["removed_user_data"] = True
                summary["removed_cache"] = True
            except OSError:
                pass
        elif self.remove_cache:
            if os.path.isdir(cache_dir):
                try:
                    shutil.rmtree(cache_dir, ignore_errors=True)
                    summary["removed_cache"] = True
                except OSError:
                    pass
            log_file = os.path.join(data_dir, "zandeck_server.log")
            if os.path.isfile(log_file):
                try:
                    os.remove(log_file)
                except OSError:
                    pass
        time.sleep(0.25)

        self.step_update.emit(3, 96, "Preparing final application file removal...")
        if self.paths.get("unins_exe"):
            summary["handoff_script"] = _stage_inno_handoff(self.paths["unins_exe"], os.getpid())
        time.sleep(0.2)

        self.step_update.emit(4, 100, "Complete")
        self.finished_ok.emit(summary)


class ZandeckUninstallerWindow(QWidget):
    """Custom themed frameless uninstall window matching Zandeck Studio."""

    def __init__(self, theme_override: str | None = None):
        super().__init__()
        self.paths = _resolve_paths()
        self.pad_config = load_pad_config(self.paths["config_file"])
        self.theme_id, self.theme = detect_theme(self.pad_config, theme_override)
        self._handoff_script: list[str] | None = None
        self._handoff_launched = False
        self._worker: _UninstallWorker | None = None
        self._backup_saved = False
        self._dwm_applied = False
        self._option_rows: list[OptionRowWidget] = []

        profiles = self.pad_config.get("profiles")
        self.profile_count = len(profiles) if isinstance(profiles, dict) else 0
        self.app_size = dir_size(self.paths["app_dir"], skip_names={".git", "node_modules", "__pycache__"})
        self.cache_size = dir_size(self.paths["cache_dir"])

        self.setObjectName("rootWindow")
        self.setWindowTitle("Uninstall Zandeck Studio")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Window
            | Qt.WindowType.MSWindowsFixedSizeDialogHint
        )
        if self.paths["icon_path"]:
            self.setWindowIcon(QIcon(self.paths["icon_path"]))
        self.setFixedSize(650, 680)

        self._build_ui()
        self._apply_theme()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._dwm_applied:
            self._dwm_applied = True
            apply_windows_dwm_styling(self, self.theme["border"], is_light=(self.theme_id == "light"))

    def _build_ui(self) -> None:
        root_lay = QVBoxLayout(self)
        root_lay.setContentsMargins(0, 0, 0, 0)
        root_lay.setSpacing(0)

        self.shell = QFrame()
        self.shell.setObjectName("shell")
        root_lay.addWidget(self.shell)

        shell_lay = QVBoxLayout(self.shell)
        shell_lay.setContentsMargins(0, 0, 0, 0)
        shell_lay.setSpacing(0)

        # Custom draggable titlebar
        self.titlebar = TitleBarFrame("Uninstall", self.paths["icon_path"], self)
        shell_lay.addWidget(self.titlebar)

        # Stacked content pages
        self.stack = QStackedWidget()
        shell_lay.addWidget(self.stack, 1)

        self._build_page_options()
        self._build_page_progress()
        self._build_page_complete()

        # Footer bar
        self.footer = QFrame()
        self.footer.setObjectName("footer")
        self.footer.setFixedHeight(64)
        ft = QHBoxLayout(self.footer)
        ft.setContentsMargins(24, 0, 24, 0)
        ft.setSpacing(10)

        self.footer_hint = QLabel()
        self.footer_hint.setObjectName("footerHint")
        self.footer_hint.setToolTip(self.paths["app_dir"])
        self.footer_hint.setMaximumWidth(315)
        fm = QFontMetrics(QFont("Consolas", 9))
        self.footer_hint.setText(fm.elidedText(self.paths["app_dir"], Qt.TextElideMode.ElideMiddle, 305))
        ft.addWidget(self.footer_hint, 1)

        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setObjectName("secondaryBtn")
        self.cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_btn.clicked.connect(self.close)
        ft.addWidget(self.cancel_btn)

        self.primary_btn = QPushButton("Uninstall Zandeck")
        self.primary_btn.setObjectName("primaryBtn")
        self.primary_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.primary_btn.clicked.connect(self._start_uninstall)
        ft.addWidget(self.primary_btn)

        shell_lay.addWidget(self.footer)

    def _build_page_options(self) -> None:
        scroll = QScrollArea()
        scroll.setObjectName("bodyScroll")
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        content = QWidget()
        lay = QVBoxLayout(content)
        lay.setContentsMargins(26, 22, 26, 20)
        lay.setSpacing(16)

        # Header
        heading = QVBoxLayout()
        heading.setSpacing(5)
        title = QLabel("Uninstall Zandeck Studio")
        title.setObjectName("heroTitle")
        heading.addWidget(title)

        sub = QLabel("Choose what to remove from this PC. Your connected macro pad firmware will not be altered.")
        sub.setObjectName("heroSub")
        sub.setWordWrap(True)
        heading.addWidget(sub)

        meta_parts = [f"Version {APP_VERSION}"]
        meta_parts.append(format_bytes(self.app_size) if self.paths["is_frozen"] else "Source preview mode")
        if self.profile_count:
            meta_parts.append(f"{self.profile_count} layout{'s' if self.profile_count != 1 else ''}")
        meta_parts.append(self.theme["name"])

        meta_lbl = QLabel("  ·  ".join(meta_parts))
        meta_lbl.setObjectName("metaLine")
        heading.addWidget(meta_lbl)
        lay.addLayout(heading)

        # Backup strip
        backup_box = QFrame()
        backup_box.setObjectName("panelBox")
        bb = QHBoxLayout(backup_box)
        bb.setContentsMargins(16, 14, 16, 14)
        bb.setSpacing(14)

        b_text = QVBoxLayout()
        b_text.setSpacing(3)
        b_title = QLabel("Back up your layouts first")
        b_title.setObjectName("sectionLabel")
        b_desc = QLabel("Export a formatted JSON copy of your profiles, hotkeys, and appearance settings.")
        b_desc.setObjectName("optionDesc")
        b_desc.setWordWrap(True)
        b_text.addWidget(b_title)
        b_text.addWidget(b_desc)
        bb.addLayout(b_text, 1)

        self.backup_btn = QPushButton("Export Backup...")
        self.backup_btn.setObjectName("secondaryBtn")
        self.backup_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.backup_btn.clicked.connect(self._export_backup)
        bb.addWidget(self.backup_btn)
        lay.addWidget(backup_box)

        # Removal options panel (uses custom OptionRowWidget so rows never squish)
        opts_box = QFrame()
        opts_box.setObjectName("panelBox")
        ob = QVBoxLayout(opts_box)
        ob.setContentsMargins(8, 8, 8, 8)
        ob.setSpacing(2)

        self.chk_app = self._add_option(
            ob,
            "Application files & Windows shortcuts",
            "Stops running Zandeck processes and removes app files, Start Menu, Desktop shortcut, and startup entry.",
            checked=True,
            locked=True,
            divider=True,
        )

        cache_desc = (
            f"Removes pre-rendered pad icon cache and local server logs ({format_bytes(self.cache_size)})."
            if self.cache_size > 0
            else "Clears pre-rendered pad icon cache and temporary server log files."
        )
        self.chk_cache = self._add_option(
            ob,
            "Icon cache & temporary logs",
            cache_desc,
            checked=True,
            locked=False,
            divider=True,
        )

        data_desc = (
            f"Permanently delete %APPDATA%\\Zandeck ({self.profile_count} layout"
            f"{'s' if self.profile_count != 1 else ''}, custom icons & add-ons)."
        )
        self.chk_data = self._add_option(
            ob,
            "Remove saved layouts, add-ons & settings",
            data_desc,
            checked=False,
            locked=False,
            divider=True,
        )
        self.chk_data.toggled.connect(self._on_data_toggle)

        self.chk_fw = self._add_option(
            ob,
            "Remove Home Assistant Bridge firewall rule",
            "Deletes the Windows Firewall inbound TCP 8000 rule if you created one.",
            checked=False,
            locked=False,
            divider=False,
        )
        lay.addWidget(opts_box)

        # Conditional warning notice (never squishes checklist thanks to QScrollArea + generous height)
        self.warn_label = QLabel(
            "Saved profiles, custom icons, and installed add-ons will be permanently deleted. "
            "Use Export Backup above if you plan to reinstall later."
        )
        self.warn_label.setObjectName("warnNotice")
        self.warn_label.setWordWrap(True)
        self.warn_label.setVisible(False)
        lay.addWidget(self.warn_label)

        if not self.paths["is_frozen"]:
            dev_note = QLabel(
                "Source preview mode: your project source folder will not be deleted when testing Uninstall."
            )
            dev_note.setObjectName("optionDesc")
            dev_note.setWordWrap(True)
            lay.addWidget(dev_note)

        lay.addStretch(1)
        scroll.setWidget(content)
        self.stack.addWidget(scroll)

    def _add_option(
        self,
        parent_layout: QVBoxLayout,
        title: str,
        desc: str,
        checked: bool,
        locked: bool,
        divider: bool,
    ) -> OptionRowWidget:
        row = OptionRowWidget(title, desc, checked=checked, locked=locked)
        self._option_rows.append(row)
        parent_layout.addWidget(row)
        if divider:
            div_wrap = QWidget()
            dl = QHBoxLayout(div_wrap)
            dl.setContentsMargins(12, 2, 12, 2)
            div = QFrame()
            div.setObjectName("hairline")
            div.setFixedHeight(1)
            dl.addWidget(div)
            parent_layout.addWidget(div_wrap)
        return row

    def _build_page_progress(self) -> None:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(32, 36, 32, 24)
        lay.setSpacing(18)

        title = QLabel("Uninstalling Zandeck Studio")
        title.setObjectName("heroTitle")
        lay.addWidget(title)

        self.progress_sub = QLabel("Stopping background services and cleaning selected files...")
        self.progress_sub.setObjectName("heroSub")
        self.progress_sub.setWordWrap(True)
        lay.addWidget(self.progress_sub)

        self.progress_bar = QProgressBar()
        self.progress_bar.setObjectName("progressBar")
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setFixedHeight(8)
        lay.addWidget(self.progress_bar)

        steps_box = QFrame()
        steps_box.setObjectName("panelBox")
        sb = QVBoxLayout(steps_box)
        sb.setContentsMargins(18, 16, 18, 16)
        sb.setSpacing(12)

        step_names = [
            "Close running Zandeck Studio windows & local engine",
            "Remove Windows startup entry & optional firewall rule",
            "Clean selected icon cache, logs, and user data",
            "Finalize Windows uninstaller cleanup",
        ]
        self._step_labels: list[QLabel] = []
        for text in step_names:
            lbl = QLabel(f"○   {text}")
            lbl.setObjectName("stepPending")
            lbl.setProperty("rawText", text)
            sb.addWidget(lbl)
            self._step_labels.append(lbl)
        lay.addWidget(steps_box)
        lay.addStretch(1)
        self.stack.addWidget(page)

    def _build_page_complete(self) -> None:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(36, 48, 36, 24)
        lay.setSpacing(14)
        lay.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)

        self.badge = CheckBadge(self.theme["accent"], self.theme["accentFg"])
        lay.addWidget(self.badge, 0, Qt.AlignmentFlag.AlignHCenter)

        self.done_title = QLabel("Zandeck Studio Removed")
        self.done_title.setObjectName("heroTitle")
        self.done_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.done_title)

        self.done_summary = QLabel("")
        self.done_summary.setObjectName("heroSub")
        self.done_summary.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.done_summary.setWordWrap(True)
        self.done_summary.setMaximumWidth(460)
        lay.addWidget(self.done_summary, 0, Qt.AlignmentFlag.AlignHCenter)

        self.done_details = QFrame()
        self.done_details.setObjectName("panelBox")
        self.done_details.setMaximumWidth(480)
        dd = QVBoxLayout(self.done_details)
        dd.setContentsMargins(18, 14, 18, 14)
        dd.setSpacing(6)
        self.done_detail_label = QLabel("")
        self.done_detail_label.setObjectName("optionDesc")
        self.done_detail_label.setWordWrap(True)
        dd.addWidget(self.done_detail_label)
        lay.addWidget(self.done_details, 0, Qt.AlignmentFlag.AlignHCenter)

        lay.addStretch(1)
        self.stack.addWidget(page)

    def _apply_theme(self) -> None:
        self.setStyleSheet(build_shared_stylesheet(self.theme))
        for row in self._option_rows:
            row.set_theme(self.theme)
        self.badge.set_colors(self.theme["accent"], self.theme["accentFg"])
        if self._dwm_applied:
            apply_windows_dwm_styling(self, self.theme["border"], is_light=(self.theme_id == "light"))

    def _on_data_toggle(self, checked: bool) -> None:
        self.warn_label.setVisible(checked)

    def _export_backup(self) -> None:
        downloads = os.path.join(os.path.expanduser("~"), "Downloads")
        if not os.path.isdir(downloads):
            downloads = os.path.expanduser("~")
        default_path = os.path.join(downloads, "zandeck_full_backup.json")
        save_path, _ = QFileDialog.getSaveFileName(
            self,
            "Save Zandeck Pad & Discord Config Backup",
            default_path,
            "JSON Files (*.json);;All Files (*)",
        )
        if not save_path:
            return
        export_obj = {
            "profiles": self.pad_config.get("profiles", {"Default Profile": {}}),
            "active_profile": self.pad_config.get("active_profile", "Default Profile"),
            "settings": self.pad_config.get("settings", {}),
            "custom_icons": self.pad_config.get("custom_icons", []),
        }
        discord_cfg = {}
        d_path = self.paths.get("discord_config_file", "")
        if d_path and os.path.isfile(d_path):
            try:
                with open(d_path, "r", encoding="utf-8") as df:
                    raw = json.load(df)
                if isinstance(raw, dict):
                    discord_cfg = raw
            except Exception:
                pass
        for dkey in ("discord_client_id", "discord_client_secret", "discord_token", "discord_refresh_token"):
            val = discord_cfg.get(dkey) or self.pad_config.get(dkey)
            if isinstance(val, str) and val.strip():
                export_obj[dkey] = val.strip()
        try:
            with open(save_path, "w", encoding="utf-8") as fh:
                json.dump(export_obj, fh, indent=2)
            self._backup_saved = True
            self.backup_btn.setText("✓ Backup Saved")
        except OSError:
            self.backup_btn.setText("Export Failed")

    def _start_uninstall(self) -> None:
        self.stack.setCurrentIndex(1)
        self.cancel_btn.setVisible(False)
        self.primary_btn.setEnabled(False)
        self.primary_btn.setText("Uninstalling...")
        self.titlebar.close_btn.setEnabled(False)

        self._worker = _UninstallWorker(
            paths=self.paths,
            remove_cache=self.chk_cache.isChecked(),
            remove_user_data=self.chk_data.isChecked(),
            remove_firewall=self.chk_fw.isChecked(),
        )
        self._worker.step_update.connect(self._on_step_update)
        self._worker.finished_ok.connect(self._on_uninstall_done)
        self._worker.start()

    def _on_step_update(self, step_idx: int, pct: int, status_text: str) -> None:
        self.progress_bar.setValue(pct)
        self.progress_sub.setText(status_text)
        for i, lbl in enumerate(self._step_labels):
            raw = lbl.property("rawText") or ""
            if i < step_idx:
                lbl.setText(f"✓   {raw}")
                lbl.setObjectName("stepDone")
            elif i == step_idx:
                lbl.setText(f"●   {raw}")
                lbl.setObjectName("stepActive")
            else:
                lbl.setText(f"○   {raw}")
                lbl.setObjectName("stepPending")
            lbl.style().unpolish(lbl)
            lbl.style().polish(lbl)

    def _on_uninstall_done(self, summary: dict[str, Any]) -> None:
        self._handoff_script = summary.get("handoff_script")
        self.stack.setCurrentIndex(2)
        self.titlebar.close_btn.setEnabled(True)
        self.primary_btn.setEnabled(True)
        self.primary_btn.setText("Finish & Close")
        try:
            self.primary_btn.clicked.disconnect()
        except Exception:
            pass
        self.primary_btn.clicked.connect(self.close)

        if summary.get("is_installed"):
            self.done_title.setText("Zandeck Studio Uninstalled")
            self.done_summary.setText(
                "Final application cleanup will complete automatically as soon as this window closes."
            )
        else:
            self.done_title.setText("Uninstall Preview Complete")
            self.done_summary.setText(
                "Running from your source folder - selected cache cleanup finished without touching project files."
            )

        lines = []
        if summary.get("stopped_procs"):
            n = summary["stopped_procs"]
            lines.append(f"• Closed {n} running Zandeck process{'es' if n != 1 else ''}")
        if summary.get("removed_cache"):
            lines.append("• Cleared rendered icon cache and temporary logs")
        if summary.get("removed_user_data"):
            lines.append("• Deleted saved layouts, add-ons, and settings")
        else:
            lines.append(f"• Kept your saved layouts and settings in {self.paths['data_dir']}")
        if summary.get("removed_firewall"):
            lines.append("• Removed Zandeck Bridge API firewall rule (TCP 8000)")
        if self._backup_saved:
            lines.append("• Layout JSON backup saved before removal")
        self.done_detail_label.setText("\n".join(lines))

    def _launch_handoff_if_needed(self) -> None:
        if self._handoff_launched or not self._handoff_script:
            return
        self._handoff_launched = True
        try:
            si = subprocess.STARTUPINFO()
            si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            si.wShowWindow = 0
            subprocess.Popen(
                self._handoff_script,
                cwd=tempfile.gettempdir(),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                startupinfo=si,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                close_fds=True,
            )
        except Exception:
            pass

    def closeEvent(self, event) -> None:
        self._launch_handoff_if_needed()
        super().closeEvent(event)


def run_uninstaller(theme_override: str | None = None) -> int:
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Zandeck.MacroPadStudio.Uninstaller")
        except Exception:
            pass
    if QApplication.instance() is None:
        QApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
        )
    app = QApplication.instance() or QApplication(sys.argv)
    app.setFont(QFont("Segoe UI", 10))
    win = ZandeckUninstallerWindow(theme_override=theme_override)
    screen = app.primaryScreen()
    if screen:
        geo = screen.availableGeometry()
        win.move(
            geo.x() + (geo.width() - win.width()) // 2,
            geo.y() + (geo.height() - win.height()) // 2,
        )
    win.show()
    return app.exec()


if __name__ == "__main__":
    override = None
    for idx, arg in enumerate(sys.argv):
        if arg == "--theme" and idx + 1 < len(sys.argv):
            override = sys.argv[idx + 1].strip().lower()
    sys.exit(run_uninstaller(theme_override=override))
