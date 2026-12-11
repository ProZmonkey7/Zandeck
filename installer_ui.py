"""
installer_ui.py - Custom Themed Zandeck Studio Windows Installer (PyQt6)

Matches uninstaller_ui.py 1:1 via theme_shell.py:
- Auto-detects existing Zandeck Studio install path and active color theme on upgrades.
- Interactive 12-theme color style picker live inside the installer (persists chosen theme
  into %APPDATA%\\Zandeck\\pad_config.json without overwriting existing layouts/profiles).
- Opaque native DWM-rounded frameless window (instant repaints, zero layered-window bugs).
- Wraps Inno Setup's Zandeck-Core-Setup.exe silently (/VERYSILENT) to install files,
  Start Menu shortcuts, Desktop shortcut, Windows startup entry, and Add/Remove Programs
  registration (which launches Zandeck's custom themed uninstaller).
"""
from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
import time
from typing import Any

import psutil
from PyQt6.QtCore import QRectF, Qt, QThread, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QIcon, QPainter, QPen
from PyQt6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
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
    load_pad_config,
)


def _bundle_dir() -> str:
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(sys.executable)))
    return os.path.dirname(os.path.abspath(__file__))


def _appdata_dir() -> str:
    appdata = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(appdata, "Zandeck")


def _detect_existing_install_dir() -> tuple[str, bool]:
    """Check Windows Uninstall registry for an existing Zandeck Studio install folder."""
    default_dir = os.path.join(
        os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"),
        "Programs",
        "Zandeck Studio",
    )
    if sys.platform == "win32":
        try:
            import winreg
            subkey = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\{8E9B3B4F-5F41-4A78-9C1B-7D3A6D6F4B21}_is1"
            for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
                try:
                    with winreg.OpenKey(root, subkey) as key:
                        loc, _ = winreg.QueryValueEx(key, "InstallLocation")
                        loc = str(loc or "").strip().rstrip("\\/")
                        if loc and os.path.isdir(loc):
                            return loc, True
                except OSError:
                    continue
        except Exception:
            pass
    if os.path.isfile(os.path.join(default_dir, "Zandeck.exe")):
        return default_dir, True
    return default_dir, False


def _find_core_setup_exe(bundle_root: str) -> str:
    candidates = [
        os.path.join(bundle_root, "Zandeck-Core-Setup.exe"),
        os.path.join(bundle_root, "build", "core_installer", "Zandeck-Core-Setup.exe"),
        os.path.join(bundle_root, "installer_out", "Zandeck-Core-Setup.exe"),
    ]
    for c in candidates:
        if os.path.isfile(c):
            return c
    return ""


def _stop_running_zandeck() -> int:
    targets = []
    me = os.getpid()
    for proc in psutil.process_iter(["pid", "name"]):
        try:
            if proc.info["pid"] == me:
                continue
            name = (proc.info.get("name") or "").lower()
            if name == "zandeck.exe":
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


def _save_selected_theme_non_destructive(theme_id: str) -> None:
    """Persist chosen color style in %APPDATA%\\Zandeck\\pad_config.json without touching existing profiles."""
    if theme_id not in THEMES:
        return
    data_dir = _appdata_dir()
    os.makedirs(data_dir, exist_ok=True)
    cfg_path = os.path.join(data_dir, "pad_config.json")
    data = load_pad_config(cfg_path)
    if not data:
        data = {
            "profiles": {"Default Profile": {}},
            "active_profile": "Default Profile",
            "settings": {},
        }
    if not isinstance(data.get("settings"), dict):
        data["settings"] = {}
    data["settings"]["theme"] = theme_id
    try:
        with open(cfg_path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=4)
    except OSError:
        pass


def _add_firewall_rule_if_requested() -> bool:
    if sys.platform != "win32":
        return False
    ps_cmd = (
        'if (-not (Get-NetFirewallRule -DisplayName "Zandeck Bridge API (TCP 8000)" -ErrorAction SilentlyContinue)) { '
        'New-NetFirewallRule -DisplayName "Zandeck Bridge API (TCP 8000)" '
        '-Direction Inbound -Protocol TCP -LocalPort 8000 -Profile Private -RemoteAddress LocalSubnet -Action Allow '
        '}'
    )
    try:
        # Use ShellExecuteW "runas" only when user explicitly opted into the firewall rule
        rc = ctypes.windll.shell32.ShellExecuteW(
            None,
            "runas",
            "powershell.exe",
            f'-NoProfile -WindowStyle Hidden -Command "{ps_cmd}"',
            None,
            0,
        )
        return int(rc) > 32
    except Exception:
        return False


class _ThemeSwatchButton(QPushButton):
    """Crisp circular two-tone swatch representing one of Zandeck's 12 color styles."""

    def __init__(self, theme_id: str, theme_data: dict[str, str], parent=None):
        super().__init__(parent)
        self.theme_id = theme_id
        self.theme_data = theme_data
        self._selected = False
        self._ring_color = QColor(theme_data["accent"])
        self.setFixedSize(28, 28)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(theme_data["name"])
        self.setStyleSheet("QPushButton { background: transparent; border: none; }")

    def set_selected(self, selected: bool, active_text_color: str) -> None:
        self._selected = selected
        self._ring_color = QColor(active_text_color)
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Outer selection ring
        if self._selected:
            p.setPen(QPen(self._ring_color, 2.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QRectF(1.5, 1.5, 25.0, 25.0))

        # Inner two-tone disc (bg + accent half)
        inner = QRectF(5.0, 5.0, 18.0, 18.0)
        p.setPen(QPen(QColor(self.theme_data["border"]), 1.0))
        p.setBrush(QColor(self.theme_data["bg"]))
        p.drawEllipse(inner)

        # Right-bottom accent arc
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(self.theme_data["accent"]))
        p.drawPie(inner, -45 * 16, 180 * 16)


class _InstallWorker(QThread):
    step_update = pyqtSignal(int, int, str)
    finished_result = pyqtSignal(dict)

    def __init__(
        self,
        core_setup_exe: str,
        install_dir: str,
        theme_id: str,
        create_desktop: bool,
        enable_autostart: bool,
        add_firewall: bool,
    ):
        super().__init__()
        self.core_setup_exe = core_setup_exe
        self.install_dir = install_dir
        self.theme_id = theme_id
        self.create_desktop = create_desktop
        self.enable_autostart = enable_autostart
        self.add_firewall = add_firewall

    def run(self) -> None:
        result: dict[str, Any] = {
            "ok": True,
            "error": "",
            "install_dir": self.install_dir,
            "preview_mode": not bool(self.core_setup_exe),
            "firewall_added": False,
        }

        # Step 0: Stop running Zandeck instances
        self.step_update.emit(0, 15, "Closing any running Zandeck Studio windows...")
        _stop_running_zandeck()
        time.sleep(0.25)

        # Step 1: Run bundled Inno Setup core installer silently
        self.step_update.emit(1, 30, f"Installing Zandeck Studio to {self.install_dir}...")
        if self.core_setup_exe and os.path.isfile(self.core_setup_exe):
            tasks = []
            if self.create_desktop:
                tasks.append("desktopicon")
            if self.enable_autostart:
                tasks.append("autostart")
            tasks_arg = ",".join(tasks) if tasks else "!desktopicon,!autostart"
            pf_roots = [
                os.path.normcase(os.path.abspath(p))
                for p in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"))
                if p
            ]
            norm_target = os.path.normcase(os.path.abspath(self.install_dir))
            scope_flag = "/ALLUSERS" if any(norm_target.startswith(r) for r in pf_roots) else "/CURRENTUSER"
            cmd = [
                self.core_setup_exe,
                "/VERYSILENT",
                "/SUPPRESSMSGBOXES",
                "/NORESTART",
                "/SP-",
                scope_flag,
                f"/DIR={self.install_dir}",
                f"/TASKS={tasks_arg}",
            ]
            try:
                proc = subprocess.Popen(
                    cmd,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                pct = 32
                while proc.poll() is None:
                    if pct < 78:
                        pct += 2
                        self.step_update.emit(1, pct, "Copying application files and configuring shortcuts...")
                    time.sleep(0.35)
                if proc.returncode != 0:
                    result["ok"] = False
                    result["error"] = f"Installer returned exit code {proc.returncode}."
                    self.finished_result.emit(result)
                    return
            except Exception as e:
                result["ok"] = False
                result["error"] = str(e)
                self.finished_result.emit(result)
                return
        else:
            # Source preview mode (no Zandeck-Core-Setup.exe bundled yet)
            for pct in (42, 56, 70):
                self.step_update.emit(1, pct, "Preview mode: simulating installation steps...")
                time.sleep(0.22)

        # Step 2: Apply chosen color theme & optional firewall rule
        self.step_update.emit(2, 85, f"Applying {THEMES[self.theme_id]['name']} color style...")
        _save_selected_theme_non_destructive(self.theme_id)
        if self.add_firewall and self.core_setup_exe:
            result["firewall_added"] = _add_firewall_rule_if_requested()
        time.sleep(0.22)

        # Step 3: Finalize
        self.step_update.emit(3, 96, "Finalizing Zandeck Studio setup...")
        time.sleep(0.2)
        self.step_update.emit(4, 100, "Complete")
        self.finished_result.emit(result)


class ZandeckInstallerWindow(QWidget):
    """Custom themed frameless installer window matching Zandeck Studio & Uninstaller."""

    def __init__(self, theme_override: str | None = None):
        super().__init__()
        self.bundle_dir = _bundle_dir()
        self.core_setup_exe = _find_core_setup_exe(self.bundle_dir)
        self.default_install_dir, self.is_upgrade = _detect_existing_install_dir()

        icon_png = os.path.join(self.bundle_dir, "static", "icon.png")
        icon_ico = os.path.join(self.bundle_dir, "static", "zandeck.ico")
        self.icon_path = icon_png if os.path.isfile(icon_png) else (icon_ico if os.path.isfile(icon_ico) else "")

        existing_cfg = load_pad_config(os.path.join(_appdata_dir(), "pad_config.json"))
        self.theme_id, self.theme = detect_theme(existing_cfg, theme_override)

        self._dwm_applied = False
        self._option_rows: list[OptionRowWidget] = []
        self._swatches: list[_ThemeSwatchButton] = []
        self._worker: _InstallWorker | None = None
        self._installed_dir = self.default_install_dir
        self._launch_on_finish = True

        self.setObjectName("rootWindow")
        self.setWindowTitle("Zandeck Studio Setup")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Window
            | Qt.WindowType.MSWindowsFixedSizeDialogHint
        )
        if self.icon_path:
            self.setWindowIcon(QIcon(self.icon_path))
        self.setFixedSize(650, 700)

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

        self.titlebar = TitleBarFrame("Update" if self.is_upgrade else "Setup", self.icon_path, self)
        shell_lay.addWidget(self.titlebar)

        self.stack = QStackedWidget()
        shell_lay.addWidget(self.stack, 1)

        self._build_page_setup()
        self._build_page_progress()
        self._build_page_complete()

        # Footer
        self.footer = QFrame()
        self.footer.setObjectName("footer")
        self.footer.setFixedHeight(64)
        ft = QHBoxLayout(self.footer)
        ft.setContentsMargins(24, 0, 24, 0)
        ft.setSpacing(10)

        self.footer_hint = QLabel(f"Zandeck Studio v{APP_VERSION} · Windows x64")
        self.footer_hint.setObjectName("footerHint")
        ft.addWidget(self.footer_hint, 1)

        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setObjectName("secondaryBtn")
        self.cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_btn.clicked.connect(self.close)
        ft.addWidget(self.cancel_btn)

        self.primary_btn = QPushButton("Update Zandeck" if self.is_upgrade else "Install Zandeck")
        self.primary_btn.setObjectName("primaryBtn")
        self.primary_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.primary_btn.clicked.connect(self._start_install)
        ft.addWidget(self.primary_btn)

        shell_lay.addWidget(self.footer)

    def _build_page_setup(self) -> None:
        scroll = QScrollArea()
        scroll.setObjectName("bodyScroll")
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        content = QWidget()
        lay = QVBoxLayout(content)
        lay.setContentsMargins(26, 22, 26, 20)
        lay.setSpacing(15)

        # Header
        heading = QVBoxLayout()
        heading.setSpacing(5)
        hero_text = "Update Zandeck Studio" if self.is_upgrade else "Install Zandeck Studio"
        title = QLabel(hero_text)
        title.setObjectName("heroTitle")
        heading.addWidget(title)

        sub_text = (
            "Your existing layouts, add-ons, and custom settings will be preserved during this update."
            if self.is_upgrade
            else "Set up your 15-key macro pad studio, ESP32/RP2040 flasher, and local desktop engine."
        )
        sub = QLabel(sub_text)
        sub.setObjectName("heroSub")
        sub.setWordWrap(True)
        heading.addWidget(sub)
        lay.addLayout(heading)

        # Live Color Style Picker Card
        theme_box = QFrame()
        theme_box.setObjectName("panelBox")
        tb_lay = QVBoxLayout(theme_box)
        tb_lay.setContentsMargins(16, 13, 16, 13)
        tb_lay.setSpacing(10)

        t_top = QHBoxLayout()
        t_top.setSpacing(8)
        t_lbl = QLabel("Color Style")
        t_lbl.setObjectName("sectionLabel")
        t_top.addWidget(t_lbl)
        t_top.addStretch(1)
        self.theme_name_lbl = QLabel(self.theme["name"])
        self.theme_name_lbl.setObjectName("mutedMeta")
        t_top.addWidget(self.theme_name_lbl)
        tb_lay.addLayout(t_top)

        swatch_row = QHBoxLayout()
        swatch_row.setSpacing(8)
        for tid, tdata in THEMES.items():
            sw = _ThemeSwatchButton(tid, tdata)
            sw.clicked.connect(lambda _chk=False, k=tid: self._select_theme(k))
            self._swatches.append(sw)
            swatch_row.addWidget(sw)
        swatch_row.addStretch(1)
        tb_lay.addLayout(swatch_row)
        lay.addWidget(theme_box)

        # Install Location Card
        loc_box = QFrame()
        loc_box.setObjectName("panelBox")
        lb = QVBoxLayout(loc_box)
        lb.setContentsMargins(16, 13, 16, 13)
        lb.setSpacing(8)

        loc_lbl = QLabel("Install Location")
        loc_lbl.setObjectName("sectionLabel")
        lb.addWidget(loc_lbl)

        path_row = QHBoxLayout()
        path_row.setSpacing(8)
        self.dir_input = QLineEdit(self.default_install_dir)
        self.dir_input.setObjectName("pathInput")
        path_row.addWidget(self.dir_input, 1)

        browse_btn = QPushButton("Browse...")
        browse_btn.setObjectName("secondaryBtn")
        browse_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        browse_btn.clicked.connect(self._browse_dir)
        path_row.addWidget(browse_btn)
        lb.addLayout(path_row)
        lay.addWidget(loc_box)

        # Install Options Checklist
        opts_box = QFrame()
        opts_box.setObjectName("panelBox")
        ob = QVBoxLayout(opts_box)
        ob.setContentsMargins(8, 8, 8, 8)
        ob.setSpacing(2)

        self.chk_desktop = self._add_option(
            ob,
            "Create a Desktop shortcut",
            "Places a quick-launch Zandeck Studio icon on your Windows desktop.",
            checked=True,
            divider=True,
        )
        self.chk_autostart = self._add_option(
            ob,
            "Launch minimized to system tray at Windows startup",
            "Keeps your macro pad synced automatically whenever you sign into Windows.",
            checked=True,
            divider=True,
        )
        self.chk_firewall = self._add_option(
            ob,
            "Allow Home Assistant Bridge API in Windows Firewall",
            "Creates an inbound private-network rule on TCP port 8000 (prompts for Admin permission).",
            checked=False,
            divider=True,
        )
        self.chk_launch = self._add_option(
            ob,
            "Launch Zandeck Studio when setup finishes",
            "Opens Zandeck Studio immediately after installation completes.",
            checked=True,
            divider=False,
        )
        lay.addWidget(opts_box)

        if not self.core_setup_exe:
            preview_lbl = QLabel(
                "Preview mode: build with build_installer.bat to bundle Zandeck-Core-Setup.exe into Zandeck-Setup.exe."
            )
            preview_lbl.setObjectName("optionDesc")
            preview_lbl.setWordWrap(True)
            lay.addWidget(preview_lbl)

        lay.addStretch(1)
        scroll.setWidget(content)
        self.stack.addWidget(scroll)

    def _add_option(
        self,
        parent_layout: QVBoxLayout,
        title: str,
        desc: str,
        checked: bool,
        divider: bool,
    ) -> OptionRowWidget:
        row = OptionRowWidget(title, desc, checked=checked, locked=False)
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

        title = QLabel("Updating Zandeck Studio" if self.is_upgrade else "Installing Zandeck Studio")
        title.setObjectName("heroTitle")
        lay.addWidget(title)

        self.progress_sub = QLabel("Preparing installation...")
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
            "Close any running Zandeck Studio instances",
            "Install application files, shortcuts & custom uninstaller",
            "Save selected color style & optional firewall rule",
            "Finalize Zandeck Studio installation",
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
        lay.setContentsMargins(36, 52, 36, 24)
        lay.setSpacing(14)
        lay.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)

        self.badge = CheckBadge(self.theme["accent"], self.theme["accentFg"])
        lay.addWidget(self.badge, 0, Qt.AlignmentFlag.AlignHCenter)

        self.done_title = QLabel("Zandeck Studio Ready")
        self.done_title.setObjectName("heroTitle")
        self.done_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.done_title)

        self.done_summary = QLabel("")
        self.done_summary.setObjectName("heroSub")
        self.done_summary.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.done_summary.setWordWrap(True)
        self.done_summary.setMaximumWidth(460)
        lay.addWidget(self.done_summary, 0, Qt.AlignmentFlag.AlignHCenter)

        done_box = QFrame()
        done_box.setObjectName("panelBox")
        done_box.setMaximumWidth(480)
        db = QVBoxLayout(done_box)
        db.setContentsMargins(18, 14, 18, 14)
        self.done_detail_lbl = QLabel("")
        self.done_detail_lbl.setObjectName("optionDesc")
        self.done_detail_lbl.setWordWrap(True)
        db.addWidget(self.done_detail_lbl)
        lay.addWidget(done_box, 0, Qt.AlignmentFlag.AlignHCenter)

        lay.addStretch(1)
        self.stack.addWidget(page)

    def _select_theme(self, theme_id: str) -> None:
        if theme_id not in THEMES:
            return
        self.theme_id = theme_id
        self.theme = THEMES[theme_id]
        self.theme_name_lbl.setText(self.theme["name"])
        self._apply_theme()

    def _apply_theme(self) -> None:
        self.setStyleSheet(build_shared_stylesheet(self.theme))
        for row in self._option_rows:
            row.set_theme(self.theme)
        for sw in self._swatches:
            sw.set_selected(sw.theme_id == self.theme_id, self.theme["text"])
        self.badge.set_colors(self.theme["accent"], self.theme["accentFg"])
        if self._dwm_applied:
            apply_windows_dwm_styling(self, self.theme["border"], is_light=(self.theme_id == "light"))

    def _browse_dir(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self,
            "Choose Zandeck Studio Install Folder",
            self.dir_input.text().strip() or self.default_install_dir,
        )
        if chosen:
            if not chosen.lower().rstrip("\\/").endswith("zandeck studio"):
                chosen = os.path.join(chosen, "Zandeck Studio")
            self.dir_input.setText(os.path.normpath(chosen))

    def _start_install(self) -> None:
        install_dir = self.dir_input.text().strip() or self.default_install_dir
        self._installed_dir = install_dir
        self._launch_on_finish = self.chk_launch.isChecked()

        self.stack.setCurrentIndex(1)
        self.cancel_btn.setVisible(False)
        self.primary_btn.setEnabled(False)
        self.primary_btn.setText("Installing...")
        self.titlebar.close_btn.setEnabled(False)

        self._worker = _InstallWorker(
            core_setup_exe=self.core_setup_exe,
            install_dir=install_dir,
            theme_id=self.theme_id,
            create_desktop=self.chk_desktop.isChecked(),
            enable_autostart=self.chk_autostart.isChecked(),
            add_firewall=self.chk_firewall.isChecked(),
        )
        self._worker.step_update.connect(self._on_step_update)
        self._worker.finished_result.connect(self._on_install_done)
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

    def _on_install_done(self, result: dict[str, Any]) -> None:
        self.stack.setCurrentIndex(2)
        self.titlebar.close_btn.setEnabled(True)
        self.primary_btn.setEnabled(True)

        try:
            self.primary_btn.clicked.disconnect()
        except Exception:
            pass

        if not result.get("ok"):
            self.done_title.setText("Installation Failed")
            self.done_summary.setText(result.get("error") or "An unexpected error occurred during setup.")
            self.done_detail_lbl.setText("Try closing any running Zandeck processes or choosing a different folder.")
            self.primary_btn.setText("Close")
            self.primary_btn.clicked.connect(self.close)
            return

        if result.get("preview_mode"):
            self.done_title.setText("Installer Preview Complete")
            self.done_summary.setText(
                f"Theme saved ({self.theme['name']}). Build Zandeck-Setup.exe with build_installer.bat for full installation."
            )
            self.primary_btn.setText("Finish")
            self.primary_btn.clicked.connect(self.close)
        else:
            self.done_title.setText("Zandeck Studio Updated" if self.is_upgrade else "Zandeck Studio Installed")
            self.done_summary.setText("Everything is set up and ready for your macro pad.")
            self.primary_btn.setText("Launch Zandeck" if self._launch_on_finish else "Finish")
            self.primary_btn.clicked.connect(self._finish_and_maybe_launch)

        lines = [
            f"• Location: {self._installed_dir}",
            f"• Color style: {self.theme['name']}",
        ]
        if self.chk_desktop.isChecked():
            lines.append("• Desktop & Start Menu shortcuts ready")
        if self.chk_autostart.isChecked():
            lines.append("• Automatic launch at Windows startup enabled")
        if result.get("firewall_added"):
            lines.append("• Home Assistant Bridge firewall rule configured (TCP 8000)")
        self.done_detail_lbl.setText("\n".join(lines))

    def _finish_and_maybe_launch(self) -> None:
        if self._launch_on_finish:
            exe_path = os.path.join(self._installed_dir, "Zandeck.exe")
            if os.path.isfile(exe_path):
                try:
                    if sys.platform == "win32":
                        ctypes.windll.shell32.ShellExecuteW(None, "open", exe_path, None, self._installed_dir, 1)
                    else:
                        subprocess.Popen([exe_path], cwd=self._installed_dir, start_new_session=True)
                except Exception:
                    pass
        self.close()


def run_installer(theme_override: str | None = None) -> int:
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Zandeck.MacroPadStudio.Installer")
        except Exception:
            pass
    if QApplication.instance() is None:
        QApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
        )
    app = QApplication.instance() or QApplication(sys.argv)
    app.setFont(QFont("Segoe UI", 10))
    win = ZandeckInstallerWindow(theme_override=theme_override)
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
    sys.exit(run_installer(theme_override=override))
