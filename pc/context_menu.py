from __future__ import annotations

import sys
import winreg
from pathlib import Path

MENU_KEY = r"Software\Classes\*\shell\LanLink"
ICON_PATH = Path(__file__).resolve().with_name("lanlink.ico")
DIALOG_PATH = Path(__file__).resolve().with_name("send_dialog.py")


def _pythonw() -> str:
    exe = Path(sys.executable)
    candidate = exe.with_name("pythonw.exe")
    return str(candidate if candidate.exists() else exe)


def _command() -> str:
    return f'"{_pythonw()}" "{DIALOG_PATH}" "%1"'


def is_installed() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, MENU_KEY, 0, winreg.KEY_READ):
            return True
    except OSError:
        return False


def install() -> bool:
    try:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, MENU_KEY, 0, winreg.KEY_WRITE) as key:
            winreg.SetValueEx(key, "MUIVerb", 0, winreg.REG_SZ, "通过LanLink发送")
            winreg.SetValueEx(key, "Icon", 0, winreg.REG_SZ, str(ICON_PATH))
            winreg.SetValueEx(key, "MultiSelectModel", 0, winreg.REG_SZ, "Player")
            with winreg.CreateKeyEx(key, "command", 0, winreg.KEY_WRITE) as command:
                winreg.SetValueEx(command, "", 0, winreg.REG_SZ, _command())
        return True
    except OSError:
        return False


def uninstall() -> bool:
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, MENU_KEY + r"\command")
    except OSError:
        pass
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, MENU_KEY)
        return True
    except OSError:
        return not is_installed()