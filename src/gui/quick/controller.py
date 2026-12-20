"""主界面的全部状态和规则。QML 只负责画，这里负责"该显示什么、点了做什么"。"""

from __future__ import annotations

import json
import tempfile
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from PySide6.QtCore import Property, QObject, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QGuiApplication, QImage, QImageReader

from src.attachments import FILE_LIMIT_LABEL, MAX_FILE_BYTES, format_size, guess_mime, media_kind
from src.call import call_note_preview, decode_call_note
from src.protocol import validate_group_name
from src.gui.logic import (
    ChatItem,
    classify_row,
    day_label,
    decode_reply,
    encode_reply,
    finalize_groups,
    hidden_key,
    list_clock,
    message_clock,
    security_hint,
)
from src.gui.quick.audio import VoicePlayer, VoiceRecorder
from src.gui.quick.images import TomImages, avatar_color, avatar_text
from src.gui.quick.message_actions import MessageActions
from src.gui.quick.models import DictListModel
from src.protocol import MAX_GROUP_MEMBERS, ProtocolError
from src.voice import MIN_VOICE_MS, duration_ms, format_duration, peaks_from_pcm, pcm_to_wav

CONV_ROLES = [
    "title",
    "preview",
    "clock",
    "unread",
    "pinned",
    "muted",
    "kind",
    "online",
    "secret",
    "avatarColor",
    "avatarText",
    "avatarImage",
]

MESSAGE_ROLES = [
    "kind",
    "sender",
    "senderName",
    "mine",
    "body",
    "clock",
    "historyTime",
    "state",
    "showAvatar",
    "showName",
    "replyAuthor",
    "replyText",
    "hint",
    "media",
    "fileName",
    "fileSize",
    "fileExt",
    "imageUrl",
    "imageWidth",
    "imageHeight",
    "progress",
    "durationMs",
    "durationText",
    "peaks",
    "playing",
    "playRatio",
    "canSave",
    "encrypted",
    "avatarColor",
    "avatarText",
    "avatarImage",
]

EMOJIS = [
    "😀", "😁", "😂", "🤣", "😊", "😍", "😘", "😎", "🤔", "😴",
    "😭", "😡", "😱", "🥳", "😅", "🙃", "😉", "😇", "🤗", "🤫",
    "👍", "👎", "👏", "🙏", "💪", "👌", "✌️", "🤝", "👋", "🫡",
    "❤️", "💔", "🔥", "🎉", "🌹", "☕", "🍻", "🎂", "⭐", "✅",
]

FILE_COLORS = {
    "pdf": "#E5453B",
    "doc": "#2F7BEF",
    "docx": "#2F7BEF",
    "xls": "#1FA55B",
    "xlsx": "#1FA55B",
    "csv": "#1FA55B",
    "ppt": "#F0743A",
    "pptx": "#F0743A",
    "zip": "#8C67E8",
    "rar": "#8C67E8",
    "7z": "#8C67E8",
    "txt": "#7E8C9A",
    "md": "#7E8C9A",
    "mp3": "#F29E0C",
    "wav": "#F29E0C",
    "mp4": "#5D6BF0",
    "mov": "#5D6BF0",
}


def _load_set(raw: object) -> set[str]:
    if not raw:
        return set()
    try:
        value = json.loads(str(raw))
    except json.JSONDecodeError:
        return set()
    return {str(item) for item in value} if isinstance(value, list) else set()


def file_color(name: str) -> str:
    ext = Path(name or "").suffix.lower().lstrip(".")
    return FILE_COLORS.get(ext, "#7E8C9A")


class ChatController(QObject):
    toast = Signal(str, bool)
    stateChanged = Signal()
    headerChanged = Signal()
    socialChanged = Signal()
    composeChanged = Signal()
    callChanged = Signal()
    callFrame = Signal(str, int)
    updateChanged = Signal()
    roomChanged = Signal()
    imageReady = Signal(str, str)
    videoReady = Signal(str, str, str)
    fingerprintReady = Signal(str, str)
    scrollToEnd = Signal(bool)
    newBelow = Signal(int)
    updateChecked = Signal(object, str, bool)
    updateProgress = Signal(str)
    updateFinished = Signal(str)
    pickRequested = Signal(str)

    def __init__(self, worker, snapshot: dict, images: TomImages, parent=None) -> None:
        super().__init__(parent)
        self.worker = worker
        self.images = images
        self.data: dict[str, Any] = dict(snapshot or {})
        self.username = str(self.data.get("username") or "")
        self.conversations = DictListModel(CONV_ROLES, self)
        self.messages = DictListModel(MESSAGE_ROLES, self)
        self._items: list[ChatItem] = []
        self._current = ""
        self._page = 0
        self._connected = bool(self.data.get("connected", True))
        self._banner = ""
        self._banner_mode = "hidden"
        self.unread: dict[str, int] = {
            str(k): int(v) for k, v in (self.data.get("unread") or {}).items()
        }
        self._pins = _load_set(self.data.get("pins"))
        self._mutes = _load_set(self.data.get("mutes"))
        self._hidden = _load_set(self.data.get("hidden"))
        self._hidden_chats = _load_set(self.data.get("hidden_chats"))
        self._search = ""
        self._search_mode = False
        self._history_hits: list[dict] = []
        self._group_hits: list[dict] = []
        self._friend_results: list[dict] = []
        self._contact_query = ""
        self._contact_pick = ""
        self._staged: dict[str, Any] | None = None
        self._reply: dict[str, str] = {}
        self._draft = ""
        self._typing_peer = ""
        self._pending_new = 0
        self._room_view: dict[str, Any] = {}
        self._room_ids = [r for r in str(self.data.get("rooms") or "").split(",") if r]
        self._room_error = ""
        self._update_busy = False
        self._update_error = False
        self._update_status = ""
        self._pending_update: dict | None = None
        self._opening_video = False
        # 录音
        self.recorder = VoiceRecorder()
        self.recorder.started.connect(self._on_record_started)
        self.recorder.failed.connect(self._on_record_failed)
        self.recorder.limitReached.connect(lambda: self.finishRecording(True))
        self._recording = False
        self._record_timer = QTimer(self)
        self._record_timer.setInterval(100)
        self._record_timer.timeout.connect(self.composeChanged.emit)
        # 播放
        self.player = VoicePlayer()
        self.player.progress.connect(self._on_play_progress)
        self.player.finished.connect(self._on_play_finished)
        self.player.failed.connect(lambda text: self.toast.emit(text, True))
        self._voice_loading = ""
        # 通话
        from src.gui.call_audio import CallCapture, CallPlayback
        from src.gui.call_screen import CallScreen
        from src.gui.call_video import CallCamera

        self._call: dict[str, Any] = {"phase": "idle"}
        self._call_capture = CallCapture()
        self._call_playback = CallPlayback()
        self._call_camera = CallCamera()
        self._call_screen = CallScreen()
        self._muted = False
        self._camera_off = False
        self._camera_note = ""
        self._camera_watch = QTimer(self)
        self._camera_watch.setSingleShot(True)
        self._camera_watch.setInterval(5000)
        self._camera_watch.timeout.connect(self._check_camera_frames)
        self._camera_frames_at_start = 0
        self._remote_frames = 0
        self._local_frames = 0
        self._remote_share = False
        self._remote_at = 0.0
        self._share_timer = QTimer(self)
        self._share_timer.setInterval(500)
        self._share_timer.timeout.connect(self._check_remote_share)
        self._clock_timer = QTimer(self)
        self._clock_timer.setInterval(1000)
        self._clock_timer.timeout.connect(self.callChanged.emit)
        self.updateChecked.connect(self._show_update_result)
        self.updateProgress.connect(self._show_update_progress)
        self.updateFinished.connect(self._finish_update)
        self._wire(worker)
        self._actions = MessageActions(self)
        conv = str(self.data.get("current_conv") or "")
        self._rebuild_conversations()
        if conv and conv.startswith(("dm:", "group:")):
            QTimer.singleShot(0, lambda: self.openConversation(conv))

    # ------------------------------------------------------------ 接线
    def _wire(self, worker) -> None:
        worker.snapshot.connect(self.on_snapshot)
        worker.incoming.connect(self.on_incoming)
        worker.historyReady.connect(self.on_history)
        worker.searchReady.connect(self.on_search_results)
        worker.messageState.connect(self.on_message_state)
        worker.fileProgress.connect(self.on_file_progress)
        worker.actionResult.connect(self.on_action_result)
        worker.connectionChanged.connect(self.on_connection)
        worker.callState.connect(self.on_call_state)
        worker.callAudio.connect(self.on_call_audio)
        worker.callVideo.connect(self.on_call_video)
        worker.roomState.connect(self.on_room_state)

    # ------------------------------------------------------------ 属性
    @Property(QObject, constant=True)
    def actions(self):
        return self._actions

    def _get_conversations(self):
        return self.conversations

    def _get_messages(self):
        return self.messages

    conversationModel = Property(QObject, _get_conversations, constant=True)
    messageModel = Property(QObject, _get_messages, constant=True)

    @Property(str, constant=True)
    def me(self) -> str:
        return self.username

    @Property(str, notify=stateChanged)
    def myName(self) -> str:
        profile = self.data.get("profile") or {}
        return str(profile.get("display_name") or self.username)

    @Property("QVariantMap", notify=stateChanged)
    def myAvatar(self) -> dict:
        profile = self.data.get("profile") or {}
        return self._avatar(self.username, str(profile.get("avatar") or ""))

    @Property("QVariantMap", notify=stateChanged)
    def profile(self) -> dict:
        return dict(self.data.get("profile") or {})

    @Property("QVariantMap", notify=stateChanged)
    def privacy(self) -> dict:
        return dict(self.data.get("privacy") or {})

    @Property(int, notify=stateChanged)
    def page(self) -> int:
        return self._page

    @Property(str, notify=stateChanged)
    def currentConv(self) -> str:
        return self._current

    @Property(bool, notify=stateChanged)
    def connected(self) -> bool:
        return self._connected

    @Property(str, notify=stateChanged)
    def bannerText(self) -> str:
        return self._banner

    @Property(str, notify=stateChanged)
    def bannerMode(self) -> str:
        return self._banner_mode

    @Property(int, notify=stateChanged)
    def unreadTotal(self) -> int:
        return sum(v for k, v in self.unread.items() if k not in self._mutes)

    @Property(int, notify=socialChanged)
    def contactBadge(self) -> int:
        return (
            len(self.data.get("incoming") or [])
            + len(self.data.get("group_incoming") or [])
            + len(self.data.get("group_requests") or [])
        )

    @Property(bool, notify=stateChanged)
    def searching(self) -> bool:
        return self._search_mode

    @Property("QVariantMap", notify=headerChanged)
    def header(self) -> dict:
        return self._header()

    @Property("QVariantMap", notify=composeChanged)
    def compose(self) -> dict:
        staged = self._staged or {}
        rec_ms = self.recorder.elapsed_ms() if self._recording else 0
        return {
            "staged": bool(staged),
            "stagedName": str(staged.get("name") or ""),
            "stagedMeta": str(staged.get("meta") or ""),
            "stagedMedia": str(staged.get("media") or ""),
            "stagedImage": str(staged.get("image") or ""),
            "replyAuthor": self._reply.get("author", ""),
            "replyText": self._reply.get("quote", ""),
            "recording": self._recording,
            "recordText": format_duration(rec_ms),
            "recordMs": rec_ms,
            "levels": list(self.recorder.levels[-24:]) if self._recording else [],
            "canSend": self._current.startswith(("dm:", "group:")),
        }

    @Property(list, constant=True)
    def emojis(self) -> list:
        return list(EMOJIS)

    @Property(str, constant=True)
    def version(self) -> str:
        from src.version import APP_VERSION

        return APP_VERSION

    @Property("QVariantMap", notify=updateChanged)
    def update(self) -> dict:
        found = self._pending_update or {}
        return {
            "available": bool(found),
            "busy": self._update_busy,
            "error": self._update_error,
            "version": str(found.get("version") or ""),
            "notes": str(found.get("notes") or ""),
            "status": self._update_status,
        }

    # ------------------------------------------------------------ 工具
    def _avatar(self, name: str, avatar: str = "", group: bool = False) -> dict:
        return {
            "color": avatar_color(name, avatar),
            "text": avatar_text(name, group),
            "image": self.images.put_avatar(avatar),
        }

    def _person(self, name: str) -> dict:
        for key in ("friends", "incoming", "outgoing", "blocked", "rejected"):
            for item in self.data.get(key) or []:
                if str(item.get("username")) == name:
                    return dict(item)
        if name == self.username:
            profile = dict(self.data.get("profile") or {})
            profile["username"] = name
            return profile
        return {"username": name}

    def _display(self, name: str) -> str:
        person = self._person(name)
        return str(person.get("display_name") or name)

    def _person_avatar(self, name: str) -> dict:
        person = self._person(name)
        return self._avatar(name, str(person.get("avatar") or ""))

    def _online(self) -> set[str]:
        return {str(name) for name in self.data.get("online") or []}

    def _dm_peer(self, conv: str) -> str:
        return conv[3:].split("#", 1)[0] if conv.startswith("dm:") else ""

    def _dm_allowed(self, name: str) -> bool:
        if "friends" not in self.data:
            return True
        return any(str(item.get("username")) == name for item in self.data.get("friends") or [])

    def conv_title(self, conv: str) -> str:
        for prefix in ("invite:", "joining:", "find:", "wait:", "group:"):
            if conv.startswith(prefix):
                return conv[len(prefix) :]
        if conv.startswith("request:"):
            return conv.split(":", 2)[-1]
        if conv.startswith("dm:"):
            peer, _sep, tid = conv[3:].partition("#")
            if tid:
                info = (self.data.get("threads") or {}).get(conv) or {}
                title = str(info.get("title") or "")
                if title and title != peer:
                    return title
            return self._display(peer)
        return conv

    def _secret(self, conv: str) -> bool:
        return (self.data.get("conversation_privacy") or {}).get(conv) == "high"

    @staticmethod
    def _split_request(conv: str) -> tuple[str, str]:
        user, _sep, group = conv[len("request:") :].partition(":")
        return (user, group) if group else ("", user)

    def _invite_preview(self, name: str) -> str:
        for item in self.data.get("group_incoming") or []:
            if str(item.get("group") or "") == name:
                return f"{item.get('inviter') or '好友'} 邀请你加入群聊"
        return "邀请你加入群聊"

    def _submit(self, action: str, **payload: Any) -> None:
        self.worker.submit(action, **payload)

    # ------------------------------------------------------------ 会话列表
    def _conv_row(self, conv: str, preview: str, ts: float) -> dict:
        kind = "dm" if conv.startswith("dm:") else "group"
        peer = self._dm_peer(conv)
        if kind == "dm":
            avatar = self._person_avatar(peer)
        else:
            avatar = self._avatar(self.conv_title(conv), group=True)
        return {
            "key": conv,
            "title": self.conv_title(conv),
            "preview": preview,
            "clock": list_clock(ts),
            "unread": int(self.unread.get(conv, 0)),
            "pinned": conv in self._pins,
            "muted": conv in self._mutes,
            "kind": kind,
            "online": kind == "dm" and peer in self._online(),
            "secret": self._secret(conv),
            "avatarColor": avatar["color"],
            "avatarText": avatar["text"],
            "avatarImage": avatar["image"],
        }

    def _rebuild_conversations(self) -> None:
        if self._search_mode:
            self._render_search()
            return
        data = self.data
        recent = {str(row["conv"]): row for row in data.get("recent") or []}
        keys = set(recent)
        groups = data.get("groups") or {}
        keys.update(f"group:{name}" for name in groups)
        threads = data.get("threads") or {}
        keys.update(threads)
        threaded = {str(info.get("peer")) for info in threads.values() if isinstance(info, dict)}
        keys.update(f"dm:{name}" for name in data.get("sessions") or {} if name not in threaded)
        for item in data.get("group_incoming") or []:
            name = str(item.get("group") or "")
            if name and name not in groups:
                keys.add(f"invite:{name}")
        for item in data.get("group_joining") or []:
            name = str(item.get("group") or "")
            if name and name not in groups:
                keys.add(f"joining:{name}")
        for item in data.get("group_requests") or []:
            name = str(item.get("group") or "")
            user = str(item.get("username") or "")
            if name and user:
                keys.add(f"request:{user}:{name}")
        keys.difference_update(self._hidden_chats)
        if self._current and not self._current.startswith(("find:", "wait:")):
            keys.add(self._current)
        ordered = sorted(
            keys,
            key=lambda key: (
                0 if key in self._pins else 1,
                0 if key.startswith(("invite:", "request:")) else 1,
                -float(recent.get(key, {}).get("ts", 0) or 0),
                key,
            ),
        )
        rows = []
        for conv in ordered:
            row = recent.get(conv, {})
            preview = str(row.get("body") or "")
            preview = call_note_preview(preview) or preview
            if conv.startswith("invite:"):
                preview = preview or self._invite_preview(conv[7:])
            elif conv.startswith("request:"):
                user, _group = self._split_request(conv)
                preview = preview or f"{user} 申请加入群聊"
            elif conv.startswith("joining:"):
                preview = preview or "正在加入"
            elif conv.startswith("group:") and row:
                sender = str(row.get("sender") or "")
                if sender and sender not in {self.username, "系统"} and preview:
                    preview = f"{self._display(sender)}: {preview}"
            if self._typing_peer and conv == f"dm:{self._typing_peer}":
                preview = "对方正在输入…"
            rows.append(self._conv_row(conv, preview, float(row.get("ts", 0) or 0)))
        self.conversations.set_rows(rows)
        self.stateChanged.emit()

    # ------------------------------------------------------------ 快照
    @Slot(object)
    def on_snapshot(self, data: object) -> None:
        if not isinstance(data, dict):
            return
        self.data = dict(data)
        self._rebuild_conversations()
        conv = self._current
        groups = self.data.get("groups") or {}
        if conv.startswith("invite:") and conv[7:] in groups:
            self.openConversation(f"group:{conv[7:]}")
        elif conv.startswith("joining:") and conv[8:] in groups:
            self.openConversation(f"group:{conv[8:]}")
        self._refresh_avatars()
        self.headerChanged.emit()
        self.socialChanged.emit()
        self.stateChanged.emit()

    def _refresh_avatars(self) -> None:
        for row in self.messages.rows:
            if row.get("kind") != "message" or not row.get("sender"):
                continue
            avatar = self._person_avatar(str(row["sender"]))
            self.messages.update(
                str(row["key"]),
                senderName=self._display(str(row["sender"])),
                avatarColor=avatar["color"],
                avatarText=avatar["text"],
                avatarImage=avatar["image"],
            )

    # ------------------------------------------------------------ 页面
    @Slot(int)
    def showPage(self, index: int) -> None:
        if self._page == index:
            return
        self._page = index
        if index != 0 and self._search_mode:
            self.search("")
        if index == 1 and not self._contact_pick:
            self._contact_pick = "new" if self.contactBadge else ""
        self.stateChanged.emit()
        self.socialChanged.emit()

    # ------------------------------------------------------------ 打开会话
    @Slot(str)
    def openConversation(self, conv: str) -> None:
        if not conv:
            return
        if conv.startswith("find:"):
            self._submit("group_join", group=conv[5:])
            return
        if conv.startswith("wait:"):
            self.toast.emit("已申请，等待对方同意", False)
            return
        if self._recording:
            self.cancelRecording()
        self.player.stop()
        if self._search_mode:
            self._search_mode = False
            self._search = ""
        self._restore_chat(conv)
        self._current = conv
        self._page = 0
        self._typing_peer = ""
        self.unread[conv] = 0
        self._pending_new = 0
        self._reply = {}
        self._submit("mark_read", unread=self.unread)
        self._submit("set_ui", current_conv=conv)
        self._items = []
        self.messages.clear()
        if conv.startswith(("dm:", "group:")):
            self._submit("history", conv=conv)
        self._rebuild_conversations()
        self.headerChanged.emit()
        self.composeChanged.emit()
        self.stateChanged.emit()
        self.newBelow.emit(0)

    @Slot()
    def closeConversation(self) -> None:
        self._current = ""
        self._items = []
        self.messages.clear()
        self.headerChanged.emit()
        self.stateChanged.emit()

    def _header(self) -> dict:
        conv = self._current
        result = {
            "conv": conv,
            "title": "",
            "subtitle": "",
            "kind": "",
            "canCall": False,
            "secret": False,
            "pinned": conv in self._pins,
            "muted": conv in self._mutes,
            "members": [],
            "inviteText": "",
            "pending": conv.startswith(("invite:", "request:")),
            "typing": bool(self._typing_peer),
            "avatarColor": "",
            "avatarText": "",
            "avatarImage": "",
        }
        if not conv:
            return result
        result["title"] = self.conv_title(conv)
        if conv.startswith("dm:"):
            peer = self._dm_peer(conv)
            avatar = self._person_avatar(peer)
            result.update(
                kind="dm",
                canCall=True,
                secret=self._secret(conv),
                subtitle="在线" if peer in self._online() else "",
                peer=peer,
                avatarColor=avatar["color"],
                avatarText=avatar["text"],
                avatarImage=avatar["image"],
            )
            result["members"] = [self._member(peer), self._member(self.username)]
        elif conv.startswith("group:"):
            name = conv[6:]
            members = list((self.data.get("groups") or {}).get(name) or [])
            result.update(kind="group", subtitle=f"{len(members)}")
            result["members"] = [self._member(m) for m in members]
            avatar = self._avatar(name, group=True)
            result.update(avatarColor=avatar["color"], avatarText=avatar["text"])
        elif conv.startswith("invite:"):
            result.update(kind="invite", subtitle="等待你同意", inviteText=self._invite_preview(conv[7:]))
        elif conv.startswith("request:"):
            user, name = self._split_request(conv)
            result.update(kind="request", subtitle=f"{user} 申请加入", inviteText=f"{user} 申请加入「{name}」")
        elif conv.startswith("joining:"):
            result.update(kind="joining", subtitle="正在加入", inviteText="已申请加入，等待群主同意")
        return result

    def _member(self, name: str) -> dict:
        avatar = self._person_avatar(name)
        return {
            "name": name,
            "display": self._display(name),
            "color": avatar["color"],
            "text": avatar["text"],
            "image": avatar["image"],
        }

    # ------------------------------------------------------------ 历史与消息
    @Slot(str, object)
    def on_history(self, conv: str, rows: object) -> None:
        if conv != self._current or not isinstance(rows, list):
            return
        items: list[ChatItem] = []
        self._append_rows(items, rows)
        extra = []
        for pending in self.data.get("pending") or []:
            if pending.get("conv") != conv:
                continue
            local_id = str(pending.get("local_id") or "")
            matched = None
            for item in items:
                if item.local_id == local_id or (
                    item.kind == "message"
                    and item.mine
                    and not item.local_id
                    and item.raw == str(pending.get("body") or "")
                ):
                    matched = item
                    break
            if matched is not None:
                matched.state = str(pending.get("state") or matched.state)
                matched.local_id = local_id
                matched.key = local_id
                attachment = pending.get("attachment")
                if matched.attachment is None and isinstance(attachment, dict):
                    matched.attachment = attachment
                if matched.attachment and matched.state == "sending":
                    matched.progress = max(0.0, matched.progress)
                continue
            extra.append(
                {
                    "sender": self.username,
                    "body": pending.get("body") or "",
                    "ts": pending.get("ts"),
                    "state": pending.get("state"),
                    "local_id": local_id,
                    "attachment": pending.get("attachment"),
                }
            )
        if extra:
            self._append_rows(items, extra)
        self._items = items
        self._publish(full=True)
        self.scrollToEnd.emit(False)

    def _append_rows(self, items: list[ChatItem], rows: list[dict]) -> None:
        conv = self._current
        for row in rows:
            sender = str(row.get("sender") or "")
            raw = str(row.get("body") or "")
            ts = float(row.get("ts") or time.time())
            local_id = str(row.get("local_id") or "")
            attachment = row.get("attachment") if isinstance(row.get("attachment"), dict) else None
            shown = str(attachment.get("caption") or "") if attachment else raw
            history_id = int(row.get("history_id") or 0)
            if self._hidden and hidden_key(conv, sender, ts, raw) in self._hidden:
                continue
            call = self._call_record(sender, raw)
            if call is not None:
                item = self._call_item(call, ts, raw, key=f"{ts:.3f}:call:{len(items)}")
                item.history_id = history_id
                items.append(item)
                continue
            kind = classify_row(sender, shown, str(row.get("kind") or ""))
            author, quote, text = ("", "", shown)
            if kind == "message":
                author, quote, text = decode_reply(shown)
            state = str(row.get("state") or "accepted")
            items.append(
                ChatItem(
                    sender=sender,
                    mine=sender == self.username and kind == "message",
                    ts=ts,
                    kind=kind,
                    body=text if kind == "message" else shown,
                    raw=raw,
                    state=state,
                    local_id=local_id,
                    reply_author=author,
                    reply_text=quote,
                    hint=security_hint(shown) or "",
                    key=local_id or (f"history:{history_id}" if history_id else f"{ts:.3f}:{sender}:{len(items)}"),
                    history_id=history_id,
                    attachment=attachment,
                    progress=0.0 if attachment and state == "sending" else -1.0,
                )
            )

    def _with_dates(self) -> list[ChatItem]:
        shown: list[ChatItem] = []
        last_ts = None
        for item in self._items:
            if item.kind == "message" or item.kind in {"system", "security"}:
                if last_ts is None or item.ts - last_ts > 300 or day_label(item.ts) != day_label(last_ts):
                    label = self._time_label(item.ts)
                    shown.append(ChatItem(kind="date", body=label, ts=item.ts, key=f"date:{item.key}"))
                last_ts = item.ts
            shown.append(item)
        finalize_groups(shown, is_group=self._current.startswith("group:"))
        return shown

    @staticmethod
    def _time_label(ts: float) -> str:
        day = day_label(ts)
        clock = message_clock(ts)
        return clock if day == "今天" else f"{day} {clock}"

    def _call_record(self, sender: str, body: str) -> tuple[bool, str, str] | None:
        return decode_call_note(body) if sender == "系统" else None

    def _call_item(self, call: tuple[bool, str, str], ts: float, raw: str, *, key: str) -> ChatItem:
        outgoing, media, text = call
        peer = self._dm_peer(self._current)
        return ChatItem(
            sender=self.username if outgoing or not peer else peer,
            mine=outgoing,
            ts=ts,
            kind="message",
            body=text,
            raw=raw,
            key=key,
            attachment={"media": "call", "call_media": media, "can_save": False},
        )

    def _message_row(self, item: ChatItem) -> dict:
        attachment = item.attachment if isinstance(item.attachment, dict) else {}
        media = str(attachment.get("media") or "") if attachment else ""
        if media == "voice" or (attachment and attachment.get("duration_ms") and attachment.get("peaks")):
            media = "voice"
        name = str(attachment.get("call_media") or "") if media == "call" else str(attachment.get("name") or "")
        image_url = ""
        width = height = 0
        if media == "image":
            raw = attachment.get("data")
            if isinstance(raw, (bytes, bytearray)) and raw:
                image_url = self.images.put_blob(bytes(raw))
            else:
                path = str(attachment.get("path") or "")
                if path and Path(path).is_file():
                    image_url = QUrl.fromLocalFile(path).toString()
            if image_url:
                width, height = self._image_size(attachment, image_url)
        sender = item.sender
        avatar = self._person_avatar(sender) if item.kind == "message" else {"color": "", "text": "", "image": ""}
        duration = int(attachment.get("duration_ms") or 0) if attachment else 0
        progress = item.progress if item.progress >= 0 else -1.0
        return {
            "key": item.key,
            "kind": item.kind,
            "sender": sender,
            "senderName": self._display(sender) if item.kind == "message" else "",
            "mine": item.mine,
            "body": item.body if not item.hint else f"{item.body}\n{item.hint}",
            "clock": message_clock(item.ts),
            "historyTime": time.strftime("%Y-%m-%d %H:%M", time.localtime(item.ts)),
            "state": item.state,
            "showAvatar": True,
            "showName": bool(item.show_name),
            "replyAuthor": item.reply_author,
            "replyText": item.reply_text,
            "hint": item.hint,
            "media": media,
            "fileName": name,
            "fileSize": format_size(int(attachment.get("size") or 0)) if attachment else "",
            "fileExt": file_color(name),
            "imageUrl": image_url,
            "imageWidth": width,
            "imageHeight": height,
            "progress": progress,
            "durationMs": duration,
            "durationText": f"{max(1, round(duration / 1000))}\"" if duration else "",
            "peaks": list(attachment.get("peaks") or []) if attachment else [],
            "playing": bool(attachment.get("playing")) if attachment else False,
            "playRatio": float(attachment.get("play_ratio") or 0.0) if attachment else 0.0,
            "canSave": bool(attachment.get("can_save", True)) if attachment else False,
            "encrypted": bool(attachment.get("encrypted")) if attachment else False,
            "avatarColor": avatar["color"],
            "avatarText": avatar["text"],
            "avatarImage": avatar["image"],
        }

    def _image_size(self, attachment: dict, url: str) -> tuple[int, int]:
        cached = attachment.get("_size")
        if isinstance(cached, tuple):
            return cached
        image = QImage()
        raw = attachment.get("data")
        if isinstance(raw, (bytes, bytearray)) and raw:
            image.loadFromData(bytes(raw))
        else:
            reader = QImageReader(str(attachment.get("path") or ""))
            size = reader.size()
            if size.isValid():
                result = (size.width(), size.height())
                attachment["_size"] = result
                return result
        result = (image.width(), image.height()) if not image.isNull() else (0, 0)
        attachment["_size"] = result
        return result

    def _publish(self, full: bool = False) -> None:
        shown = self._with_dates()
        rows = [self._message_row(item) for item in shown]
        if full:
            self.messages.clear()
        self.messages.set_rows(rows)

    def _find(self, local_id: str) -> ChatItem | None:
        for item in self._items:
            if item.local_id == local_id or item.key == local_id:
                return item
        return None

    def _refresh_item(self, item: ChatItem) -> None:
        row = self._message_row(item)
        if not self.messages.update(item.key, **{k: v for k, v in row.items() if k not in {"key", "showName"}}):
            self._publish()

    def append_message(
        self,
        sender: str,
        body: str,
        ts: float,
        *,
        mine: bool,
        state: str = "accepted",
        kind: str = "chat",
        local_id: str = "",
        attachment: dict | None = None,
        history_id: int = 0,
    ) -> ChatItem:
        call = self._call_record(sender, body)
        if call is not None:
            item = self._call_item(call, ts, body, key=uuid.uuid4().hex)
            item.history_id = history_id
            self._items.append(item)
            self._publish()
            self.scrollToEnd.emit(True)
            return item
        mapped = "security" if kind == "error" else classify_row(sender, body, kind)
        author, quote, text = decode_reply(body) if mapped == "message" else ("", "", body)
        item = ChatItem(
            sender=sender,
            mine=mine and mapped == "message",
            ts=ts,
            kind=mapped,
            body=text if mapped == "message" else body,
            raw=body,
            state=state,
            local_id=local_id,
            reply_author=author,
            reply_text=quote,
            hint=security_hint(body) or "",
            key=local_id or uuid.uuid4().hex,
            history_id=history_id,
            attachment=attachment,
            progress=0.0 if attachment and state == "sending" else -1.0,
        )
        self._items.append(item)
        self._publish()
        if mine:
            self._pending_new = 0
            self.newBelow.emit(0)
            self.scrollToEnd.emit(True)
        else:
            self.scrollToEnd.emit(True)
        return item

    @Slot()
    def seenBottom(self) -> None:
        if self._pending_new:
            self._pending_new = 0
            self.newBelow.emit(0)

    @Slot(bool)
    def noteBottom(self, at_bottom: bool) -> None:
        if at_bottom:
            self.seenBottom()

    # ------------------------------------------------------------ 发送
    def _blocked_reason(self) -> str | None:
        conv = self._current
        if not conv:
            return "先选择一个聊天"
        if not conv.startswith(("dm:", "group:")):
            return "先同意加入，才能在群里发消息"
        if conv.startswith("dm:") and not self._dm_allowed(self._dm_peer(conv)):
            return "需要对方同意好友申请后才能发消息"
        return None

    @Slot(str, result=bool)
    def sendText(self, text: str) -> bool:
        if self._staged:
            return self._send_staged(text)
        if not text.strip():
            return False
        reason = self._blocked_reason()
        if reason:
            self.toast.emit(reason, True)
            return False
        if len(text.encode("utf-8")) > 48 * 1024:
            self.toast.emit("消息过长；加密信封必须小于 64KB", True)
            return False
        if self._reply:
            text = encode_reply(self._reply["author"], self._reply["quote"], text.strip())
            self._reply = {}
            self.composeChanged.emit()
        local_id = uuid.uuid4().hex
        self.append_message(self.username, text, time.time(), mine=True, state="sending", local_id=local_id)
        self._submit("send", local_id=local_id, conv=self._current, text=text)
        return True

    @Slot(str, str, str)
    def on_message_state(self, local_id: str, state: str, error: str) -> None:
        item = self._find(local_id)
        if item is not None:
            item.state = state
            if state == "accepted" and item.attachment:
                item.progress = -1.0
            self._refresh_item(item)
        if state == "failed":
            self.toast.emit(f"发送失败：{error}" if error else "发送失败", True)

    @Slot(str, int, int)
    @Slot(str, "qlonglong", "qlonglong")
    def on_file_progress(self, local_id: str, done: int, total: int) -> None:
        item = self._find(local_id)
        if item is None or total <= 0:
            return
        item.progress = max(0.0, min(1.0, done / total))
        self.messages.update(item.key, progress=item.progress)

    @Slot(str)
    def retry(self, local_id: str) -> None:
        item = self._find(local_id)
        if item is None or not self._current:
            return
        item.state = "sending"
        attachment = item.attachment
        if isinstance(attachment, dict) and attachment.get("media") == "voice":
            item.progress = 0.0
            self._refresh_item(item)
            pcm = attachment.get("pcm")
            if isinstance(pcm, (bytes, bytearray)) and pcm:
                self._submit("send_voice", local_id=local_id, conv=self._current, wav=pcm_to_wav(bytes(pcm)))
            else:
                self._submit(
                    "send_file", local_id=local_id, conv=self._current, path="", caption="",
                    name="voice.wav", mime="audio/wav",
                )
            return
        if attachment:
            item.progress = 0.0
            self._refresh_item(item)
            self._submit(
                "send_file",
                local_id=local_id,
                conv=self._current,
                path=str(attachment.get("path") or ""),
                caption=str(attachment.get("caption") or item.body),
                name=str(attachment.get("name") or ""),
                mime=str(attachment.get("mime") or ""),
                **attachment.get("forward", {}),
            )
            return
        self._refresh_item(item)
        self._submit("send", local_id=local_id, conv=self._current, text=item.raw)

    # ------------------------------------------------------------ 附件
    @Slot("QVariantList")
    def stageUrls(self, urls: list) -> None:
        paths = []
        for url in urls or []:
            text = url.toLocalFile() if isinstance(url, QUrl) else QUrl(str(url)).toLocalFile() or str(url)
            if text:
                paths.append(text)
        if len(paths) > 1:
            self.toast.emit("一次发一个文件", False)
        if paths:
            self.stagePath(paths[0])

    @Slot(str)
    def stagePath(self, path: str) -> None:
        if path.startswith("file:"):
            path = QUrl(path).toLocalFile()
        file_path = Path(path)
        if not file_path.is_file():
            self.toast.emit("找不到这个文件", True)
            return
        size = file_path.stat().st_size
        if size > MAX_FILE_BYTES:
            self.toast.emit(f"文件超过 {FILE_LIMIT_LABEL}，发送前已拒绝", True)
            return
        mime = guess_mime(file_path.name)
        kind = media_kind(mime)
        label = {"image": "图片", "video": "视频"}.get(kind, "文件")
        self._staged = {
            "path": str(file_path),
            "name": file_path.name,
            "size": size,
            "mime": mime,
            "media": kind,
            "meta": f"{label} · {format_size(size)}",
            "image": QUrl.fromLocalFile(str(file_path)).toString() if kind == "image" else "",
        }
        self.composeChanged.emit()

    @Slot()
    def clearStaged(self) -> None:
        self._staged = None
        self.composeChanged.emit()

    @Slot(result=bool)
    def pasteImage(self) -> bool:
        clipboard = QGuiApplication.clipboard()
        mime = clipboard.mimeData()
        if mime is None:
            return False
        if mime.hasUrls():
            local = [url for url in mime.urls() if url.isLocalFile()]
            if local:
                self.stageUrls(local)
                return True
        if not mime.hasImage() or (mime.hasText() and mime.text().strip()):
            return False
        image = clipboard.image()
        if image.isNull():
            return False
        folder = Path(tempfile.gettempdir()) / "tomchat-paste"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"截图{time.strftime('%Y%m%d%H%M%S')}.png"
        if not image.save(str(path), "PNG"):
            return False
        self.stagePath(str(path))
        return True

    def _send_staged(self, caption: str) -> bool:
        staged = self._staged
        if staged is None:
            return False
        reason = self._blocked_reason()
        if reason:
            self.toast.emit(reason, True)
            return False
        caption = caption.strip()
        if self._reply:
            caption = encode_reply(self._reply["author"], self._reply["quote"], caption or str(staged["name"]))
            self._reply = {}
        if len(caption.encode("utf-8")) > 2000:
            self.toast.emit("附件说明过长", True)
            return False
        local_id = uuid.uuid4().hex
        attachment = {
            "name": staged["name"],
            "mime": staged["mime"],
            "size": staged["size"],
            "path": staged["path"],
            "media": staged["media"],
            "caption": caption,
            "sha256": "",
            "can_save": True,
        }
        self._staged = None
        self.composeChanged.emit()
        self.append_message(
            self.username, caption, time.time(), mine=True, state="sending",
            local_id=local_id, attachment=attachment,
        )
        self._submit(
            "send_file",
            local_id=local_id,
            conv=self._current,
            path=str(attachment["path"]),
            caption=caption,
            name=str(attachment["name"]),
            mime=str(attachment["mime"]),
        )
        return True

    @Slot(str)
    def openAttachment(self, key: str) -> None:
        item = self._find(key)
        if item is None:
            return
        attachment = item.attachment or {}
        kind = str(attachment.get("media") or "file")
        if kind == "voice" or attachment.get("duration_ms"):
            self.toggleVoice(key)
            return
        title = str(attachment.get("name") or "图片")
        if kind == "image":
            raw = attachment.get("data")
            if isinstance(raw, (bytes, bytearray)) and raw:
                self.imageReady.emit(self.images.put_blob(bytes(raw)), title)
                return
            path = str(attachment.get("path") or "")
            if path and Path(path).is_file():
                self.imageReady.emit(QUrl.fromLocalFile(path).toString(), title)
                return
            file_id = str(attachment.get("id") or "")
            if not file_id:
                self.toast.emit("图片不在本机", True)
                return
            self._submit("open_image", id=file_id, title=title)
            return
        if attachment.get("encrypted"):
            file_id = str(attachment.get("file_id") or "")
            if item.state == "sending" or not file_id:
                self.toast.emit("视频还在接收", False)
                return
            if self._opening_video:
                return
            self._opening_video = True
            self._submit("materialize_video", file_id=file_id, title=str(attachment.get("name") or "视频"))
            self.toast.emit("正在从加密缓存打开", False)
            return
        path = str(attachment.get("path") or "")
        if not path or not Path(path).is_file():
            self.toast.emit("文件还在接收" if item.state == "sending" else "文件不在本机", item.state != "sending")
            return
        if kind == "video":
            self.videoReady.emit(QUrl.fromLocalFile(path).toString(), str(attachment.get("name") or "视频"), "")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    @Slot(str)
    def revealAttachment(self, key: str) -> None:
        item = self._find(key)
        path = str(((item.attachment or {}) if item else {}).get("path") or "")
        if path and Path(path).exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(path).parent)))
        else:
            self.toast.emit("文件不在本机", True)

    @Slot(str, str)
    def saveAttachment(self, key: str, dest: str) -> None:
        item = self._find(key)
        if item is None or not dest:
            return
        attachment = item.attachment or {}
        if not attachment.get("can_save", True):
            self.toast.emit("这个聊天是私密的，不能把图片或视频另存成明文", True)
            return
        if dest.startswith("file:"):
            dest = QUrl(dest).toLocalFile()
        self._submit(
            "save_attachment",
            conv=self._current,
            body=item.raw,
            dest=dest,
            id=str(attachment.get("id") or attachment.get("file_id") or ""),
            mime=str(attachment.get("mime") or ""),
        )

    @Slot(str, str)
    def exportVideo(self, file_id: str, dest: str) -> None:
        if dest.startswith("file:"):
            dest = QUrl(dest).toLocalFile()
        if not file_id or not dest:
            return
        if not dest.endswith(".evideo"):
            dest += ".evideo"
        self._submit("export_video", file_id=file_id, dest=dest)

    @Slot(str, result=str)
    def videoFileId(self, key: str) -> str:
        item = self._find(key)
        return str(((item.attachment or {}) if item else {}).get("file_id") or "")

    @Slot(str, result=str)
    def attachmentName(self, key: str) -> str:
        item = self._find(key)
        return str(((item.attachment or {}) if item else {}).get("name") or "文件")

    # ------------------------------------------------------------ 消息菜单
    @Slot(str)
    def copyMessage(self, key: str) -> None:
        item = self._find(key)
        if item is None:
            return
        QGuiApplication.clipboard().setText(item.body or item.raw)
        self.toast.emit("已复制", False)

    @Slot(str)
    def quoteMessage(self, key: str) -> None:
        item = self._find(key)
        if item is None:
            return
        quote = item.body or str((item.attachment or {}).get("name") or "")
        if not quote:
            return
        self._reply = {"author": self._display(item.sender) if item.sender else "对方", "quote": quote}
        self.composeChanged.emit()

    @Slot()
    def clearQuote(self) -> None:
        self._reply = {}
        self.composeChanged.emit()

    @Slot(str)
    def deleteMessage(self, key: str) -> None:
        self._actions.deleteSelected([key])

    # ------------------------------------------------------------ 收消息
    @Slot(object)
    def on_incoming(self, item: object) -> None:
        if not isinstance(item, dict):
            return
        kind = str(item.get("kind") or "chat")
        local_id = str(item.get("local_id") or "")
        sender = str(item.get("sender") or "")
        history_id = int(item.get("history_id") or 0)
        if kind == "typing":
            self._typing_peer = sender
            self.headerChanged.emit()
            QTimer.singleShot(5000, self._clear_typing)
            return
        if kind == "file_abort":
            found = self._find(local_id)
            if found is not None:
                self._items = [current for current in self._items if current is not found]
                self._publish()
            return
        if kind == "presence":
            note = str(item.get("text") or "")
            if note:
                self.toast.emit(note, False)
            return
        if kind == "call_note":
            self._call_note(str(item.get("conv") or ""), str(item.get("text") or ""), history_id)
            return
        if kind in {"social", "moment"}:
            return
        group = item.get("group")
        conv = str(item.get("conv") or "")
        if not conv:
            conv = f"group:{group}" if group else (f"dm:{sender}" if sender and sender != "系统" else "")
        attachment = item.get("attachment") if isinstance(item.get("attachment"), dict) else None
        if item.get("error"):
            attachment = None
            body = str(item.get("error") or "")
            kind = "error"
        elif attachment:
            body = str(attachment.get("caption") or "")
        else:
            body = str(item.get("text") or "")
        if self._typing_peer == sender:
            self._typing_peer = ""
            self.headerChanged.emit()
        if kind == "file_progress":
            if conv and conv == self._current and attachment and local_id:
                self._upsert_file(local_id, sender, attachment, "sending")
            return
        if kind == "file" and attachment and local_id and conv == self._current:
            self._upsert_file(local_id, sender, attachment, "accepted", history_id)
            return
        if conv and conv == self._current:
            self.append_message(sender, body, time.time(), mine=False, kind=kind, attachment=attachment, history_id=history_id)
            self._pending_new += 1
            self.newBelow.emit(self._pending_new)
        elif conv:
            self._restore_chat(conv)
            self.unread[conv] = self.unread.get(conv, 0) + 1
            self._submit("mark_read", unread=self.unread)
            self._rebuild_conversations()
            self._notify(conv, sender, body or ("[文件]" if attachment else ""))
        if item.get("error"):
            self.toast.emit(str(item["error"]), True)

    def _clear_typing(self) -> None:
        if self._typing_peer:
            self._typing_peer = ""
            self.headerChanged.emit()

    def _notify(self, conv: str, sender: str, body: str) -> None:
        if conv in self._mutes:
            return
        app = QGuiApplication.instance()
        if app is not None:
            try:
                app.alert(None, 0)  # type: ignore[attr-defined]
            except Exception:
                pass

    def _upsert_file(self, local_id: str, sender: str, attachment: dict, state: str, history_id: int = 0) -> None:
        existing = self._find(local_id)
        if existing is None and history_id:
            existing = next((m for m in self._items if m.history_id == history_id), None)
        if existing is None:
            self.append_message(
                sender, str(attachment.get("caption") or ""), time.time(), mine=False,
                state=state, kind="file", local_id=local_id, attachment=attachment, history_id=history_id,
            )
            return
        existing.history_id = history_id or existing.history_id
        existing.attachment = attachment
        existing.state = state
        existing.progress = 0.0 if state == "sending" else -1.0
        caption = str(attachment.get("caption") or "")
        if caption:
            existing.body = caption
        existing.local_id = local_id
        self._refresh_item(existing)

    # ------------------------------------------------------------ 语音消息
    @Slot()
    def startRecording(self) -> None:
        if self._recording:
            return
        reason = self._blocked_reason()
        if reason:
            self.toast.emit(reason, True)
            return
        if self._call.get("phase") not in {"idle", ""}:
            self.toast.emit("正在通话", True)
            return
        self.player.stop()
        self._recording = True
        self.composeChanged.emit()
        self.recorder.start()

    def _on_record_started(self) -> None:
        self._record_timer.start()
        self.composeChanged.emit()

    def _on_record_failed(self, text: str) -> None:
        self._recording = False
        self._record_timer.stop()
        self.composeChanged.emit()
        self.toast.emit(text, True)

    @Slot()
    def cancelRecording(self) -> None:
        if not self._recording:
            return
        self._recording = False
        self._record_timer.stop()
        self.recorder.stop()
        self.composeChanged.emit()
        self.toast.emit("已取消", False)

    @Slot(bool)
    def finishRecording(self, reached_limit: bool = False) -> None:
        if not self._recording:
            return
        self._recording = False
        self._record_timer.stop()
        pcm = self.recorder.stop()
        self.composeChanged.emit()
        self.queue_voice(pcm, reached_limit=reached_limit)

    def queue_voice(self, pcm: bytes, *, reached_limit: bool = False) -> None:
        length = duration_ms(pcm)
        if length < MIN_VOICE_MS:
            self.toast.emit("说话时间太短", False)
            return
        reason = self._blocked_reason()
        if reason:
            self.toast.emit(reason, True)
            return
        wav = pcm_to_wav(pcm)
        local_id = uuid.uuid4().hex
        attachment = {
            "name": "语音",
            "mime": "audio/wav",
            "size": len(wav),
            "path": "",
            "media": "voice",
            "caption": "",
            "duration_ms": length,
            "peaks": peaks_from_pcm(pcm),
            "pcm": pcm,
            "rate": 16000,
            "encrypted": True,
            "sha256": "",
        }
        self.append_message(
            self.username, "", time.time(), mine=True, state="sending", local_id=local_id, attachment=attachment
        )
        self._submit("send_voice", local_id=local_id, conv=self._current, wav=wav)
        if reached_limit:
            self.toast.emit("已经录了 3 分钟，这段先发出去了", False)

    @Slot(str)
    def toggleVoice(self, key: str) -> None:
        item = self._find(key)
        if item is None:
            return
        if self.player.token == item.key:
            self.player.stop()
            return
        attachment = item.attachment if isinstance(item.attachment, dict) else {}
        pcm = attachment.get("pcm")
        if isinstance(pcm, (bytes, bytearray)) and pcm:
            self.player.play(item.key, bytes(pcm), int(attachment.get("rate") or 16000))
            return
        if item.state == "sending":
            self.toast.emit("语音还在接收", False)
            return
        file_id = str(attachment.get("file_id") or attachment.get("id") or "")
        if not file_id:
            self.toast.emit("语音不在本机", True)
            return
        self.player.stop()
        self._voice_loading = item.key
        self._submit("open_voice", id=file_id, token=item.key)

    def _on_play_progress(self, token: str, ratio: float) -> None:
        item = self._find(token)
        if item is None or not isinstance(item.attachment, dict):
            return
        item.attachment["playing"] = True
        item.attachment["play_ratio"] = ratio
        self.messages.update(item.key, playing=True, playRatio=ratio)

    def _on_play_finished(self, token: str) -> None:
        item = self._find(token)
        if item is None or not isinstance(item.attachment, dict):
            return
        item.attachment["playing"] = False
        item.attachment["play_ratio"] = 0.0
        self.messages.update(item.key, playing=False, playRatio=0.0)

    # ------------------------------------------------------------ 结果
    @Slot(str, bool, object)
    def on_action_result(self, action: str, ok: bool, data: object) -> None:
        if not ok:
            if action in {"room_create", "room_join"}:
                self._room_error = str(data)
                self.roomChanged.emit()
                return
            if action == "materialize_video":
                self._opening_video = False
            if action == "open_voice":
                self._voice_loading = ""
            self.toast.emit(str(data), True)
            return
        if action in {"room_create", "room_join", "room_leave", "room_send"} and isinstance(data, dict):
            self.on_room_state(data)
            return
        if action == "materialize_video" and isinstance(data, dict):
            self._opening_video = False
            path = str(data.get("path") or "")
            self.videoReady.emit(
                QUrl.fromLocalFile(path).toString(), str(data.get("title") or "视频"), str(data.get("file_id") or "")
            )
            return
        if action == "export_video" and isinstance(data, str):
            self.toast.emit(data, False)
            return
        if action in {"send", "send_file", "send_voice"} and isinstance(data, dict):
            local_id = str(data.get("local_id") or "")
            attachment = data.get("attachment")
            item = self._find(local_id)
            if item is not None and data.get("history_id"):
                item.history_id = int(data["history_id"])
            if item is not None and isinstance(attachment, dict):
                old = item.attachment if isinstance(item.attachment, dict) else {}
                merged = dict(attachment)
                for key in ("pcm", "rate", "data", "_size"):
                    if key in old and key not in merged:
                        merged[key] = old[key]
                item.attachment = merged
                self._refresh_item(item)
            return
        if action == "open_voice" and isinstance(data, dict):
            token = str(data.get("token") or "")
            pcm = data.get("pcm")
            if token != self._voice_loading:
                return
            self._voice_loading = ""
            if not isinstance(pcm, (bytes, bytearray)) or not pcm:
                self.toast.emit("语音解不开", True)
                return
            self.player.play(token, bytes(pcm), int(data.get("rate") or 16000))
            return
        if action == "create_thread" and isinstance(data, dict):
            conv = str(data.get("conv") or "")
            if conv:
                self.openConversation(conv)
            return
        if action == "save_attachment" and isinstance(data, str):
            self.toast.emit("已保存", False)
        elif action == "open_image" and isinstance(data, dict):
            raw = data.get("data")
            if isinstance(raw, (bytes, bytearray)) and raw:
                self.imageReady.emit(self.images.put_blob(bytes(raw)), str(data.get("title") or "图片"))
            else:
                self.toast.emit("图片还在加密缓存里，暂时打不开", True)
        elif action == "search_users" and isinstance(data, dict):
            self._friend_results = list(data.get("users") or [])
            self.socialChanged.emit()
        elif action == "search_groups" and isinstance(data, dict):
            self._group_hits = list(data.get("groups") or [])
            self.socialChanged.emit()
            if self._search_mode:
                self._render_search()
        elif action == "create_group":
            self.openConversation(f"group:{data}")
        elif action == "fingerprint" and isinstance(data, dict):
            self.fingerprintReady.emit(str(data["username"]), str(data["fingerprint"]))
        elif action in {"group_respond", "group_approve", "group_join", "group_deny"} and isinstance(data, str):
            self.toast.emit(data, False)
        elif action == "friend_request":
            self.toast.emit("好友申请已发送", False)
        elif action == "profile_set":
            self.toast.emit("资料已保存", False)
        elif action == "privacy_set":
            self.toast.emit("隐私设置已保存", False)
        elif action == "moment_post":
            self.toast.emit("已发表", False)

    @Slot(bool, str)
    def on_connection(self, connected: bool, text: str) -> None:
        self._connected = connected
        if connected:
            self._banner_mode = "hidden"
        elif "重连" in text or "正在" in text:
            self._banner_mode = "warn"
        else:
            self._banner_mode = "error"
        self._banner = text
        self.stateChanged.emit()

    # ------------------------------------------------------------ 搜索
    @Slot(str)
    def search(self, query: str) -> None:
        query = query.strip()
        self._search = query
        if not query:
            self._search_mode = False
            self._history_hits = []
            self._group_hits = []
            self._rebuild_conversations()
            return
        self._search_mode = True
        self._history_hits = []
        self._render_search()
        self._submit("search", query=query)
        self._submit("search_groups", query=query)

    @Slot(object)
    def on_search_results(self, rows: object) -> None:
        if not self._search_mode or not isinstance(rows, list):
            return
        self._history_hits = list(rows)
        self._render_search()

    def _render_search(self) -> None:
        needle = self._search.lower()
        merged: list[dict] = []
        seen: set[str] = set()
        local: list[dict] = []
        for person in self.data.get("friends") or []:
            name = str(person.get("username") or "")
            display = str(person.get("display_name") or name)
            if name and (needle in name.lower() or needle in display.lower()):
                local.append({"conv": f"dm:{name}", "body": "联系人", "ts": 0})
        for name in self.data.get("groups") or {}:
            if needle in str(name).lower():
                local.append({"conv": f"group:{name}", "body": "群聊", "ts": 0})
        hits = []
        for item in self._group_hits:
            name = str(item.get("name") or "")
            if not name or needle not in name.lower():
                continue
            relation = str(item.get("relation") or "")
            if relation == "member":
                hits.append({"conv": f"group:{name}", "body": "群聊", "ts": 0})
            elif relation == "invited":
                hits.append({"conv": f"invite:{name}", "body": f"{item.get('inviter') or '好友'} 邀请你加入", "ts": 0})
            elif relation == "requested":
                hits.append({"conv": f"wait:{name}", "body": "已申请，等待对方同意", "ts": 0})
            elif relation == "joining":
                hits.append({"conv": f"joining:{name}", "body": "正在加入", "ts": 0})
            else:
                hits.append(
                    {
                        "conv": f"find:{name}",
                        "body": f"{item.get('via') or '好友'} 的群 · {item.get('size') or 0} 人 · 点击申请加入",
                        "ts": 0,
                    }
                )
        for row in local + hits + list(self._history_hits):
            conv = str(row.get("conv") or "")
            if not conv or conv in seen:
                continue
            seen.add(conv)
            merged.append(row)
        rows = []
        for row in merged:
            conv = str(row["conv"])
            body = str(row.get("body") or "")
            if conv.startswith("dm:") and row.get("sender") and body not in {"联系人"}:
                body = f"{body}"
            rows.append(self._conv_row(conv, body, float(row.get("ts") or 0)))
        self.conversations.set_rows(rows)
        self.stateChanged.emit()

    # ------------------------------------------------------------ 置顶、免打扰
    @Slot(str)
    def togglePin(self, key: str) -> None:
        self._toggle(self._pins, key)

    @Slot(str)
    def toggleMute(self, key: str) -> None:
        self._toggle(self._mutes, key)

    def _toggle(self, target: set[str], key: str) -> None:
        if not key:
            return
        if key in target:
            target.remove(key)
        else:
            target.add(key)
        self._submit(
            "set_ui",
            pins=json.dumps(sorted(self._pins), ensure_ascii=False),
            mutes=json.dumps(sorted(self._mutes), ensure_ascii=False),
        )
        self._rebuild_conversations()
        self.headerChanged.emit()

    def _restore_chat(self, key: str) -> None:
        if key in self._hidden_chats:
            self._hidden_chats.remove(key)
            self._submit("set_ui", hidden_chats=json.dumps(sorted(self._hidden_chats)))

    @Slot(str)
    def hideConversation(self, key: str) -> None:
        if not key.startswith(("dm:", "group:")):
            return
        self._hidden_chats.add(key)
        self._submit("set_ui", hidden_chats=json.dumps(sorted(self._hidden_chats)))
        self.unread[key] = 0
        self._submit("mark_read", unread=self.unread)
        if key == self._current:
            self.closeConversation()
            self._submit("set_ui", current_conv="")
        self._rebuild_conversations()

    @Slot(str)
    def markUnread(self, key: str) -> None:
        self.unread[key] = max(1, self.unread.get(key, 0))
        self._submit("mark_read", unread=self.unread)
        self._rebuild_conversations()

    @Slot()
    def markAllRead(self) -> None:
        self.unread.clear()
        self._submit("mark_read", unread={})
        self._rebuild_conversations()

    @Slot(str)
    def markRead(self, key: str) -> None:
        self.unread[key] = 0
        self._submit("mark_read", unread=self.unread)
        self._rebuild_conversations()

    @Slot()
    def showFingerprint(self) -> None:
        if self._current.startswith("dm:"):
            self._submit("fingerprint", username=self._dm_peer(self._current))

    @Slot(str)
    def copyText(self, text: str) -> None:
        QGuiApplication.clipboard().setText(text)
        self.toast.emit("已复制", False)

    # ------------------------------------------------------------ 群邀请
    @Slot()
    def acceptInvite(self) -> None:
        conv = self._current
        if conv.startswith("invite:"):
            self._submit("group_respond", group=conv[7:], accept=True)
        elif conv.startswith("request:"):
            user, group = self._split_request(conv)
            self._submit("group_approve", group=group, username=user, accept=True)

    @Slot()
    def declineInvite(self) -> None:
        conv = self._current
        if conv.startswith("invite:"):
            self._submit("group_respond", group=conv[7:], accept=False)
            self.closeConversation()
        elif conv.startswith("request:"):
            user, group = self._split_request(conv)
            self._submit("group_deny", group=group, username=user)
            self.closeConversation()

    # ------------------------------------------------------------ 通讯录
    @Property("QVariantList", notify=socialChanged)
    def contactList(self) -> list:
        query = self._contact_query.lower()
        rows: list[dict] = []
        groups = sorted(str(name) for name in (self.data.get("groups") or {}))
        friends = []
        for item in self.data.get("friends") or []:
            name = str(item.get("username") or "")
            if not name or name == self.username:
                continue
            display = str(item.get("display_name") or name)
            if query and query not in name.lower() and query not in display.lower():
                continue
            friends.append((display, name, item))
        groups = [g for g in groups if not query or query in g.lower()]
        if groups:
            rows.append({"kind": "header", "title": "群聊", "key": "h:groups"})
            for name in groups:
                avatar = self._avatar(name, group=True)
                rows.append(
                    {
                        "kind": "group",
                        "key": f"group:{name}",
                        "title": name,
                        "subtitle": f"{len((self.data.get('groups') or {}).get(name) or [])} 人",
                        "avatarColor": avatar["color"],
                        "avatarText": avatar["text"],
                        "avatarImage": "",
                    }
                )
        online = self._online()
        letter = None
        for display, name, item in sorted(friends, key=lambda row: (self._letter(row[0]) == "#", self._letter(row[0]), row[0].lower())):
            current = self._letter(display)
            if current != letter:
                letter = current
                rows.append({"kind": "header", "title": current, "key": f"h:{current}"})
            avatar = self._avatar(name, str(item.get("avatar") or ""))
            rows.append(
                {
                    "kind": "person",
                    "key": f"dm:{name}",
                    "title": display,
                    "subtitle": name if display != name else "",
                    "online": name in online,
                    "avatarColor": avatar["color"],
                    "avatarText": avatar["text"],
                    "avatarImage": avatar["image"],
                }
            )
        return rows

    @staticmethod
    def _letter(name: str) -> str:
        text = (name or "").strip()
        if not text:
            return "#"
        ch = text[0].upper()
        if "A" <= ch <= "Z":
            return ch
        try:
            from pypinyin import lazy_pinyin  # type: ignore

            spelled = lazy_pinyin(text[0])
            if spelled and spelled[0][:1].isalpha():
                return spelled[0][:1].upper()
        except Exception:
            pass
        return "#"

    @Property(str, notify=socialChanged)
    def contactPick(self) -> str:
        return self._contact_pick

    @Slot(str)
    def pickContact(self, key: str) -> None:
        self._contact_pick = key
        self.socialChanged.emit()

    @Slot(str)
    def searchContacts(self, query: str) -> None:
        self._contact_query = query.strip()
        if self._contact_query:
            self._submit("search_users", query=self._contact_query)
            self._submit("search_groups", query=self._contact_query)
        else:
            self._friend_results = []
            self._group_hits = []
        self.socialChanged.emit()

    @Property(str, notify=socialChanged)
    def contactQuery(self) -> str:
        return self._contact_query

    @Property("QVariantMap", notify=socialChanged)
    def contactCard(self) -> dict:
        key = self._contact_pick
        if key.startswith("dm:"):
            name = key[3:]
            person = self._person(name)
            avatar = self._avatar(name, str(person.get("avatar") or ""))
            threads = [
                {"conv": conv, "title": self.conv_title(conv), "secret": self._secret(conv)}
                for conv, info in (self.data.get("threads") or {}).items()
                if isinstance(info, dict) and info.get("peer") == name
            ]
            return {
                "kind": "person",
                "name": name,
                "display": str(person.get("display_name") or name),
                "bio": str(person.get("bio") or ""),
                "online": name in self._online(),
                "avatarColor": avatar["color"],
                "avatarText": avatar["text"],
                "avatarImage": avatar["image"],
                "threads": threads,
            }
        if key.startswith("group:"):
            name = key[6:]
            members = list((self.data.get("groups") or {}).get(name) or [])
            avatar = self._avatar(name, group=True)
            return {
                "kind": "group",
                "name": name,
                "display": name,
                "bio": f"{len(members)} 位成员",
                "members": [self._member(m) for m in members],
                "avatarColor": avatar["color"],
                "avatarText": avatar["text"],
                "avatarImage": "",
            }
        return {"kind": key or ""}

    def _card(self, item: dict, **extra: Any) -> dict:
        name = str(item.get("username") or "")
        avatar = self._avatar(name, str(item.get("avatar") or ""))
        result = {
            "name": name,
            "display": str(item.get("display_name") or name),
            "bio": str(item.get("bio") or ""),
            "greeting": str(item.get("greeting") or ""),
            "relation": str(item.get("relation") or ""),
            "avatarColor": avatar["color"],
            "avatarText": avatar["text"],
            "avatarImage": avatar["image"],
        }
        result.update(extra)
        return result

    @Property("QVariantMap", notify=socialChanged)
    def requests(self) -> dict:
        data = self.data
        return {
            "incoming": [self._card(item) for item in data.get("incoming") or []],
            "outgoing": [self._card(item) for item in data.get("outgoing") or []],
            "rejected": [self._card(item) for item in data.get("rejected") or []],
            "blocked": [self._card(item) for item in data.get("blocked") or []],
            "results": [
                self._card(item, relation=self._relation(str(item.get("username") or ""), str(item.get("relation") or "")))
                for item in self._friend_results
            ]
            if self._contact_query
            else [],
            "groupResults": [dict(item) for item in self._group_hits] if self._contact_query else [],
            "groupInvites": [dict(item) for item in data.get("group_incoming") or []],
            "groupOutgoing": [dict(item) for item in data.get("group_outgoing") or []],
            "groupRequests": [dict(item) for item in data.get("group_requests") or []],
            "groupJoining": [dict(item) for item in data.get("group_joining") or []],
        }

    def _relation(self, name: str, fallback: str) -> str:
        if name == self.username:
            return "self"
        for key, relation in (("friends", "friend"), ("outgoing", "outgoing"), ("incoming", "incoming"), ("blocked", "blocked")):
            if any(str(item.get("username")) == name for item in self.data.get(key) or []):
                return relation
        return "none" if fallback in {"friend", "outgoing", "incoming", "blocked", ""} else fallback

    @Slot(str, str)
    def friendRequest(self, name: str, greeting: str) -> None:
        self._submit("friend_request", username=name, greeting=greeting or f"我是 {self.myName}")

    @Slot(str, bool)
    def friendRespond(self, name: str, accept: bool) -> None:
        self._submit("friend_respond", username=name, accept=accept)

    @Slot(str)
    def friendRemove(self, name: str) -> None:
        self._submit("friend_remove", username=name)
        if self._contact_pick == f"dm:{name}":
            self._contact_pick = ""
            self.socialChanged.emit()

    @Slot(str)
    def friendBlock(self, name: str) -> None:
        self._submit("friend_block", username=name)

    @Slot(str, bool)
    def groupRespond(self, group: str, accept: bool) -> None:
        self._submit("group_respond", group=group, accept=accept)

    @Slot(str, str, bool)
    def groupApprove(self, group: str, name: str, accept: bool) -> None:
        if accept:
            self._submit("group_approve", group=group, username=name, accept=True)
        else:
            self._submit("group_deny", group=group, username=name)

    @Slot(str)
    def groupJoin(self, group: str) -> None:
        self._submit("group_join", group=group)

    @Slot(str)
    def openFriendChat(self, name: str) -> None:
        name = name.split("#", 1)[0]
        threads = self.data.get("threads") or {}
        convs = sorted(
            (conv for conv, info in threads.items() if isinstance(info, dict) and info.get("peer") == name),
            key=lambda conv: float((threads.get(conv) or {}).get("created") or 0),
        )
        if convs:
            self.openConversation(convs[-1])
            return
        recent = {str(row.get("conv")) for row in self.data.get("recent") or []}
        if f"dm:{name}" in recent or name in (self.data.get("sessions") or {}):
            self.openConversation(f"dm:{name}")
            return
        self._submit("create_thread", username=name, level="low")

    @Slot(str)
    def openSecretChat(self, name: str) -> None:
        self._submit("create_thread", username=name.split("#", 1)[0], level="high")

    @Property("QVariantList", notify=socialChanged)
    def friends(self) -> list:
        result = []
        for item in self.data.get("friends") or []:
            name = str(item.get("username") or "")
            if not name or name == self.username:
                continue
            avatar = self._avatar(name, str(item.get("avatar") or ""))
            result.append(
                {
                    "name": name,
                    "display": str(item.get("display_name") or name),
                    "avatarColor": avatar["color"],
                    "avatarText": avatar["text"],
                    "avatarImage": avatar["image"],
                }
            )
        return sorted(result, key=lambda row: row["display"].lower())

    @Property(int, constant=True)
    def maxGroupMembers(self) -> int:
        return MAX_GROUP_MEMBERS - 1

    @Slot(str, str)
    def newChat(self, name: str, level: str) -> None:
        if name:
            self._submit("create_thread", username=name, level="high" if level == "high" else "low")

    @Slot(str, "QVariantList")
    def newGroup(self, name: str, members: list) -> None:
        names = [str(m) for m in members or [] if m]
        if not names:
            self.toast.emit("至少选一位好友", True)
            return
        if not name.strip():
            picked = [self._display(n) for n in names[:3]]
            name = "、".join(picked) + ("等" if len(names) > 3 else "")
        name = name.strip()[:32]
        try:
            validate_group_name(name)
        except ProtocolError as exc:
            self.toast.emit(str(exc), True)
            return
        self._submit("create_group", name=name, members=names)

    # ------------------------------------------------------------ 朋友圈
    @Property("QVariantList", notify=stateChanged)
    def moments(self) -> list:
        result = []
        for item in self.data.get("moments") or []:
            entry = dict(item)
            author = str(entry.get("author") or "")
            avatar = self._avatar(author, str(entry.get("avatar") or ""))
            entry["avatarColor"] = avatar["color"]
            entry["avatarText"] = avatar["text"]
            entry["avatarImage"] = avatar["image"]
            entry["name"] = str(entry.get("display_name") or author)
            image = str(entry.get("image") or "")
            entry["imageUrl"] = self.images.put_avatar("jpeg:" + image) if image else ""
            entry.pop("image", None)
            entry["clock"] = self._moment_clock(float(entry.get("created") or 0))
            entry["likeNames"] = "，".join(
                str(p.get("display_name") or p.get("username") or "") for p in entry.get("like_people") or []
            )
            comments = []
            for comment in entry.get("comments") or []:
                row = dict(comment)
                row["name"] = str(row.get("display_name") or row.get("author") or "")
                comments.append(row)
            entry["comments"] = comments
            result.append(entry)
        return result

    @staticmethod
    def _moment_clock(ts: float) -> str:
        if not ts:
            return ""
        delta = time.time() - ts
        if delta < 60:
            return "刚刚"
        if delta < 3600:
            return f"{int(delta // 60)}分钟前"
        if delta < 86400:
            return f"{int(delta // 3600)}小时前"
        if delta < 86400 * 2:
            return "昨天"
        return time.strftime("%m月%d日", time.localtime(ts))

    @Slot(str, str, str)
    def postMoment(self, body: str, image_path: str, visibility: str) -> None:
        image = ""
        if image_path:
            if image_path.startswith("file:"):
                image_path = QUrl(image_path).toLocalFile()
            from src.gui.media import jpeg_token
            from src.social import MAX_MOMENT_IMAGE_CHARS

            try:
                image = jpeg_token(image_path, max_edge=320, max_chars=MAX_MOMENT_IMAGE_CHARS)
            except ValueError as exc:
                self.toast.emit(str(exc), True)
                return
        if not body.strip() and not image:
            self.toast.emit("写点什么再发表", True)
            return
        self._submit("moment_post", body=body.strip(), image=image, visibility=visibility or "friends")

    @Slot(str)
    def likeMoment(self, moment_id: str) -> None:
        self._submit("moment_like", id=moment_id)

    @Slot(str, str, str)
    def commentMoment(self, moment_id: str, body: str, reply_to: str) -> None:
        if body.strip():
            self._submit("moment_comment", id=moment_id, body=body.strip(), reply_to=reply_to)

    @Slot(str)
    def deleteMoment(self, moment_id: str) -> None:
        self._submit("moment_delete", id=moment_id)

    @Slot()
    def refreshSocial(self) -> None:
        self._submit("refresh_social")

    # ------------------------------------------------------------ 文件
    @Property("QVariantList", notify=stateChanged)
    def files(self) -> list:
        result = []
        for item in self.data.get("dropbox") or []:
            row = dict(item)
            name = str(row.get("name") or "")
            row["color"] = file_color(name)
            row["sizeText"] = format_size(int(row.get("size") or 0))
            row["clock"] = list_clock(float(row.get("created") or 0))
            row["peerName"] = self._display(str(row.get("peer") or ""))
            result.append(row)
        return result

    @Slot(str)
    def openPath(self, path: str) -> None:
        if path and Path(path).exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))
        else:
            self.toast.emit("文件不在本机", True)

    @Slot(str)
    def revealPath(self, path: str) -> None:
        if path and Path(path).exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(path).parent)))
        else:
            self.toast.emit("文件不在本机", True)

    # ------------------------------------------------------------ 资料与隐私
    @Slot(str, str)
    def saveProfile(self, display_name: str, bio: str) -> None:
        profile = dict(self.data.get("profile") or {})
        self._submit(
            "profile_set",
            display_name=display_name.strip(),
            bio=bio.strip(),
            avatar=str(profile.get("avatar") or ""),
        )

    @Slot(str)
    def setAvatarImage(self, path: str) -> None:
        if path.startswith("file:"):
            path = QUrl(path).toLocalFile()
        from src.gui.media import jpeg_token
        from src.social import MAX_AVATAR_CHARS

        try:
            token = jpeg_token(path, max_edge=128, max_chars=MAX_AVATAR_CHARS, prefix="jpeg:")
        except ValueError as exc:
            self.toast.emit(str(exc), True)
            return
        self._set_avatar(token)

    @Slot(int)
    def setAvatarPreset(self, index: int) -> None:
        self._set_avatar(f"preset:{index}")

    def _set_avatar(self, token: str) -> None:
        profile = dict(self.data.get("profile") or {})
        self._submit(
            "profile_set",
            display_name=str(profile.get("display_name") or ""),
            bio=str(profile.get("bio") or ""),
            avatar=token,
        )

    @Slot(bool, str, bool, bool)
    def savePrivacy(self, require_approval: bool, moments: str, show_online: bool, searchable: bool) -> None:
        self._submit(
            "privacy_set",
            require_approval=require_approval,
            moments_visibility=moments,
            show_online=show_online,
            searchable=searchable,
        )

    @Property("QVariantList", constant=True)
    def presetColors(self) -> list:
        from src.gui.quick.images import AVATAR_COLORS

        return list(AVATAR_COLORS)

    # ------------------------------------------------------------ 更新
    @Slot()
    def checkUpdate(self) -> None:
        self._run_update_check(manual=True)

    def _run_update_check(self, manual: bool = False) -> None:
        if self._update_busy:
            return
        if manual:
            self._update_error = False
            self._update_status = "正在检查更新…"
            self.updateChanged.emit()

        def work() -> None:
            from src.update import available_update

            try:
                found = available_update()
                error = ""
            except Exception as exc:
                found, error = None, str(exc)
            self.updateChecked.emit(found, error, manual)

        threading.Thread(target=work, daemon=True).start()

    def _show_update_result(self, found: object, error: str, manual: bool) -> None:
        if self._update_busy or (not manual and self._update_error):
            return
        self._update_error = bool(error and manual)
        if error:
            if manual:
                self._update_status = "暂时检查不到更新"
        elif not isinstance(found, dict):
            if manual:
                self._pending_update = None
                self._update_status = "已经是最新版本"
        else:
            self._pending_update = found
            self._update_status = f"发现新版本 {found.get('version')}"
        self.updateChanged.emit()

    @Slot()
    def installUpdate(self) -> None:
        update = self._pending_update
        if not update or self._update_busy:
            return
        self._update_busy = True
        self._update_error = False
        self._show_update_progress("正在下载更新…")

        def work() -> None:
            try:
                from src.update import install_update

                install_update(update, self.updateProgress.emit)
                error = ""
            except Exception as exc:
                error = str(exc) or "更新失败"
            self.updateFinished.emit(error)

        threading.Thread(target=work, daemon=True).start()

    @Slot(str)
    def _show_update_progress(self, status: str) -> None:
        self._update_status = status
        self.updateChanged.emit()

    @Slot(str)
    def _finish_update(self, error: str) -> None:
        self._update_busy = False
        if error:
            self._update_error = True
            self._show_update_progress(error)
            self.toast.emit(error, True)
            return
        self._update_status = "更新已开始，软件即将重新打开"
        self.updateChanged.emit()
        QGuiApplication.quit()

    # ------------------------------------------------------------ 会议室
    @Property("QVariantMap", notify=roomChanged)
    def room(self) -> dict:
        view = dict(self._room_view)
        messages = []
        for msg in view.get("messages") or []:
            row = dict(msg)
            row["clock"] = message_clock(float(row.get("timestamp") or 0) / (1000 if float(row.get("timestamp") or 0) > 1e11 else 1))
            row["mine"] = row.get("senderId") == self.username
            avatar = self._person_avatar(str(row.get("senderId") or ""))
            row["avatarColor"] = avatar["color"]
            row["avatarText"] = avatar["text"]
            row["avatarImage"] = avatar["image"]
            messages.append(row)
        view["messages"] = messages
        view["recent"] = list(self._room_ids)
        view["error"] = self._room_error
        view["active"] = bool(view.get("room"))
        return view

    @Slot(object)
    def on_room_state(self, view: object) -> None:
        self._room_view = dict(view) if isinstance(view, dict) else {}
        room = str(self._room_view.get("room") or "")
        if room and room not in self._room_ids:
            self._room_ids.insert(0, room)
            self._room_ids = self._room_ids[:12]
            self._submit("set_ui", rooms=",".join(self._room_ids))
        self._room_error = ""
        self.roomChanged.emit()

    @Slot()
    def createRoom(self) -> None:
        from src.room.signaling import new_room_id

        self._room_error = ""
        self._submit("room_create", room=new_room_id())

    @Slot(str)
    def joinRoom(self, text: str) -> None:
        from src.room.signaling import clean_room_id

        raw = text.strip()
        if raw.startswith("tomchat://room/"):
            raw = raw[len("tomchat://room/") :]
        try:
            room = clean_room_id(raw)
        except Exception as exc:
            self._room_error = str(exc) or "房间号不对"
            self.roomChanged.emit()
            return
        self._room_error = ""
        self._submit("room_join", room=room)

    @Slot()
    def leaveRoom(self) -> None:
        self._submit("room_leave")

    @Slot(str)
    def sendRoom(self, text: str) -> None:
        if text.strip():
            self._submit("room_send", text=text.strip())

    @Slot(bool)
    def roomTyping(self, on: bool) -> None:
        self._submit("room_typing", on=on)

    # ------------------------------------------------------------ 通话
    @Property("QVariantMap", notify=callChanged)
    def call(self) -> dict:
        state = dict(self._call)
        phase = str(state.get("phase") or "idle")
        peer = str(state.get("peer") or "")
        started = state.get("started")
        clock = ""
        if phase == "active" and started:
            from src.call import elapsed_seconds, format_call_clock

            clock = format_call_clock(elapsed_seconds(float(started)))
        avatar = self._person_avatar(peer) if peer else {"color": "", "text": "", "image": ""}
        return {
            "phase": phase,
            "peer": peer,
            "title": self._display(peer) if peer else "",
            "role": str(state.get("role") or ""),
            "media": str(state.get("media") or "audio"),
            "path": str(state.get("path") or ""),
            "clock": clock,
            "muted": self._muted,
            "cameraOff": self._camera_off,
            "cameraNote": self._camera_note,
            "sharing": self._call_screen.sharing,
            "remoteSharing": self._remote_share,
            "avatarColor": avatar["color"],
            "avatarText": avatar["text"],
            "avatarImage": avatar["image"],
        }

    @Slot(bool)
    def dial(self, video: bool) -> None:
        conv = self._current
        if not conv.startswith("dm:"):
            return
        self.dialPeer(self._dm_peer(conv), video)

    @Slot(str, bool)
    def dialPeer(self, peer: str, video: bool) -> None:
        if self._call.get("phase") not in {"idle", "", None}:
            self.toast.emit("正在通话", False)
            return
        if not self._dm_allowed(peer):
            self.toast.emit("需要对方同意好友申请后才能通话", True)
            return
        if self._recording:
            self.cancelRecording()
        self.player.stop()
        self._camera_off = False
        self._muted = False
        from src.gui import permissions

        # 拨号前就把授权问好，接通后不会因为等授权而没声音、黑屏。
        permissions.request(permissions.MICROPHONE)
        if video:
            permissions.request(permissions.CAMERA)
        self._submit("call_invite", peer=peer, video=video)

    @Slot()
    def acceptCall(self) -> None:
        from src.gui import permissions

        permissions.request(permissions.MICROPHONE)
        if self._call.get("media") == "video":
            permissions.request(permissions.CAMERA)
        self._submit("call_accept")

    @Slot()
    def rejectCall(self) -> None:
        self._submit("call_reject")

    @Slot()
    def hangup(self) -> None:
        self._submit("call_hangup")

    @Slot(object)
    def on_call_state(self, state: object) -> None:
        if not isinstance(state, dict):
            return
        was = str(self._call.get("phase") or "idle")
        self._call = dict(state)
        phase = str(state.get("phase") or "idle")
        if phase == "active" and was != "active":
            self._start_call_media()
        elif phase != "active" and was == "active":
            self._stop_call_media()
        if phase == "idle":
            self._muted = False
            self._camera_off = False
            self._remote_share = False
            self.images.clear_frame("remote")
            self.images.clear_frame("local")
        if phase == "active":
            self._clock_timer.start()
        else:
            self._clock_timer.stop()
        self.callChanged.emit()

    def _start_call_media(self) -> None:
        self._stop_call_media()
        notes = []
        mic = self._call_capture.start(self._on_call_pcm, self._media_error)
        if mic:
            notes.append(mic)
        speaker = self._call_playback.start()
        if speaker:
            notes.append(speaker)
        if notes:
            self.toast.emit("，".join(notes), True)
        if self._call.get("media") == "video" and not self._camera_off:
            self._start_camera()
        self._share_timer.start()

    def _start_camera(self) -> None:
        self._camera_note = ""
        self._camera_frames_at_start = self._local_frames
        note = self._call_camera.start(self._on_call_jpeg, self._camera_error)
        if note:
            self._camera_error(note)
        else:
            self._camera_watch.start()

    def _camera_error(self, text: str) -> None:
        self._camera_watch.stop()
        self._camera_note = text
        self.toast.emit(text, True)
        self.callChanged.emit()

    def _check_camera_frames(self) -> None:
        if (
            self._local_frames != self._camera_frames_at_start
            or self._camera_off
            or self._call_screen.sharing
            or self._call.get("phase") != "active"
        ):
            return
        from src.gui import permissions

        if permissions.status(permissions.CAMERA) == "granted":
            self._camera_error("摄像头没有画面，可能正被其他应用占用")
        else:
            self._camera_error(permissions.denied_text(permissions.CAMERA))

    def _stop_call_media(self) -> None:
        self._camera_watch.stop()
        self._camera_note = ""
        self._call_capture.stop()
        self._call_playback.stop()
        self._call_camera.stop()
        self._call_screen.stop()
        self._share_timer.stop()

    def _media_error(self, text: str) -> None:
        self.toast.emit(text, True)

    def _on_call_pcm(self, pcm: bytes) -> None:
        if self._muted or self._call.get("phase") != "active":
            return
        self.worker.push_call_audio(pcm)

    def _on_call_jpeg(self, jpeg: bytes) -> None:
        if self._camera_off or self._call.get("phase") != "active" or self._call_screen.sharing:
            return
        if self.images.put_frame_jpeg("local", jpeg):
            if self._camera_note:
                self._camera_note = ""
                self.callChanged.emit()
            self._local_frames += 1
            self.callFrame.emit("local", self._local_frames)
        self.worker.push_call_video(jpeg)

    def _on_screen_jpeg(self, jpeg: bytes) -> None:
        if self._call.get("phase") != "active" or not self._call_screen.sharing:
            return
        self.worker.push_call_video(jpeg)

    @Slot(object)
    def on_call_audio(self, pcm: object) -> None:
        if self._call.get("phase") == "active" and isinstance(pcm, (bytes, bytearray)):
            self._call_playback.push(bytes(pcm))

    @Slot(object)
    def on_call_video(self, jpeg: object) -> None:
        if self._call.get("phase") != "active" or not isinstance(jpeg, (bytes, bytearray)):
            return
        if not self.images.put_frame_jpeg("remote", bytes(jpeg)):
            return
        width, height = self.images.frame_size("remote")
        self._remote_at = time.monotonic()
        sharing = width >= 480 and height >= 360 and width * height > 480 * 360
        if sharing != self._remote_share:
            self._remote_share = sharing
            self.callChanged.emit()
        self._remote_frames += 1
        self.callFrame.emit("remote", self._remote_frames)

    def _check_remote_share(self) -> None:
        if self._remote_share and time.monotonic() - self._remote_at > 2.0:
            self._remote_share = False
            self.callChanged.emit()

    @Slot()
    def toggleCallMute(self) -> None:
        self._muted = not self._muted
        self.callChanged.emit()

    @Slot()
    def toggleCamera(self) -> None:
        if self._call_screen.sharing:
            return
        self._camera_off = not self._camera_off
        if self._camera_off:
            self._camera_watch.stop()
            self._camera_note = ""
            self._call_camera.stop()
            self.images.clear_frame("local")
            self._local_frames += 1
            self.callFrame.emit("local", self._local_frames)
        elif self._call.get("phase") == "active":
            self._start_camera()
        self.callChanged.emit()

    @Slot()
    def toggleShare(self) -> None:
        if self._call.get("phase") != "active":
            return
        if self._call_screen.sharing:
            self._call_screen.stop()
            if self._call.get("media") == "video" and not self._camera_off:
                self._start_camera()
            self.callChanged.emit()
            return
        self._call_camera.stop()
        note = self._call_screen.start(self._on_screen_jpeg)
        if note:
            self.toast.emit(note, True)
            if self._call.get("media") == "video" and not self._camera_off:
                self._start_camera()
        self.callChanged.emit()

    def _call_note(self, conv: str, body: str, history_id: int = 0) -> None:
        if not body:
            return
        if conv and conv == self._current:
            self.append_message("系统", body, time.time(), mine=False, kind="chat", history_id=history_id)
        elif conv:
            self._restore_chat(conv)
            self.unread[conv] = self.unread.get(conv, 0) + 1
            self._submit("mark_read", unread=self.unread)
            self._rebuild_conversations()

    # ------------------------------------------------------------ 关闭
    def shutdown(self) -> None:
        if self._recording:
            self.recorder.stop()
        self.player.stop()
        if self._call.get("phase") not in {"idle", "", None}:
            self._submit("call_hangup")
        self._stop_call_media()

    @Slot(str, result=str)
    def avatarUrlFor(self, avatar: str) -> str:
        return self.images.put_avatar(avatar)
