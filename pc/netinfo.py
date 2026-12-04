from __future__ import annotations

import ipaddress
import json
import re
import socket
import subprocess
import time
from dataclasses import dataclass
from typing import Optional

VIRTUAL_HINT = re.compile(
    r"(?i)(meta|mihomo|clash|wintun|wireguard|tailscale|zerotier|tap|tun|vpn|"
    r"virtual|vmware|hyper-v|vethernet|wsl|loopback|bluetooth|sv-connection|"
    r"virtnet|npcap|pseudo)"
)

PS_SCRIPT = r"""
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$ErrorActionPreference = 'SilentlyContinue'
Get-NetIPConfiguration | ForEach-Object {
  $idx = $_.InterfaceIndex
  $adapter = Get-NetAdapter -InterfaceIndex $idx
  $ipif = Get-NetIPInterface -InterfaceIndex $idx -AddressFamily IPv4
  $addr = $_.IPv4Address | Select-Object -First 1
  $gw = $_.IPv4DefaultGateway | Select-Object -First 1
  [pscustomobject]@{
    alias   = $_.InterfaceAlias
    index   = $idx
    ip      = $addr.IPAddress
    prefix  = $addr.PrefixLength
    gateway = $gw.NextHop
    metric  = $ipif.InterfaceMetric
    status  = $adapter.Status
    desc    = $adapter.InterfaceDescription
  }
} | ConvertTo-Json -Depth 3
"""


@dataclass
class LanInterface:
    ip: str
    prefix: int
    alias: str
    gateway: str = ""
    metric: int = 9999

    @property
    def network(self) -> ipaddress.IPv4Network:
        return ipaddress.ip_network(f"{self.ip}/{self.prefix}", strict=False)

    def contains(self, client_ip: str) -> bool:
        try:
            return ipaddress.ip_address(client_ip) in self.network
        except ValueError:
            return False


def _valid(ip: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return (
        addr.version == 4
        and not addr.is_loopback
        and not addr.is_link_local
        and not addr.is_multicast
        and not addr.is_unspecified
        and not ipaddress.ip_address(ip) in ipaddress.ip_network("198.18.0.0/15")
    )


def _query_windows() -> list[LanInterface]:
    flags = 0x08000000  # CREATE_NO_WINDOW
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", PS_SCRIPT],
            capture_output=True,
            timeout=8,
            creationflags=flags,
        )
        text = proc.stdout.decode("utf-8", errors="replace").strip()
        if not text:
            return []
        data = json.loads(text)
        if isinstance(data, dict):
            data = [data]
    except (OSError, subprocess.SubprocessError, ValueError):
        return []

    result: list[LanInterface] = []
    for item in data:
        ip = (item.get("ip") or "").strip()
        if not ip or not _valid(ip):
            continue
        if (item.get("status") or "").lower() != "up":
            continue
        alias = (item.get("alias") or "").strip()
        desc = (item.get("desc") or "").strip()
        if VIRTUAL_HINT.search(alias) or VIRTUAL_HINT.search(desc):
            continue
        try:
            prefix = int(item.get("prefix") or 24)
        except (TypeError, ValueError):
            prefix = 24
        try:
            metric = int(item.get("metric") or 9999)
        except (TypeError, ValueError):
            metric = 9999
        result.append(
            LanInterface(
                ip=ip,
                prefix=prefix,
                alias=alias,
                gateway=(item.get("gateway") or "").strip(),
                metric=metric,
            )
        )
    return result


def _query_psutil() -> list[LanInterface]:
    try:
        import psutil
    except ImportError:
        return []
    stats = psutil.net_if_stats()
    found: list[LanInterface] = []
    for name, addrs in psutil.net_if_addrs().items():
        if VIRTUAL_HINT.search(name):
            continue
        stat = stats.get(name)
        if stat is not None and not stat.isup:
            continue
        for addr in addrs:
            if addr.family != socket.AF_INET:
                continue
            if not _valid(addr.address):
                continue
            try:
                prefix = ipaddress.IPv4Network(
                    f"0.0.0.0/{addr.netmask}", strict=False
                ).prefixlen
            except (TypeError, ValueError):
                prefix = 24
            found.append(LanInterface(ip=addr.address, prefix=prefix, alias=name))
    found.sort(key=lambda item: (
        0 if re.search(r"(?i)(wlan|wi-fi|ethernet|以太网)", item.alias) else 1,
        item.alias,
    ))
    return found


def _fallback() -> list[LanInterface]:
    return _query_psutil()


def list_candidates() -> list[LanInterface]:
    # psutil is fast; PowerShell gives gateway/metric but is slow.
    fast = _query_psutil()
    if len(fast) == 1:
        return fast
    ranked = _query_windows()
    if ranked:
        return ranked
    return fast


class LanInfo:
    def __init__(self, ttl: float = 5.0):
        self._ttl = ttl
        self._at = 0.0
        self._current: Optional[LanInterface] = None
        self._all: list[LanInterface] = []

    def refresh(self) -> None:
        self._all = list_candidates()
        self._current = self._all[0] if self._all else None
        self._at = time.time()

    def current(self) -> Optional[LanInterface]:
        if time.time() - self._at > self._ttl:
            self.refresh()
        return self._current

    def all(self) -> list[LanInterface]:
        if time.time() - self._at > self._ttl:
            self.refresh()
        return self._all

    def is_lan_client(self, client_ip: str) -> bool:
        if not client_ip:
            return False
        if client_ip in ("127.0.0.1", "::1", "localhost"):
            return True
        current = self.current()
        if current and client_ip == current.ip:
            return True
        for item in self.all():
            if item.contains(client_ip):
                return True
        return False

    def is_local(self, client_ip: str) -> bool:
        # Only loopback is trusted without a token. The tray opens 127.0.0.1,
        # so requests coming from the machine's own LAN IP still need the token.
        return client_ip in ("127.0.0.1", "::1", "localhost")