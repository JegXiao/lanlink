from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import wireless_store

log = logging.getLogger("lanlink.adb")

_IPV4 = re.compile(r"^(?:\d{1,3}\.){3}\d{1,3}$")
_STATES = {
    "device",
    "offline",
    "unauthorized",
    "authorizing",
    "connecting",
    "recovery",
    "sideload",
    "bootloader",
    "host",
    "unknown",
}
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


@dataclass
class WirelessDevice:
    serial: str
    state: str
    model: str = ""
    product: str = ""
    device: str = ""
    transport_id: str = ""
    hardware_serial: str = ""

    def public(self) -> dict:
        return {
            "serial": self.serial,
            "state": self.state,
            "model": self.model,
            "product": self.product,
            "device": self.device,
            "transport_id": self.transport_id,
            "hardware_serial": self.hardware_serial,
        }


def find_adb() -> str | None:
    """Prefer the SDK adb that Android Studio itself uses."""
    names = ("adb.exe", "adb") if os.name == "nt" else ("adb",)
    candidates: list[str] = []

    # Android Studio normally uses the SDK's platform-tools adb. Calling a
    # different adb version can restart the shared adb server, so keep this
    # ahead of whatever happens to be first in PATH.
    for env_name in ("ANDROID_SDK_ROOT", "ANDROID_HOME"):
        root = os.environ.get(env_name)
        if root:
            for name in names:
                candidates.append(str(Path(root) / "platform-tools" / name))

    local = os.environ.get("LOCALAPPDATA")
    if local:
        for name in names:
            candidates.append(
                str(Path(local) / "Android" / "Sdk" / "platform-tools" / name)
            )

    # pythonw started by the Run key / Task Scheduler can occasionally lack
    # LOCALAPPDATA, so keep the usual per-user SDK location as a fallback.
    for name in names:
        candidates.append(
            str(Path.home() / "AppData" / "Local" / "Android" / "Sdk"
                / "platform-tools" / name)
        )

    found = shutil.which("adb")
    if found:
        candidates.append(found)

    seen: set[str] = set()
    for candidate in candidates:
        if candidate in seen:
            continue
        seen.add(candidate)
        try:
            if Path(candidate).is_file():
                return candidate
        except OSError:
            continue
    return None


def is_wireless_serial(serial: str) -> bool:
    if "._adb-tls-connect._tcp" in serial:
        return True
    host, sep, port = serial.rpartition(":")
    if not sep or not port.isdigit():
        return False
    if host.startswith("[") and host.endswith("]"):
        return True
    return bool(_IPV4.match(host))


def _parse_line(line: str) -> WirelessDevice | None:
    tokens = line.split()
    state_index = next(
        (index for index, token in enumerate(tokens) if token in _STATES),
        None,
    )
    if state_index is None or state_index == 0:
        return None

    # mDNS service names can contain spaces, e.g.
    # "adb-XXXX (2)._adb-tls-connect._tcp device product:... model:...".
    serial = " ".join(tokens[:state_index]).strip()
    if not serial:
        return None

    info: dict[str, str] = {}
    for token in tokens[state_index + 1:]:
        key, sep, value = token.partition(":")
        if sep and key:
            info[key] = value

    return WirelessDevice(
        serial=serial,
        state=tokens[state_index],
        model=info.get("model", ""),
        product=info.get("product", ""),
        device=info.get("device", ""),
        transport_id=info.get("transport_id", ""),
    )


def parse_devices(output: str) -> list[WirelessDevice]:
    devices: list[WirelessDevice] = []
    for raw in output.splitlines():
        line = raw.strip()
        if not line or line.startswith("List of devices") or line.startswith("*"):
            continue
        device = _parse_line(line)
        if device and is_wireless_serial(device.serial):
            devices.append(device)
    return devices


def _is_ip_serial(serial: str) -> bool:
    return ":" in serial and "._adb-tls-connect._tcp" not in serial


def _hardware_serial(adb: str, device: WirelessDevice, cache: dict[str, str]) -> str:
    cached = cache.get(device.serial)
    if cached:
        return cached
    serial = ""
    if device.state == "device":
        try:
            completed = subprocess.run(
                [adb, "-s", device.serial, "shell", "getprop", "ro.serialno"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=2,
                creationflags=_CREATE_NO_WINDOW,
            )
            if completed.returncode == 0:
                serial = (completed.stdout or "").strip().splitlines()[0].strip()
        except (OSError, subprocess.SubprocessError, IndexError):
            serial = ""
    if not serial:
        match = re.match(
            r"^adb-(.+)-[^-]+(?: \(\d+\))?\._adb-tls-connect", device.serial
        )
        if match:
            serial = match.group(1)
    serial = serial or device.serial
    cache[device.serial] = serial
    return serial


def dedupe_devices(adb: str, devices: list[WirelessDevice], cache: dict[str, str]) -> list[WirelessDevice]:
    """One entry per physical device; prefer an explicit IP:port transport."""
    grouped: dict[str, WirelessDevice] = {}
    for device in devices:
        hardware = _hardware_serial(adb, device, cache)
        device.hardware_serial = hardware
        key = hardware or device.serial
        existing = grouped.get(key)
        if existing is None:
            grouped[key] = device
        elif _is_ip_serial(device.serial) and not _is_ip_serial(existing.serial):
            grouped[key] = device
    result = list(grouped.values())
    active_models = {
        device.model
        for device in result
        if device.state == "device" and device.model
    }
    return [
        device
        for device in result
        if (device.state == "device" or device.model)
        and (
            device.state == "device"
            or not device.model
            or device.model not in active_models
        )
    ]


class AdbMonitor:
    """Background poller so /api/state never blocks on adb."""

    def __init__(self, interval: float = 4.0) -> None:
        self.interval = interval
        self._lock = threading.Lock()
        self._devices: list[dict] = []
        self._error = ""
        self._adb_path = ""
        self._version = ""
        self._installed_as = ""
        self._hardware_cache: dict[str, str] = {}
        self._updated_at = 0.0
        self._stop = threading.Event()
        self._force = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(
            target=self._run, name="LanLinkAdb", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._force.set()

    def refresh(self) -> None:
        """Ask the poller to check again now (used by the panel button)."""
        self._force.set()

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "adb_available": bool(self._adb_path),
                "adb_path": self._adb_path,
                "adb_version": self._version,
                "adb_installed_as": self._installed_as,
                "devices": list(self._devices),
                "error": self._error,
                "updated_at": self._updated_at,
            }

    def _run(self) -> None:
        while not self._stop.is_set():
            self._poll()
            self._force.wait(self.interval)
            self._force.clear()

    def _poll(self) -> None:
        adb = find_adb()
        if not adb:
            with self._lock:
                self._adb_path = ""
                self._devices = []
                self._error = "未找到 adb（请确认 Android SDK platform-tools）"
                self._updated_at = time.time()
            return

        if adb != self._adb_path or not self._version:
            try:
                version_out = subprocess.run(
                    [adb, "version"],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=5,
                    creationflags=_CREATE_NO_WINDOW,
                )
                version = ""
                installed_as = ""
                for line in (version_out.stdout or "").splitlines():
                    line = line.strip()
                    if line.startswith("Version "):
                        version = line.removeprefix("Version ").strip()
                    elif line.startswith("Installed as "):
                        installed_as = line.removeprefix("Installed as ").strip()
                with self._lock:
                    self._version = version
                    self._installed_as = installed_as
            except Exception:
                log.debug("adb version check failed", exc_info=True)

        try:
            completed = subprocess.run(
                [adb, "devices", "-l"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=5,
                creationflags=_CREATE_NO_WINDOW,
            )
            if completed.returncode != 0:
                message = (completed.stderr or completed.stdout or "").strip()
                devices: list[dict] = []
                error = message or f"adb devices 退出码 {completed.returncode}"
            else:
                raw_devices = parse_devices(completed.stdout or "")
                devices = [
                    item.public()
                    for item in dedupe_devices(adb, raw_devices, self._hardware_cache)
                ]
                for item in devices:
                    if item.get("state") != "device":
                        continue
                    host, sep, port = str(item.get("serial", "")).rpartition(":")
                    if sep and port.isdigit():
                        wireless_store.remember(
                            host,
                            int(port),
                            str(item.get("hardware_serial") or ""),
                            str(item.get("model") or ""),
                        )
                error = ""
        except subprocess.TimeoutExpired:
            devices = []
            error = "adb 响应超时"
        except Exception as exc:  # noqa: BLE001 - keep the panel alive
            log.debug("adb poll failed", exc_info=True)
            devices = []
            error = f"读取 adb 失败：{exc}"

        with self._lock:
            self._adb_path = adb
            self._devices = devices
            self._error = error
            self._updated_at = time.time()