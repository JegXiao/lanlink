from __future__ import annotations

import logging
import sys
import threading
import winreg
from pathlib import Path

import config

log = logging.getLogger("lanlink.notify")

APP_ID = "LanLink"
ICON = Path(__file__).resolve().with_name("lanlink.ico")
AUMID_KEY = rf"Software\Classes\AppUserModelId\{APP_ID}"
PROTOCOL_KEY = r"Software\Classes\lanlink"
OPEN_FOLDER_SCRIPT = Path(__file__).resolve().with_name("open_folder.py")


def _pythonw() -> str:
    exe = Path(sys.executable)
    candidate = exe.with_name("pythonw.exe")
    return str(candidate if candidate.exists() else exe)


def register() -> None:
    """Register the toast AUMID and the lanlink:// protocol (HKCU only)."""
    try:
        with winreg.CreateKeyEx(
            winreg.HKEY_CURRENT_USER, AUMID_KEY, 0, winreg.KEY_WRITE
        ) as key:
            winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, APP_ID)
            winreg.SetValueEx(key, "IconUri", 0, winreg.REG_SZ, str(ICON))
    except OSError:
        log.warning("failed to register AppUserModelId", exc_info=True)

    try:
        with winreg.CreateKeyEx(
            winreg.HKEY_CURRENT_USER, PROTOCOL_KEY, 0, winreg.KEY_WRITE
        ) as key:
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, "URL:LanLink")
            winreg.SetValueEx(key, "URL Protocol", 0, winreg.REG_SZ, "")
            with winreg.CreateKeyEx(
                key, r"shell\open\command", 0, winreg.KEY_WRITE
            ) as command:
                winreg.SetValueEx(
                    command,
                    "",
                    0,
                    winreg.REG_SZ,
                    f'"{_pythonw()}" "{OPEN_FOLDER_SCRIPT}" "%1"',
                )
    except OSError:
        log.warning("failed to register lanlink protocol", exc_info=True)


def notify_received(name: str) -> None:
    threading.Thread(target=_show_received, args=(name,), daemon=True).start()


def _show_received(name: str) -> None:
    try:
        from winotify import Notification, audio

        toast = Notification(
            app_id=APP_ID,
            title="收到文件",
            msg=name,
            icon=str(ICON),
            duration="short",
            launch="lanlink://open-folder",
        )
        toast.add_actions(label="打开文件夹", launch="lanlink://open-folder")
        toast.set_audio(audio.Default, loop=False)
        toast.show()
    except Exception:
        log.exception("failed to show received-file toast")