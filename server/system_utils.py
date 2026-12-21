import ctypes
import os
import sys
import psutil

if sys.platform == "win32":
    from ctypes import wintypes
else:
    wintypes = None

AUTO_SWITCH_IGNORED_EXES = {
    "zandeck.exe",
    "searchhost.exe",
    "shellexperiencehost.exe",
    "startmenuexperiencehost.exe",
    "applicationframehost.exe",
    "textinputhost.exe",
    "lockapp.exe",
    "taskmgr.exe",
    "dwm.exe",
    "systemsettings.exe",
}
OWN_PID = os.getpid()


def get_foreground_exe_and_pid() -> tuple[str, int]:
    if sys.platform != "win32" or wintypes is None:
        return "", 0
    try:
        hwnd = ctypes.windll.user32.GetForegroundWindow()
        if not hwnd:
            return "", 0
        pid = wintypes.DWORD(0)
        ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if not pid.value:
            return "", 0
        proc = psutil.Process(pid.value)
        return (proc.name() or "").strip(), int(pid.value)
    except Exception:
        return "", 0


def list_running_window_apps() -> list[dict]:
    if sys.platform == "win32" and wintypes is not None:
        found: dict[str, tuple[str, str]] = {}
        try:
            user32 = ctypes.windll.user32
            EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

            def _cb(hwnd, _lparam):
                try:
                    if not user32.IsWindowVisible(hwnd):
                        return True
                    length = user32.GetWindowTextLengthW(hwnd)
                    if length <= 0:
                        return True
                    buf = ctypes.create_unicode_buffer(length + 1)
                    user32.GetWindowTextW(hwnd, buf, length + 1)
                    title = buf.value.strip()
                    if not title or title in ("Program Manager", "Default IME", "MSCTFIME UI"):
                        return True
                    pid = wintypes.DWORD(0)
                    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                    if not pid.value or int(pid.value) == OWN_PID:
                        return True
                    exe = (psutil.Process(pid.value).name() or "").strip()
                    low = exe.lower()
                    if not exe or low in AUTO_SWITCH_IGNORED_EXES or low == "explorer.exe":
                        return True
                    if low not in found:
                        found[low] = (exe, title[:64])
                except Exception:
                    pass
                return True

            user32.EnumWindows(EnumWindowsProc(_cb), 0)
        except Exception:
            pass
        return [{"exe": exe, "title": title} for exe, title in sorted(found.values(), key=lambda x: x[0].lower())]

    seen: dict[str, dict] = {}
    for proc in psutil.process_iter(["name"]):
        try:
            name = (proc.info.get("name") or "").strip()
            if not name:
                continue
            key = name.lower()
            if key not in seen:
                seen[key] = {"exe": name, "title": name}
        except Exception:
            continue
    return sorted(seen.values(), key=lambda item: item["exe"].lower())[:60]
