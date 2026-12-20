"""低时延 WebSocket 传输：关压缩、关 Nagle、关代理，并拼出局域网/穿透地址。"""

from __future__ import annotations

import inspect
import ipaddress
import socket
from typing import Any
from urllib.parse import urlparse

from src.protocol import MAX_WS_MESSAGE

PING_INTERVAL = 20
PING_TIMEOUT = 20
OPEN_TIMEOUT = 4
CLOSE_TIMEOUT = 5
WRITE_LIMIT = 1024 * 1024
MAX_QUEUE = 32


def _is_ipv6_literal(value: str) -> bool:
    try:
        ipaddress.IPv6Address(value)
    except ValueError:
        return False
    return True


def websocket_uri(host: str, port: int = 8765) -> str:
    """把登录框里的主机、完整 URL 或穿透域名收成 ws/wss 地址。"""
    raw = (host or "").strip()
    if not raw:
        raw = "127.0.0.1"
    lowered = raw.lower()
    if lowered.startswith("https://"):
        raw = "wss://" + raw[8:]
        lowered = raw.lower()
    elif lowered.startswith("http://"):
        raw = "ws://" + raw[7:]
        lowered = raw.lower()
    if lowered.startswith("ws://") or lowered.startswith("wss://"):
        return raw.rstrip("/")

    explicit_port: int | None = None
    hostname = raw
    if raw.startswith("["):
        end = raw.find("]")
        if end != -1:
            hostname = raw[: end + 1]
            rest = raw[end + 1 :]
            if rest.startswith(":") and rest[1:].isdigit():
                explicit_port = int(rest[1:])
    elif _is_ipv6_literal(raw):
        hostname = f"[{raw}]"
    elif raw.count(":") == 1:
        maybe_host, maybe_port = raw.rsplit(":", 1)
        if maybe_port.isdigit():
            hostname = maybe_host
            explicit_port = int(maybe_port)

    use_port = explicit_port if explicit_port is not None else int(port)
    name = hostname.strip("[]").lower()
    tunnel_host = name.endswith(
        (
            ".trycloudflare.com",
            ".cfargotunnel.com",
            ".lhr.life",
            ".localhost.run",
            ".serveo.net",
            ".tunnl.gg",
        )
    )
    if tunnel_host and explicit_port is None and use_port in {80, 443, 8765}:
        return f"wss://{hostname}"
    if use_port == 443:
        return f"wss://{hostname}"
    if use_port == 80:
        return f"ws://{hostname}"
    scheme = "wss" if tunnel_host else "ws"
    return f"{scheme}://{hostname}:{use_port}"


def tune_tcp(ws: Any) -> None:
    """关掉 Nagle，让小信封和 40ms 通话帧立刻发出去。"""
    sock = None
    transport = getattr(ws, "transport", None)
    if transport is not None:
        sock = transport.get_extra_info("socket")
    if sock is None:
        sock = getattr(ws, "socket", None)
    if sock is None:
        return
    try:
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    except OSError:
        return
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
    except OSError:
        return


def serve_kwargs() -> dict[str, Any]:
    return {
        "max_size": MAX_WS_MESSAGE,
        "compression": None,
        "ping_interval": PING_INTERVAL,
        "ping_timeout": PING_TIMEOUT,
        "close_timeout": CLOSE_TIMEOUT,
        "open_timeout": OPEN_TIMEOUT,
        "write_limit": WRITE_LIMIT,
        "max_queue": MAX_QUEUE,
    }


def connect_kwargs() -> dict[str, Any]:
    kwargs: dict[str, Any] = {
        # 好友列表和群状态等聚合响应可能超过单个请求的 64 KiB。
        "max_size": 8 * 1024 * 1024 + MAX_WS_MESSAGE,
        "compression": None,
        "ping_interval": PING_INTERVAL,
        "ping_timeout": PING_TIMEOUT,
        "close_timeout": CLOSE_TIMEOUT,
        "open_timeout": OPEN_TIMEOUT,
        "write_limit": WRITE_LIMIT,
        "max_queue": MAX_QUEUE,
    }
    try:
        import websockets

        if "proxy" in inspect.signature(websockets.connect).parameters:
            kwargs["proxy"] = None
    except Exception:
        pass
    return kwargs


def uri_host_port(uri: str) -> tuple[str, int]:
    parsed = urlparse(uri)
    host = parsed.hostname or "127.0.0.1"
    if parsed.port:
        return host, parsed.port
    if parsed.scheme == "wss":
        return host, 443
    return host, 80
