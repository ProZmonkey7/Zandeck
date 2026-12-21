import ctypes
import json
import os
import select
import socket
import struct
import sys

if sys.platform == "win32":
    import msvcrt
    from ctypes import wintypes

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel32.PeekNamedPipe.argtypes = [
        wintypes.HANDLE,
        wintypes.LPVOID,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
        ctypes.POINTER(wintypes.DWORD),
        ctypes.POINTER(wintypes.DWORD),
    ]
    _kernel32.PeekNamedPipe.restype = wintypes.BOOL
else:
    msvcrt = None
    wintypes = None
    _kernel32 = None


class DiscordConn:
    def __init__(self, path: str):
        self._f = None
        self._sock = None
        if sys.platform == "win32":
            self._f = open(path, "r+b", buffering=0)
        else:
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                s.connect(path)
            except Exception:
                s.close()
                raise
            self._sock = s

    def read(self, n: int) -> bytes:
        if n == 0:
            return b""
        if self._f is not None:
            return self._f.read(n)
        return self._sock.recv(n)

    def write(self, data: bytes):
        if self._f is not None:
            view = memoryview(data)
            while len(view):
                written = self._f.write(view)
                if not written:
                    raise BrokenPipeError("pipe write returned 0 bytes")
                view = view[written:]
        else:
            self._sock.sendall(data)

    def available(self) -> bool:
        if self._f is not None:
            avail = wintypes.DWORD(0)
            handle = msvcrt.get_osfhandle(self._f.fileno())
            ok = _kernel32.PeekNamedPipe(handle, None, 0, None, ctypes.byref(avail), None)
            if not ok:
                raise BrokenPipeError("Discord pipe closed")
            return avail.value > 0
        readable, _, _ = select.select([self._sock], [], [], 0)
        return bool(readable)

    def close(self):
        try:
            if self._f is not None:
                self._f.close()
            if self._sock is not None:
                self._sock.close()
        except Exception:
            pass


def discord_pipe_paths():
    if sys.platform == "win32":
        for i in range(10):
            yield rf"\\.\pipe\discord-ipc-{i}"
        return
    bases = []
    for var in ("XDG_RUNTIME_DIR", "TMPDIR", "TMP", "TEMP"):
        val = os.environ.get(var)
        if val and val not in bases:
            bases.append(val)
    if "/tmp" not in bases:
        bases.append("/tmp")
    for sub in ("", "app/com.discordapp.Discord", "snap.discord"):
        for base in bases:
            for i in range(10):
                yield os.path.join(base, sub, f"discord-ipc-{i}")


def open_discord_conn():
    for path in discord_pipe_paths():
        try:
            conn = DiscordConn(path)
            print(f"\n[Discord IPC] Connected to {path}")
            return conn
        except (FileNotFoundError, ConnectionRefusedError, NotADirectoryError):
            continue
        except Exception as e:
            print(f"[Discord IPC] {path} error: {repr(e)}")
    return None


def write_ipc_frame(conn, opcode: int, payload: dict):
    data = json.dumps(payload).encode("utf-8")
    conn.write(struct.pack("<II", opcode, len(data)) + data)


def read_ipc_exact(conn, length: int):
    buf = bytearray()
    while len(buf) < length:
        chunk = conn.read(length - len(buf))
        if not chunk:
            return None
        buf.extend(chunk)
    return bytes(buf)


def read_ipc_frame(conn):
    header = read_ipc_exact(conn, 8)
    if header is None:
        return None, None
    op, length = struct.unpack("<II", header)
    body = read_ipc_exact(conn, length)
    if body is None:
        return None, None
    if not body:
        return op, {}
    try:
        return op, json.loads(body.decode("utf-8"))
    except ValueError:
        return op, {}


def parse_discord_voice_member(vs):
    if not isinstance(vs, dict):
        return None
    user = vs.get("user") or {}
    uid = str(user.get("id") or "")
    if not uid:
        return None
    name = str(vs.get("nick") or user.get("global_name") or user.get("username") or "User")
    v_state = vs.get("voice_state") or {}
    muted = bool(vs.get("mute") or v_state.get("self_mute") or v_state.get("mute"))
    deafened = bool(vs.get("deaf") or v_state.get("self_deaf") or v_state.get("deaf"))
    return {"id": uid, "name": name, "mute": muted, "deaf": deafened}


def parse_discord_voice_states(voice_states) -> list[dict]:
    members = []
    if not isinstance(voice_states, list):
        return members
    for vs in voice_states:
        parsed = parse_discord_voice_member(vs)
        if parsed:
            members.append(parsed)
    return members
