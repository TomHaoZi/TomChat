"""会议室消息的去重和排序。

每条消息用 (senderId, seq, timestamp) 标识。同一发送者的同一序号只保留一次。
展示顺序先看时间，再看发送者和序号，避免各端因为到达先后不同而排乱。
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RoomMessage:
    sender_id: str
    seq: int
    timestamp: int
    text: str
    kind: str = "chat"

    @property
    def key(self) -> tuple[str, int, int]:
        return (self.sender_id, self.seq, self.timestamp)


class MessageLog:
    def __init__(self) -> None:
        self._seen: set[tuple[str, int]] = set()
        self.items: list[RoomMessage] = []

    def add(self, message: RoomMessage) -> bool:
        mark = (message.sender_id, message.seq)
        if mark in self._seen:
            return False
        self._seen.add(mark)
        self.items.append(message)
        self.items.sort(key=lambda item: (item.timestamp, item.sender_id, item.seq))
        return True

    def clear(self) -> None:
        self._seen.clear()
        self.items.clear()
