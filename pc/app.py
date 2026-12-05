from __future__ import annotations

import argparse
import asyncio
import ctypes
import logging
import os
import socket
import sys
import threading
import time
import traceback
import webbrowser
from logging.handlers import RotatingFileHandler
from pathlib import Path

import uvicorn
import win32api
import win32event
import winerror

import config
import notify
from adb_pair import AdbPairingManager, PortScanManager, WirelessKeeper
from clipboard import ClipboardWatcher
from server import AppState, add_history, create_app
from tray import run_tray

log = logging.getLogger("lanlink")

MUTEX_NAME = "LanLink_PC_SingleInstance"


def setup_logging(console: bool) -> None:
    config.APP_DIR.mkdir(parents=True, exist_ok=True)
    handlers: list[logging.Handler] = [
        RotatingFileHandler(
            config.APP_DIR / "lanlink.log",
            maxBytes=2_000_000,
            backupCount=2,
            encoding="utf-8",
        )
    ]
    if console:
        handlers.append(logging.StreamHandler(sys.stdout))
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=handlers,
    )


def acquire_single_instance():
    handle = win32event.CreateMutex(None, False, MUTEX_NAME)
    if win32api.GetLastError() == winerror.ERROR_ALREADY_EXISTS:
        return None
    return handle


def pick_port(preferred: int) -> int:
    for port in range(preferred, preferred + 20):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind(("0.0.0.0", port))
                return port
            except OSError:
                continue
    return preferred


def make_on_change(state: AppState):
    def on_change(text: str, digest: str) -> None:
        if state.cfg.paused:
            return
        add_history(state, text, "电脑")
        if state.loop and state.hub.devices:
            asyncio.run_coroutine_threadsafe(
                state.hub.broadcast({
                    "type": "clip",
                    "text": text,
                    "origin": "电脑",
                    "ts": time.time(),
                }),
                state.loop,
            )

    return on_change


def main() -> int:
    parser = argparse.ArgumentParser(description="LanLink PC")
    parser.add_argument("--console", action="store_true", help="keep a console window")
    parser.add_argument("--no-tray", action="store_true", help="run without the tray icon")
    parser.add_argument("--open-panel", action="store_true", help="open the panel after startup")
    args = parser.parse_args()

    setup_logging(args.console and sys.stdout is not None)
    log.info("LanLink %s starting", config.VERSION)

    mutex = acquire_single_instance()
    if mutex is None:
        cfg = config.load()
        webbrowser.open(f"http://127.0.0.1:{cfg.port}/")
        log.info("already running; opened panel")
        return 0

    cfg = config.load()
    port = pick_port(cfg.port)
    if port != cfg.port:
        log.warning("port %d busy, using %d", cfg.port, port)
        cfg.port = port
        config.save(cfg)

    Path(cfg.receive_dir).mkdir(parents=True, exist_ok=True)
    config.APP_DIR.joinpath("outbox").mkdir(parents=True, exist_ok=True)
    notify.register()

    state = AppState(cfg=cfg)
    state.adb_monitor.start()
    state.adb_pairing = AdbPairingManager(on_paired=state.adb_monitor.refresh)
    state.adb_portscan = PortScanManager(on_changed=state.adb_monitor.refresh)
    state.adb_keeper = WirelessKeeper(on_changed=state.adb_monitor.refresh)
    state.adb_keeper.start()
    state.watcher = ClipboardWatcher(make_on_change(state))
    app = create_app(state)

    server = uvicorn.Server(uvicorn.Config(
        app,
        host="0.0.0.0",
        port=cfg.port,
        log_level="warning",
        access_log=False,
        lifespan="on",
        log_config=None,
    ))
    thread = threading.Thread(target=server.run, name="LanLinkServer", daemon=True)
    thread.start()

    deadline = time.time() + 20
    while not server.started and time.time() < deadline:
        time.sleep(0.1)
    if not server.started:
        log.error("server failed to start on port %d", cfg.port)
        ctypes.windll.user32.MessageBoxW(
            0,
            f"LanLink 服务启动失败（端口 {cfg.port}）。\n请查看日志：\n{config.APP_DIR / 'lanlink.log'}",
            "LanLink",
            0x10,
        )
        return 1

    state.lan.refresh()
    state.watcher.start()
    log.info("listening on %s:%d", state.lan.current().ip if state.lan.current() else "?", cfg.port)

    if args.open_panel:
        webbrowser.open(f"http://127.0.0.1:{cfg.port}/")
        log.info("opened panel")

    stopped = threading.Event()

    def shutdown() -> None:
        if stopped.is_set():
            return
        stopped.set()
        state.watcher.stop()
        state.adb_monitor.stop()
        if state.adb_pairing:
            state.adb_pairing.stop()
        if state.adb_portscan:
            state.adb_portscan.stop()
        if state.adb_keeper:
            state.adb_keeper.stop()
        server.should_exit = True
        log.info("shutdown requested")

    if args.no_tray:
        log.info("panel: http://127.0.0.1:%d/", cfg.port)
        try:
            while not stopped.is_set():
                time.sleep(0.5)
        except KeyboardInterrupt:
            shutdown()
        finally:
            shutdown()
            thread.join(timeout=3)
        return 0

    try:
        run_tray(state, shutdown)
    except Exception:
        log.exception("tray failed; falling back to console loop")
        try:
            webbrowser.open(f"http://127.0.0.1:{cfg.port}/")
        except Exception:
            pass
        try:
            while not stopped.is_set():
                time.sleep(0.5)
        except KeyboardInterrupt:
            shutdown()
    finally:
        shutdown()
        thread.join(timeout=3)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception:
        logging.exception("fatal error")
        ctypes.windll.user32.MessageBoxW(
            0,
            traceback.format_exc(),
            "LanLink 启动失败",
            0x10,
        )
        raise SystemExit(1)