"""物理网卡。

开着 Clash/Surge 这类 TUN 代理时，直连用的 UDP 会被吸进代理：
STUN 看到的是代理出口地址，打洞必然失败，就算通了也要绕道代理。
把直连套接字钉在物理网卡上（macOS 的 IP_BOUND_IF），就能绕开代理。
"""

from __future__ import annotations

import ctypes
import ctypes.util
import ipaddress
import socket
import sys

IP_BOUND_IF = 25
_IFF_UP = 0x1
_IFF_LOOPBACK = 0x8
_SKIP_PREFIXES = ("lo", "utun", "gif", "stf", "awdl", "llw", "anpi", "ap", "tun", "tap", "ipsec", "ppp")
_PROXY_TUN_NET = ipaddress.ip_network("198.18.0.0/15")


def proxy_tun(ip: str) -> bool:
    """Clash/Surge 等 TUN 代理占用 198.18.0.0/15，对方连不到这个地址。"""
    try:
        return ipaddress.ip_address(ip) in _PROXY_TUN_NET
    except ValueError:
        return False


class _SockAddr(ctypes.Structure):
    _fields_ = [("sa_len", ctypes.c_uint8), ("sa_family", ctypes.c_uint8), ("sa_data", ctypes.c_uint8 * 14)]


class _IfAddrs(ctypes.Structure):
    pass


_IfAddrs._fields_ = [
    ("ifa_next", ctypes.POINTER(_IfAddrs)),
    ("ifa_name", ctypes.c_char_p),
    ("ifa_flags", ctypes.c_uint),
    ("ifa_addr", ctypes.POINTER(_SockAddr)),
    ("ifa_netmask", ctypes.c_void_p),
    ("ifa_dstaddr", ctypes.c_void_p),
    ("ifa_data", ctypes.c_void_p),
]


def physical_interfaces() -> list[tuple[str, str]]:
    """[(网卡名, IPv4)]，以太网/Wi-Fi 排前面。只在 macOS 上能列出来。"""
    if sys.platform != "darwin":
        return []
    try:
        libc = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)
        head = ctypes.POINTER(_IfAddrs)()
        if libc.getifaddrs(ctypes.byref(head)) != 0:
            return []
    except Exception:
        return []
    found: list[tuple[str, str]] = []
    try:
        node = head
        while node:
            item = node.contents
            node = item.ifa_next
            addr = item.ifa_addr
            if not addr or addr.contents.sa_family != socket.AF_INET:
                continue
            if not item.ifa_flags & _IFF_UP or item.ifa_flags & _IFF_LOOPBACK:
                continue
            name = (item.ifa_name or b"").decode(errors="replace")
            if not name or name.startswith(_SKIP_PREFIXES):
                continue
            ip = socket.inet_ntoa(bytes(addr.contents.sa_data[2:6]))
            parsed = ipaddress.ip_address(ip)
            if parsed.is_link_local or parsed.is_loopback or proxy_tun(ip):
                continue
            found.append((name, ip))
    finally:
        libc.freeifaddrs(head)
    found.sort(key=lambda pair: (not pair[0].startswith("en"), pair[0]))
    return found


def physical_ipv4() -> list[str]:
    return [ip for _name, ip in physical_interfaces()]


IPV6_BOUND_IF = 125
_V6_PROBES = ("2400:3200::1", "2001:4860:4860::8888")


def global_ipv6() -> list[str]:
    """本机的公网 IPv6。国内宽带和手机大多有，不用穿 NAT 就能直连。

    对公网地址 connect 一下 UDP 套接字不会发包，只让系统选出源地址。
    """
    found: list[str] = []
    for probe in _V6_PROBES:
        try:
            sock = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
        except OSError:
            return found
        try:
            bind_physical(sock)
            sock.connect((probe, 53))
            ip = sock.getsockname()[0].split("%")[0]
        except OSError:
            continue
        finally:
            sock.close()
        try:
            parsed = ipaddress.IPv6Address(ip)
        except ValueError:
            continue
        if parsed.is_global and parsed.ipv4_mapped is None and ip not in found:
            found.append(ip)
    return found


def bind_physical(sock: socket.socket) -> bool:
    """让套接字只走物理网卡。做不到就原样返回 False，不影响正常使用。"""
    if sys.platform != "darwin":
        return False
    interfaces = physical_interfaces()
    if not interfaces:
        return False
    try:
        index = socket.if_nametoindex(interfaces[0][0])
        if sock.family == socket.AF_INET6:
            sock.setsockopt(socket.IPPROTO_IPV6, IPV6_BOUND_IF, index)
        else:
            sock.setsockopt(socket.IPPROTO_IP, IP_BOUND_IF, index)
        return True
    except OSError:
        return False
