from __future__ import annotations

import io
import ipaddress
import logging
import re
import subprocess
import threading
import time
from typing import Callable

from PIL import Image

try:
    from zeroconf import ServiceBrowser, ServiceListener, Zeroconf
except ImportError:  # requirements.txt should install it
    ServiceBrowser = ServiceListener = Zeroconf = None  # type: ignore[assignment]

from adb_watch import find_adb, parse_devices

log = logging.getLogger("lanlink.adb.pair")

ANSI_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
QR_CHARS = "█▀▄ "
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _clean_output(text: str) -> str:
    text = ANSI_RE.sub("", text or "")
    lines = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or set(line) <= set(QR_CHARS):
            continue
        lines.append(line)
    message = " ".join(lines).strip()
    return message[:500]


def _valid_target(host: str, port: int) -> tuple[str, str] | None:
    host = (host or "").strip()
    if not host or not (1 <= port <= 65535):
        return None
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return None
    target = f"[{host}]:{port}" if address.version == 6 else f"{host}:{port}"
    return host, target


def _run_adb(args: list[str], timeout: float) -> tuple[int, str]:
    adb = find_adb()
    if not adb:
        return 1, "未找到 adb（请确认 Android SDK platform-tools）"
    try:
        completed = subprocess.run(
            [adb, *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=CREATE_NO_WINDOW,
        )
        return completed.returncode, (completed.stdout or "") + (completed.stderr or "")
    except subprocess.TimeoutExpired:
        return 124, "adb 操作超时"
    except Exception as exc:  # noqa: BLE001
        return 1, f"adb 操作失败：{exc}"


def _connected_serials() -> set[str]:
    rc, output = _run_adb(["devices"], timeout=5)
    if rc != 0:
        return set()
    return {device.serial for device in parse_devices(output) if device.state == "device"}


def connect(host: str, port: int) -> dict:
    parsed = _valid_target(host, port)
    if not parsed:
        return {"ok": False, "message": "请输入有效的 IP 地址和端口"}
    _, target = parsed
    if target in _connected_serials():
        return {"ok": True, "message": "已连接", "target": target}
    code, output = _run_adb(["connect", target], timeout=12)
    low = output.lower()
    ok = code == 0 and ("connected to" in low or "already connected" in low)
    return {
        "ok": ok,
        "message": _clean_output(output) or ("连接成功" if ok else "连接失败"),
        "target": target,
    }


def _txt(properties: dict, key: str) -> str:
    value = properties.get(key.encode())
    if value is None:
        return ""
    try:
        return value.decode("utf-8", "replace")
    except Exception:
        return ""


def _first_ipv4(addresses: list[str]) -> str:
    for address in addresses:
        try:
            if ipaddress.ip_address(address).version == 4:
                return address
        except ValueError:
            continue
    return ""


def _connected_tcp_services() -> list[dict]:
    """Also expose devices adb already knows by IP:port, even if mDNS is quiet."""
    rc, output = _run_adb(["devices", "-l"], timeout=5)
    if rc != 0:
        return []
    services: list[dict] = []
    for device in parse_devices(output):
        host, sep, port = device.serial.rpartition(":")
        if not sep or not port.isdigit() or not host:
            continue
        try:
            if ipaddress.ip_address(host).version != 4:
                continue
        except ValueError:
            continue
        services.append({
            "kind": "connect",
            "name": device.serial,
            "host": host,
            "port": int(port),
            "server": "",
            "model": device.model,
            "given_name": device.model.replace("_", " "),
            "serial": device.serial,
            "api": "",
            "source": "adb",
        })
    return services


def discover_services(timeout: float = 4.0) -> tuple[list[dict], str]:
    """Browse mDNS and merge devices adb already knows by IP:port."""
    adb_services = _connected_tcp_services()
    if Zeroconf is None:
        return adb_services, "" if adb_services else "缺少 zeroconf，请先运行 pip install -r pc/requirements.txt"

    found: dict[tuple[str, str], dict] = {}
    lock = threading.Lock()

    class Listener(ServiceListener):
        def add_service(self, zc: Zeroconf, service_type: str, name: str) -> None:
            info = zc.get_service_info(service_type, name, timeout=2000)
            if not info or not info.port:
                return
            host = _first_ipv4(info.parsed_addresses())
            if not host:
                return
            kind = "connect" if "_adb-tls-connect" in service_type else "pairing"
            props = info.properties or {}
            item = {
                "kind": kind,
                "name": name.removesuffix(".local."),
                "host": host,
                "port": info.port,
                "server": (info.server or "").removesuffix(".local."),
                "model": _txt(props, "name"),
                "given_name": _txt(props, "given_name"),
                "serial": _txt(props, "serial"),
                "api": _txt(props, "api"),
                "source": "mdns",
            }
            with lock:
                found[(kind, name)] = item

        def update_service(self, zc: Zeroconf, service_type: str, name: str) -> None:
            self.add_service(zc, service_type, name)

        def remove_service(self, zc: Zeroconf, service_type: str, name: str) -> None:
            pass

    zc = None
    error = ""
    try:
        zc = Zeroconf()
        listener = Listener()
        browsers = [
            ServiceBrowser(zc, "_adb-tls-connect._tcp.local.", listener),
            ServiceBrowser(zc, "_adb-tls-pairing._tcp.local.", listener),
        ]
        time.sleep(max(1.0, min(timeout, 10.0)))
        del browsers
    except Exception as exc:  # noqa: BLE001
        log.debug("mDNS discovery failed", exc_info=True)
        error = f"mDNS 扫描失败：{exc}"
    finally:
        if zc is not None:
            try:
                zc.close()
            except Exception:
                pass

    with lock:
        services = list(found.values())
    known = {(item["kind"], item["host"], item["port"]) for item in services}
    for item in adb_services:
        key = (item["kind"], item["host"], item["port"])
        if key not in known:
            services.append(item)
            known.add(key)
    services.sort(key=lambda item: (item["kind"] != "connect", item.get("given_name") or item["name"]))
    if not services and error:
        return [], error
    return services, ""


def _connect_discovered(host: str | None = None) -> list[str]:
    services, _ = discover_services(3.5)
    connected = _connected_serials()
    messages: list[str] = []
    for item in services:
        if item["kind"] != "connect":
            continue
        if host and item["host"] != host:
            continue
        target = f"{item['host']}:{item['port']}"
        if target in connected:
            messages.append(target)
            continue
        serial = item.get("serial") or ""
        if serial and any(serial in existing for existing in connected):
            messages.append(target)
            continue
        result = connect(item["host"], item["port"])
        if result["ok"]:
            messages.append(result["target"])
    return messages


def pair_with_code(host: str, port: int, code: str) -> dict:
    parsed = _valid_target(host, port)
    code = (code or "").strip()
    if not parsed:
        return {"ok": False, "message": "请输入有效的 IP 地址和端口"}
    if not (code.isdigit() and len(code) == 6):
        return {"ok": False, "message": "配对码必须是 6 位数字"}
    _, target = parsed

    rc, output = _run_adb(["pair", target, code], timeout=25)
    low = output.lower()
    if rc != 0 or "failed" in low or ("paired" not in low and "success" not in low):
        return {
            "ok": False,
            "message": _clean_output(output) or "配对失败",
            "target": target,
        }

    connected = _connect_discovered(host)
    if connected:
        message = f"配对成功，已连接 {', '.join(connected)}"
    else:
        message = "配对成功；如果未自动连接，请在手机无线调试页查看连接端口，或点“扫描局域网”后连接"
    return {"ok": True, "message": message, "target": target, "connected": connected}


def _render_qr_art(lines: list[str]) -> bytes | None:
    if not lines:
        return None
    width = max(len(line) for line in lines)
    if width < 20:
        return None
    rows: list[list[int]] = []
    for line in lines:
        top: list[int] = []
        bottom: list[int] = []
        for ch in line.ljust(width):
            if ch == "█":
                top.append(255)
                bottom.append(255)
            elif ch == "▀":
                top.append(255)
                bottom.append(0)
            elif ch == "▄":
                top.append(0)
                bottom.append(255)
            else:
                top.append(0)
                bottom.append(0)
        rows.append(top)
        rows.append(bottom)

    height = len(rows)
    image = Image.new("L", (width, height), 255)
    image.putdata([value for row in rows for value in row])
    border = 3
    canvas = Image.new("L", (width + border * 2, height + border * 2), 255)
    canvas.paste(image, (border, border))
    scale = max(4, min(10, 240 // max(canvas.width, 1)))
    canvas = canvas.resize(
        (canvas.width * scale, canvas.height * scale), Image.Resampling.NEAREST
    )
    buffer = io.BytesIO()
    canvas.save(buffer, format="PNG")
    return buffer.getvalue()


class AdbPairingManager:
    """Owns one `adb pair --qr` process at a time."""

    def __init__(self, on_paired: Callable[[], None] | None = None) -> None:
        self._lock = threading.Lock()
        self._proc: subprocess.Popen | None = None
        self._thread: threading.Thread | None = None
        self._qr_png: bytes | None = None
        self._status = "idle"
        self._message = ""
        self._started_at = 0.0
        self._stopped = False
        self._generation = 0
        self._on_paired = on_paired or (lambda: None)

    def start_qr(self) -> dict:
        self.stop()
        adb = find_adb()
        with self._lock:
            self._generation += 1
            generation = self._generation
            self._stopped = False
            self._qr_png = None
            self._status = "starting"
            self._message = "正在生成二维码…"
            self._started_at = time.time()
            self._proc = None
        if not adb:
            with self._lock:
                self._status = "failed"
                self._message = "未找到 adb（请确认 Android SDK platform-tools）"
            return self.snapshot()

        # QR pairing makes the phone connect back to adb, so Windows Firewall
        # must allow the adb program. Do this once, in the background.
        try:
            from firewall import ensure_adb_rule
            threading.Thread(
                target=ensure_adb_rule,
                args=(adb,),
                name="LanLinkAdbFirewall",
                daemon=True,
            ).start()
        except Exception:
            log.debug("adb firewall setup failed", exc_info=True)

        try:
            proc = subprocess.Popen(
                [adb, "pair", "--qr"],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=CREATE_NO_WINDOW,
            )
        except Exception as exc:  # noqa: BLE001
            with self._lock:
                self._status = "failed"
                self._message = f"启动 adb pair --qr 失败：{exc}"
            return self.snapshot()

        with self._lock:
            self._proc = proc
        self._thread = threading.Thread(
            target=self._read_qr,
            args=(proc, generation),
            name="LanLinkQrPair",
            daemon=True,
        )
        self._thread.start()
        return self.snapshot()

    def _read_qr(self, proc: subprocess.Popen, generation: int) -> None:
        qr_lines: list[str] = []
        in_qr = False
        qr_ready = False
        tail: list[str] = []

        def is_current() -> bool:
            return generation == self._generation and not self._stopped

        def publish_qr() -> None:
            nonlocal qr_ready
            if qr_ready or not qr_lines or not is_current():
                return
            png = _render_qr_art(qr_lines)
            if not png:
                return
            qr_ready = True
            with self._lock:
                if generation != self._generation:
                    return
                self._qr_png = png
                if self._status == "starting":
                    self._status = "waiting"
                self._message = "等待手机扫描二维码"

        try:
            if proc.stdout is not None:
                for raw in proc.stdout:
                    line = ANSI_RE.sub("", raw.rstrip("\r\n"))
                    if not in_qr and any(ch in line for ch in "█▀▄"):
                        in_qr = True
                    if in_qr:
                        if len(line) >= 20 and set(line) <= set(QR_CHARS):
                            qr_lines.append(line)
                            continue
                        if line.strip() == "":
                            in_qr = False
                            publish_qr()
                        else:
                            in_qr = False
                    if line.strip():
                        tail.append(line.strip())
                    if "Waiting for device" in line:
                        publish_qr()
            rc = proc.wait()
        except Exception as exc:  # noqa: BLE001
            log.debug("QR reader failed", exc_info=True)
            rc = 1
            tail.append(str(exc))
        publish_qr()

        with self._lock:
            if self._stopped or generation != self._generation:
                return
            low = " ".join(tail).lower()
            if qr_ready and rc == 0 and "failed" not in low:
                self._status = "paired"
                self._message = "配对成功"
            elif rc == 0 and not qr_ready:
                self._status = "failed"
                self._message = "adb 未生成二维码"
            else:
                self._status = "failed"
                self._message = _clean_output(" ".join(tail)) or "配对失败"

        if self._status == "paired":
            try:
                self._on_paired()
            except Exception:
                log.debug("paired callback failed", exc_info=True)
            threading.Thread(
                target=self._auto_connect,
                args=(generation,),
                name="LanLinkAutoConnect",
                daemon=True,
            ).start()

    def _auto_connect(self, generation: int) -> None:
        time.sleep(1.2)
        if generation != self._generation or self._stopped:
            return
        try:
            _connect_discovered()
        except Exception:
            log.debug("auto connect failed", exc_info=True)
        try:
            self._on_paired()
        except Exception:
            pass

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "status": self._status,
                "message": self._message,
                "has_qr": self._qr_png is not None,
                "started_at": self._started_at,
                "running": self._proc is not None and self._proc.poll() is None,
            }

    def qr_png(self) -> bytes | None:
        with self._lock:
            return self._qr_png

    def stop(self) -> None:
        with self._lock:
            self._generation += 1
            self._stopped = True
            proc = self._proc
            if self._status in {"starting", "waiting"}:
                self._status = "stopped"
                self._message = "已取消"
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=2)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass