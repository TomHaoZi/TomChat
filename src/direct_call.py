"""通话媒体的用户直连。

信令仍走原来的加密信封。接通后的声音和画面走 UDP：
先收集本机地址和 STUN 映射，再互相打洞。打洞成功后媒体不再经过服务器。
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import os
import socket
import struct
import time
from collections.abc import Callable

PUNCH_MAGIC = b"ECP1"
MEDIA_MAGIC = b"ECM1"
STUN_SERVERS = (
    ("stun.miwifi.com", 3478),
    ("stun.cloudflare.com", 3478),
    ("stun.l.google.com", 19302),
)
DIRECT_WAIT = 0.35
# 这么久没收到对方的包，就当直连断了，改回服务器转发，同时继续打洞。
DIRECT_ALIVE = 2.0
SOCKET_BUFFER = 1 << 20
_PROXY_TUN_NET = ipaddress.ip_network("198.18.0.0/15")


def local_ipv4() -> list[str]:
    found: list[str] = ["127.0.0.1"]
    try:
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            probe.connect(("8.8.8.8", 80))
            found.append(probe.getsockname()[0])
        finally:
            probe.close()
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            found.append(info[4][0])
    except OSError:
        pass
    ordered: list[str] = []
    for ip in found:
        if ip and ip not in ordered and not ip.startswith("0.") and not _proxy_tun(ip):
            ordered.append(ip)
    return ordered


def _proxy_tun(ip: str) -> bool:
    """Clash/Surge 等 TUN 代理占用 198.18.0.0/15，对方连不到这个地址。"""
    try:
        return ipaddress.ip_address(ip) in _PROXY_TUN_NET
    except ValueError:
        return False


def _stun_once(sock: socket.socket, host: str, port: int, timeout: float) -> str:
    tid = os.urandom(12)
    packet = struct.pack("!HHI", 0x0001, 0, 0x2112A442) + tid
    sock.settimeout(timeout)
    sock.sendto(packet, (host, port))
    data, _addr = sock.recvfrom(2048)
    if len(data) < 20 or data[8:20] != tid:
        return ""
    pos = 20
    while pos + 4 <= len(data):
        kind, length = struct.unpack("!HH", data[pos : pos + 4])
        pos += 4
        value = data[pos : pos + length]
        pos += (length + 3) & ~3
        if kind != 0x0020 or len(value) < 8 or value[1] != 0x01:
            continue
        port_x = struct.unpack("!H", value[2:4])[0] ^ 0x2112
        ip_x = struct.unpack("!I", value[4:8])[0] ^ 0x2112A442
        ip = socket.inet_ntoa(struct.pack("!I", ip_x))
        return f"{ip}:{port_x}"
    return ""


def stun_request(tid: bytes) -> bytes:
    return struct.pack("!HHI", 0x0001, 0, 0x2112A442) + tid


def parse_stun_mapped(data: bytes, tid: bytes) -> str:
    if len(data) < 20 or data[8:20] != tid:
        return ""
    pos = 20
    while pos + 4 <= len(data):
        kind, length = struct.unpack("!HH", data[pos : pos + 4])
        pos += 4
        value = data[pos : pos + length]
        pos += (length + 3) & ~3
        if kind != 0x0020 or len(value) < 8 or value[1] != 0x01:
            continue
        port_x = struct.unpack("!H", value[2:4])[0] ^ 0x2112
        ip_x = struct.unpack("!I", value[4:8])[0] ^ 0x2112A442
        ip = socket.inet_ntoa(struct.pack("!I", ip_x))
        return f"{ip}:{port_x}"
    return ""


def stun_mapped(sock: socket.socket, timeout: float = 0.2) -> str:
    for host, port in STUN_SERVERS:
        try:
            mapped = _stun_once(sock, host, port, timeout)
        except OSError:
            mapped = ""
        if mapped:
            sock.settimeout(None)
            sock.setblocking(False)
            return mapped
    try:
        sock.settimeout(None)
        sock.setblocking(False)
    except OSError:
        pass
    return ""


def parse_candidate(token: str) -> tuple[str, int] | None:
    if token.count(":") != 1:
        return None
    host, port_text = token.split(":")
    if not port_text.isdigit():
        return None
    port = int(port_text)
    if not host or not 1 <= port <= 65535:
        return None
    return host, port


class DirectCall:
    """一条通话一条 UDP 套接字。

    打洞包里带一个"我听得到你"的标记。只有双方都确认听得到对方，
    才算直连可用；否则一边直发、一边收不到，就成了单向通话。
    """

    def __init__(self, key: bytes, call_id: bytes, on_media: Callable[[bytes], None]) -> None:
        self.key = key
        self.call_id = call_id
        self.on_media = on_media
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        for option in (socket.SO_RCVBUF, socket.SO_SNDBUF):
            try:
                self.sock.setsockopt(socket.SOL_SOCKET, option, SOCKET_BUFFER)
            except OSError:
                pass
        self.sock.bind(("0.0.0.0", 0))
        self.sock.setblocking(False)
        self.peer: tuple[str, int] | None = None
        self.targets: list[tuple[str, int]] = []
        self.opened = time.time()
        self.mapped = ""
        self._stun_tid = b""
        self.on_mapped: Callable[[str], None] | None = None
        self.last_heard = 0.0
        self.peer_hears_us = 0.0

    @property
    def port(self) -> int:
        return int(self.sock.getsockname()[1])

    def hears_peer(self, now: float | None = None) -> bool:
        current = time.monotonic() if now is None else now
        return self.peer is not None and current - self.last_heard < DIRECT_ALIVE

    @property
    def ready(self) -> bool:
        now = time.monotonic()
        return self.hears_peer(now) and now - self.peer_hears_us < DIRECT_ALIVE

    def local_candidates(self) -> list[str]:
        port = self.port
        return [f"{ip}:{port}" for ip in local_ipv4()]

    def add_mapped(self, mapped: str) -> list[str]:
        found = self.local_candidates()
        if mapped and mapped not in found:
            found.append(mapped)
        return found

    def set_targets(self, candidates: list[str]) -> None:
        targets: list[tuple[str, int]] = []
        for token in candidates:
            parsed = parse_candidate(token)
            if parsed is not None and parsed not in targets:
                targets.append(parsed)
        self.targets = targets

    def begin_stun(self) -> None:
        """同时问几个 STUN，不堵住打洞。映射端口必须来自这条通话套接字。"""
        if os.environ.get("TOMCHAT_DISABLE_STUN") == "1":
            return
        self._stun_tid = os.urandom(12)
        packet = stun_request(self._stun_tid)
        for host, port in STUN_SERVERS:
            try:
                self.sock.sendto(packet, (host, port))
            except OSError:
                continue

    def punch(self) -> None:
        packet = self._punch_packet()
        destinations = list(self.targets)
        if self.peer is not None and self.peer not in destinations:
            destinations.append(self.peer)
        for target in destinations:
            try:
                self.sock.sendto(packet, target)
            except OSError:
                continue

    def send_media(self, payload: bytes) -> bool:
        if self.peer is None:
            return False
        packet = MEDIA_MAGIC + self.call_id + payload
        try:
            self.sock.sendto(packet, self.peer)
        except OSError:
            return False
        return True

    def fileno(self) -> int:
        return self.sock.fileno()

    def drain(self) -> None:
        while True:
            try:
                data, addr = self.sock.recvfrom(2048)
            except BlockingIOError:
                return
            except OSError:
                return
            self._accept(data, addr)

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass

    def _punch_mac(self, flag: int) -> bytes:
        return hmac.new(
            self.key, PUNCH_MAGIC + self.call_id + bytes([flag]), hashlib.sha256
        ).digest()[:16]

    def _punch_packet(self) -> bytes:
        flag = 1 if self.hears_peer() else 0
        return PUNCH_MAGIC + self.call_id + bytes([flag]) + self._punch_mac(flag)

    def _accept(self, data: bytes, addr: tuple[str, int]) -> None:
        if self._stun_tid and not self.mapped:
            mapped = parse_stun_mapped(data, self._stun_tid)
            if mapped:
                self.mapped = mapped
                callback = self.on_mapped
                if callback is not None:
                    callback(mapped)
                return
        now = time.monotonic()
        source = (addr[0], int(addr[1]))
        if data.startswith(PUNCH_MAGIC) and len(data) == 4 + 16 + 1 + 16:
            call_id = data[4:20]
            flag = data[20]
            if call_id != self.call_id or flag not in (0, 1):
                return
            if not hmac.compare_digest(data[21:], self._punch_mac(flag)):
                return
            if self.peer is None or source == self.peer or not self.hears_peer(now):
                self.peer = source
            if source != self.peer:
                return
            self.last_heard = now
            if flag:
                self.peer_hears_us = now
            try:
                self.sock.sendto(self._punch_packet(), self.peer)
            except OSError:
                pass
            return
        if not data.startswith(MEDIA_MAGIC) or len(data) < 4 + 16 + 16:
            return
        if data[4:20] != self.call_id:
            return
        if self.peer is not None and source == self.peer:
            self.last_heard = now
        self.on_media(data[20:])
