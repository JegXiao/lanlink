from __future__ import annotations

import hashlib
import json
import os
import re
import time
import uuid
from pathlib import Path

from fastapi import HTTPException, UploadFile

MAX_UPLOAD_BYTES = 4 * 1024 * 1024 * 1024
CHUNK = 1024 * 1024
OUTBOX_TTL = 24 * 3600

_RESERVED = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}
_INVALID = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def sanitize_filename(name: str) -> str:
    name = (name or "").replace("\\", "/").split("/")[-1]
    name = _INVALID.sub("_", name).strip(" .")
    if not name:
        name = "file"
    stem = name.split(".")[0].upper()
    if stem in _RESERVED:
        name = "_" + name
    if len(name) > 180:
        stem, dot, ext = name.rpartition(".")
        if dot and len(ext) <= 16:
            name = stem[: 180 - len(ext) - 1] + "." + ext
        else:
            name = name[:180]
    return name


def unique_path(folder: Path, name: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    candidate = folder / name
    if not candidate.exists():
        return candidate
    stem, dot, ext = name.rpartition(".")
    if not dot:
        stem, ext = name, ""
    for i in range(1, 1000):
        suffix = f" ({i})" + (f".{ext}" if ext else "")
        candidate = folder / (stem + suffix)
        if not candidate.exists():
            return candidate
    raise HTTPException(status_code=409, detail="filename conflict")


async def save_upload(upload: UploadFile, folder: Path) -> dict:
    folder.mkdir(parents=True, exist_ok=True)
    safe = sanitize_filename(upload.filename or "file")
    target = unique_path(folder, safe)
    digest = hashlib.sha256()
    size = 0
    try:
        with target.open("wb") as fh:
            while True:
                chunk = await upload.read(CHUNK)
                if not chunk:
                    break
                size += len(chunk)
                if size > MAX_UPLOAD_BYTES:
                    raise HTTPException(status_code=413, detail="file too large")
                digest.update(chunk)
                fh.write(chunk)
    except Exception:
        try:
            target.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    return {
        "name": target.name,
        "path": str(target),
        "size": size,
        "sha256": digest.hexdigest(),
    }


def stage_outbox(src: Path, outbox: Path, display_name: str | None = None) -> dict:
    outbox.mkdir(parents=True, exist_ok=True)
    file_id = uuid.uuid4().hex
    stored = outbox / file_id
    digest = hashlib.sha256()
    size = 0
    with src.open("rb") as rf, stored.open("wb") as wf:
        while True:
            chunk = rf.read(CHUNK)
            if not chunk:
                break
            size += len(chunk)
            digest.update(chunk)
            wf.write(chunk)
    meta = {
        "id": file_id,
        "name": sanitize_filename(display_name or src.name),
        "size": size,
        "sha256": digest.hexdigest(),
        "created": time.time(),
    }
    (outbox / f"{file_id}.json").write_text(
        json.dumps(meta, ensure_ascii=False), encoding="utf-8"
    )
    return meta


def read_outbox_meta(outbox: Path, file_id: str) -> dict | None:
    if not re.fullmatch(r"[0-9a-f]{32}", file_id or ""):
        return None
    meta_path = outbox / f"{file_id}.json"
    if not meta_path.exists():
        return None
    try:
        return json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def outbox_path(outbox: Path, file_id: str) -> Path | None:
    if not re.fullmatch(r"[0-9a-f]{32}", file_id or ""):
        return None
    path = outbox / file_id
    return path if path.exists() else None


def clean_outbox(outbox: Path) -> None:
    if not outbox.exists():
        return
    now = time.time()
    for item in outbox.iterdir():
        try:
            if item.is_file() and now - item.stat().st_mtime > OUTBOX_TTL:
                item.unlink()
        except OSError:
            pass


def received_files(folder: Path, limit: int = 30) -> list[dict]:
    if not folder.exists():
        return []
    items = []
    for path in folder.iterdir():
        try:
            if not path.is_file():
                continue
            stat = path.stat()
            items.append({
                "name": path.name,
                "size": stat.st_size,
                "mtime": stat.st_mtime,
                "path": str(path),
            })
        except OSError:
            continue
    items.sort(key=lambda x: x["mtime"], reverse=True)
    return items[:limit]