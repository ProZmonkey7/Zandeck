"""
desktop_app.py - Zandeck Studio PyQt6 Desktop Shell

Features:
- Instant launch with non-blocking FastAPI startup & splash screen (no frozen UI)
- Single-instance lock + safe ghost-server cleanup scoped strictly to this project
- Asynchronous server start/restart via QThread with /api/health readiness check
- Remembers Editor & Simulator window geometry via QSettings
- System tray integration with Editor, Simulator, Browser launch, Restart, and Quit
- Clean Windows process-tree shutdown (no orphaned uvicorn processes)
"""
import ctypes
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import webbrowser

IS_FROZEN = bool(getattr(sys, "frozen", False))
BUNDLE_DIR = (
    getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(sys.executable)))
    if IS_FROZEN
    else os.path.dirname(os.path.abspath(__file__))
)
APP_DIR = os.path.dirname(os.path.abspath(sys.executable)) if IS_FROZEN else BUNDLE_DIR

# Fast-path headless subprocess modes (BEFORE importing PyQt6/WebEngine!)
if "--server" in sys.argv:
    import main as _zandeck_server
    _srv_port = int(os.environ.get("ZANDECK_PORT", "8000"))
    for _idx, _arg in enumerate(sys.argv):
        if _arg == "--port" and _idx + 1 < len(sys.argv):
            try:
                _srv_port = int(sys.argv[_idx + 1])
            except ValueError:
                pass
    _srv_host = os.environ.get("ZANDECK_HOST", "127.0.0.1")
    _zandeck_server.run_server(host=_srv_host, port=_srv_port)
    sys.exit(0)

if len(sys.argv) >= 2 and sys.argv[1] == "--esptool":
    import esptool as _esptool
    _esp_args = sys.argv[2:]
    try:
        _esptool.main(_esp_args)
    except SystemExit as _se:
        sys.exit(_se.code)
    sys.exit(0)

if "--uninstall" in sys.argv:
    import uninstaller_ui as _zandeck_uninstaller
    _theme_override = None
    for _idx, _arg in enumerate(sys.argv):
        if _arg == "--theme" and _idx + 1 < len(sys.argv):
            _theme_override = sys.argv[_idx + 1].strip().lower()
    sys.exit(_zandeck_uninstaller.run_uninstaller(theme_override=_theme_override))

import psutil
from PyQt6.QtCore import QObject, QLockFile, QSettings, Qt, QThread, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QAction, QIcon
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtWebEngineCore import QWebEngineProfile
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import QApplication, QFileDialog, QMainWindow, QMenu, QSystemTrayIcon

# Reduce noisy Qt window logs in terminal
os.environ.setdefault("QT_LOGGING_RULES", "qt.qpa.window=false")

BASE_DIR = BUNDLE_DIR
SERVER_SCRIPT = os.path.join(BASE_DIR, "main.py")
ICON_PATH = os.path.join(BASE_DIR, "static", "icon.png")
if not os.path.exists(ICON_PATH):
    ICON_PATH = os.path.join(BASE_DIR, "static", "zandeck.ico")
SERVER_HOST = "127.0.0.1"
_IPC_SERVER_NAME = "zandeck_studio_ipc_v2"


def _find_free_port(preferred: int = 8000) -> int:
    """Return preferred port if unused on 127.0.0.1, otherwise pick an unused ephemeral port."""
    for candidate in (preferred, 0):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.bind((SERVER_HOST, candidate))
                return int(s.getsockname()[1])
        except OSError:
            continue
    return preferred


SERVER_PORT = _find_free_port(8000)
BASE_URL = f"http://{SERVER_HOST}:{SERVER_PORT}"


def _build_loading_html(port: int) -> str:
    return LOADING_HTML_TEMPLATE.replace("__PORT__", str(port))


LOADING_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<style>
  body {
    margin: 0; height: 100vh; display: flex; flex-direction: column;
    align-items: center; justify-content: center; gap: 16px;
    background: radial-gradient(circle at center, #1b120d 0%, #120c09 100%);
    color: #f3e5d8; font-family: 'Segoe UI Variable', 'Segoe UI', sans-serif;
    user-select: none;
  }
  .spinner {
    width: 38px; height: 38px; border-radius: 50%;
    border: 3px solid #36251b; border-top-color: #d92020;
    animation: spin 0.75s linear infinite;
  }
  .title { font-size: 16px; font-weight: 700; letter-spacing: 0.4px; }
  .sub { font-size: 12px; color: #8c7362; }
  @keyframes spin { to { transform: rotate(360deg); } }
</style>
</head>
<body>
  <div class="spinner"></div>
  <div class="title">Starting Zandeck Studio</div>
  <div class="sub">Launching local engine on 127.0.0.1:__PORT__...</div>
</body>
</html>
"""

ERROR_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<style>
  body {
    margin: 0; height: 100vh; display: flex; flex-direction: column;
    align-items: center; justify-content: center; gap: 12px; padding: 24px;
    background: #120c09; color: #f3e5d8; text-align: center;
    font-family: 'Segoe UI Variable', 'Segoe UI', sans-serif;
  }
  h2 { margin: 0; color: #d92020; font-size: 18px; }
  p { margin: 0; color: #8c7362; font-size: 13px; max-width: 420px; line-height: 1.5; }
</style>
</head>
<body>
  <h2>Zandeck Server Could Not Start</h2>
  <p>Check the console output for Python dependency errors, or choose <strong>Restart Server</strong> from the system tray menu.</p>
</body>
</html>
"""


def _norm(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))


def kill_ghost_servers() -> None:
    """Terminate leftover copies of THIS project's server without touching other processes."""
    target = _norm(SERVER_SCRIPT)
    self_exe = _norm(sys.executable)
    me = os.getpid()
    for proc in psutil.process_iter(["pid", "name"]):
        try:
            if proc.info["pid"] == me:
                continue
            cmdline = proc.cmdline()
            if IS_FROZEN:
                if cmdline and _norm(cmdline[0]) == self_exe and "--server" in cmdline[1:]:
                    print(f"[Zandeck] Cleaning up previous frozen server (PID: {proc.info['pid']})")
                    proc.kill()
                continue
            name = (proc.info["name"] or "").lower()
            if not name.startswith("python"):
                continue
            if not any(a.lower().endswith("main.py") for a in cmdline[1:]):
                continue
            cwd = proc.cwd()
            if any(_norm(os.path.join(cwd, a)) == target for a in cmdline[1:]):
                print(f"[Zandeck] Cleaning up previous server process (PID: {proc.info['pid']})")
                proc.kill()
        except (psutil.Error, OSError):
            continue


def _check_health(port: int) -> bool:
    """Verify our Zandeck FastAPI app is actively serving /api/health on the chosen port."""
    try:
        with urllib.request.urlopen(f"http://{SERVER_HOST}:{port}/api/health", timeout=0.6) as resp:
            if 200 <= resp.status < 300:
                payload = json.loads(resp.read().decode("utf-8", errors="ignore"))
                return isinstance(payload, dict) and payload.get("ok") is True and payload.get("app") == "zandeck"
    except Exception:
        return False
    return False


# Background Worker for Non-Blocking Server Startup / Restart
class _ServerStartWorker(QThread):
    finished_boot = pyqtSignal(bool)

    def __init__(self, manager: "ServerManager", do_restart: bool = False):
        super().__init__()
        self._manager = manager
        self._do_restart = do_restart

    def run(self) -> None:
        if self._do_restart:
            self._manager.stop_sync()
        ok = self._manager.start_and_wait_sync(timeout=18.0)
        self.finished_boot.emit(ok)


class ServerManager(QObject):
    """Owns the FastAPI subprocess lifecycle cleanly off the UI thread."""

    server_ready = pyqtSignal()
    server_failed = pyqtSignal()
    server_crashed = pyqtSignal()

    def __init__(self, port: int):
        super().__init__()
        self.port = port
        self.proc: subprocess.Popen | None = None
        self.restarting = False
        self.cleaned_up = False
        self.crash_notified = False
        self.auto_restarts = 0
        self._worker: _ServerStartWorker | None = None

    def start_async(self, restart: bool = False) -> None:
        if self._worker is not None and self._worker.isRunning():
            return
        self.restarting = True
        self.crash_notified = False
        self._worker = _ServerStartWorker(self, do_restart=restart)
        self._worker.finished_boot.connect(self._on_boot_done)
        self._worker.start()

    def _on_boot_done(self, ok: bool) -> None:
        self.restarting = False
        if ok:
            self.auto_restarts = 0
            self.server_ready.emit()
        else:
            self.server_failed.emit()

    def start_and_wait_sync(self, timeout: float = 18.0) -> bool:
        env = dict(os.environ, PYTHONUNBUFFERED="1", ZANDECK_PORT=str(self.port))
        kwargs: dict = {"cwd": APP_DIR if IS_FROZEN else BASE_DIR, "env": env}
        if sys.platform == "win32":
            flags = subprocess.CREATE_NEW_PROCESS_GROUP
            if IS_FROZEN:
                flags |= getattr(subprocess, "CREATE_NO_WINDOW", 0)
            kwargs["creationflags"] = flags

        print(f"[Zandeck] Starting FastAPI server on {SERVER_HOST}:{self.port}...")
        cmd = [sys.executable, "--server", "--port", str(self.port)] if IS_FROZEN else [sys.executable, SERVER_SCRIPT]
        self.proc = subprocess.Popen(cmd, **kwargs)

        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.cleaned_up:
                return False
            if self.proc.poll() is not None:
                return False
            if _check_health(self.port):
                return True
            time.sleep(0.2)
        return False

    def stop_sync(self) -> None:
        """Gracefully terminate the server and any child interpreters spawned by a venv launcher."""
        proc = self.proc
        if proc is None:
            return
        try:
            parent = psutil.Process(proc.pid)
            procs = [parent] + parent.children(recursive=True)
        except psutil.NoSuchProcess:
            procs = []

        if proc.poll() is None:
            try:
                if sys.platform == "win32":
                    proc.send_signal(signal.CTRL_BREAK_EVENT)
                else:
                    proc.terminate()
            except Exception:
                pass

        _, alive = psutil.wait_procs(procs, timeout=4)
        for p in alive:
            try:
                p.terminate()
            except psutil.Error:
                pass
        _, alive = psutil.wait_procs(alive, timeout=2.5)
        for p in alive:
            try:
                p.kill()
            except psutil.Error:
                pass
        self.proc = None

    def poll_health(self) -> None:
        if self.cleaned_up or self.restarting or self.proc is None:
            return
        if self.proc.poll() is not None and not self.crash_notified:
            self.crash_notified = True
            self.server_crashed.emit()


# Custom WebView & Persistent Windows
MENU_STYLE = """
QMenu {
    background-color: #1b120d;
    color: #f3e5d8;
    border: 1px solid #36251b;
    border-radius: 6px;
    padding: 5px;
    font-family: 'Segoe UI Variable', 'Segoe UI', sans-serif;
    font-size: 13px;
}
QMenu::item {
    padding: 7px 22px;
    border-radius: 4px;
}
QMenu::item:selected {
    background-color: #251a13;
    color: #ff3333;
}
QMenu::separator {
    height: 1px;
    background: #36251b;
    margin: 5px 12px;
}
"""


class CustomWebView(QWebEngineView):
    """WebView with Zandeck-themed right-click actions."""

    def __init__(self, on_open_simulator=None, target_url: str = BASE_URL):
        super().__init__()
        self._on_open_simulator = on_open_simulator
        self._target_url = target_url

    def contextMenuEvent(self, event) -> None:
        menu = QMenu(self)
        menu.setStyleSheet(MENU_STYLE)

        reload_action = menu.addAction("Reload Interface")
        browser_action = menu.addAction("Open in Browser")
        sim_action = None
        if self._on_open_simulator:
            sim_action = menu.addAction("Open Pad Simulator")
        menu.addSeparator()
        close_action = menu.addAction("Hide to Tray")

        chosen = menu.exec(event.globalPos())
        if chosen == reload_action:
            self.reload()
        elif chosen == browser_action:
            webbrowser.open(self._target_url)
        elif sim_action is not None and chosen == sim_action:
            self._on_open_simulator()
        elif chosen == close_action:
            self.window().hide()


class AppWindow(QMainWindow):
    """Main window that remembers geometry and minimizes to tray on close."""

    def __init__(
        self,
        title: str,
        settings_key: str,
        default_width: int,
        default_height: int,
        url: str,
        icon: QIcon,
        on_open_simulator=None,
    ):
        super().__init__()
        self._settings_key = settings_key
        self._target_url = url
        self._loaded = False

        self.setWindowTitle(title)
        self.setMinimumSize(460, 320)
        self.resize(default_width, default_height)
        self.setStyleSheet("QMainWindow { background-color: #120c09; }")
        self.setWindowIcon(icon)

        self.browser = CustomWebView(on_open_simulator=on_open_simulator, target_url=url)
        self.browser.setHtml(_build_loading_html(SERVER_PORT))
        self.setCentralWidget(self.browser)

        self._restore_geometry()

    def _restore_geometry(self) -> None:
        settings = QSettings("Zandeck", "MacroPadStudio")
        geom = settings.value(f"window/{self._settings_key}/geometry")
        if geom:
            self.restoreGeometry(geom)

    def save_geometry(self) -> None:
        settings = QSettings("Zandeck", "MacroPadStudio")
        settings.setValue(f"window/{self._settings_key}/geometry", self.saveGeometry())

    def show_loading(self) -> None:
        self._loaded = False
        self.browser.setHtml(_build_loading_html(SERVER_PORT))

    def show_error(self) -> None:
        self._loaded = False
        self.browser.setHtml(ERROR_HTML)

    def load_live_url(self) -> None:
        self._loaded = True
        self.browser.setUrl(QUrl(self._target_url))

    def reload_if_loaded(self) -> None:
        if self._loaded:
            self.browser.reload()
        else:
            self.load_live_url()

    def closeEvent(self, event) -> None:
        self.save_geometry()
        event.ignore()
        self.hide()


def bring_to_front(window: AppWindow) -> None:
    window.show()
    window.setWindowState(window.windowState() & ~Qt.WindowState.WindowMinimized)
    window.raise_()
    window.activateWindow()


# Entry Point
def main() -> int:
    if sys.platform == "win32":
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("zandeck.studio.macropad.v2")

    qt_app = QApplication(sys.argv)
    qt_app.setQuitOnLastWindowClosed(False)
    app_icon = QIcon(ICON_PATH) if os.path.exists(ICON_PATH) else QIcon()
    qt_app.setWindowIcon(app_icon)

    # Single-instance guard BEFORE touching ghost servers
    lock = QLockFile(os.path.join(tempfile.gettempdir(), "zandeck_studio.lock"))
    if not lock.tryLock(200):
        # Signal the running instance to raise its Editor window
        sock = QLocalSocket()
        sock.connectToServer(_IPC_SERVER_NAME)
        if sock.waitForConnected(400):
            sock.write(b"RAISE\n")
            sock.flush()
            sock.waitForBytesWritten(400)
            sock.disconnectFromServer()
        return 0

    kill_ghost_servers()

    global SERVER_PORT, BASE_URL
    SERVER_PORT = _find_free_port(8000)
    BASE_URL = f"http://{SERVER_HOST}:{SERVER_PORT}"

    server_is_ready = {"ok": False}
    simulator_window = AppWindow(
        title="Zandeck Simulator",
        settings_key="simulator",
        default_width=760,
        default_height=520,
        url=f"{BASE_URL}/pad",
        icon=app_icon,
    )

    def open_simulator() -> None:
        if server_is_ready["ok"] and not simulator_window._loaded:
            simulator_window.load_live_url()
        bring_to_front(simulator_window)

    editor_window = AppWindow(
        title="Zandeck — Macro Pad Studio",
        settings_key="editor",
        default_width=1280,
        default_height=780,
        url=f"{BASE_URL}/config",
        icon=app_icon,
        on_open_simulator=open_simulator,
    )

    # Local IPC server so second launches bring the existing window to front
    QLocalServer.removeServer(_IPC_SERVER_NAME)
    ipc_server = QLocalServer()
    if ipc_server.listen(_IPC_SERVER_NAME):
        def _on_ipc_conn():
            while ipc_server.hasPendingConnections():
                conn = ipc_server.nextPendingConnection()
                if conn:
                    conn.readAll()
                    conn.disconnectFromServer()
                    bring_to_front(editor_window)
        ipc_server.newConnection.connect(_on_ipc_conn)

    if "--minimized" not in sys.argv:
        editor_window.show()

    # Wire native Save File dialog for all WebEngine downloads (Export JSON, Starter Template, SVG, etc.)
    def on_download_requested(download) -> None:
        suggested = download.downloadFileName() or "download"
        ext = os.path.splitext(suggested)[1].lower()
        filter_map = {
            ".json": "JSON Files (*.json);;All Files (*)",
            ".py": "Python Files (*.py);;All Files (*)",
            ".svg": "SVG Vector Files (*.svg);;All Files (*)",
            ".zip": "ZIP Archives (*.zip);;All Files (*)",
            ".stl": "STL 3D Models (*.stl);;All Files (*)",
        }
        file_filter = filter_map.get(ext, "All Files (*)")
        downloads_dir = os.path.join(os.path.expanduser("~"), "Downloads")
        if not os.path.isdir(downloads_dir):
            downloads_dir = os.path.expanduser("~")
        default_path = os.path.join(downloads_dir, suggested)
        parent_win = editor_window if editor_window.isVisible() else None
        save_path, _ = QFileDialog.getSaveFileName(
            parent_win,
            "Save File",
            default_path,
            file_filter,
        )
        if not save_path:
            download.cancel()
            return
        download.setDownloadDirectory(os.path.dirname(save_path))
        download.setDownloadFileName(os.path.basename(save_path))
        download.accept()

    default_profile = QWebEngineProfile.defaultProfile()
    default_profile.clearHttpCache()
    default_profile.downloadRequested.connect(on_download_requested)

    # Server lifecycle manager (non-blocking)
    server = ServerManager(SERVER_PORT)

    def on_server_ready() -> None:
        server_is_ready["ok"] = True
        editor_window.load_live_url()
        if simulator_window.isVisible():
            simulator_window.load_live_url()

    def on_server_failed() -> None:
        server_is_ready["ok"] = False
        editor_window.show_error()
        if simulator_window.isVisible():
            simulator_window.show_error()
        tray_icon.showMessage(
            "Zandeck Studio",
            "Server failed to start. Check terminal logs or try Restart Server.",
            QSystemTrayIcon.MessageIcon.Warning,
            5000,
        )

    def on_server_crashed() -> None:
        server_is_ready["ok"] = False
        if server.auto_restarts < 3:
            server.auto_restarts += 1
            delay_ms = server.auto_restarts * 1500
            tray_icon.showMessage(
                "Zandeck Studio",
                f"Backend stopped unexpectedly — auto-restarting ({server.auto_restarts}/3)...",
                QSystemTrayIcon.MessageIcon.Warning,
                4000,
            )
            QTimer.singleShot(delay_ms, lambda: server.start_async(restart=True) if not server.cleaned_up else None)
        else:
            tray_icon.showMessage(
                "Zandeck Studio",
                "The backend server stopped repeatedly. Use Restart Server from the tray menu.",
                QSystemTrayIcon.MessageIcon.Warning,
                6000,
            )

    server.server_ready.connect(on_server_ready)
    server.server_failed.connect(on_server_failed)
    server.server_crashed.connect(on_server_crashed)

    # System Tray
    tray_icon = QSystemTrayIcon(app_icon, qt_app)
    tray_icon.setToolTip("Zandeck — Macro Pad Studio")
    tray_menu = QMenu()
    tray_menu.setStyleSheet(MENU_STYLE)

    act_editor = QAction("Open Studio Editor", qt_app)
    act_editor.triggered.connect(lambda: bring_to_front(editor_window))
    tray_menu.addAction(act_editor)

    act_sim = QAction("Open Pad Simulator", qt_app)
    act_sim.triggered.connect(open_simulator)
    tray_menu.addAction(act_sim)

    act_browser = QAction("Open in Web Browser", qt_app)
    act_browser.triggered.connect(lambda: webbrowser.open(f"{BASE_URL}/config"))
    tray_menu.addAction(act_browser)

    tray_menu.addSeparator()

    def trigger_restart() -> None:
        editor_window.show_loading()
        simulator_window.show_loading()
        server.start_async(restart=True)

    act_restart = QAction("Restart Server", qt_app)
    act_restart.triggered.connect(trigger_restart)
    tray_menu.addAction(act_restart)

    act_quit = QAction("Quit Zandeck", qt_app)
    act_quit.triggered.connect(qt_app.quit)
    tray_menu.addAction(act_quit)

    tray_icon.setContextMenu(tray_menu)
    tray_icon.show()

    def on_tray_click(reason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            bring_to_front(editor_window)

    tray_icon.activated.connect(on_tray_click)

    # Clean shutdown
    def cleanup() -> None:
        if server.cleaned_up:
            return
        server.cleaned_up = True
        print("[Zandeck] Shutting down...")
        editor_window.save_geometry()
        simulator_window.save_geometry()
        tray_icon.hide()
        try:
            ipc_server.close()
        except Exception:
            pass
        if server._worker is not None and server._worker.isRunning():
            server._worker.wait(5000)
        server.stop_sync()
        lock.unlock()

    qt_app.aboutToQuit.connect(cleanup)

    # Terminal Ctrl+C responsiveness
    signal.signal(signal.SIGINT, lambda *_: qt_app.quit())
    heartbeat = QTimer()
    heartbeat.timeout.connect(lambda: None)
    heartbeat.start(200)

    # Server crash watchdog
    watchdog = QTimer()
    watchdog.timeout.connect(server.poll_health)
    watchdog.start(3000)

    # Kick off non-blocking backend launch
    server.start_async(restart=False)

    code = qt_app.exec()
    cleanup()
    return code


if __name__ == "__main__":
    sys.exit(main())
