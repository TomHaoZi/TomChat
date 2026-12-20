"""会议室信令。服务器只转发加入、离开、Offer、Answer 和 ICE Candidate。"""

from __future__ import annotations

import re
import secrets
from typing import Any

ROOM_RE = re.compile(r"^[A-Z0-9]{6,8}$")
MAX_ROOM_MEMBERS = 8
SIGNAL_KINDS = frozenset({"offer", "answer", "ice"})


def new_room_id() -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(secrets.choice(alphabet) for _ in range(6))


def clean_room_id(value: object) -> str:
    room = str(value or "").strip().upper()
    if not ROOM_RE.fullmatch(room):
        raise ValueError("房间号是 6 到 8 位字母或数字")
    return room


def invite_text(room: str) -> str:
    return f"tomchat://room/{room}"


def clean_signal(msg: dict[str, Any]) -> tuple[str, str, str, dict[str, Any]]:
    room = clean_room_id(msg.get("room"))
    target = str(msg.get("to") or "")
    kind = str(msg.get("kind") or "")
    payload = msg.get("payload")
    if kind not in SIGNAL_KINDS or not isinstance(payload, dict):
        raise ValueError("信令无效")
    return room, target, kind, payload
