"""会议室的 ICE 配置。默认公共 STUN，TURN 只在配置了地址时启用。"""

from __future__ import annotations

import os

from aiortc import RTCConfiguration, RTCIceServer

STUN_URLS = (
    "stun:stun.cloudflare.com:3478",
    "stun:stun.l.google.com:19302",
    "stun:stun.miwifi.com:3478",
)


def ice_servers() -> list[RTCIceServer]:
    servers = [RTCIceServer(urls=list(STUN_URLS))]
    turn = os.environ.get("TOMCHAT_TURN_URL", "").strip()
    if not turn:
        return servers
    username = os.environ.get("TOMCHAT_TURN_USER", "").strip()
    password = os.environ.get("TOMCHAT_TURN_PASS", "").strip()
    servers.append(RTCIceServer(urls=[turn], username=username or None, credential=password or None))
    return servers


def rtc_configuration() -> RTCConfiguration:
    return RTCConfiguration(iceServers=ice_servers())
