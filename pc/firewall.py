from __future__ import annotations

import ctypes
import logging
import subprocess
import time
import winreg

RULE_NAME = "LanLink"
ADB_RULE_NAME = "LanLinkADB"
CREATE_NO_WINDOW = 0x08000000
log = logging.getLogger("lanlink.firewall")

_netsh = r"C:\Windows\System32\netsh.exe"
_powershell = r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"
_FW_KEY = (
    r"SYSTEM\CurrentControlSet\Services\SharedAccess\Parameters"
    r"\FirewallPolicy\FirewallRules"
)


def _rule_allows(value: object, port: int) -> bool:
    if not isinstance(value, str):
        return False
    fields: dict[str, list[str]] = {}
    for part in value.split("|"):
        if "=" in part:
            key, val = part.split("=", 1)
            fields.setdefault(key.lower(), []).append(val)
    if not any(v.upper() == "ALLOW" for v in fields.get("action", [])):
        return False
    if not any(v.upper() == "TRUE" for v in fields.get("active", [])):
        return False
    if not any(v.lower() == "in" for v in fields.get("dir", [])):
        return False
    if not any(v == "6" for v in fields.get("protocol", [])):
        return False
    for value in fields.get("lport", []):
        for token in value.split(","):
            token = token.strip()
            if token.isdigit() and int(token) == port:
                return True
    return False


def rule_exists() -> bool:
    try:
        proc = subprocess.run(
            [_netsh, "advfirewall", "firewall", "show", "rule", f"name={RULE_NAME}"],
            capture_output=True,
            timeout=6,
            creationflags=CREATE_NO_WINDOW,
        )
        return proc.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def adb_rule_exists() -> bool:
    try:
        proc = subprocess.run(
            [_netsh, "advfirewall", "firewall", "show", "rule", f"name={ADB_RULE_NAME}"],
            capture_output=True,
            timeout=6,
            creationflags=CREATE_NO_WINDOW,
        )
        return proc.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def ensure_adb_rule(adb_path: str | None) -> tuple[bool, str]:
    """Allow the SDK adb to receive QR-pairing/mDNS traffic."""
    if not adb_path:
        return False, "未找到 adb"
    if adb_rule_exists():
        return True, "adb 防火墙规则已存在"
    args = (
        "advfirewall firewall add rule "
        f'name="{ADB_RULE_NAME}" dir=in action=allow program="{adb_path}" '
        "enable=yes profile=any"
    )
    try:
        rc = ctypes.windll.shell32.ShellExecuteW(
            None, "runas", _netsh, args, None, 0
        )
    except Exception as exc:  # noqa: BLE001
        log.warning("adb elevation failed: %s", exc)
        return False, str(exc)
    if rc <= 32:
        return False, f"ShellExecuteW={rc} (UAC cancelled?)"
    for _ in range(8):
        time.sleep(0.6)
        if adb_rule_exists():
            return True, "已添加 adb 防火墙规则"
    return True, "已请求管理员权限；如未生效请到 Windows 防火墙检查"


def port_allowed(port: int) -> bool:
    """True if any enabled inbound allow rule covers this TCP port.

    The registry holds all firewall rules in a compact, localized-agnostic
    format, so this is a fast read. PowerShell is only a fallback for the
    rare case where the registry cannot be opened.
    """
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, _FW_KEY) as key:
            index = 0
            while True:
                try:
                    _, value, _ = winreg.EnumValue(key, index)
                except OSError:
                    break
                index += 1
                if _rule_allows(value, port):
                    return True
        return False
    except OSError:
        return _port_allowed_powershell(port)


def _port_allowed_powershell(port: int) -> bool:
    script = (
        "$r = Get-NetFirewallRule -Direction Inbound -Enabled True -Action Allow "
        "-ErrorAction SilentlyContinue | Get-NetFirewallPortFilter "
        "-ErrorAction SilentlyContinue | Where-Object { "
        f"$_.Protocol -eq 'TCP' -and $_.LocalPort -eq '{port}' "
        "} | Select-Object -First 1; "
        "if ($r) { 'ALLOWED' } else { 'MISSING' }"
    )
    try:
        proc = subprocess.run(
            [_powershell, "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True,
            timeout=12,
            creationflags=CREATE_NO_WINDOW,
        )
        return "ALLOWED" in proc.stdout.decode("utf-8", errors="replace")
    except (OSError, subprocess.SubprocessError):
        return False


def add_rule_elevated(port: int) -> tuple[bool, str]:
    args = (
        "advfirewall firewall add rule "
        f"name={RULE_NAME} dir=in action=allow protocol=TCP "
        f"localport={port} profile=any"
    )
    try:
        rc = ctypes.windll.shell32.ShellExecuteW(
            None, "runas", _netsh, args, None, 0
        )
    except Exception as exc:  # noqa: BLE001
        log.warning("elevation failed: %s", exc)
        return False, str(exc)
    if rc <= 32:
        return False, f"ShellExecuteW={rc} (UAC cancelled?)"
    return True, "已请求管理员权限添加防火墙规则"


def ensure_rule(port: int) -> tuple[bool, str]:
    if rule_exists() or port_allowed(port):
        return True, "防火墙已放行 TCP %d" % port
    ok, message = add_rule_elevated(port)
    if not ok:
        return False, message
    # netsh runs in a separate elevated process; wait until the rule appears.
    for _ in range(12):
        time.sleep(0.6)
        if port_allowed(port):
            return True, "已添加防火墙规则"
    return False, "规则未生效，请到 Windows 防火墙手动检查"