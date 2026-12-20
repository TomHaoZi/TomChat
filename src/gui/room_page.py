"""会议室界面：列表、聊天、成员和连接状态。正文只在成员之间直连。"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from src.gui.theme import Palette
from src.room.signaling import clean_room_id, invite_text, new_room_id

STATE_LABEL = {
    "connecting": "连接中",
    "connected": "已直连",
    "reconnecting": "重连中",
}


class RoomList(QWidget):
    createRequested = Signal(str)
    joinRequested = Signal(str)
    leaveRequested = Signal()

    def __init__(self) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 8, 16, 16)
        layout.setSpacing(8)
        hint = QLabel("会议室里的消息只在成员之间直连，服务器只转发连接信令。")
        hint.setObjectName("secondary")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.create_button = QPushButton("创建会议室")
        self.create_button.setObjectName("primary")
        self.create_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.create_button.setMinimumHeight(28)
        self.create_button.clicked.connect(self._create)
        layout.addWidget(self.create_button)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.join_field = QLineEdit()
        self.join_field.setPlaceholderText("房间号")
        self.join_field.setMinimumHeight(28)
        self.join_field.returnPressed.connect(self._join)
        join = QPushButton("加入")
        join.setObjectName("primary")
        join.setCursor(Qt.CursorShape.PointingHandCursor)
        join.setMinimumHeight(28)
        join.clicked.connect(self._join)
        row.addWidget(self.join_field, 1)
        row.addWidget(join)
        layout.addLayout(row)
        self.error = QLabel("")
        self.error.setObjectName("caption")
        self.error.setWordWrap(True)
        layout.addWidget(self.error)
        self.rooms = QListWidget()
        self.rooms.itemActivated.connect(self._open_item)
        self.rooms.itemClicked.connect(self._open_item)
        layout.addWidget(self.rooms, 1)
        self.leave_button = QPushButton("离开会议室")
        self.leave_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.leave_button.setMinimumHeight(28)
        self.leave_button.clicked.connect(self.leaveRequested.emit)
        self.leave_button.hide()

    def set_rooms(self, rooms: list[str], current: str) -> None:
        self.rooms.clear()
        for room in rooms:
            item = QListWidgetItem(room if room != current else f"{room}  ·  当前")
            item.setData(Qt.ItemDataRole.UserRole, room)
            self.rooms.addItem(item)
        self.leave_button.setVisible(bool(current))

    def show_error(self, text: str) -> None:
        self.error.setText(text)

    def _create(self) -> None:
        self.error.setText("")
        self.createRequested.emit(new_room_id())

    def _join(self) -> None:
        raw = self.join_field.text().strip()
        if raw.startswith("tomchat://room/"):
            raw = raw.rsplit("/", 1)[-1]
        try:
            room = clean_room_id(raw)
        except ValueError as exc:
            self.error.setText(str(exc))
            return
        self.error.setText("")
        self.joinRequested.emit(room)

    def _open_item(self, item: QListWidgetItem) -> None:
        room = str(item.data(Qt.ItemDataRole.UserRole) or "")
        if room:
            self.joinRequested.emit(room)


class RoomBoard(QWidget):
    sendRequested = Signal(str)
    typingChanged = Signal(bool)
    leaveRequested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("chat")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._palette: Palette | None = None
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        main = QWidget()
        column = QVBoxLayout(main)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        header = QWidget()
        header.setObjectName("header")
        header.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        header.setFixedHeight(56)
        head = QHBoxLayout(header)
        head.setContentsMargins(16, 8, 16, 8)
        titles = QVBoxLayout()
        titles.setSpacing(0)
        self.title = QLabel("会议室")
        self.title.setObjectName("title")
        self.invite = QLabel("")
        self.invite.setObjectName("caption")
        self.invite.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        titles.addWidget(self.title)
        titles.addWidget(self.invite)
        head.addLayout(titles, 1)
        self.leave = QPushButton("离开")
        self.leave.setCursor(Qt.CursorShape.PointingHandCursor)
        self.leave.setMinimumHeight(28)
        self.leave.clicked.connect(self.leaveRequested.emit)
        head.addWidget(self.leave)
        column.addWidget(header)
        self.typing = QLabel("")
        self.typing.setObjectName("caption")
        self.typing.setContentsMargins(16, 4, 16, 0)
        column.addWidget(self.typing)
        self.messages = QTextEdit()
        self.messages.setReadOnly(True)
        column.addWidget(self.messages, 1)
        composer = QWidget()
        composer.setObjectName("composer")
        composer.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        entry = QHBoxLayout(composer)
        entry.setContentsMargins(16, 8, 16, 12)
        entry.setSpacing(8)
        self.composer = QLineEdit()
        self.composer.setPlaceholderText("消息")
        self.composer.setMinimumHeight(28)
        self.composer.returnPressed.connect(self._send)
        self.composer.textChanged.connect(lambda text: self.typingChanged.emit(bool(text.strip())))
        send = QPushButton("发送")
        send.setObjectName("primary")
        send.setCursor(Qt.CursorShape.PointingHandCursor)
        send.setMinimumHeight(28)
        send.clicked.connect(self._send)
        entry.addWidget(self.composer, 1)
        entry.addWidget(send)
        column.addWidget(composer)
        root.addWidget(main, 1)

        self.members = QWidget()
        self.members.setObjectName("sidebar")
        self.members.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.members.setFixedWidth(220)
        side = QVBoxLayout(self.members)
        side.setContentsMargins(16, 16, 16, 16)
        side.setSpacing(8)
        label = QLabel("成员")
        label.setObjectName("name")
        side.addWidget(label)
        self.member_list = QListWidget()
        side.addWidget(self.member_list, 1)
        root.addWidget(self.members)
        self.show_empty()

    def apply_palette(self, palette: Palette) -> None:
        self._palette = palette
        self.messages.setStyleSheet(
            f"QTextEdit {{ background:{palette.bg_chat}; color:{palette.text}; border:none; padding:12px; }}"
        )

    def show_empty(self) -> None:
        self.title.setText("会议室")
        self.invite.setText("创建或加入一间会议室")
        self.typing.setText("")
        self.messages.setPlainText("消息不会经过服务器。")
        self.member_list.clear()
        self.composer.setEnabled(False)

    def render(self, view: dict[str, Any], username: str) -> None:
        room = str(view.get("room") or "")
        if not room:
            self.show_empty()
            return
        self.composer.setEnabled(True)
        self.title.setText(f"会议室 {room}")
        self.invite.setText(str(view.get("invite") or invite_text(room)))
        typing = [name for name in view.get("typing") or [] if name != username]
        self.typing.setText("、".join(typing) + " 正在输入" if typing else "")
        lines = []
        for item in view.get("messages") or []:
            kind = str(item.get("kind") or "chat")
            text = str(item.get("text") or "")
            sender = str(item.get("senderId") or "")
            if kind == "note":
                lines.append(text)
            else:
                who = "我" if sender == username else sender
                lines.append(f"{who}：{text}")
        self.messages.setPlainText("\n".join(lines) if lines else "还没有消息")
        links = {str(item.get("name")): item for item in view.get("links") or []}
        self.member_list.clear()
        for name in view.get("members") or []:
            if name == username:
                self.member_list.addItem(f"{name}  ·  我")
                continue
            link = links.get(str(name)) or {}
            state = STATE_LABEL.get(str(link.get("state") or ""), "连接中")
            rtt = link.get("rtt_ms")
            delay = f"  {int(rtt)} ms" if isinstance(rtt, int) else ""
            self.member_list.addItem(f"{name}  ·  {state}{delay}")

    def _send(self) -> None:
        text = self.composer.text().strip()
        if not text:
            return
        self.composer.clear()
        self.typingChanged.emit(False)
        self.sendRequested.emit(text)
