"""
audio_switch.py - list playback devices and switch the Windows default output.

Install:   pip install pycaw comtypes

Public API (both are blocking, so call them with asyncio.to_thread from FastAPI):
    list_audio_devices()                 -> (devices, error)
    set_default_audio_device(value)      -> (ok, message)

`devices` is a list of {"id": str, "name": str, "default": bool} for ACTIVE playback devices.
`value` is a device id (what the page stores). If no id matches, it is treated as a device
name (exact match first, then substring), so a hand-typed name also works.
"""
import sys
import threading
import warnings

IS_WINDOWS = sys.platform == "win32"

_RENDER_PREFIX = "{0.0.0.00000000}"

if IS_WINDOWS:
    import ctypes
    import comtypes
    from comtypes import COMMETHOD, GUID, HRESULT, IUnknown, CLSCTX_ALL

    class IPolicyConfig(IUnknown):
        """Undocumented-but-stable Windows interface used by every 'switch default audio device' tool.
        Only SetDefaultEndpoint is called; the other methods exist to keep the vtable order correct."""
        _iid_ = GUID("{F8679F50-850A-41CF-9C72-430F290290C8}")
        _methods_ = (
            COMMETHOD([], HRESULT, "GetMixFormat", (["in"], ctypes.c_wchar_p, "dev"), (["in"], ctypes.c_void_p, "fmt")),
            COMMETHOD([], HRESULT, "GetDeviceFormat", (["in"], ctypes.c_wchar_p, "dev"), (["in"], ctypes.c_int, "dflt"), (["in"], ctypes.c_void_p, "fmt")),
            COMMETHOD([], HRESULT, "ResetDeviceFormat", (["in"], ctypes.c_wchar_p, "dev")),
            COMMETHOD([], HRESULT, "SetDeviceFormat", (["in"], ctypes.c_wchar_p, "dev"), (["in"], ctypes.c_void_p, "ep"), (["in"], ctypes.c_void_p, "mix")),
            COMMETHOD([], HRESULT, "GetProcessingPeriod", (["in"], ctypes.c_wchar_p, "dev"), (["in"], ctypes.c_int, "dflt"), (["in"], ctypes.c_void_p, "d"), (["in"], ctypes.c_void_p, "m")),
            COMMETHOD([], HRESULT, "SetProcessingPeriod", (["in"], ctypes.c_wchar_p, "dev"), (["in"], ctypes.c_void_p, "p")),
            COMMETHOD([], HRESULT, "GetShareMode", (["in"], ctypes.c_wchar_p, "dev"), (["in"], ctypes.c_void_p, "m")),
            COMMETHOD([], HRESULT, "SetShareMode", (["in"], ctypes.c_wchar_p, "dev"), (["in"], ctypes.c_void_p, "m")),
            COMMETHOD([], HRESULT, "GetPropertyValue", (["in"], ctypes.c_wchar_p, "dev"), (["in"], ctypes.c_void_p, "key"), (["in"], ctypes.c_void_p, "v")),
            COMMETHOD([], HRESULT, "SetPropertyValue", (["in"], ctypes.c_wchar_p, "dev"), (["in"], ctypes.c_void_p, "key"), (["in"], ctypes.c_void_p, "v")),
            COMMETHOD([], HRESULT, "SetDefaultEndpoint", (["in"], ctypes.c_wchar_p, "deviceId"), (["in"], ctypes.c_int, "role")),
            COMMETHOD([], HRESULT, "SetEndpointVisibility", (["in"], ctypes.c_wchar_p, "dev"), (["in"], ctypes.c_int, "visible")),
        )

    _CLSID_POLICY_CONFIG_CLIENT = GUID("{870AF99C-171D-4F9E-AF0D-E63DF40C2BC9}")


_COM_TLS = threading.local()


class _Com:
    """Initialise COM once per thread and keep it alive.

    Calling CoUninitialize at the end of each block crashes when pycaw pointers
    are released afterwards (access violation in IUnknown.Release), so the
    apartment stays open for the lifetime of the (pooled) worker thread.
    """
    def __enter__(self):
        if not getattr(_COM_TLS, "ready", False):
            try:
                comtypes.CoInitialize()
            except OSError:
                pass
            _COM_TLS.ready = True
        return self

    def __exit__(self, *exc):
        return False


def _default_render_id():
    try:
        from pycaw.pycaw import AudioUtilities
        spk = AudioUtilities.GetSpeakers()
        if spk is None:
            return None
        if hasattr(spk, "GetId"):
            return spk.GetId()
        return getattr(spk, "id", None)
    except Exception:
        return None


def _list_unlocked():
    from pycaw.pycaw import AudioUtilities
    default_id = _default_render_id()
    devices, seen = [], set()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        all_devices = AudioUtilities.GetAllDevices()
    for d in all_devices:
        dev_id = getattr(d, "id", None)
        if not dev_id or not dev_id.startswith(_RENDER_PREFIX) or dev_id in seen:
            continue
        state = getattr(d, "state", None)
        if state is not None:
            if (getattr(state, "name", None) != "Active") and (getattr(state, "value", state) != 1):
                continue  # skip disabled / unplugged / not present
        name = getattr(d, "FriendlyName", None) or "Unnamed device"
        seen.add(dev_id)
        devices.append({"id": dev_id, "name": name, "default": dev_id == default_id})
    devices.sort(key=lambda x: x["name"].lower())
    return devices


def get_default_audio_device_id():
    """Fast path: return only the current default playback endpoint ID without enumerating all devices."""
    if not IS_WINDOWS:
        return None
    try:
        with _Com():
            return _default_render_id()
    except Exception:
        return None


def list_audio_devices():
    if not IS_WINDOWS:
        return [], "Audio switching is only supported on Windows"
    try:
        with _Com():
            return _list_unlocked(), None
    except ImportError:
        return [], "Install pycaw: pip install pycaw comtypes"
    except Exception as e:
        return [], f"Could not list audio devices: {e!r}"


def _resolve(value, devices):
    value = (value or "").strip()
    if not value:
        return None
    for d in devices:
        if d["id"] == value:
            return d
    low = value.lower()
    for d in devices:
        if d["name"].lower() == low:
            return d
    for d in devices:
        if low in d["name"].lower():
            return d
    return None


def set_default_audio_device(value):
    if not IS_WINDOWS:
        return False, "Audio switching is only supported on Windows"
    try:
        with _Com():
            devices = _list_unlocked()
            target = _resolve(value, devices)
            if not target:
                return False, f"Audio device not found (unplugged or disabled?): {value!r}"
            policy = comtypes.CoCreateInstance(_CLSID_POLICY_CONFIG_CLIENT, interface=IPolicyConfig, clsctx=CLSCTX_ALL)
            # roles: 0 = console, 1 = multimedia, 2 = communications
            for role in (0, 1, 2):
                policy.SetDefaultEndpoint(target["id"], role)
            return True, f"Default audio output set to: {target['name']}"
    except ImportError:
        return False, "Install pycaw: pip install pycaw comtypes"
    except Exception as e:
        return False, f"Could not switch audio device: {e!r}"


if __name__ == "__main__":
    # Quick test:  python audio_switch.py            -> lists devices
    #              python audio_switch.py "Speakers" -> switches to a device by name/id
    if len(sys.argv) > 1:
        print(set_default_audio_device(" ".join(sys.argv[1:])))
    else:
        devs, err = list_audio_devices()
        print(err or "")
        for d in devs:
            print(("* " if d["default"] else "  ") + d["name"] + "   " + d["id"])