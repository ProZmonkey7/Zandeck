"""
theme_shell.py - Shared 12-Theme Native PyQt6 Shell for Zandeck Installer & Uninstaller

Design goals:
- Zero WA_TranslucentBackground + QGraphicsDropShadowEffect bugs on Windows
  (uses native opaque frameless window + Windows 11 DWM rounded corners & shadow
  so hover highlights, checkboxes, and progress bars repaint instantaneously).
- Crisp custom OptionRowWidget that never squishes text and never strips '&' mnemonics.
- Exact 12-theme color parity with static/config.html.
"""
from __future__ import annotations

import ctypes
import json
import os
import sys
from typing import Any

from PyQt6.QtCore import QPoint, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

APP_VERSION = "1.0.0"

# Exact mirror of the 12 curated Zandeck Studio themes in static/config.html
THEMES: dict[str, dict[str, str]] = {
    "espresso": {
        "name": "Warm Espresso",
        "bg": "#120c09", "rail": "#0a0705", "panel": "#1b120d", "surface": "#251a13",
        "accent": "#d92020", "accentHover": "#ff3333", "accentFg": "#ffffff",
        "text": "#f3e5d8", "muted": "#8c7362", "border": "#36251b",
    },
    "ocean": {
        "name": "Deep Ocean",
        "bg": "#0f172a", "rail": "#090e1a", "panel": "#1e293b", "surface": "#334155",
        "accent": "#38bdf8", "accentHover": "#7dd3fc", "accentFg": "#082f49",
        "text": "#f8fafc", "muted": "#94a3b8", "border": "#475569",
    },
    "cyber": {
        "name": "Cyber Neon",
        "bg": "#09090b", "rail": "#050507", "panel": "#18181b", "surface": "#27272a",
        "accent": "#facc15", "accentHover": "#fde047", "accentFg": "#09090b",
        "text": "#f4f4f5", "muted": "#a1a1aa", "border": "#ec4899",
    },
    "forest": {
        "name": "Matcha Forest",
        "bg": "#0b1410", "rail": "#070d0a", "panel": "#122019", "surface": "#1b2f25",
        "accent": "#22c55e", "accentHover": "#4ade80", "accentFg": "#052e16",
        "text": "#ecfdf5", "muted": "#7fa692", "border": "#254234",
    },
    "violet": {
        "name": "Obsidian Violet",
        "bg": "#0e0b16", "rail": "#08060d", "panel": "#171224", "surface": "#231c36",
        "accent": "#a855f7", "accentHover": "#c084fc", "accentFg": "#ffffff",
        "text": "#f3e8ff", "muted": "#9b8ab5", "border": "#342a4f",
    },
    "amber": {
        "name": "Amber Console",
        "bg": "#14110e", "rail": "#0c0a08", "panel": "#1e1914", "surface": "#2b241c",
        "accent": "#f59e0b", "accentHover": "#fbbf24", "accentFg": "#1c1405",
        "text": "#fef3c7", "muted": "#9e8d76", "border": "#3e3326",
    },
    "nord": {
        "name": "Nordic Frost",
        "bg": "#161b22", "rail": "#0e1218", "panel": "#1f2630", "surface": "#2b3543",
        "accent": "#67e8f9", "accentHover": "#a5f3fc", "accentFg": "#082f49",
        "text": "#eef6ff", "muted": "#8c9eb5", "border": "#3a4759",
    },
    "crimson": {
        "name": "Crimson Carbon",
        "bg": "#0c0c0e", "rail": "#060608", "panel": "#16161a", "surface": "#222228",
        "accent": "#ef4444", "accentHover": "#f87171", "accentFg": "#ffffff",
        "text": "#f4f4f5", "muted": "#8e8e9e", "border": "#31313b",
    },
    "sakura": {
        "name": "Sakura Dusk",
        "bg": "#160e14", "rail": "#0e080d", "panel": "#22161f", "surface": "#31202d",
        "accent": "#f472b6", "accentHover": "#f9a8d4", "accentFg": "#2c071b",
        "text": "#fdf2f8", "muted": "#ad89a2", "border": "#472f41",
    },
    "solarized": {
        "name": "Solarized Slate",
        "bg": "#002b36", "rail": "#001e26", "panel": "#073642", "surface": "#0f4756",
        "accent": "#cb4b16", "accentHover": "#ea580c", "accentFg": "#ffffff",
        "text": "#eee8d5", "muted": "#839496", "border": "#1c5a6a",
    },
    "mono": {
        "name": "Monochrome Ink",
        "bg": "#090909", "rail": "#040404", "panel": "#141414", "surface": "#212121",
        "accent": "#e5e5e5", "accentHover": "#ffffff", "accentFg": "#0a0a0a",
        "text": "#fafafa", "muted": "#8a8a8a", "border": "#333333",
    },
    "light": {
        "name": "Alabaster Light",
        "bg": "#f4f1ec", "rail": "#e6e0d7", "panel": "#ffffff", "surface": "#ece7df",
        "accent": "#d92020", "accentHover": "#b91c1c", "accentFg": "#ffffff",
        "text": "#1c1613", "muted": "#6e6056", "border": "#d6cec3",
    },
}


def hex_rgba(hex_color: str, alpha: float) -> str:
    c = QColor(hex_color)
    return f"rgba({c.red()}, {c.green()}, {c.blue()}, {alpha:.3f})"


def format_bytes(num_bytes: int) -> str:
    if num_bytes <= 0:
        return "0 KB"
    val = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if val < 1024.0 or unit == "GB":
            if unit == "B":
                return f"{int(val)} B"
            return f"{val:.1f} {unit}" if unit in ("MB", "GB") else f"{int(round(val))} {unit}"
        val /= 1024.0
    return "0 KB"


def dir_size(path: str, skip_names: set[str] | None = None) -> int:
    if not path or not os.path.isdir(path):
        return 0
    skip = skip_names or set()
    total = 0
    try:
        for root, dirs, files in os.walk(path):
            dirs[:] = [d for d in dirs if d not in skip]
            for fn in files:
                try:
                    total += os.path.getsize(os.path.join(root, fn))
                except OSError:
                    pass
    except OSError:
        pass
    return total


def load_pad_config(config_file: str) -> dict[str, Any]:
    if config_file and os.path.isfile(config_file):
        try:
            with open(config_file, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def detect_theme(config: dict[str, Any], theme_override: str | None = None) -> tuple[str, dict[str, str]]:
    if theme_override and theme_override in THEMES:
        return theme_override, THEMES[theme_override]
    settings = config.get("settings") if isinstance(config.get("settings"), dict) else {}
    theme_id = str(settings.get("theme") or "espresso").strip().lower()
    if theme_id not in THEMES:
        theme_id = "espresso"
    return theme_id, THEMES[theme_id]


def apply_windows_dwm_styling(widget: QWidget, border_hex: str, is_light: bool = False) -> None:
    """
    Apply native Windows 11 DWM rounded corners + border color to an opaque
    frameless window. Deliberately does NOT call DwmExtendFrameIntoClientArea,
    which shifts mouse click hit-boxes up and left on frameless Qt6 windows.
    """
    if sys.platform != "win32":
        return
    try:
        hwnd = int(widget.winId())
        dwmapi = ctypes.windll.dwmapi

        # DWMWA_USE_IMMERSIVE_DARK_MODE (20)
        dark = ctypes.c_int(0 if is_light else 1)
        dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(dark), ctypes.sizeof(dark))

        # DWMWA_WINDOW_CORNER_PREFERENCE (33) -> DWMWCP_ROUND (2)
        corner_pref = ctypes.c_int(2)
        dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(corner_pref), ctypes.sizeof(corner_pref))

        # DWMWA_BORDER_COLOR (34) -> COLORREF (0x00BBGGRR)
        c = QColor(border_hex)
        colorref = ctypes.c_uint32((c.blue() << 16) | (c.green() << 8) | c.red())
        dwmapi.DwmSetWindowAttribute(hwnd, 34, ctypes.byref(colorref), ctypes.sizeof(colorref))
    except Exception:
        pass


class CheckBadge(QWidget):
    """Crisp vector checkmark emblem painted in the active theme's accent palette."""

    def __init__(self, accent: str, accent_fg: str, parent=None):
        super().__init__(parent)
        self._accent = QColor(accent)
        self._fg = QColor(accent_fg)
        self.setFixedSize(58, 58)

    def set_colors(self, accent: str, accent_fg: str) -> None:
        self._accent = QColor(accent)
        self._fg = QColor(accent_fg)
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        halo = QColor(self._accent)
        halo.setAlpha(40)
        p.setBrush(halo)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(2, 2, 54, 54)

        p.setBrush(self._accent)
        p.drawEllipse(10, 10, 38, 38)

        pen = QPen(self._fg, 3.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        path = QPainterPath()
        path.moveTo(21.0, 29.5)
        path.lineTo(26.5, 35.0)
        path.lineTo(37.5, 23.0)
        p.drawPath(path)


class _CheckboxBox(QWidget):
    """Custom vector-painted 18x18 checkbox square (crisp at all DPI scales, instant repaint)."""

    def __init__(self, checked: bool, locked: bool, parent=None):
        super().__init__(parent)
        self._checked = checked
        self._locked = locked
        self._hovered = False
        self._theme = THEMES["espresso"]
        self.setFixedSize(18, 18)

    def set_state(self, checked: bool, hovered: bool | None = None) -> None:
        self._checked = checked
        if hovered is not None:
            self._hovered = hovered
        self.update()

    def set_theme(self, theme: dict[str, str]) -> None:
        self._theme = theme
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        t = self._theme
        rect = QRectF(1.0, 1.0, 16.0, 16.0)

        if self._checked:
            fill = QColor(t["accent"])
            if self._locked:
                fill.setAlpha(215)
            p.setBrush(fill)
            p.setPen(QPen(fill, 1.5))
            p.drawRoundedRect(rect, 4.5, 4.5)

            pen = QPen(
                QColor(t["accentFg"]),
                2.2,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin,
            )
            p.setPen(pen)
            path = QPainterPath()
            path.moveTo(4.6, 9.3)
            path.lineTo(7.7, 12.3)
            path.lineTo(13.5, 5.9)
            p.drawPath(path)
        else:
            bg = QColor(t["surface"])
            border = QColor(t["accent"] if self._hovered else t["border"])
            p.setBrush(bg)
            p.setPen(QPen(border, 1.5))
            p.drawRoundedRect(rect, 4.5, 4.5)


class OptionRowWidget(QFrame):
    """
    Full-row clickable checkbox option with guaranteed non-squishing layout,
    proper '&' text rendering (no mnemonic stripping), and smooth hover tint.
    """

    toggled = pyqtSignal(bool)

    def __init__(
        self,
        title: str,
        description: str,
        checked: bool = False,
        locked: bool = False,
        parent=None,
    ):
        super().__init__(parent)
        self._checked = checked
        self._locked = locked
        self._hovered = False
        self._theme = THEMES["espresso"]

        self.setObjectName("optionRow")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        if not locked:
            self.setCursor(Qt.CursorShape.PointingHandCursor)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 11, 12, 11)
        lay.setSpacing(12)
        lay.setAlignment(Qt.AlignmentFlag.AlignTop)

        self._box = _CheckboxBox(checked, locked, self)
        box_wrap = QVBoxLayout()
        box_wrap.setContentsMargins(0, 2, 0, 0)
        box_wrap.addWidget(self._box)
        box_wrap.addStretch(1)
        lay.addLayout(box_wrap)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(3)

        self._title_lbl = QLabel(title)
        self._title_lbl.setObjectName("optTitle")
        self._title_lbl.setTextFormat(Qt.TextFormat.PlainText)
        self._title_lbl.setWordWrap(True)
        self._title_lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        text_col.addWidget(self._title_lbl)

        self._desc_lbl = QLabel(description)
        self._desc_lbl.setObjectName("optDesc")
        self._desc_lbl.setTextFormat(Qt.TextFormat.PlainText)
        self._desc_lbl.setWordWrap(True)
        self._desc_lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        text_col.addWidget(self._desc_lbl)

        lay.addLayout(text_col, 1)

    def isChecked(self) -> bool:
        return self._checked

    def setChecked(self, val: bool) -> None:
        val = bool(val)
        if self._checked == val:
            return
        self._checked = val
        self._box.set_state(self._checked, self._hovered)
        self.toggled.emit(self._checked)

    def setDescription(self, text: str) -> None:
        self._desc_lbl.setText(text)

    def set_theme(self, theme: dict[str, str]) -> None:
        self._theme = theme
        self._box.set_theme(theme)
        self._refresh_row_style()

    def _refresh_row_style(self) -> None:
        t = self._theme
        bg = t["surface"] if (self._hovered and not self._locked) else "transparent"
        self.setStyleSheet(f"QFrame#optionRow {{ background-color: {bg}; border-radius: 8px; border: none; }}")

    def enterEvent(self, event) -> None:
        if not self._locked:
            self._hovered = True
            self._box.set_state(self._checked, True)
            self._refresh_row_style()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        if self._hovered:
            self._hovered = False
            self._box.set_state(self._checked, False)
            self._refresh_row_style()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if not self._locked and event.button() == Qt.MouseButton.LeftButton:
            if self.rect().contains(event.position().toPoint()):
                self.setChecked(not self._checked)
                event.accept()
                return
        super().mouseReleaseEvent(event)


class TitleBarFrame(QFrame):
    """Draggable custom Zandeck titlebar using Qt6 native startSystemMove()."""

    def __init__(self, subtitle: str, icon_path: str, parent_window: QWidget):
        super().__init__(parent_window)
        self._win = parent_window
        self._drag_offset: QPoint | None = None

        self.setObjectName("titlebar")
        self.setFixedHeight(52)

        tb = QHBoxLayout(self)
        tb.setContentsMargins(18, 0, 12, 0)
        tb.setSpacing(10)

        icon_box = QLabel()
        icon_box.setObjectName("brandMark")
        icon_box.setFixedSize(26, 26)
        icon_box.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if icon_path and os.path.isfile(icon_path):
            pm = QPixmap(icon_path).scaled(
                20, 20, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
            )
            icon_box.setPixmap(pm)
        else:
            icon_box.setText("Z")
        tb.addWidget(icon_box)

        brand = QLabel("Zandeck Studio")
        brand.setObjectName("brandTitle")
        tb.addWidget(brand)

        sep = QLabel("·")
        sep.setObjectName("mutedMeta")
        tb.addWidget(sep)

        self.subtitle_lbl = QLabel(subtitle)
        self.subtitle_lbl.setObjectName("mutedMeta")
        tb.addWidget(self.subtitle_lbl)

        tb.addStretch(1)

        self.min_btn = QPushButton("—")
        self.min_btn.setObjectName("winBtn")
        self.min_btn.setFixedSize(32, 28)
        self.min_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.min_btn.clicked.connect(parent_window.showMinimized)
        tb.addWidget(self.min_btn)

        self.close_btn = QPushButton("✕")
        self.close_btn.setObjectName("winCloseBtn")
        self.close_btn.setFixedSize(32, 28)
        self.close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_btn.clicked.connect(parent_window.close)
        tb.addWidget(self.close_btn)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            # Prefer Qt6's native OS system move (smooth Windows snap + zero repaint artifacts)
            handle = self._win.windowHandle()
            if handle is not None and handle.startSystemMove():
                event.accept()
                return
            self._drag_offset = event.globalPosition().toPoint() - self._win.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            self._win.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_offset = None
        super().mouseReleaseEvent(event)


def build_shared_stylesheet(t: dict[str, str]) -> str:
    accent_tint = hex_rgba(t["accent"], 0.14)
    accent_border = hex_rgba(t["accent"], 0.45)
    return f"""
        QWidget#rootWindow {{
            background-color: {t["bg"]};
            font-family: 'Segoe UI', 'DM Sans', sans-serif;
            color: {t["text"]};
        }}
        QWidget {{
            font-family: 'Segoe UI', 'DM Sans', sans-serif;
            color: {t["text"]};
        }}
        QFrame#shell {{
            background-color: {t["bg"]};
            border: 1px solid {t["border"]};
        }}
        QFrame#titlebar {{
            background-color: {t["rail"]};
            border-bottom: 1px solid {t["border"]};
        }}
        QLabel#brandMark {{
            background-color: {t["surface"]};
            border: 1px solid {t["border"]};
            border-radius: 7px;
            font-weight: 700;
            font-size: 13px;
            color: {t["accent"]};
        }}
        QLabel#brandTitle {{
            font-size: 13px;
            font-weight: 700;
            color: {t["text"]};
        }}
        QLabel#mutedMeta {{
            font-size: 12px;
            color: {t["muted"]};
        }}
        QPushButton#winBtn, QPushButton#winCloseBtn {{
            background: transparent;
            border: none;
            border-radius: 6px;
            color: {t["muted"]};
            font-size: 12px;
            font-weight: 600;
        }}
        QPushButton#winBtn:hover {{
            background-color: {t["surface"]};
            color: {t["text"]};
        }}
        QPushButton#winCloseBtn:hover {{
            background-color: {t["accent"]};
            color: {t["accentFg"]};
        }}
        QScrollArea#bodyScroll {{
            background: transparent;
            border: none;
        }}
        QScrollArea#bodyScroll > QWidget > QWidget {{
            background: transparent;
        }}
        QScrollBar:vertical {{
            background: transparent;
            width: 8px;
            margin: 4px 2px 4px 2px;
        }}
        QScrollBar::handle:vertical {{
            background: {t["border"]};
            border-radius: 4px;
            min-height: 28px;
        }}
        QScrollBar::handle:vertical:hover {{
            background: {t["muted"]};
        }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
            height: 0px;
        }}
        QLabel#heroTitle {{
            font-size: 21px;
            font-weight: 700;
            color: {t["text"]};
        }}
        QLabel#heroSub {{
            font-size: 13px;
            color: {t["muted"]};
        }}
        QLabel#metaLine {{
            font-size: 12px;
            color: {t["muted"]};
            padding-top: 2px;
        }}
        QFrame#panelBox {{
            background-color: {t["panel"]};
            border: 1px solid {t["border"]};
            border-radius: 10px;
        }}
        QFrame#hairline {{
            background-color: {t["border"]};
            border: none;
        }}
        QLabel#sectionLabel {{
            font-size: 13px;
            font-weight: 600;
            color: {t["text"]};
        }}
        QLabel#optTitle {{
            font-size: 13px;
            font-weight: 600;
            color: {t["text"]};
            background: transparent;
        }}
        QLabel#optDesc, QLabel#optionDesc {{
            font-size: 12px;
            color: {t["muted"]};
            background: transparent;
        }}
        QLineEdit#pathInput {{
            background-color: {t["bg"]};
            color: {t["text"]};
            border: 1px solid {t["border"]};
            border-radius: 7px;
            padding: 8px 11px;
            font-family: 'Cascadia Code', 'Consolas', monospace;
            font-size: 12px;
        }}
        QLineEdit#pathInput:focus {{
            border-color: {t["accent"]};
        }}
        QLabel#warnNotice {{
            background-color: {accent_tint};
            border: 1px solid {accent_border};
            border-radius: 8px;
            padding: 10px 13px;
            font-size: 12px;
            color: {t["text"]};
        }}
        QProgressBar#progressBar {{
            background-color: {t["surface"]};
            border: 1px solid {t["border"]};
            border-radius: 4px;
        }}
        QProgressBar#progressBar::chunk {{
            background-color: {t["accent"]};
            border-radius: 3px;
        }}
        QLabel#stepPending {{
            font-size: 12.5px;
            color: {t["muted"]};
        }}
        QLabel#stepActive {{
            font-size: 12.5px;
            font-weight: 600;
            color: {t["text"]};
        }}
        QLabel#stepDone {{
            font-size: 12.5px;
            color: {t["accent"]};
            font-weight: 600;
        }}
        QFrame#footer {{
            background-color: {t["rail"]};
            border-top: 1px solid {t["border"]};
        }}
        QLabel#footerHint {{
            font-family: 'Cascadia Code', 'Consolas', monospace;
            font-size: 11px;
            color: {t["muted"]};
        }}
        QPushButton#secondaryBtn {{
            background-color: {t["surface"]};
            color: {t["text"]};
            border: 1px solid {t["border"]};
            border-radius: 8px;
            padding: 8px 16px;
            font-size: 12.5px;
            font-weight: 600;
        }}
        QPushButton#secondaryBtn:hover {{
            border-color: {t["accent"]};
            background-color: {t["panel"]};
        }}
        QPushButton#secondaryBtn:disabled {{
            color: {t["muted"]};
        }}
        QPushButton#primaryBtn {{
            background-color: {t["accent"]};
            color: {t["accentFg"]};
            border: 1px solid {t["accent"]};
            border-radius: 8px;
            padding: 8px 18px;
            font-size: 12.5px;
            font-weight: 700;
        }}
        QPushButton#primaryBtn:hover {{
            background-color: {t["accentHover"]};
            border-color: {t["accentHover"]};
        }}
        QPushButton#primaryBtn:disabled {{
            background-color: {t["surface"]};
            color: {t["muted"]};
            border-color: {t["border"]};
        }}
    """
