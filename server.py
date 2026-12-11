#!/usr/bin/env python3
"""
idevice-dashboard - a friendly local web UI for iOS device diagnostics.

A libimobiledevice-backed replacement for 3uTools' device panel.
Stdlib only. Binds to 127.0.0.1. Nothing leaves your machine.
"""

import datetime
import json
import os
import plistlib
import shutil
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

HERE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(HERE, "static")
# Localhost by default. Containers must set IDEVICE_DASH_HOST=0.0.0.0 so the
# published port is reachable; outside a container that exposes it to the LAN.
HOST = os.environ.get("IDEVICE_DASH_HOST", "127.0.0.1")
PORT = int(os.environ.get("IDEVICE_DASH_PORT", "8787"))

# ---------------------------------------------------------------- tool lookup

_TOOLS = {}
_EXTRA_PATH = "/opt/homebrew/bin:/usr/local/bin:/opt/homebrew/sbin"


def tool(name):
    """Resolve a libimobiledevice binary, caching the result."""
    if name not in _TOOLS:
        _TOOLS[name] = shutil.which(name) or shutil.which(
            name, path=_EXTRA_PATH
        )
    return _TOOLS[name]


def run(args, timeout=25):
    """Run a command, returning (ok, stdout_bytes, stderr_text)."""
    exe = tool(args[0])
    if not exe:
        return False, b"", f"{args[0]} is not installed"
    try:
        p = subprocess.run([exe] + args[1:], capture_output=True, timeout=timeout)
        return p.returncode == 0, p.stdout, p.stderr.decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        return False, b"", f"{args[0]} timed out after {timeout}s"
    except Exception as exc:  # noqa: BLE001
        return False, b"", str(exc)


def run_plist(args, timeout=25):
    """Run a command expected to emit a plist; return the parsed dict."""
    ok, out, err = run(args, timeout=timeout)
    if not ok or not out.strip():
        return None, err
    try:
        data = plistlib.loads(out)
        return (data if isinstance(data, dict) else None), None
    except Exception as exc:  # noqa: BLE001
        return None, f"could not parse output: {exc}"


def udid_args(udid):
    return ["-u", udid] if udid else []


def info_plist(udid, domain=None, timeout=25):
    """ideviceinfo -x for a domain, parsed into a dict. {} on failure."""
    args = ["ideviceinfo", "-x"] + udid_args(udid)
    if domain:
        args += ["-q", domain]
    data, _ = run_plist(args, timeout=timeout)
    return data or {}


# ------------------------------------------------------------- lookup tables

# RegionInfo suffix -> sales region, derived offline from the model number.
REGIONS = {
    "AA": "United States", "AB": "Egypt / Jordan", "AE": "UAE",
    "AH": "Qatar", "AM": "United States", "AP": "Asia Pacific",
    "B": "UK / Ireland", "BR": "Brazil", "BT": "Taiwan", "BZ": "Brazil",
    "C": "Canada", "CH": "China", "CN": "China", "CZ": "Czech Republic",
    "D": "Germany", "DN": "Austria / Germany", "E": "Mexico",
    "EE": "Estonia", "EL": "Greece", "ER": "Ireland", "ET": "Estonia",
    "F": "France", "FB": "France / Luxembourg",
    "FD": "Austria / Liechtenstein / Switzerland", "FS": "Finland",
    "GB": "United Kingdom", "GH": "Hungary", "GR": "Greece", "HB": "Israel",
    "HN": "India", "IN": "India", "IP": "Italy", "IT": "Italy",
    "J": "Japan", "JP": "Japan", "KH": "China / Korea",
    "KN": "Denmark / Norway", "KS": "Finland / Sweden", "LA": "Colombia",
    "LE": "Argentina", "LL": "United States", "LP": "Poland",
    "LT": "Lithuania", "LV": "Latvia", "LZ": "Chile / Paraguay / Uruguay",
    "MG": "Hungary", "MM": "Hungary", "MY": "Malaysia",
    "ND": "Netherlands", "NF": "Belgium / France / Luxembourg",
    "PK": "Finland", "PL": "Poland", "PM": "Poland", "PO": "Portugal",
    "PP": "Philippines", "QB": "Russia", "QL": "Italy / Portugal / Spain",
    "QN": "Denmark / Norway / Sweden", "RK": "Kazakhstan",
    "RM": "Russia / Kazakhstan", "RO": "Romania", "RP": "Russia",
    "RR": "Russia", "RS": "Russia", "RU": "Russia", "SE": "Serbia",
    "SL": "Slovakia", "SO": "South Africa", "SU": "Ukraine", "T": "Italy",
    "TA": "Taiwan", "TH": "Thailand", "TU": "Turkey", "TY": "Italy",
    "UA": "Ukraine", "VC": "Canada", "VN": "Vietnam",
    "X": "Australia / New Zealand", "ZA": "South Africa",
    "ZD": "Austria / Germany / Netherlands", "ZG": "Nordic",
    "ZP": "Hong Kong / Macau", "ZQ": "Hong Kong",
}

# ProductType -> marketing name, iPhone 8 onward plus recent iPads.
MODELS = {
    "iPhone10,1": "iPhone 8", "iPhone10,4": "iPhone 8",
    "iPhone10,2": "iPhone 8 Plus", "iPhone10,5": "iPhone 8 Plus",
    "iPhone10,3": "iPhone X", "iPhone10,6": "iPhone X",
    "iPhone11,8": "iPhone XR", "iPhone11,2": "iPhone XS",
    "iPhone11,4": "iPhone XS Max", "iPhone11,6": "iPhone XS Max",
    "iPhone12,1": "iPhone 11", "iPhone12,3": "iPhone 11 Pro",
    "iPhone12,5": "iPhone 11 Pro Max", "iPhone12,8": "iPhone SE (2nd gen)",
    "iPhone13,1": "iPhone 12 mini", "iPhone13,2": "iPhone 12",
    "iPhone13,3": "iPhone 12 Pro", "iPhone13,4": "iPhone 12 Pro Max",
    "iPhone14,4": "iPhone 13 mini", "iPhone14,5": "iPhone 13",
    "iPhone14,2": "iPhone 13 Pro", "iPhone14,3": "iPhone 13 Pro Max",
    "iPhone14,6": "iPhone SE (3rd gen)", "iPhone14,7": "iPhone 14",
    "iPhone14,8": "iPhone 14 Plus", "iPhone15,2": "iPhone 14 Pro",
    "iPhone15,3": "iPhone 14 Pro Max", "iPhone15,4": "iPhone 15",
    "iPhone15,5": "iPhone 15 Plus", "iPhone16,1": "iPhone 15 Pro",
    "iPhone16,2": "iPhone 15 Pro Max", "iPhone17,3": "iPhone 16",
    "iPhone17,4": "iPhone 16 Plus", "iPhone17,1": "iPhone 16 Pro",
    "iPhone17,2": "iPhone 16 Pro Max", "iPhone17,5": "iPhone 16e",
    "iPhone18,1": "iPhone 17 Pro", "iPhone18,2": "iPhone 17 Pro Max",
    "iPhone18,3": "iPhone 17", "iPhone18,4": "iPhone Air",
    "iPad13,18": "iPad (10th gen)", "iPad14,3": "iPad Pro 11 (4th gen)",
    "iPad14,5": "iPad Pro 12.9 (6th gen)", "iPad14,8": "iPad Air 11 (M2)",
    "iPad16,3": "iPad Pro 11 (M4)", "iPad16,5": "iPad Pro 13 (M4)",
}

# Bundle IDs that only exist on a jailbroken or sideload-patched device.
JAILBREAK_IDS = {
    "com.saurik.Cydia": "Cydia",
    "org.coolstar.SileoStore": "Sileo",
    "org.coolstar.sileo": "Sileo",
    "xyz.willy.Zebra": "Zebra",
    "com.opa334.Dopamine": "Dopamine",
    "com.opa334.TrollStore": "TrollStore",
    "com.opa334.TrollStorePersistenceHelper": "TrollStore Helper",
    "com.tigisoftware.Filza": "Filza",
    "com.icraze.installer": "Installer",
}


def fmt_bytes(n):
    """Human-readable size in decimal units, the way Apple labels storage."""
    try:
        n = float(n)
    except (TypeError, ValueError):
        return None
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1000 or unit == "TB":
            return f"{n:.2f} {unit}" if unit in ("GB", "TB") else f"{n:.0f} {unit}"
        n /= 1000.0
    return None


def nominal_capacity(total_bytes):
    """Map raw flash size onto the marketing capacity (128GB, 256GB, ...)."""
    if not total_bytes:
        return None
    gb = total_bytes / 1_000_000_000.0
    for tier in (32, 64, 128, 256, 512, 1024, 2048):
        if gb <= tier * 1.08:
            return f"{tier} GB" if tier < 1024 else f"{tier // 1024} TB"
    return None


# ------------------------------------------------------------ data gathering

def list_devices():
    ok, out, err = run(["idevice_id", "-l"], timeout=10)
    if not ok:
        # "Unable to retrieve device list" means usbmuxd itself is unreachable,
        # which is a different problem from "no iPhone plugged in". In a
        # container it almost always means the socket mount is missing.
        if "retrieve device list" in (err or "").lower():
            in_docker = os.path.exists("/.dockerenv")
            hint = (
                "Cannot reach usbmuxd. The container needs the host's socket: "
                "-v /var/run/usbmuxd:/var/run/usbmuxd (Linux hosts only - "
                "Docker Desktop on macOS/Windows cannot pass USB through)."
                if in_docker else
                "Cannot reach usbmuxd. On macOS it ships with Apple's tooling; "
                "on Linux start it with: sudo systemctl start usbmuxd"
            )
            return [], hint
        return [], (err or "").strip()
    return [l.strip() for l in out.decode().splitlines() if l.strip()], None


def battery_block(udid):
    """
    Charge level comes from lockdown. Health, cycles and capacities come from
    the AppleSmartBattery IORegistry entry, inside its BatteryData sub-dict -
    that is where iOS 16+ keeps DesignCapacity and NominalChargeCapacity.
    Health is NominalChargeCapacity / DesignCapacity, the same ratio iOS shows
    in Settings > Battery > Battery Health.
    """
    out = {
        "level": None, "charging": False, "external": False,
        "fully_charged": False, "cycles": None, "health_pct": None,
        "design_mah": None, "full_charge_mah": None, "nominal_mah": None,
        "remaining_mah": None, "voltage_v": None, "amperage_ma": None,
        "time_remaining_min": None, "serial": None, "adapter": None,
        "error": None,
    }

    b = info_plist(udid, "com.apple.mobile.battery", timeout=15)
    if b:
        out["level"] = b.get("BatteryCurrentCapacity")
        out["charging"] = bool(b.get("BatteryIsCharging"))
        out["external"] = bool(b.get("ExternalConnected"))
        out["fully_charged"] = bool(b.get("FullyCharged"))

    reg, err = run_plist(
        ["idevicediagnostics"] + udid_args(udid)
        + ["ioregentry", "AppleSmartBattery"],
        timeout=30,
    )
    io = (reg or {}).get("IORegistry") or {}

    if io:
        bd = io.get("BatteryData") or {}
        design = bd.get("DesignCapacity")
        nominal = bd.get("NominalChargeCapacity")
        full = bd.get("FullChargeCapacity") or bd.get("AppleRawMaxCapacity")

        out["cycles"] = io.get("CycleCount") or bd.get("CycleCount")
        out["design_mah"] = design
        out["nominal_mah"] = nominal
        out["full_charge_mah"] = full
        out["remaining_mah"] = bd.get("RemainingCapacity") or bd.get(
            "AppleRawCurrentCapacity"
        )
        out["serial"] = io.get("Serial")
        if io.get("Voltage"):
            out["voltage_v"] = round(io["Voltage"] / 1000.0, 3)
        if io.get("Amperage") is not None:
            out["amperage_ma"] = io.get("Amperage")
        if io.get("TimeRemaining"):
            out["time_remaining_min"] = io.get("TimeRemaining")
        adapter = io.get("AdapterDetails") or {}
        if adapter.get("Description"):
            watts = None
            if adapter.get("AdapterVoltage") and adapter.get("Current"):
                watts = round(
                    adapter["AdapterVoltage"] * adapter["Current"] / 1_000_000.0, 1
                )
            out["adapter"] = {
                "description": adapter.get("Description"),
                "watts": watts,
                "wireless": bool(adapter.get("IsWireless")),
            }
        if design and nominal:
            out["health_pct"] = round(nominal / float(design) * 100.0, 1)
    else:
        # Fall back to the gas gauge, which at least still reports cycles.
        gg, _ = run_plist(
            ["idevicediagnostics"] + udid_args(udid) + ["diagnostics", "GasGauge"],
            timeout=20,
        )
        gauge = (gg or {}).get("GasGauge") or {}
        if gauge.get("CycleCount"):
            out["cycles"] = gauge["CycleCount"]
        else:
            out["error"] = (err or "").strip() or "diagnostics relay unavailable"

    return out


def storage_block(udid):
    """
    iOS reports two different 'free space' figures. AmountDataAvailable is what
    is free right now; TotalDataAvailable additionally counts purgeable caches
    iOS would evict under pressure. Both are shown rather than picking one.
    """
    d = info_plist(udid, "com.apple.disk_usage", timeout=20)
    total = d.get("TotalDiskCapacity")
    data_total = d.get("TotalDataCapacity")
    free_now = d.get("AmountDataAvailable")
    free_purgeable = d.get("TotalDataAvailable")
    system = d.get("TotalSystemCapacity")

    used = None
    if data_total is not None and free_now is not None:
        used = data_total - free_now

    pct_free = None
    if data_total and free_now is not None:
        pct_free = round(free_now / float(data_total) * 100.0, 1)

    purgeable = None
    if free_purgeable is not None and free_now is not None:
        purgeable = max(0, free_purgeable - free_now)

    return {
        "total_bytes": total,
        "data_total_bytes": data_total,
        "free_bytes": free_now,
        "free_purgeable_bytes": free_purgeable,
        "purgeable_bytes": purgeable,
        "system_bytes": system,
        "used_bytes": used,
        "total_h": fmt_bytes(total),
        "free_h": fmt_bytes(free_now),
        "free_purgeable_h": fmt_bytes(free_purgeable),
        "purgeable_h": fmt_bytes(purgeable),
        "system_h": fmt_bytes(system),
        "used_h": fmt_bytes(used),
        "pct_free": pct_free,
        "nominal": nominal_capacity(total),
    }


# ------------------------------------------------- installed apps (cached)

APPS_CACHE = {"state": "idle", "apps": [], "count": 0, "error": None,
              "fetched_at": None, "jailbreak": None}
APPS_LOCK = threading.Lock()


def _parse_apps(raw):
    """ideviceinstaller --xml emits a plist array of Info.plist dicts."""
    try:
        entries = plistlib.loads(raw)
    except Exception:  # noqa: BLE001
        return []
    if isinstance(entries, dict):
        entries = list(entries.values())
    if not isinstance(entries, list):
        return []

    apps = []
    for e in entries:
        if not isinstance(e, dict):
            continue
        bundle = e.get("CFBundleIdentifier")
        if not bundle:
            continue
        apps.append({
            "bundle_id": bundle,
            "version": e.get("CFBundleShortVersionString")
                       or e.get("CFBundleVersion") or "",
            "name": e.get("CFBundleDisplayName") or e.get("CFBundleName") or bundle,
        })
    apps.sort(key=lambda a: (a["name"] or "").lower())
    return apps


def fetch_apps(udid):
    """Populate APPS_CACHE. Slow (10-60s), so it runs on a worker thread."""
    with APPS_LOCK:
        if APPS_CACHE["state"] == "loading":
            return
        APPS_CACHE.update(state="loading", error=None)

    ok, out, err = run(
        ["ideviceinstaller"] + udid_args(udid) + ["list", "--user", "--xml"],
        timeout=180,
    )

    with APPS_LOCK:
        if not ok:
            APPS_CACHE.update(
                state="error",
                error=(err or "ideviceinstaller failed").strip(),
                fetched_at=time.time(),
            )
            return
        apps = _parse_apps(out)
        found = [
            JAILBREAK_IDS[a["bundle_id"]]
            for a in apps if a["bundle_id"] in JAILBREAK_IDS
        ]
        APPS_CACHE.update(
            state="ready", apps=apps, count=len(apps), error=None,
            fetched_at=time.time(),
            jailbreak={"detected": bool(found), "packages": found},
        )


def snapshot(udid=None):
    devices, err = list_devices()
    if err:
        return {"ok": False, "error": err, "devices": []}
    if not devices:
        return {"ok": False, "error": "no_device", "devices": []}
    if udid not in devices:
        udid = devices[0]

    base = info_plist(udid, None, timeout=25)
    if not base:
        return {
            "ok": False,
            "error": "Device detected but not readable - unlock it and tap Trust.",
            "devices": devices,
            "udid": udid,
        }

    product_type = base.get("ProductType")
    model_no = base.get("ModelNumber")
    region = base.get("RegionInfo") or ""

    device = {
        "udid": udid,
        "name": base.get("DeviceName"),
        "marketing_name": MODELS.get(product_type, product_type),
        "product_type": product_type,
        "hardware_model": base.get("HardwareModel"),
        "model_number": f"{model_no} {region}".strip() if model_no else None,
        "region_code": region or None,
        "sales_region": REGIONS.get(region.replace("/A", "")),
        "serial": base.get("SerialNumber"),
        "imei": base.get("InternationalMobileEquipmentIdentity"),
        "imei2": base.get("InternationalMobileEquipmentIdentity2"),
        "meid": base.get("MobileEquipmentIdentifier"),
        "ios_version": base.get("ProductVersion"),
        "build": base.get("BuildVersion"),
        "baseband": base.get("BasebandVersion"),
        "firmware": base.get("FirmwareVersion"),
        "wifi_mac": base.get("WiFiAddress"),
        "bluetooth_mac": base.get("BluetoothAddress"),
        "phone_number": base.get("PhoneNumber"),
        "cpu": base.get("CPUArchitecture"),
        "timezone": base.get("TimeZone"),
        "activation": base.get("ActivationState"),
        "passcode_set": bool(base.get("PasswordProtected")),
        "color_code": base.get("DeviceColor"),
        "enclosure_color_code": base.get("DeviceEnclosureColor"),
    }

    bat = battery_block(udid)
    sto = storage_block(udid)

    with APPS_LOCK:
        jb = APPS_CACHE.get("jailbreak")
        apps_state = APPS_CACHE["state"]

    return {
        "ok": True,
        "devices": devices,
        "device": device,
        "battery": bat,
        "storage": sto,
        "jailbreak": jb,
        "apps_state": apps_state,
        "checks": build_checks(device, bat, sto, jb),
        "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
    }


def build_checks(device, bat, sto, jb):
    """Derive verdicts from measured values only - nothing is assumed."""
    checks = []

    def add(label, status, detail):
        checks.append({"label": label, "status": status, "detail": detail})

    if device.get("serial") and device.get("product_type"):
        add("Basic Information", "ok",
            f"{device['marketing_name']} identified over USB")
    else:
        add("Basic Information", "warn", "Incomplete identifiers returned")

    h = bat.get("health_pct")
    if h is None:
        add("Battery Health", "unknown",
            bat.get("error") or "Not reported by this iOS version")
    elif h >= 80:
        add("Battery Health", "ok", f"{h}% of original capacity")
    elif h >= 70:
        add("Battery Health", "warn", f"{h}% of original capacity - ageing")
    else:
        add("Battery Health", "bad",
            f"{h}% of original capacity - replacement recommended")

    c = bat.get("cycles")
    if c is None:
        add("Charge Cycles", "unknown", "Not reported by this iOS version")
    elif c < 500:
        add("Charge Cycles", "ok", f"{c} cycles")
    elif c < 1000:
        add("Charge Cycles", "warn", f"{c} cycles - past typical design life")
    else:
        add("Charge Cycles", "bad", f"{c} cycles - well past design life")

    pf = sto.get("pct_free")
    if pf is None:
        add("Storage", "unknown", "Disk usage not reported")
    elif pf >= 15:
        add("Storage", "ok", f"{sto.get('free_h')} free ({pf}%)")
    elif pf >= 5:
        add("Storage", "warn", f"Only {sto.get('free_h')} free ({pf}%)")
    else:
        add("Storage", "bad", f"Critically low - {sto.get('free_h')} free ({pf}%)")

    act = device.get("activation")
    if act == "Activated":
        add("Activation", "ok", "Device is activated")
    elif act:
        add("Activation", "warn", f"State: {act}")
    else:
        add("Activation", "unknown", "Activation state not reported")

    if device.get("passcode_set"):
        add("Passcode Lock", "ok", "Passcode is set")
    else:
        add("Passcode Lock", "warn", "No passcode set on this device")

    if jb is None:
        add("Jailbreak", "unknown", "Open the Apps tab to scan")
    elif jb.get("detected"):
        add("Jailbreak", "bad", "Found: " + ", ".join(jb["packages"]))
    else:
        add("Jailbreak", "ok", "No jailbreak packages found")

    return checks


# ---------------------------------------------------------------- backup job

BACKUP = {"running": False, "lines": [], "started": None, "dest": None,
          "finished": None, "returncode": None}
BACKUP_LOCK = threading.Lock()


def backup_worker(udid, dest, encrypted_note):
    args = [tool("idevicebackup2")] + udid_args(udid) + ["backup", "--full", dest]
    with BACKUP_LOCK:
        BACKUP.update(running=True, lines=[f"Backing up to {dest}", encrypted_note],
                      dest=dest, started=time.time(), finished=None, returncode=None)
    rc = -1
    try:
        p = subprocess.Popen(args, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, bufsize=1,
                             universal_newlines=True)
        for line in p.stdout:
            line = line.rstrip()
            if not line:
                continue
            with BACKUP_LOCK:
                BACKUP["lines"].append(line)
                if len(BACKUP["lines"]) > 500:
                    del BACKUP["lines"][:-500]
        p.wait()
        rc = p.returncode
    except Exception as exc:  # noqa: BLE001
        with BACKUP_LOCK:
            BACKUP["lines"].append(f"ERROR: {exc}")
    with BACKUP_LOCK:
        BACKUP.update(running=False, finished=time.time(), returncode=rc)


# ------------------------------------------------------------------- HTTP app

class Handler(BaseHTTPRequestHandler):
    server_version = "idevice-dashboard"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # keep the console quiet
        return

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, default=str))

    def do_GET(self):  # noqa: N802
        u = urlparse(self.path)
        path, q = u.path, parse_qs(u.query)
        udid = (q.get("udid") or [None])[0]

        if path in ("/", "/index.html"):
            return self._serve_static("index.html")
        if path.startswith("/static/"):
            return self._serve_static(path[len("/static/"):])

        if path == "/api/health":
            needed = ("idevice_id", "ideviceinfo", "idevicediagnostics",
                      "idevicebackup2", "ideviceinstaller", "idevicesyslog")
            missing = [t for t in needed if not tool(t)]
            return self._json({"ok": not missing, "missing": missing})

        if path == "/api/device":
            return self._json(snapshot(udid))

        if path == "/api/apps":
            devs, _ = list_devices()
            target = udid or (devs[0] if devs else None)
            with APPS_LOCK:
                state = APPS_CACHE["state"]
            if state in ("idle", "error") or q.get("refresh"):
                threading.Thread(target=fetch_apps, args=(target,),
                                 daemon=True).start()
                time.sleep(0.2)
            with APPS_LOCK:
                return self._json(dict(APPS_CACHE))

        if path == "/api/syslog":
            return self._stream_syslog(udid)

        if path == "/api/backup/status":
            with BACKUP_LOCK:
                return self._json(dict(BACKUP))

        return self._json({"error": "not found"}, 404)

    def do_POST(self):  # noqa: N802
        if urlparse(self.path).path != "/api/backup/start":
            return self._json({"error": "not found"}, 404)

        length = int(self.headers.get("Content-Length") or 0)
        try:
            payload = json.loads(self.rfile.read(length) or b"{}")
        except Exception:  # noqa: BLE001
            payload = {}

        with BACKUP_LOCK:
            if BACKUP["running"]:
                return self._json({"ok": False, "error": "already running"}, 409)
        if not tool("idevicebackup2"):
            return self._json({"ok": False, "error": "idevicebackup2 missing"}, 500)

        dest = os.path.expanduser(
            (payload.get("dest") or "").strip() or "~/Documents/iPhone-Backups"
        )
        try:
            os.makedirs(dest, exist_ok=True)
        except OSError as exc:
            return self._json({"ok": False, "error": str(exc)}, 400)

        devs, _ = list_devices()
        udid = payload.get("udid") or (devs[0] if devs else None)
        note = ("If the device has backup encryption on, it will prompt you "
                "for the passcode.")
        threading.Thread(target=backup_worker, args=(udid, dest, note),
                         daemon=True).start()
        return self._json({"ok": True, "dest": dest})

    def _stream_syslog(self, udid):
        """Server-sent events carrying live device log lines."""
        exe = tool("idevicesyslog")
        if not exe:
            return self._json({"error": "idevicesyslog missing"}, 500)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()
        p = subprocess.Popen([exe] + udid_args(udid), stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, bufsize=1,
                             universal_newlines=True)
        try:
            for line in p.stdout:
                payload = json.dumps({"line": line.rstrip()})
                self.wfile.write(f"data: {payload}\n\n".encode())
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            p.terminate()
            try:
                p.wait(timeout=3)
            except subprocess.TimeoutExpired:
                p.kill()
        self.close_connection = True

    def _serve_static(self, rel):
        safe = os.path.normpath(rel).lstrip("/")
        full = os.path.join(STATIC, safe)
        if not full.startswith(STATIC) or not os.path.isfile(full):
            return self._send(404, "not found", "text/plain; charset=utf-8")
        types = {".html": "text/html; charset=utf-8",
                 ".css": "text/css; charset=utf-8",
                 ".js": "application/javascript; charset=utf-8",
                 ".svg": "image/svg+xml"}
        ctype = types.get(os.path.splitext(full)[1], "application/octet-stream")
        with open(full, "rb") as fh:
            self._send(200, fh.read(), ctype)


def main():
    missing = [t for t in ("idevice_id", "ideviceinfo") if not tool(t)]
    if missing:
        print(f"!  Missing tools: {', '.join(missing)}")
        print("   Install with: brew install libimobiledevice ideviceinstaller\n")
    print("  iDevice Dashboard")
    print(f"  http://{HOST}:{PORT}   (local only - nothing leaves this Mac)")
    print("  Ctrl-C to stop.\n")
    srv = ThreadingHTTPServer((HOST, PORT), Handler)
    srv.daemon_threads = True
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n  Stopped.")
        srv.shutdown()


if __name__ == "__main__":
    main()
