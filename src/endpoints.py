"""桌面客户端默认连树莓派。同一局域网优先直连，失败后再走公网穿透。"""

from __future__ import annotations

import os
import socket
from urllib.parse import urlparse

from src.discovery import known_public_urls, public_websocket_uris, remember_public_url
from src.paths import resource_path
from src.transport import uri_host_port, websocket_uri

PI_HOST = "192.168.0.8"
PI_PORT = 8765


def bundled_public_uri() -> str:
    env = os.environ.get("TOMCHAT_PUBLIC_URI", "").strip()
    if env:
        return websocket_uri(env)
    path = resource_path("packaging", "public-uri.txt")
    if path.is_file():
        text = path.read_text(encoding="utf-8-sig").strip()
        if text:
            return websocket_uri(text)
    return ""


def default_host() -> str:
    return PI_HOST


def default_port() -> int:
    return PI_PORT


def _endpoint(host: str, port: int) -> tuple[str, int]:
    uri = websocket_uri(host or PI_HOST, port)
    name, used_port = uri_host_port(uri)
    return name.lower(), used_port


def is_pi_target(host: str, port: int = PI_PORT) -> bool:
    raw = (host or "").strip()
    if not raw:
        return True
    name, used_port = _endpoint(raw, port)
    if name in {PI_HOST, "tomchat", "tomchat.local", "raspberrypi", "raspberrypi.local"} and used_port == PI_PORT:
        return True
    public = bundled_public_uri()
    if not public:
        return False
    public_host = (urlparse(public).hostname or "").lower()
    return bool(public_host) and name == public_host


def connection_uris(host: str, port: int = PI_PORT) -> list[str]:
    """返回按延迟从低到高的候选地址。用户手填的非树莓派地址不改。"""
    primary = websocket_uri(host or PI_HOST, port)
    if not is_pi_target(host, port):
        return [primary]
    ordered: list[str] = []
    lan = websocket_uri(PI_HOST, PI_PORT)
    public = bundled_public_uri()
    for uri in (lan, public, primary):
        if uri and uri not in ordered:
            ordered.append(uri)
    return ordered


def lan_reachable(timeout: float = 0.2) -> bool:
    try:
        with socket.create_connection((PI_HOST, PI_PORT), timeout=timeout):
            return True
    except OSError:
        return False


def resolve_connection_uris(host: str, port: int = PI_PORT, *, refresh: bool = False) -> list[str]:
    """登录先用本机已知地址。只有都连不上时，才上网刷新公网地址。"""
    primary = websocket_uri(host or PI_HOST, port)
    if not is_pi_target(host, port):
        return [primary]
    lan = websocket_uri(PI_HOST, PI_PORT)
    public = public_websocket_uris() if refresh else public_websocket_uris(known_public_urls())
    bundled = bundled_public_uri()
    ordered: list[str] = []
    lan_up = lan_reachable()
    sequence = [lan, *public, bundled, primary] if lan_up else [*public, bundled, lan, primary]
    for uri in sequence:
        if uri and uri not in ordered:
            ordered.append(uri)
    return ordered


def remember_connected_uri(uri: str) -> None:
    if str(uri).startswith("wss://"):
        remember_public_url(uri)
