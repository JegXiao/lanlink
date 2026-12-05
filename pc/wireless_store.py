from __future__ import annotations

import json
import logging
import os
import threading
import time
from pathlib import Path

import config

log = logging.getLogger("lanlink.wireless.store")

CACHE_PATH = config.APP_DIR / "wireless_endpoints.json"
MAX_AGE = 30 * 24 * 3600
MAX_ENTRIES = 30
_WRITE_INTERVAL = 300.0

_lock = threading.Lock()


def _read() -> list[dict]:
    try:
        data = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
        entries = data.get("endpoints", []) if isinstance(data, dict) else []
    except Exception:
        return []
    now = time.time()
    clean: list[dict] = []
    for item in entries:
        if not isinstance(item, dict):
            continue
        host = str(item.get("host") or "").strip()
        try:
            port = int(item.get("port"))
        except (TypeError, ValueError):
            continue
        seen = float(item.get("last_seen") or 0)
        if not host or not (1 <= port <= 65535):
            continue
        if seen and now - seen > MAX_AGE:
            continue
        clean.append({
            "host": host,
            "port": port,
            "serial": str(item.get("serial") or ""),
            "model": str(item.get("model") or ""),
            "given_name": str(item.get("given_name") or ""),
            "last_seen": seen,
        })
    clean.sort(key=lambda item: item.get("last_seen") or 0, reverse=True)
    return clean[:MAX_ENTRIES]


def _write(entries: list[dict]) -> None:
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = CACHE_PATH.with_suffix(".tmp")
    tmp.write_text(
        json.dumps({"endpoints": entries}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    os.replace(tmp, CACHE_PATH)


def load_endpoints() -> list[dict]:
    with _lock:
        return _read()


def forget(host: str, port: int) -> None:
    host = (host or "").strip()
    try:
        port = int(port)
    except (TypeError, ValueError):
        return
    with _lock:
        entries = _read()
        remaining = [
            item for item in entries
            if not (item["host"] == host and item["port"] == port)
        ]
        if len(remaining) == len(entries):
            return
        try:
            _write(remaining)
        except OSError:
            log.debug("wireless cache write failed", exc_info=True)


def clear() -> None:
    with _lock:
        try:
            _write([])
        except OSError:
            log.debug("wireless cache write failed", exc_info=True)


def remember(
    host: str,
    port: int,
    serial: str = "",
    model: str = "",
    given_name: str = "",
) -> None:
    host = (host or "").strip()
    try:
        port = int(port)
    except (TypeError, ValueError):
        return
    if not host or not (1 <= port <= 65535):
        return
    with _lock:
        entries = _read()
        now = time.time()
        for item in entries:
            if item["host"] == host and item["port"] == port:
                same = (
                    item.get("serial") == serial
                    and item.get("model") == model
                    and item.get("given_name") == given_name
                )
                if same and now - float(item.get("last_seen") or 0) < _WRITE_INTERVAL:
                    return
                item.update({
                    "serial": serial or item.get("serial", ""),
                    "model": model or item.get("model", ""),
                    "given_name": given_name or item.get("given_name", ""),
                    "last_seen": now,
                })
                break
        else:
            entries.insert(0, {
                "host": host,
                "port": port,
                "serial": serial,
                "model": model,
                "given_name": given_name,
                "last_seen": now,
            })
        entries.sort(key=lambda item: item.get("last_seen") or 0, reverse=True)
        try:
            _write(entries[:MAX_ENTRIES])
        except OSError:
            log.debug("wireless cache write failed", exc_info=True)