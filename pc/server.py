from __future__ import annotations

import asyncio
import hmac
import io
import json
import logging
import os
import threading
import time
import urllib.parse
import uuid
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path

import qrcode
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel

import autostart
import config
import context_menu
import files
import firewall
import netinfo
import notify
from adb_pair import (
    AdbPairingManager,
    PortScanManager,
    connect as adb_connect,
    discover_services,
    pair_with_code,
    repair_wireless,
)
from adb_watch import AdbMonitor
from clipboard import ClipboardWatcher, text_hash

log = logging.getLogger("lanlink.server")

PANEL_DIR = Path(__file__).resolve().parent / "panel"
MAX_CLIP_TEXT = 200_000
HISTORY_LIMIT = 20


class ClipIn(BaseModel):
    text: str


class SettingsIn(BaseModel):
    paused: bool | None = None
    auto_start: bool | None = None
    auto_accept_files: bool | None = None


class SendPathsIn(BaseModel):
    paths: list[str]
    device_id: str = "all"


class ContextMenuIn(BaseModel):
    enabled: bool


class DeviceNameIn(BaseModel):
    name: str


class AdbPairIn(BaseModel):
    host: str
    port: int
    code: str


class AdbConnectIn(BaseModel):
    host: str
    port: int


class AdbPortScanIn(BaseModel):
    host: str


class AdbRepairIn(BaseModel):
    mode: str


class PairIn(BaseModel):
    code: str


@dataclass
class Device:
    id: str
    name: str
    platform: str
    ws: WebSocket
    connected_at: float

    def public(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "platform": self.platform,
            "connected_at": self.connected_at,
        }


class Hub:
    def __init__(self) -> None:
        self.devices: dict[str, Device] = {}
        self._lock = asyncio.Lock()

    async def add(self, device: Device) -> None:
        async with self._lock:
            old = self.devices.get(device.id)
            self.devices[device.id] = device
        if old:
            try:
                await old.ws.close(code=1000)
            except Exception:
                pass

    async def remove(self, device_id: str) -> None:
        async with self._lock:
            self.devices.pop(device_id, None)

    async def broadcast(self, message: dict, exclude: str | None = None) -> None:
        async with self._lock:
            targets = list(self.devices.values())
        dead: list[str] = []
        for device in targets:
            if device.id == exclude:
                continue
            try:
                await device.ws.send_json(message)
            except Exception:
                dead.append(device.id)
        if dead:
            async with self._lock:
                for device_id in dead:
                    self.devices.pop(device_id, None)

    async def close_all(self, code: int = 1008) -> None:
        async with self._lock:
            targets = list(self.devices.values())
            self.devices.clear()
        for device in targets:
            try:
                await device.ws.close(code=code)
            except Exception:
                pass


@dataclass
class AppState:
    cfg: config.Config
    lan: netinfo.LanInfo = field(default_factory=lambda: netinfo.LanInfo(ttl=60.0))
    hub: Hub = field(default_factory=Hub)
    watcher: ClipboardWatcher | None = None
    history: list[dict] = field(default_factory=list)
    history_lock: threading.Lock = field(default_factory=threading.Lock)
    loop: asyncio.AbstractEventLoop | None = None
    outbox: Path = field(default_factory=lambda: config.APP_DIR / "outbox")
    last_remote_hash: str = ""
    qr_cache: tuple[str, bytes] | None = None
    firewall_cache: tuple[float, bool] = field(default_factory=lambda: (0.0, False))
    context_menu_cache: tuple[float, bool] = field(default_factory=lambda: (0.0, False))
    pair_attempts: dict[str, list[float]] = field(default_factory=dict)
    started_at: float = field(default_factory=time.time)
    adb_monitor: AdbMonitor = field(default_factory=AdbMonitor)
    adb_pairing: AdbPairingManager | None = None
    adb_portscan: PortScanManager | None = None
    adb_keeper: object | None = None


def add_history(state: AppState, text: str, origin: str) -> None:
    digest = text_hash(text)
    with state.history_lock:
        if state.history and state.history[0].get("hash") == digest:
            return
        state.history.insert(0, {
            "id": uuid.uuid4().hex,
            "hash": digest,
            "text": text,
            "origin": origin,
            "ts": time.time(),
        })
        del state.history[HISTORY_LIMIT:]


def history_snapshot(state: AppState) -> list[dict]:
    with state.history_lock:
        return list(state.history)


def pairing_uri(state: AppState) -> str:
    current = state.lan.current()
    if not current:
        return ""
    query = urllib.parse.urlencode({
        "host": current.ip,
        "port": state.cfg.port,
        "token": state.cfg.token,
        "name": state.cfg.device_name,
    })
    return "lanlink://pair?" + query


def qr_payload(state: AppState) -> str:
    """Compact QR content: short payload -> far fewer modules, easier to scan."""
    current = state.lan.current()
    if not current:
        return ""
    return f"L1|{current.ip}|{state.cfg.port}|{state.cfg.pair_code}"


def make_qr(data: str) -> bytes:
    image = qrcode.make(data, box_size=8, border=2)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def client_ip(request: Request) -> str:
    return request.client.host if request.client else ""


def is_local(state: AppState, request: Request) -> bool:
    return state.lan.is_local(client_ip(request))


def require_local(state: AppState, request: Request) -> None:
    if not is_local(state, request):
        raise HTTPException(status_code=403, detail="local access only")


def require_token(state: AppState, request: Request) -> None:
    if is_local(state, request):
        return
    header = request.headers.get("authorization", "")
    expected = "Bearer " + state.cfg.token
    if not hmac.compare_digest(header, expected):
        raise HTTPException(status_code=401, detail="invalid token")


def state_snapshot(state: AppState) -> dict:
    current = state.lan.current()
    return {
        "version": config.VERSION,
        "device_name": state.cfg.device_name,
        "port": state.cfg.port,
        "lan_ip": current.ip if current else None,
        "lan_alias": current.alias if current else None,
        "pairing_uri": pairing_uri(state),
        "panel_url": "http://127.0.0.1:%d/" % state.cfg.port,
        "token": state.cfg.token,
        "pair_code": state.cfg.pair_code,
        "paused": state.cfg.paused,
        "auto_start": autostart.is_enabled(),
        "auto_accept_files": state.cfg.auto_accept_files,
        "firewall_ok": state.firewall_cache[1],
        "context_menu": state.context_menu_cache[1],
        "receive_dir": state.cfg.receive_dir,
        "devices": [device.public() for device in state.hub.devices.values()],
        "history": history_snapshot(state),
        "received": files.received_files(Path(state.cfg.receive_dir)),
        "wireless_debug": state.adb_monitor.snapshot(),
        "wireless_pairing": state.adb_pairing.snapshot() if state.adb_pairing else {},
        "wireless_portscan": state.adb_portscan.snapshot() if state.adb_portscan else {},
        "started_at": state.started_at,
    }


def create_app(state: AppState) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_: FastAPI):
        state.loop = asyncio.get_running_loop()
        await asyncio.to_thread(state.lan.refresh)
        # rule_exists() is a quick netsh lookup; port_allowed() enumerates all
        # firewall rules and is too slow for startup. The maintenance task
        # below refreshes the port-based result in the background.
        state.firewall_cache = (time.time(), firewall.rule_exists())
        state.context_menu_cache = (
            time.time(),
            await asyncio.to_thread(context_menu.is_installed),
        )

        async def maintenance_loop() -> None:
            while True:
                try:
                    await asyncio.to_thread(state.lan.refresh)
                    allowed = await asyncio.to_thread(
                        firewall.port_allowed, state.cfg.port
                    )
                    state.firewall_cache = (time.time(), allowed)
                    installed = await asyncio.to_thread(context_menu.is_installed)
                    state.context_menu_cache = (time.time(), installed)
                except Exception:
                    log.exception("maintenance failed")
                await asyncio.sleep(20)

        async def cleanup_loop() -> None:
            while True:
                files.clean_outbox(state.outbox)
                await asyncio.sleep(1800)

        tasks = [
            asyncio.create_task(maintenance_loop()),
            asyncio.create_task(cleanup_loop()),
        ]
        try:
            yield
        finally:
            for task in tasks:
                task.cancel()

    app = FastAPI(title="LanLink", version=config.VERSION, lifespan=lifespan)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        ip = client_ip(request)
        if not state.lan.is_lan_client(ip):
            return JSONResponse({"error": "forbidden"}, status_code=403)
        return await call_next(request)

    @app.get("/")
    async def index(request: Request):
        require_local(state, request)
        return FileResponse(
            PANEL_DIR / "index.html", headers={"Cache-Control": "no-store"}
        )

    @app.get("/panel/{filename}")
    async def panel_file(filename: str, request: Request):
        require_local(state, request)
        if "/" in filename or "\\" in filename or filename.startswith("."):
            raise HTTPException(status_code=404)
        path = PANEL_DIR / filename
        if not path.is_file():
            raise HTTPException(status_code=404)
        return FileResponse(path, headers={"Cache-Control": "no-store"})

    @app.get("/favicon.ico")
    async def favicon():
        return Response(status_code=204)

    @app.get("/api/state")
    async def api_state(request: Request):
        require_local(state, request)
        return state_snapshot(state)

    @app.post("/api/adb-refresh")
    async def api_adb_refresh(request: Request):
        require_local(state, request)
        state.adb_monitor.refresh()
        return {"ok": True}

    @app.post("/api/adb/qr/start")
    async def api_adb_qr_start(request: Request):
        require_local(state, request)
        if state.adb_pairing is None:
            raise HTTPException(status_code=503, detail="adb pairing unavailable")
        return state.adb_pairing.start_qr()

    @app.get("/api/adb/qr/status")
    async def api_adb_qr_status(request: Request):
        require_local(state, request)
        if state.adb_pairing is None:
            return {"status": "idle", "message": "", "has_qr": False}
        return state.adb_pairing.snapshot()

    @app.get("/api/adb/qr.png")
    async def api_adb_qr_png(request: Request):
        require_local(state, request)
        image = state.adb_pairing.qr_png() if state.adb_pairing else None
        if image is None:
            raise HTTPException(status_code=404, detail="qr not ready")
        return Response(
            content=image,
            media_type="image/png",
            headers={"Cache-Control": "no-store"},
        )

    @app.post("/api/adb/qr/stop")
    async def api_adb_qr_stop(request: Request):
        require_local(state, request)
        if state.adb_pairing:
            state.adb_pairing.stop()
        return {"ok": True}

    @app.post("/api/adb/pair")
    async def api_adb_pair(payload: AdbPairIn, request: Request):
        require_local(state, request)
        result = await asyncio.to_thread(
            pair_with_code, payload.host, payload.port, payload.code
        )
        state.adb_monitor.refresh()
        return result

    @app.post("/api/adb/connect")
    async def api_adb_connect(payload: AdbConnectIn, request: Request):
        require_local(state, request)
        result = await asyncio.to_thread(
            adb_connect, payload.host, payload.port
        )
        state.adb_monitor.refresh()
        return result

    @app.post("/api/adb/scan")
    async def api_adb_scan(request: Request):
        require_local(state, request)
        services, error = await asyncio.to_thread(discover_services, 4.0)
        return {"ok": not bool(error), "services": services, "message": error}

    @app.post("/api/adb/portscan/start")
    async def api_adb_portscan_start(payload: AdbPortScanIn, request: Request):
        require_local(state, request)
        if state.adb_portscan is None:
            raise HTTPException(status_code=503, detail="port scan unavailable")
        return state.adb_portscan.start(payload.host)

    @app.get("/api/adb/portscan/status")
    async def api_adb_portscan_status(request: Request):
        require_local(state, request)
        if state.adb_portscan is None:
            return {"status": "idle", "running": False}
        return state.adb_portscan.snapshot()

    @app.post("/api/adb/portscan/stop")
    async def api_adb_portscan_stop(request: Request):
        require_local(state, request)
        if state.adb_portscan:
            state.adb_portscan.stop()
        return {"ok": True}

    @app.post("/api/adb/repair")
    async def api_adb_repair(payload: AdbRepairIn, request: Request):
        require_local(state, request)
        mode = payload.mode.strip().lower()
        if mode in {"reconnect", "reset"}:
            if state.adb_pairing:
                state.adb_pairing.stop()
            if state.adb_portscan:
                state.adb_portscan.stop()
        result = await asyncio.to_thread(repair_wireless, mode)
        state.adb_monitor.refresh()
        return result

    @app.get("/api/qr.png")
    async def api_qr(request: Request):
        require_local(state, request)
        payload = qr_payload(state)
        if not payload:
            raise HTTPException(status_code=503, detail="no lan address")
        if state.qr_cache is None or state.qr_cache[0] != payload:
            state.qr_cache = (payload, make_qr(payload))
        return Response(content=state.qr_cache[1], media_type="image/png",
                        headers={"Cache-Control": "no-store"})

    @app.post("/api/clipboard")
    async def api_set_clipboard(payload: ClipIn, request: Request):
        require_local(state, request)
        text = payload.text
        if not text or len(text) > MAX_CLIP_TEXT:
            raise HTTPException(status_code=400, detail="bad text")
        if state.watcher:
            state.watcher.apply_remote(text)
        add_history(state, text, "电脑")
        return {"ok": True}

    @app.post("/api/clip")
    async def api_clip(payload: ClipIn, request: Request):
        require_token(state, request)
        text = payload.text
        if not text or len(text) > MAX_CLIP_TEXT:
            raise HTTPException(status_code=400, detail="bad text")
        state.last_remote_hash = text_hash(text)
        if state.watcher:
            state.watcher.apply_remote(text)
        add_history(state, text, "手机")
        await state.hub.broadcast({"type": "clip", "text": text, "origin": "手机",
                                   "ts": time.time()})
        return {"ok": True}

    @app.post("/api/send")
    async def api_send(
        request: Request,
        file: UploadFile = File(...),
        device_id: str = Form("all"),
    ):
        require_local(state, request)
        temp_dir = state.outbox / "incoming"
        temp_dir.mkdir(parents=True, exist_ok=True)
        saved = await files.save_upload(file, temp_dir)
        meta = files.stage_outbox(Path(saved["path"]), state.outbox,
                                  display_name=saved["name"])
        try:
            Path(saved["path"]).unlink(missing_ok=True)
        except OSError:
            pass
        message = {"type": "file-offer", **meta, "from": state.cfg.device_name}
        if device_id and device_id != "all":
            for device in list(state.hub.devices.values()):
                if device.id == device_id:
                    try:
                        await device.ws.send_json(message)
                    except Exception:
                        pass
        else:
            await state.hub.broadcast(message)
        return {"ok": True, "file": meta}

    @app.post("/api/send-paths")
    async def api_send_paths(payload: SendPathsIn, request: Request):
        require_local(state, request)
        devices = list(state.hub.devices.values())
        if not devices:
            raise HTTPException(status_code=409, detail="没有已连接的设备")
        staged = []
        for raw in payload.paths:
            path = Path(raw)
            if not path.is_file():
                raise HTTPException(
                    status_code=400, detail=f"文件不存在或不是普通文件: {raw}"
                )
            staged.append(files.stage_outbox(path, state.outbox))
        for meta in staged:
            message = {"type": "file-offer", **meta, "from": state.cfg.device_name}
            if payload.device_id and payload.device_id != "all":
                target = next(
                    (device for device in devices if device.id == payload.device_id),
                    None,
                )
                if target:
                    try:
                        await target.ws.send_json(message)
                    except Exception:
                        pass
            else:
                await state.hub.broadcast(message)
        return {"ok": True, "count": len(staged), "files": staged}

    @app.get("/api/file/{file_id}")
    async def api_file(file_id: str, request: Request):
        require_token(state, request)
        meta = files.read_outbox_meta(state.outbox, file_id)
        path = files.outbox_path(state.outbox, file_id)
        if not meta or not path:
            raise HTTPException(status_code=404, detail="file not found")
        return FileResponse(path, filename=meta["name"],
                            media_type="application/octet-stream")

    @app.post("/api/upload")
    async def api_upload(request: Request, file: UploadFile = File(...)):
        require_token(state, request)
        saved = await files.save_upload(file, Path(state.cfg.receive_dir))
        log.info("received %s (%d bytes)", saved["name"], saved["size"])
        notify.notify_received(saved["name"])
        return {"ok": True, "file": saved}

    @app.get("/api/received")
    async def api_received(request: Request):
        require_local(state, request)
        return {"files": files.received_files(Path(state.cfg.receive_dir))}

    @app.post("/api/settings")
    async def api_settings(payload: SettingsIn, request: Request):
        require_local(state, request)
        if payload.paused is not None:
            state.cfg.paused = payload.paused
        if payload.auto_accept_files is not None:
            state.cfg.auto_accept_files = payload.auto_accept_files
        if payload.auto_start is not None:
            autostart.set_enabled(payload.auto_start)
            state.cfg.auto_start = payload.auto_start
        config.save(state.cfg)
        return state_snapshot(state)

    @app.post("/api/token/regenerate")
    async def api_regenerate(request: Request):
        require_local(state, request)
        state.cfg.token = config.new_token()
        config.save(state.cfg)
        state.qr_cache = None
        await state.hub.close_all()
        return state_snapshot(state)

    @app.post("/api/pair-code")
    async def api_pair_code(request: Request):
        require_local(state, request)
        state.cfg.pair_code = config.new_pair_code()
        config.save(state.cfg)
        return state_snapshot(state)

    @app.post("/api/pair")
    async def api_pair(payload: PairIn, request: Request):
        ip = client_ip(request)
        if not state.lan.is_lan_client(ip):
            raise HTTPException(status_code=403, detail="仅限局域网")
        now = time.time()
        attempts = [
            stamp for stamp in state.pair_attempts.get(ip, [])
            if now - stamp < 60
        ]
        if len(attempts) >= 5:
            raise HTTPException(status_code=429, detail="尝试次数过多，请稍后再试")
        code = (payload.code or "").strip()
        if not hmac.compare_digest(code, state.cfg.pair_code):
            attempts.append(now)
            state.pair_attempts[ip] = attempts
            raise HTTPException(status_code=403, detail="配对码错误")
        state.pair_attempts.pop(ip, None)
        return {
            "ok": True,
            "token": state.cfg.token,
            "pc_name": state.cfg.device_name,
            "version": config.VERSION,
        }

    @app.post("/api/firewall")
    async def api_firewall(request: Request):
        require_local(state, request)
        ok, message = await asyncio.to_thread(
            firewall.ensure_rule, state.cfg.port
        )
        state.firewall_cache = (time.time(), ok)
        return {"ok": ok, "message": message}

    @app.post("/api/context-menu")
    async def api_context_menu(payload: ContextMenuIn, request: Request):
        require_local(state, request)
        ok = context_menu.install() if payload.enabled else context_menu.uninstall()
        installed = context_menu.is_installed()
        state.context_menu_cache = (time.time(), installed)
        return {"ok": ok, "installed": installed}

    @app.post("/api/device-name")
    async def api_device_name(payload: DeviceNameIn, request: Request):
        require_local(state, request)
        name = payload.name.strip()
        if not name or len(name) > 40:
            raise HTTPException(status_code=400, detail="名字长度需为 1-40 个字符")
        state.cfg.device_name = name
        config.save(state.cfg)
        state.qr_cache = None
        await state.hub.broadcast({"type": "pc-name", "name": name})
        return state_snapshot(state)

    @app.post("/api/open-folder")
    async def api_open_folder(request: Request):
        require_local(state, request)
        folder = Path(state.cfg.receive_dir)
        folder.mkdir(parents=True, exist_ok=True)
        os.startfile(str(folder))  # noqa: S606 - explicit user action
        return {"ok": True}

    @app.websocket("/ws")
    async def websocket_endpoint(websocket: WebSocket):
        ip = websocket.client.host if websocket.client else ""
        if not state.lan.is_lan_client(ip):
            await websocket.close(code=1008)
            return

        await websocket.accept()
        device: Device | None = None
        try:
            raw = await asyncio.wait_for(websocket.receive_text(), timeout=8)
            hello = json.loads(raw)
            if hello.get("type") != "hello":
                await websocket.close(code=1008)
                return
            if not hmac.compare_digest(str(hello.get("token", "")), state.cfg.token):
                await websocket.close(code=1008)
                return
            device = Device(
                id=str(hello.get("device_id") or uuid.uuid4()),
                name=str(hello.get("name") or "Android"),
                platform=str(hello.get("platform") or "android"),
                ws=websocket,
                connected_at=time.time(),
            )
            await state.hub.add(device)
            await websocket.send_json({
                "type": "welcome",
                "pc_name": state.cfg.device_name,
                "version": config.VERSION,
                "history": history_snapshot(state),
                "auto_accept": state.cfg.auto_accept_files,
            })

            while True:
                raw = await websocket.receive_text()
                message = json.loads(raw)
                kind = message.get("type")
                if kind == "ping":
                    await websocket.send_json({"type": "pong"})
                elif kind == "clip":
                    text = message.get("text")
                    if isinstance(text, str) and 0 < len(text) <= MAX_CLIP_TEXT:
                        state.last_remote_hash = text_hash(text)
                        if state.watcher:
                            state.watcher.apply_remote(text)
                        add_history(state, text, device.name)
                        await state.hub.broadcast(
                            {"type": "clip", "text": text, "origin": device.name,
                             "ts": time.time()},
                            exclude=device.id,
                        )
                        await websocket.send_json({"type": "clip-ack",
                                                   "ts": time.time()})
                elif kind == "file-accept":
                    log.info("%s accepted %s", device.name, message.get("file_id"))
        except (WebSocketDisconnect, asyncio.TimeoutError, ValueError, KeyError):
            pass
        except Exception:
            log.exception("websocket error")
        finally:
            if device:
                await state.hub.remove(device.id)
            try:
                await websocket.close()
            except Exception:
                pass

    return app