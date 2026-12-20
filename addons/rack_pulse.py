"""
Zandeck Add-On: Rack Pulse (Homelab Infrastructure Monitor & Control)
Drop this file into your Zandeck `addons/` folder and click "Reload Folder".

Turn your macro pad into a color-coded homelab dashboard (Green / Amber / Red)
for Proxmox VE VMs & LXC containers, Netdata hosts, Docker/Portainer servers,
and agentless Linux/SSH boxes.

Uses only stdlib/bundled packages - uses Python stdlib + `requests` (and your
system's `ssh` client for agentless Linux host telemetry).
"""

import ipaddress
import json
import os
import re
import shutil
import socket
import subprocess
import threading
import time
import urllib.parse

try:
    import requests
except ImportError:
    requests = None


# CUSTOM RACK PULSE SVGs (32x32, cyan telemetry aesthetic)
_SVG_RACK = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<rect x="5" y="4" width="22" height="7" rx="2" fill="rgba(6,182,212,0.16)" stroke="#f3e5d8" stroke-width="1.8"/>'
    '<rect x="5" y="13" width="22" height="7" rx="2" fill="rgba(6,182,212,0.16)" stroke="#f3e5d8" stroke-width="1.8"/>'
    '<rect x="5" y="22" width="22" height="6" rx="2" fill="rgba(6,182,212,0.16)" stroke="#f3e5d8" stroke-width="1.8"/>'
    '<circle cx="9.5" cy="7.5" r="1.4" fill="#06b6d4"/>'
    '<circle cx="9.5" cy="16.5" r="1.4" fill="#22c55e"/>'
    '<circle cx="9.5" cy="25" r="1.4" fill="#06b6d4"/>'
    '</svg>'
)

_SVG_VM = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<rect x="5" y="6" width="22" height="16" rx="3" fill="rgba(6,182,212,0.16)" stroke="#f3e5d8" stroke-width="2"/>'
    '<path d="M11 26h10M16 22v4" stroke="#06b6d4" stroke-width="2.2" stroke-linecap="round"/>'
    '<path d="M10 14h4l2-3 2 6 2-3h2" fill="none" stroke="#06b6d4" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>'
    '</svg>'
)

_SVG_DOCKER = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<rect x="7" y="11" width="5" height="5" rx="1" fill="#06b6d4"/>'
    '<rect x="13.5" y="11" width="5" height="5" rx="1" fill="#06b6d4"/>'
    '<rect x="20" y="11" width="5" height="5" rx="1" fill="#f3e5d8"/>'
    '<rect x="13.5" y="5" width="5" height="5" rx="1" fill="#f3e5d8"/>'
    '<path d="M4 18h24c-.8 5.5-5.5 8.5-12 8.5S4.8 23.5 4 18Z" fill="rgba(6,182,212,0.18)" stroke="#f3e5d8" stroke-width="2"/>'
    '</svg>'
)

_SVG_PULSE = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<circle cx="16" cy="16" r="11" fill="rgba(6,182,212,0.14)" stroke="#f3e5d8" stroke-width="2"/>'
    '<path d="M7.5 16.5h4l2.2-6 3.6 11 2.4-5h4.8" fill="none" stroke="#06b6d4" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>'
    '</svg>'
)

_SVG_POWER = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<path d="M11.2 9.4a9 9 0 1 0 9.6 0" fill="none" stroke="#f3e5d8" stroke-width="2.2" stroke-linecap="round"/>'
    '<path d="M16 6v9" stroke="#06b6d4" stroke-width="2.4" stroke-linecap="round"/>'
    '</svg>'
)


# Add-on manifest
ADDON = {
    "id": "rack_pulse",
    "name": "Rack Pulse",
    "version": "1.0.0",
    "author": "Zandeck",
    "description": (
        "Live green/amber/red homelab status board for Proxmox VE VMs & LXCs, Netdata hosts, "
        "Docker engines, and agentless SSH Linux servers."
    ),
    "color": "#06b6d4",
    "icons": {
        "rack": _SVG_RACK,
        "vm": _SVG_VM,
        "docker": _SVG_DOCKER,
        "pulse": _SVG_PULSE,
        "power": _SVG_POWER,
    },
    "setup": [
        {
            "id": "add_node",
            "title": "1. Add Homelab Target (Proxmox / Netdata / SSH / Docker)",
            "description": (
                "Supports Proxmox API tokens (user@pam!tokenid=secret), Netdata HTTP (port 19999), "
                "Docker HTTP API, or agentless SSH config aliases."
            ),
            "fields": [
                {
                    "name": "node_name",
                    "label": "Friendly Name",
                    "type": "text",
                    "default": "Proxmox01",
                    "placeholder": "e.g. Proxmox01, NAS, Docker-Box",
                },
                {
                    "name": "kind",
                    "label": "Connection Type",
                    "type": "select",
                    "default": "proxmox",
                    "options": [
                        {"value": "proxmox", "label": "Proxmox VE API (VMs + LXCs + Node)"},
                        {"value": "netdata", "label": "Netdata HTTP Agent (port 19999)"},
                        {"value": "ssh", "label": "Agentless SSH Host (uses ~/.ssh/config)"},
                        {"value": "docker", "label": "Docker Engine HTTP API (port 2375)"},
                    ],
                },
                {
                    "name": "endpoint",
                    "label": "URL or SSH Host Alias",
                    "type": "text",
                    "default": "",
                    "placeholder": "https://192.168.1.10:8006 or ssh-alias",
                },
                {
                    "name": "api_token",
                    "label": "Proxmox API Token (user@pam!id=secret)",
                    "type": "text",
                    "default": "",
                    "placeholder": "Required for Proxmox only - stored locally",
                },
                {
                    "name": "verify_tls",
                    "label": "Verify HTTPS SSL Certificate (uncheck for self-signed Proxmox)",
                    "type": "checkbox",
                    "default": False,
                },
            ],
            "buttons": [
                {"id": "save_node", "label": "Connect & Sync Target", "variant": "primary"},
            ],
        },
        {
            "id": "manage_nodes",
            "title": "2. Manage Homelab Targets",
            "description": "Re-sync VMs/containers or remove a saved target.",
            "fields": [
                {
                    "name": "node_id",
                    "label": "Saved Target",
                    "type": "dynamic_select",
                    "source": "nodes",
                    "default": "",
                }
            ],
            "buttons": [
                {"id": "sync_node", "label": "Re-Sync", "variant": "primary"},
                {"id": "remove_node", "label": "Remove Target", "variant": "secondary"},
            ],
        },
    ],
    "actions": [
        {
            "id": "vm_power",
            "label": "VM / LXC Power",
            "description": "Start, Shutdown, Reboot, or Stop a Proxmox VM or LXC container (with double-press guard).",
            "icon": "power",
            "fields": [
                {
                    "name": "workload_key",
                    "label": "Proxmox VM / LXC",
                    "type": "dynamic_select",
                    "source": "workloads",
                    "default": "",
                },
                {
                    "name": "operation",
                    "label": "Power Action",
                    "type": "select",
                    "default": "start",
                    "options": [
                        {"value": "start", "label": "Start"},
                        {"value": "shutdown", "label": "Graceful Shutdown (Guarded)"},
                        {"value": "reboot", "label": "Reboot (Guarded)"},
                        {"value": "stop", "label": "Force Stop (Guarded)"},
                    ],
                },
                {
                    "name": "safety_guard",
                    "label": "Require double-press within 5s for Stop/Shutdown/Reboot",
                    "type": "checkbox",
                    "default": True,
                },
            ],
        },
        {
            "id": "docker_action",
            "label": "Docker Control",
            "description": "Start, Stop, or Restart a Docker container.",
            "icon": "docker",
            "fields": [
                {
                    "name": "container_key",
                    "label": "Docker Container",
                    "type": "dynamic_select",
                    "source": "containers",
                    "default": "",
                },
                {
                    "name": "operation",
                    "label": "Action",
                    "type": "select",
                    "default": "restart",
                    "options": [
                        {"value": "start", "label": "Start Container"},
                        {"value": "stop", "label": "Stop Container"},
                        {"value": "restart", "label": "Restart Container"},
                    ],
                },
            ],
        },
    ],
    "widgets": [
        {
            "id": "host_health",
            "label": "Host Health",
            "description": "Live green/amber/red CPU, RAM, or Disk telemetry for Proxmox, Netdata, or SSH hosts.",
            "icon": "pulse",
            "interval": 10,
            "fields": [
                {
                    "name": "node_id",
                    "label": "Homelab Target",
                    "type": "dynamic_select",
                    "source": "nodes",
                    "default": "",
                },
                {
                    "name": "metric",
                    "label": "Metric Display",
                    "type": "select",
                    "default": "cpu_ram",
                    "options": [
                        {"value": "cpu_ram", "label": "CPU % & RAM %"},
                        {"value": "disk", "label": "Storage Usage %"},
                        {"value": "status", "label": "Online / Load Summary"},
                    ],
                },
            ],
        },
        {
            "id": "vm_tile",
            "label": "VM / LXC Tile",
            "description": "Live Proxmox VM or LXC container state + CPU %. Tap to Start or Guarded Shutdown.",
            "icon": "vm",
            "interval": 10,
            "fields": [
                {
                    "name": "workload_key",
                    "label": "Proxmox VM / LXC",
                    "type": "dynamic_select",
                    "source": "workloads",
                    "default": "",
                }
            ],
        },
        {
            "id": "docker_tile",
            "label": "Docker Tile",
            "description": "Live container health (Running / Exited). Tap to Restart.",
            "icon": "docker",
            "interval": 10,
            "fields": [
                {
                    "name": "container_key",
                    "label": "Docker Container",
                    "type": "dynamic_select",
                    "source": "containers",
                    "default": "",
                }
            ],
        },
        {
            "id": "lab_overview",
            "label": "Lab Overview",
            "description": "Shows how many VMs/LXCs or containers are currently online across a target.",
            "icon": "rack",
            "interval": 15,
            "fields": [
                {
                    "name": "node_id",
                    "label": "Homelab Target",
                    "type": "dynamic_select",
                    "source": "nodes",
                    "default": "",
                }
            ],
        },
        {
            "id": "node_strip",
            "label": "Homelab Status Strip",
            "description": "Wide multi-slot bar showing node CPU %, RAM %, Disk %, and workload count side-by-side.",
            "icon": "rack",
            "interval": 10,
            "fields": [
                {
                    "name": "node_id",
                    "label": "Homelab Target",
                    "type": "dynamic_select",
                    "source": "nodes",
                    "default": "",
                },
                {
                    "name": "span",
                    "label": "Strip Width",
                    "type": "select",
                    "default": "3",
                    "options": [
                        {"value": "2", "label": "2 Keys Wide"},
                        {"value": "3", "label": "3 Keys Wide"},
                        {"value": "4", "label": "4 Keys Wide"},
                    ],
                },
            ],
        },
    ],
    "example_boards": [
        {
            "id": "rack_pulse_homelab",
            "name": "Rack Pulse Homelab",
            "description": "Proxmox & Docker live cluster overview, host CPU/RAM/Disk tiles, VM/container controls, and 4-key Node Strip.",
            "slots": {
                "1": {"label": "Lab", "type": "addon_widget", "color": "", "data": {"addon_id": "rack_pulse", "widget_id": "lab_overview", "params": {"node_id": ""}}},
                "2": {"label": "CPU / RAM", "type": "addon_widget", "color": "", "data": {"addon_id": "rack_pulse", "widget_id": "host_health", "params": {"node_id": "", "metric": "cpu_ram"}}},
                "3": {"label": "Disk", "type": "addon_widget", "color": "", "data": {"addon_id": "rack_pulse", "widget_id": "host_health", "params": {"node_id": "", "metric": "disk"}}},
                "4": {"label": "VM Tile", "type": "addon_widget", "color": "", "data": {"addon_id": "rack_pulse", "widget_id": "vm_tile", "params": {"workload_key": ""}}},
                "5": {"label": "Container", "type": "addon_widget", "color": "", "data": {"addon_id": "rack_pulse", "widget_id": "docker_tile", "params": {"container_key": ""}}},
                "6": {"label": "Start VM", "type": "addon", "color": "#166534", "icon": "power", "data": {"addon_id": "rack_pulse", "action_id": "vm_power", "params": {"workload_key": "", "operation": "start", "safety_guard": True}}},
                "7": {"label": "Reboot VM", "type": "addon", "color": "", "icon": "swap", "data": {"addon_id": "rack_pulse", "action_id": "vm_power", "params": {"workload_key": "", "operation": "reboot", "safety_guard": True}}},
                "8": {"label": "Stop VM", "type": "addon", "color": "#991b1b", "icon": "power", "data": {"addon_id": "rack_pulse", "action_id": "vm_power", "params": {"workload_key": "", "operation": "shutdown", "safety_guard": True}}},
                "9": {"label": "Restart Ctn", "type": "addon", "color": "", "icon": "service", "data": {"addon_id": "rack_pulse", "action_id": "docker_action", "params": {"container_key": "", "operation": "restart"}}},
                "11": {"label": "Node Strip", "type": "addon_widget", "color": "", "col_span": 4, "data": {"addon_id": "rack_pulse", "widget_id": "node_strip", "params": {"node_id": "", "span": "4"}}},
                "15": {"label": "Next Deck", "type": "switch_profile", "color": "", "icon": "swap", "data": {"profile_id": "_next"}},
            },
        },
    ],
}


# State, validation & telemetry collectors
_STATE_LOCK = threading.RLock()
_UNLOADED = False
_DATA_DIR = ""
_NODES: dict = {}
_GUARD_ARMED: dict = {}
_GUARD_TIMERS: dict = {}

_SAFE_ID_RE = re.compile(r"^[a-z0-9_]{1,48}$")
_SAFE_SSH_HOST_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._@-]{0,63}$")
_SAFE_PVE_NODE_RE = re.compile(r"^[A-Za-z0-9._-]{1,48}$")
_SAFE_DOCKER_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


def _ensure_data_dir(ctx: dict | None = None) -> str:
    global _DATA_DIR
    if ctx and ctx.get("data_dir"):
        _DATA_DIR = str(ctx["data_dir"])
    elif not _DATA_DIR:
        _DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".data", "rack_pulse")
    os.makedirs(_DATA_DIR, exist_ok=True)
    return _DATA_DIR


def _nodes_file() -> str:
    return os.path.join(_ensure_data_dir(), "nodes.json")


def _slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")[:36]
    return s or f"node_{int(time.time()) % 100000}"


def _validate_http_url(raw_url: str, default_scheme: str = "http") -> tuple[str, str]:
    s = str(raw_url or "").strip().rstrip("/")
    if not s:
        return "", "Enter a valid URL."
    if "://" not in s:
        if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:(?!\d)", s):
            return "", "Only http:// and https:// URLs are allowed."
        s = f"{default_scheme}://" + s
    try:
        parsed = urllib.parse.urlparse(s)
        _ = parsed.port
    except Exception:
        return "", "Invalid URL format."
    if parsed.scheme not in ("http", "https"):
        return "", "Only http:// and https:// URLs are allowed."
    if parsed.username or parsed.password:
        return "", "Do not put credentials inside the URL."
    host = (parsed.hostname or "").strip()
    if not host or any(c in host for c in ("/", "\\", " ", "@", "(", ")")):
        return "", "Invalid hostname or IP."
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_link_local or ip.is_multicast or ip.is_unspecified:
            return "", "Link-local and multicast addresses are not allowed."
    except ValueError:
        try:
            rip = ipaddress.ip_address(socket.gethostbyname(host))
            if rip.is_link_local or rip.is_multicast:
                return "", "Hostname resolves to a blocked link-local address."
        except Exception:
            pass
    return f"{parsed.scheme}://{parsed.netloc}{parsed.path}".rstrip("/"), ""


def _load_nodes():
    path = _nodes_file()
    if not os.path.isfile(path):
        return
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        if not isinstance(raw, dict):
            return
        loaded = {}
        for nid, rec in raw.items():
            if not isinstance(rec, dict) or not _SAFE_ID_RE.match(str(nid)):
                continue
            loaded[str(nid)] = rec
        with _STATE_LOCK:
            _NODES.clear()
            _NODES.update(loaded)
    except Exception:
        pass


def _save_nodes():
    path = _nodes_file()
    with _STATE_LOCK:
        payload = dict(_NODES)
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, path)
    except Exception:
        pass


def _pve_request(node: dict, method: str, path: str) -> tuple[dict | list | None, str]:
    if requests is None:
        return None, "Python 'requests' required."
    headers = {"Accept": "application/json"}
    if node.get("api_token"):
        headers["Authorization"] = f"PVEAPIToken={node['api_token']}"
    url = f"{node['endpoint']}/api2/json/{path.lstrip('/')}"
    try:
        r = requests.request(
            method,
            url,
            headers=headers,
            timeout=5.0,
            verify=bool(node.get("verify_tls", False)),
        )
        if r.status_code >= 400:
            return None, f"HTTP {r.status_code}"
        return (r.json() or {}).get("data"), ""
    except Exception as exc:
        return None, str(exc)[:120]


def _docker_request_kwargs(node: dict, timeout: float = 4.0) -> dict:
    """Build auth headers + TLS options for Docker HTTP/HTTPS endpoints."""
    headers = {"Accept": "application/json"}
    tok = str(node.get("api_token") or "").strip()
    cert = None
    if tok:
        # Optional client TLS cert pair syntax: "cert:/path/cert.pem|/path/key.pem"
        if tok.startswith("cert:") and "|" in tok:
            cpath, kpath = tok[5:].split("|", 1)
            cpath, kpath = cpath.strip(), kpath.strip()
            if os.path.isfile(cpath) and os.path.isfile(kpath):
                cert = (cpath, kpath)
        elif " " in tok:
            headers["Authorization"] = tok
        else:
            headers["Authorization"] = f"Bearer {tok}"
    kw = {
        "headers": headers,
        "timeout": timeout,
        "verify": bool(node.get("verify_tls", False)),
    }
    if cert is not None:
        kw["cert"] = cert
    return kw


def _ssh_probe(host_alias: str) -> tuple[dict | None, str]:
    if not _SAFE_SSH_HOST_RE.match(host_alias):
        return None, "Invalid SSH host alias."
    ssh_bin = shutil.which("ssh")
    if not ssh_bin:
        return None, "System 'ssh' command not found on PATH."
    # Fixed read-only telemetry one-liner - zero user input interpolated
    remote_cmd = (
        "awk '{print $1}' /proc/loadavg; "
        "nproc 2>/dev/null || grep -c ^processor /proc/cpuinfo 2>/dev/null || echo 1; "
        "free -m | awk '/Mem:/ {printf \"%.0f\\n\", ($3/$2)*100}'; "
        "df -P / | awk 'NR==2 {gsub(/%/,\"\",$5); print $5}'"
    )
    run_kwargs = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)} if os.name == "nt" else {}
    try:
        proc = subprocess.run(
            [ssh_bin, "-o", "BatchMode=yes", "-o", "ConnectTimeout=4", "--", host_alias, remote_cmd],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=6,
            shell=False,
            **run_kwargs,
        )
        if proc.returncode != 0:
            return None, (proc.stderr.decode("utf-8", errors="replace").strip() or f"SSH exit {proc.returncode}")[:100]
        lines = [ln.strip() for ln in proc.stdout.decode("utf-8", errors="replace").splitlines() if ln.strip()]
        load1 = float(lines[0]) if len(lines) > 0 else 0.0
        try:
            cores = max(1, int(float(lines[1]))) if len(lines) > 1 else 1
        except ValueError:
            cores = 1
        ram_pct = float(lines[2]) if len(lines) > 2 else 0.0
        disk_pct = float(lines[3]) if len(lines) > 3 else 0.0
        cpu_pct = min(100.0, (load1 / cores) * 100.0)
        return {"cpu_pct": cpu_pct, "cores": cores, "load1": load1, "ram_pct": ram_pct, "disk_pct": disk_pct}, ""
    except Exception as exc:
        return None, str(exc)[:100]


def _sync_node(node: dict) -> tuple[bool, str]:
    kind = node.get("kind")
    if kind == "proxmox":
        pve_nodes, err = _pve_request(node, "GET", "nodes")
        if err or not isinstance(pve_nodes, list):
            return False, f"Proxmox error: {err or 'invalid response'}"
        workloads = []
        primary_pve = ""
        for pn in pve_nodes:
            pname = str(pn.get("node") or "")
            if not _SAFE_PVE_NODE_RE.match(pname):
                continue
            if not primary_pve:
                primary_pve = pname
            for wtype in ("qemu", "lxc"):
                items, werr = _pve_request(node, "GET", f"nodes/{pname}/{wtype}")
                if not werr and isinstance(items, list):
                    for it in items:
                        vmid = str(it.get("vmid") or "")
                        if not vmid.isdigit():
                            continue
                        workloads.append({
                            "pve_node": pname,
                            "type": wtype,
                            "vmid": vmid,
                            "name": str(it.get("name") or f"{wtype}-{vmid}")[:36],
                            "status": str(it.get("status") or "stopped"),
                        })
        node["pve_node"] = primary_pve
        node["workloads"] = workloads
        return True, f"Synced Proxmox '{node['name']}' - {len(workloads)} VM/LXC workload(s)."

    if kind == "netdata":
        if requests is None:
            return False, "Python 'requests' required."
        try:
            r = requests.get(f"{node['endpoint']}/api/v1/info", timeout=4.0, verify=bool(node.get("verify_tls", False)))
            if r.status_code >= 400:
                return False, f"Netdata HTTP {r.status_code}"
            return True, f"Connected to Netdata host '{node['name']}'."
        except Exception as exc:
            return False, str(exc)[:120]

    if kind == "docker":
        if requests is None:
            return False, "Python 'requests' required."
        try:
            r = requests.get(f"{node['endpoint']}/containers/json?all=1", **_docker_request_kwargs(node, timeout=4.0))
            if r.status_code >= 400:
                return False, f"Docker API HTTP {r.status_code}"
            raw = r.json()
            containers = []
            for c in raw if isinstance(raw, list) else []:
                cid = str(c.get("Id") or "")[:12]
                names = c.get("Names") or []
                cname = (str(names[0]).lstrip("/") if names else cid)[:36]
                if cid and _SAFE_DOCKER_ID_RE.match(cid):
                    containers.append({"id": cid, "name": cname, "state": str(c.get("State") or "unknown")})
            node["containers"] = containers
            return True, f"Connected to Docker '{node['name']}' - {len(containers)} container(s)."
        except Exception as exc:
            return False, str(exc)[:120]

    if kind == "ssh":
        res, err = _ssh_probe(node["endpoint"])
        if err or not res:
            return False, f"SSH probe failed: {err}"
        return True, f"SSH connected to '{node['name']}' (RAM {int(res['ram_pct'])}%, Disk {int(res['disk_pct'])}%)."

    return False, "Unsupported target type."


def _health_color(pct: float) -> str:
    if pct >= 85:
        return "#991b1b"
    if pct >= 65:
        return "#92400e"
    return "#166534"


# Lifecycle, dynamic options & setup commands
def on_load(ctx: dict):
    global _UNLOADED
    _UNLOADED = False
    _ensure_data_dir(ctx)
    _load_nodes()


def on_unload():
    global _UNLOADED
    _UNLOADED = True
    with _STATE_LOCK:
        timers = list(_GUARD_TIMERS.values())
        _GUARD_TIMERS.clear()
        _GUARD_ARMED.clear()
        _OVERVIEW_CACHE.clear()
        _OVERVIEW_INFLIGHT.clear()
    for t in timers:
        try:
            t.cancel()
        except Exception:
            pass


def get_options(source: str) -> list:
    with _STATE_LOCK:
        if not _NODES:
            _load_nodes()
        nodes = list(_NODES.values())

    if source == "nodes":
        if not nodes:
            return [{"value": "", "label": "No homelab targets saved - add one in Setup"}]
        return [{"value": n["id"], "label": f"{n['name']} ({n['kind'].upper()})"} for n in nodes]

    if source == "workloads":
        opts = []
        for n in nodes:
            for w in n.get("workloads") or []:
                opts.append({
                    "value": f"{n['id']}::{w['pve_node']}::{w['type']}::{w['vmid']}",
                    "label": f"{w['name']} ({w['type'].upper()} {w['vmid']} · {n['name']})",
                })
        return opts or [{"value": "", "label": "No Proxmox VMs/LXCs synced yet"}]

    if source == "containers":
        opts = []
        for n in nodes:
            for c in n.get("containers") or []:
                opts.append({
                    "value": f"{n['id']}::{c['id']}",
                    "label": f"{c['name']} ({n['name']})",
                })
        return opts or [{"value": "", "label": "No Docker containers synced yet"}]

    return []


def handle_command(command_id: str, payload: dict, ctx: dict) -> dict:
    _ensure_data_dir(ctx)
    _load_nodes()
    log = ctx.get("log", print)

    if command_id == "save_node":
        name = str(payload.get("node_name") or "Homelab Node").strip()[:40]
        kind = str(payload.get("kind") or "proxmox")
        if kind not in ("proxmox", "netdata", "ssh", "docker"):
            return {"ok": False, "message": "Invalid target type.", "refresh_options": False}
        ep = str(payload.get("endpoint") or "").strip()
        if kind == "ssh":
            if not _SAFE_SSH_HOST_RE.match(ep):
                return {"ok": False, "message": "Enter a valid SSH host alias or user@host.", "refresh_options": False}
        else:
            ep, err = _validate_http_url(ep, default_scheme="https" if kind == "proxmox" else "http")
            if err:
                return {"ok": False, "message": err, "refresh_options": False}

        nid = _slugify(name)
        node = {
            "id": nid,
            "name": name,
            "kind": kind,
            "endpoint": ep,
            "api_token": str(payload.get("api_token") or "").strip()[:260],
            "verify_tls": bool(payload.get("verify_tls", False)),
            "workloads": [],
            "containers": [],
        }
        ok, msg = _sync_node(node)
        if not ok:
            return {"ok": False, "message": msg, "refresh_options": False}
        with _STATE_LOCK:
            _NODES[nid] = node
        _save_nodes()
        log(f"[Rack Pulse] {msg}")
        return {"ok": True, "message": msg, "refresh_options": True}

    if command_id == "sync_node":
        nid = str(payload.get("node_id") or "")
        with _STATE_LOCK:
            node = dict(_NODES[nid]) if nid in _NODES else None
        if not node:
            return {"ok": False, "message": "Select a saved target first.", "refresh_options": False}
        ok, msg = _sync_node(node)
        if ok:
            with _STATE_LOCK:
                _NODES[nid] = node
            _save_nodes()
        return {"ok": ok, "message": msg, "refresh_options": ok}

    if command_id == "remove_node":
        nid = str(payload.get("node_id") or "")
        with _STATE_LOCK:
            removed = _NODES.pop(nid, None)
            _OVERVIEW_CACHE.pop(nid, None)
            _OVERVIEW_INFLIGHT.discard(nid)
        _save_nodes()
        if not removed:
            return {"ok": False, "message": "Target not found.", "refresh_options": False}
        return {"ok": True, "message": f"Removed '{removed['name']}'.", "refresh_options": True}

    return {"ok": False, "message": f"Unknown command '{command_id}'", "refresh_options": False}


# Actions & live widgets
def _check_guard(key: str, text: str, ctx: dict, reset_label: str = "") -> bool:
    now = time.time()
    sid = ctx.get("slot_id")
    set_lbl = ctx.get("set_slot_label")
    with _STATE_LOCK:
        exp = _GUARD_ARMED.get(key, 0.0)
        if now <= exp:
            _GUARD_ARMED.pop(key, None)
            old_t = _GUARD_TIMERS.pop(key, None)
            if old_t is not None:
                try:
                    old_t.cancel()
                except Exception:
                    pass
            if sid and callable(set_lbl) and reset_label:
                set_lbl(sid, reset_label)
            return True
        arm_exp = now + 5.0
        _GUARD_ARMED[key] = arm_exp
    if sid and callable(set_lbl):
        set_lbl(sid, text)
        if reset_label:
            def _clear_arm(k=key, expected=arm_exp, s_id=sid, fn=set_lbl, r_lbl=reset_label):
                with _STATE_LOCK:
                    if _GUARD_ARMED.get(k) != expected:
                        return
                    _GUARD_ARMED.pop(k, None)
                    _GUARD_TIMERS.pop(k, None)
                try:
                    fn(s_id, r_lbl)
                except Exception:
                    pass
            tmr = threading.Timer(5.1, _clear_arm)
            tmr.daemon = True
            with _STATE_LOCK:
                old_t = _GUARD_TIMERS.pop(key, None)
                _GUARD_TIMERS[key] = tmr
            if old_t is not None:
                try:
                    old_t.cancel()
                except Exception:
                    pass
            tmr.start()
    return False


def execute(action_id: str, params: dict, ctx: dict):
    _ensure_data_dir(ctx)
    with _STATE_LOCK:
        if not _NODES:
            _load_nodes()
    log = ctx.get("log", print)

    if action_id == "vm_power":
        wkey = str(params.get("workload_key") or "")
        parts = wkey.split("::")
        if len(parts) != 4:
            log("[Rack Pulse] Select a Proxmox VM or LXC container first.")
            return
        nid, pve_node, wtype, vmid = parts
        if not (_SAFE_PVE_NODE_RE.match(pve_node) and wtype in ("qemu", "lxc") and vmid.isdigit()):
            return
        with _STATE_LOCK:
            node = dict(_NODES[nid]) if nid in _NODES else None
        if not node:
            return
        op = str(params.get("operation") or "start")
        if op not in ("start", "shutdown", "reboot", "stop"):
            return
        if op != "start" and bool(params.get("safety_guard", True)):
            if not _check_guard(f"vm::{wkey}::{op}", f"Confirm {op.title()}?\nVM {vmid}", ctx, reset_label=f"{op.title()}\nVM {vmid}"):
                log(f"[Rack Pulse] Safety Guard armed for {op} on {wtype}/{vmid} - press again within 5s.")
                return
        _, err = _pve_request(node, "POST", f"nodes/{pve_node}/{wtype}/{vmid}/status/{op}")
        log(f"[Rack Pulse] {wtype.upper()} {vmid} {op} -> {'OK' if not err else err}")
        return

    if action_id == "docker_action":
        ckey = str(params.get("container_key") or "")
        if "::" not in ckey or requests is None:
            return
        nid, cid = ckey.split("::", 1)
        if not _SAFE_DOCKER_ID_RE.match(cid):
            return
        with _STATE_LOCK:
            node = dict(_NODES[nid]) if nid in _NODES else None
        if not node:
            return
        op = str(params.get("operation") or "restart")
        if op not in ("start", "stop", "restart"):
            return
        try:
            r = requests.post(
                f"{node['endpoint']}/containers/{cid}/{op}",
                **_docker_request_kwargs(node, timeout=6.0),
            )
            log(f"[Rack Pulse] Docker {cid} {op} -> HTTP {r.status_code}")
        except Exception as exc:
            log(f"[Rack Pulse] Docker error: {exc}")


_OVERVIEW_CACHE: dict = {}    # node_id -> {"ok": bool, "ts": float}
_OVERVIEW_INFLIGHT: set = set()


def _refresh_overview_async(nid: str):
    try:
        with _STATE_LOCK:
            base = _NODES.get(nid)
            node_copy = dict(base) if base else None
        if not node_copy:
            return
        ok, _ = _sync_node(node_copy)
        if not _UNLOADED:
            with _STATE_LOCK:
                if ok and nid in _NODES:
                    _NODES[nid]["workloads"] = node_copy.get("workloads", [])
                    _NODES[nid]["containers"] = node_copy.get("containers", [])
                    if node_copy.get("pve_node"):
                        _NODES[nid]["pve_node"] = node_copy["pve_node"]
                if nid in _NODES:
                    _OVERVIEW_CACHE[nid] = {"ok": ok, "ts": time.time()}
    finally:
        with _STATE_LOCK:
            _OVERVIEW_INFLIGHT.discard(nid)


def poll_widget(widget_id: str, params: dict, ctx: dict):
    _ensure_data_dir(ctx)
    with _STATE_LOCK:
        if not _NODES:
            _load_nodes()

    if widget_id == "vm_tile":
        wkey = str(params.get("workload_key") or "")
        parts = wkey.split("::")
        if len(parts) != 4:
            return {"label": "Pick VM\nin Setup", "color": ""}
        nid, pve_node, wtype, vmid = parts
        with _STATE_LOCK:
            node = dict(_NODES[nid]) if nid in _NODES else None
        if not node or not (_SAFE_PVE_NODE_RE.match(pve_node) and wtype in ("qemu", "lxc") and vmid.isdigit()):
            return {"label": "No Node", "color": ""}
        st, err = _pve_request(node, "GET", f"nodes/{pve_node}/{wtype}/{vmid}/status/current")
        if err or not isinstance(st, dict):
            return {"label": f"Offline\nVM {vmid}", "color": "#7f1d1d"}
        running = str(st.get("status") or "") == "running"
        cpu = int(round(float(st.get("cpu") or 0.0) * 100.0))
        name = str(st.get("name") or f"VM {vmid}")[:12]
        if running:
            return {"label": f"CPU {cpu}%\n{name}", "color": _health_color(cpu)}
        return {"label": f"Stopped\n{name}", "color": "#7f1d1d"}

    if widget_id == "docker_tile":
        ckey = str(params.get("container_key") or "")
        if "::" not in ckey or requests is None:
            return {"label": "Pick Docker\nin Setup", "color": ""}
        nid, cid = ckey.split("::", 1)
        with _STATE_LOCK:
            node = dict(_NODES[nid]) if nid in _NODES else None
        if not node or not _SAFE_DOCKER_ID_RE.match(cid):
            return {"label": "No Docker", "color": ""}
        try:
            r = requests.get(f"{node['endpoint']}/containers/{cid}/json", **_docker_request_kwargs(node, timeout=3.5))
            if r.status_code != 200:
                return {"label": f"Err {r.status_code}\n{cid[:10]}", "color": "#7f1d1d"}
            d = r.json()
            cname = str(d.get("Name") or cid).lstrip("/")[:12]
            running = bool((d.get("State") or {}).get("Running"))
            return {"label": f"{'Running' if running else 'Exited'}\n{cname}", "color": "#166534" if running else "#7f1d1d"}
        except Exception:
            return {"label": f"Offline\n{cid[:10]}", "color": "#7f1d1d"}

    nid = str(params.get("node_id") or "")
    with _STATE_LOCK:
        raw_node = _NODES.get(nid) if nid in _NODES else (next(iter(_NODES.values())) if _NODES else None)
        node = dict(raw_node) if raw_node else None
    if not node and widget_id != "node_strip":
        return {"label": "Add Node\nin Setup", "color": ""}

    if widget_id == "node_strip":
        from xml.sax.saxutils import escape as _xe
        try:
            span = max(2, min(4, int(params.get("span") or 3)))
        except (TypeError, ValueError):
            span = 3
        t = ctx.get("theme") if isinstance(ctx.get("theme"), dict) else {}
        bg = t.get("panel") or "#141118"
        border = t.get("border") or "rgba(255,255,255,0.16)"
        txt = t.get("text") or "#f8fafc"
        sub = t.get("muted") or "#cbd5e1"
        accent = t.get("accent") or "#22c55e"
        items = []
        if not node:
            items = [
                ("Add Node", "Setup", 0.0, accent),
                ("Memory", "--", 0.0, "#64748b"),
                ("Disk", "--", 0.0, "#64748b"),
                ("Workloads", "--", 0.0, "#64748b"),
            ]
        elif node["kind"] == "proxmox":
            pname = node.get("pve_node") or ""
            st, err = _pve_request(node, "GET", f"nodes/{pname}/status") if pname else (None, "no node")
            if st and not err and isinstance(st, dict):
                cpu = float(st.get("cpu") or 0.0) * 100.0
                mem = st.get("memory") or {}
                ram = (float(mem.get("used") or 0) / max(1.0, float(mem.get("total") or 1))) * 100.0
                rfs = st.get("rootfs") or {}
                disk = (float(rfs.get("used") or 0) / max(1.0, float(rfs.get("total") or 1))) * 100.0
                w = node.get("workloads") or []
                up = sum(1 for x in w if x.get("status") == "running")
                items = [
                    (f"{node['name'][:9]} CPU", f"{int(round(cpu))}%", cpu, _health_color(cpu)),
                    ("Memory", f"{int(round(ram))}%", ram, _health_color(ram)),
                    ("Root Disk", f"{int(round(disk))}%", disk, _health_color(disk)),
                    ("Workloads", f"{up}/{len(w)} Up", (up / max(1, len(w))) * 100.0, accent),
                ]
            else:
                items = [(node["name"][:12], "Offline", 0.0, "#ef4444")]
        elif node["kind"] == "ssh":
            res, err = _ssh_probe(node["endpoint"])
            if res and not err:
                items = [
                    (f"{node['name'][:9]} Load", f"{res['load1']:.1f}", res["cpu_pct"], _health_color(res["cpu_pct"])),
                    ("Memory", f"{int(res['ram_pct'])}%", res["ram_pct"], _health_color(res["ram_pct"])),
                    ("Root Disk", f"{int(res['disk_pct'])}%", res["disk_pct"], _health_color(res["disk_pct"])),
                    ("Cores", f"{res['cores']} CPU", 100.0, accent),
                ]
            else:
                items = [(node["name"][:12], "Offline", 0.0, "#ef4444")]
        elif node["kind"] == "netdata":
            if requests is None:
                items = [(node["name"][:12], "No requests", 0.0, "#ef4444")]
            else:
                try:
                    r = requests.get(
                        f"{node['endpoint']}/api/v1/data?chart=system.cpu&after=-1&points=1&format=json",
                        timeout=3.5,
                        verify=bool(node.get("verify_tls", False)),
                    )
                    if r.status_code == 200:
                        d = r.json() if r.content else {}
                        rows = d.get("data") if isinstance(d, dict) else None
                        row = rows[0] if isinstance(rows, list) and rows else []
                        cpu = min(100.0, max(0.0, sum(float(v) for v in row[1:] if isinstance(v, (int, float)))))
                        items = [
                            (f"{node['name'][:9]} CPU", f"{int(round(cpu))}%", cpu, _health_color(cpu)),
                            ("Netdata", "Online", 100.0, accent),
                        ]
                    else:
                        items = [(node["name"][:12], f"HTTP {r.status_code}", 0.0, "#ef4444")]
                except Exception:
                    items = [(node["name"][:12], "Offline", 0.0, "#ef4444")]
        elif node["kind"] == "docker":
            if requests is None:
                items = [(node["name"][:12], "No requests", 0.0, "#ef4444")]
            else:
                try:
                    r = requests.get(
                        f"{node['endpoint']}/containers/json?all=1",
                        **_docker_request_kwargs(node, timeout=3.5),
                    )
                    if r.status_code == 200:
                        raw = r.json()
                        ctns = raw if isinstance(raw, list) else []
                        up = sum(1 for x in ctns if isinstance(x, dict) and str(x.get("State") or "").lower() == "running")
                        items = [
                            (node["name"][:12], "Online", 100.0, accent),
                            ("Containers", f"{up}/{len(ctns)}", (up / max(1, len(ctns))) * 100.0 if ctns else 0.0, "#38bdf8"),
                        ]
                    else:
                        items = [(node["name"][:12], f"HTTP {r.status_code}", 0.0, "#ef4444")]
                except Exception:
                    items = [(node["name"][:12], "Offline", 0.0, "#ef4444")]
        else:
            items = [(node["name"][:12], "Unknown", 0.0, "#64748b")]
        while len(items) < span:
            items.append(("Rack Pulse", "--", 0.0, "#64748b"))
        seg_w = 86.0
        total_w = seg_w * span
        h = 94.0
        parts = [
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total_w:.0f} {h:.0f}" preserveAspectRatio="none">',
        ]
        for idx, (lbl, val, pct, col) in enumerate(items[:span]):
            x0 = idx * seg_w
            if idx > 0:
                parts.append(f'<line x1="{x0:.1f}" y1="12" x2="{x0:.1f}" y2="{h - 12:.1f}" stroke="{border}" stroke-width="1"/>')
            bw = seg_w - 14.0
            fw = round((max(0.0, min(100.0, pct)) / 100.0) * bw, 1)
            val_sz = "15" if len(val) >= 6 else ("17" if len(val) >= 5 else "19.5")
            parts.append(f'<text x="{x0 + 7:.1f}" y="22" fill="{sub}" font-family="Segoe UI, sans-serif" font-size="12" font-weight="700">{_xe(lbl[:11])}</text>')
            parts.append(f'<text x="{x0 + seg_w - 7:.1f}" y="53" text-anchor="end" fill="{txt}" font-family="Segoe UI, sans-serif" font-size="{val_sz}" font-weight="800">{_xe(val)}</text>')
            parts.append(f'<rect x="{x0 + 7:.1f}" y="72" width="{bw:.1f}" height="10" rx="5" fill="{border}"/>')
            if fw > 0.5:
                parts.append(f'<rect x="{x0 + 7:.1f}" y="72" width="{fw:.1f}" height="10" rx="5" fill="{col}"/>')
        parts.append("</svg>")
        return {"label": "", "image": "data:image/svg+xml;utf8," + urllib.parse.quote("".join(parts), safe=""), "color": "", "col_span": span}

    if widget_id == "lab_overview":
        now = time.time()
        with _STATE_LOCK:
            ov = _OVERVIEW_CACHE.get(node["id"])
            needs_refresh = (not ov or (now - ov["ts"]) >= 60.0) and node["id"] not in _OVERVIEW_INFLIGHT
            if needs_refresh:
                _OVERVIEW_INFLIGHT.add(node["id"])
        if needs_refresh:
            threading.Thread(target=_refresh_overview_async, args=(node["id"],), name="zandeck-rp-ov", daemon=True).start()
        if ov and not ov["ok"]:
            return {"label": f"Offline\n{node['name'][:11]}", "color": "#7f1d1d"}
        if node["kind"] == "proxmox":
            w = node.get("workloads") or []
            up = sum(1 for x in w if x.get("status") == "running")
            return {"label": f"{up}/{len(w)} Up\n{node['name'][:11]}", "color": "#166534" if up > 0 else "#334155"}
        if node["kind"] == "docker":
            c = node.get("containers") or []
            up = sum(1 for x in c if x.get("state") == "running")
            return {"label": f"{up}/{len(c)} Up\n{node['name'][:11]}", "color": "#166534" if up > 0 else "#334155"}
        if ov is None:
            return {"label": f"Checking...\n{node['name'][:11]}", "color": "#334155"}
        return {"label": f"Online\n{node['name'][:11]}", "color": "#166534"}

    # host_health
    metric = str(params.get("metric") or "cpu_ram")
    if node["kind"] == "proxmox":
        pname = node.get("pve_node") or ""
        st, err = _pve_request(node, "GET", f"nodes/{pname}/status") if pname else (None, "no node")
        if err or not isinstance(st, dict):
            return {"label": f"Offline\n{node['name'][:11]}", "color": "#7f1d1d"}
        cpu = float(st.get("cpu") or 0.0) * 100.0
        mem = st.get("memory") or {}
        ram = (float(mem.get("used") or 0) / max(1.0, float(mem.get("total") or 1))) * 100.0
        rfs = st.get("rootfs") or {}
        disk = (float(rfs.get("used") or 0) / max(1.0, float(rfs.get("total") or 1))) * 100.0
        if metric == "disk":
            return {"label": f"Disk {int(round(disk))}%\n{node['name'][:11]}", "color": _health_color(disk)}
        if metric == "status":
            loadavg = st.get("loadavg") or []
            l1 = str(loadavg[0]) if loadavg else f"{cpu:.0f}%"
            return {"label": f"Load {l1}\n{node['name'][:11]}", "color": _health_color(max(cpu, ram))}
        return {"label": f"C{int(round(cpu))}% R{int(round(ram))}%\n{node['name'][:11]}", "color": _health_color(max(cpu, ram))}

    if node["kind"] == "netdata" and requests is not None:
        try:
            chart = "disk_space._" if metric == "disk" else "system.cpu"
            r = requests.get(
                f"{node['endpoint']}/api/v1/data?chart={chart}&after=-5&points=1&format=json",
                timeout=3.5,
                verify=bool(node.get("verify_tls", False)),
            )
            if r.status_code != 200:
                return {"label": f"Offline\n{node['name'][:11]}", "color": "#7f1d1d"}
            payload_nd = r.json() or {}
            rows = payload_nd.get("data") or []
            if not rows or len(rows[0]) < 2:
                return {"label": f"No Data\n{node['name'][:11]}", "color": "#334155"}
            if metric == "disk":
                labels = payload_nd.get("labels") or []
                vals = rows[0]
                used = float(vals[labels.index("used")]) if "used" in labels else 0.0
                avail = float(vals[labels.index("avail")]) if "avail" in labels else 0.0
                pct = (used / max(0.001, used + avail)) * 100.0 if (used + avail) > 0 else 0.0
                return {"label": f"Disk {int(round(pct))}%\n{node['name'][:11]}", "color": _health_color(pct)}
            cpu = sum(float(x or 0) for x in rows[0][1:])
            if metric == "status":
                return {"label": f"Online {int(round(cpu))}%\n{node['name'][:11]}", "color": _health_color(cpu)}
            return {"label": f"CPU {int(round(cpu))}%\n{node['name'][:11]}", "color": _health_color(cpu)}
        except Exception:
            return {"label": f"Offline\n{node['name'][:11]}", "color": "#7f1d1d"}

    if node["kind"] == "ssh":
        res, err = _ssh_probe(node["endpoint"])
        if err or not res:
            return {"label": f"Offline\n{node['name'][:11]}", "color": "#7f1d1d"}
        if metric == "disk":
            return {"label": f"Disk {int(res['disk_pct'])}%\n{node['name'][:11]}", "color": _health_color(res["disk_pct"])}
        if metric == "status":
            return {"label": f"Load {res['load1']:.1f}\n{node['name'][:11]}", "color": _health_color(res["cpu_pct"])}
        return {
            "label": f"L{res['load1']:.1f} R{int(res['ram_pct'])}%\n{node['name'][:11]}",
            "color": _health_color(max(res["cpu_pct"], res["ram_pct"])),
        }

    if node["kind"] == "docker" and requests is not None:
        try:
            r = requests.get(f"{node['endpoint']}/_ping", **_docker_request_kwargs(node, timeout=3.5))
            if r.status_code == 200:
                return {"label": f"Online\n{node['name'][:11]}", "color": "#166534"}
            return {"label": f"Err {r.status_code}\n{node['name'][:11]}", "color": "#7f1d1d"}
        except Exception:
            return {"label": f"Offline\n{node['name'][:11]}", "color": "#7f1d1d"}

    return {"label": f"Offline\n{node['name'][:11]}", "color": "#7f1d1d"}


def on_widget_press(widget_id: str, params: dict, ctx: dict):
    _ensure_data_dir(ctx)
    if widget_id == "docker_tile":
        # Guard against accidental single-tap container restarts
        ckey = str(params.get("container_key") or "")
        if "::" not in ckey:
            return
        _, cid = ckey.split("::", 1)
        if not _check_guard(f"docker_restart::{ckey}", f"Confirm Restart?\n{cid[:10]}", ctx):
            ctx.get("log", print)(f"[Rack Pulse] Docker restart armed for {cid[:12]} - press again within 5s.")
            return
        execute("docker_action", {"container_key": ckey, "operation": "restart"}, ctx)
    elif widget_id == "vm_tile":
        wkey = str(params.get("workload_key") or "")
        parts = wkey.split("::")
        op = "start"
        if len(parts) == 4:
            nid, pve_node, wtype, vmid = parts
            with _STATE_LOCK:
                if not _NODES:
                    _load_nodes()
                node = dict(_NODES[nid]) if nid in _NODES else None
            if node and _SAFE_PVE_NODE_RE.match(pve_node) and wtype in ("qemu", "lxc") and vmid.isdigit():
                st, err = _pve_request(node, "GET", f"nodes/{pve_node}/{wtype}/{vmid}/status/current")
                if not err and isinstance(st, dict) and str(st.get("status") or "") == "running":
                    op = "shutdown"
        execute("vm_power", {"workload_key": wkey, "operation": op, "safety_guard": True}, ctx)
