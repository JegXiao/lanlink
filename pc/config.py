from __future__ import annotations

import json
import os
import secrets
import socket
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path

APP_NAME = "LanLink"
APP_DIR = Path(os.environ.get("APPDATA", str(Path.home()))) / APP_NAME
CONFIG_PATH = APP_DIR / "config.json"
ROOT_DIR = Path(__file__).resolve().parent.parent
VERSION_FILE = ROOT_DIR / "VERSION"


def read_version() -> str:
    try:
        return VERSION_FILE.read_text(encoding="utf-8").strip() or "0.0.0"
    except OSError:
        return "0.0.0"


VERSION = read_version()

DEFAULT_RECEIVE_DIR = (
    Path("D:/LanLink分享")
    if Path("D:/").exists()
    else Path.home() / "Downloads" / APP_NAME
)


def new_token() -> str:
    return secrets.token_hex(32)


def new_pair_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


@dataclass
class Config:
    port: int = 8765
    token: str = ""
    pair_code: str = ""
    device_name: str = field(default_factory=lambda: socket.gethostname())
    receive_dir: str = field(default_factory=lambda: str(DEFAULT_RECEIVE_DIR))
    auto_start: bool = False
    paused: bool = False
    auto_accept_files: bool = True


def load() -> Config:
    APP_DIR.mkdir(parents=True, exist_ok=True)
    cfg = Config()
    if CONFIG_PATH.exists():
        try:
            raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            for key in ("port", "token", "pair_code", "device_name", "receive_dir",
                        "auto_start", "paused", "auto_accept_files"):
                if key in raw:
                    setattr(cfg, key, raw[key])
        except (OSError, ValueError):
            pass

    changed = False
    if not cfg.token or len(cfg.token) < 32:
        cfg.token = new_token()
        changed = True
    if not cfg.pair_code or len(cfg.pair_code) != 6 or not cfg.pair_code.isdigit():
        cfg.pair_code = new_pair_code()
        changed = True
    if not cfg.device_name:
        cfg.device_name = socket.gethostname()
        changed = True

    if not Path(cfg.receive_dir).is_absolute():
        cfg.receive_dir = str(DEFAULT_RECEIVE_DIR)
        changed = True

    old_default = str(Path.home() / "Downloads" / APP_NAME)
    if not cfg.receive_dir or cfg.receive_dir == old_default:
        cfg.receive_dir = str(DEFAULT_RECEIVE_DIR)
        changed = True

    if changed or not CONFIG_PATH.exists():
        save(cfg)
    return cfg


def save(cfg: Config) -> None:
    APP_DIR.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(APP_DIR), prefix=".config-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(asdict(cfg), fh, ensure_ascii=False, indent=2)
        os.replace(tmp, CONFIG_PATH)
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass