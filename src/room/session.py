"""一间会议室的会话。正文只走成员直连，不交给服务器。"""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from typing import Any

from src.room.mesh import RoomMesh
from src.room.messages import MessageLog, RoomMessage
from src.room.signaling import clean_room_id, invite_text

Request = Callable[..., Awaitable[dict[str, Any]]]
Notify = Callable[[dict[str, Any]], None]


class RoomSession:
    def __init__(self, username: str, request: Request, notify: Notify) -> None:
        self.username = username
        self.request = request
        self.notify = notify
        self.room = ""
        self.members: list[str] = []
        self.log = MessageLog()
        self.typing: dict[str, float] = {}
        self.seq = 0
        self.mesh = RoomMesh(username, self._send_signal, self._on_data, self._emit)

    def view(self) -> dict[str, Any]:
        now = time.time()
        typing = sorted(name for name, until in self.typing.items() if until > now)
        return {
            "room": self.room,
            "invite": invite_text(self.room) if self.room else "",
            "members": list(self.members),
            "links": self.mesh.snapshot(),
            "typing": typing,
            "messages": [
                {
                    "senderId": item.sender_id,
                    "seq": item.seq,
                    "timestamp": item.timestamp,
                    "text": item.text,
                    "kind": item.kind,
                }
                for item in self.log.items
            ],
        }

    async def create(self, room: str) -> dict[str, Any]:
        return await self._enter("room_create", room)

    async def join(self, room: str) -> dict[str, Any]:
        return await self._enter("room_join", room)

    async def leave(self) -> None:
        room = self.room
        self.room = ""
        self.members = []
        self.log.clear()
        self.typing.clear()
        await self.mesh.close()
        if room:
            try:
                await self.request({"type": "room_leave", "room": room}, "room_ok")
            except Exception:
                pass
        self._emit()

    async def send_text(self, text: str) -> None:
        body = text.strip()
        if not body or not self.room:
            return
        self.seq += 1
        message = RoomMessage(self.username, self.seq, int(time.time() * 1000), body)
        self.log.add(message)
        self._emit()
        await self.mesh.send(
            {
                "t": "chat",
                "senderId": message.sender_id,
                "seq": message.seq,
                "timestamp": message.timestamp,
                "text": message.text,
            }
        )

    async def set_typing(self, active: bool) -> None:
        if not self.room:
            return
        await self.mesh.send({"t": "typing", "senderId": self.username, "on": bool(active)})

    async def handle_server(self, msg: dict[str, Any]) -> None:
        kind = msg.get("type")
        if kind == "room_peer":
            room = str(msg.get("room") or "")
            if room != self.room:
                return
            members = [str(name) for name in msg.get("members") or [] if isinstance(name, str)]
            joined = str(msg.get("joined") or "")
            left = str(msg.get("left") or "")
            self.members = members
            if joined and joined != self.username:
                self._note(f"{joined} 加入了会议室")
            if left:
                self._note(f"{left} 离开了会议室")
                self.typing.pop(left, None)
            await self.mesh.sync_members(members)
            self._emit()
            return
        if kind == "room_signal":
            if str(msg.get("room") or "") != self.room:
                return
            sender = str(msg.get("from") or "")
            signal_kind = str(msg.get("kind") or "")
            payload = msg.get("payload")
            if sender and isinstance(payload, dict):
                await self.mesh.handle_signal(sender, signal_kind, payload)

    async def _enter(self, kind: str, room: str) -> dict[str, Any]:
        room_id = clean_room_id(room)
        if self.room and self.room != room_id:
            await self.leave()
        # 先记下房间号。加入成功的成员通知可能比 room_ok 先到。
        self.room = room_id
        try:
            result = await self.request({"type": kind, "room": room_id}, "room_ok")
        except Exception:
            self.room = ""
            raise
        self.members = [str(name) for name in result.get("members") or []]
        self.log.clear()
        self.seq = 0
        await self.mesh.sync_members(self.members)
        self._emit()
        return self.view()

    async def _send_signal(self, peer: str, kind: str, payload: dict[str, Any]) -> None:
        if not self.room:
            return
        await self.request(
            {
                "type": "room_signal",
                "room": self.room,
                "to": peer,
                "kind": kind,
                "payload": payload,
            },
            "room_ok",
        )

    def _on_data(self, peer: str, payload: dict[str, Any]) -> None:
        kind = payload.get("t")
        if kind == "typing":
            if payload.get("on"):
                self.typing[peer] = time.time() + 3
            else:
                self.typing.pop(peer, None)
            self._emit()
            return
        if kind != "chat":
            return
        try:
            seq = int(payload.get("seq"))
            timestamp = int(payload.get("timestamp"))
        except (TypeError, ValueError):
            return
        sender = str(payload.get("senderId") or "")
        text = str(payload.get("text") or "")
        if sender != peer or not text or seq < 1:
            return
        if self.log.add(RoomMessage(sender, seq, timestamp, text)):
            self._emit()

    def _note(self, text: str) -> None:
        self.seq += 1
        self.log.add(RoomMessage("系统", self.seq, int(time.time() * 1000), text, "note"))

    def _emit(self) -> None:
        self.notify(self.view())
