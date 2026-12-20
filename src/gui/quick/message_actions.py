"""聊天窗口的批量操作；附件只引用本机缓存，收藏不上传。"""

from __future__ import annotations

import time
import uuid
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, Property, Signal, Slot

if TYPE_CHECKING:
    from src.gui.quick.controller import ChatController


class MessageActions(QObject):
    favoritesChanged = Signal()
    recipientsChanged = Signal()

    def __init__(self, chat: ChatController) -> None:
        super().__init__(chat)
        self.chat = chat
        self._favorites: list[dict] = []
        chat.worker.actionResult.connect(self._result)
        chat.socialChanged.connect(self.recipientsChanged)

    @Property("QVariantList", notify=recipientsChanged)
    def recipients(self) -> list:
        targets = [dict(f, name="dm:" + f["name"]) for f in self.chat.friends]
        for group in self.chat.data.get("groups") or {}:
            targets.append({"name": "group:" + group, "display": group, "avatarText": "群", "avatarColor": "#65AADD"})
        return targets

    @Property("QVariantList", notify=favoritesChanged)
    def favorites(self) -> list:
        return self._favorites

    @Slot(str, bool, object)
    def _result(self, action: str, ok: bool, data: object) -> None:
        if ok and action == "hide_history" and isinstance(data, dict):
            if data["conv"] == self.chat.currentConv:
                hidden = set(data["ids"])
                self.chat._items = [m for m in self.chat._items if m.history_id not in hidden]
                self.chat._publish()
            return
        if not ok or action not in {"favorites_list", "favorites_add", "favorites_remove"}:
            return
        if action == "favorites_add":
            self.chat.toast.emit("已收藏到本机", False)
        if isinstance(data, list):
            self._favorites = data
            self.favoritesChanged.emit()

    @Slot()
    def load(self) -> None:
        self.chat.worker.submit("favorites_list")

    @Slot(str)
    def remove(self, item_id: str) -> None:
        self.chat.worker.submit("favorites_remove", item_id=item_id)

    @Slot(str, result=bool)
    def saveNote(self, text: str) -> bool:
        text = text.strip()
        if not text or len(text.encode()) > 48 * 1024:
            self.chat.toast.emit("笔记不能为空或超过 48 KB", True)
            return False
        entry = {"id": uuid.uuid4().hex, "text": text, "media": "note", "source": "我的笔记",
                 "sender": self.chat.myName, "date": time.strftime("%Y-%m-%d %H:%M"), "name": ""}
        self.chat.worker.submit("favorites_add", items=[entry])
        return True

    def _selected(self, keys: list) -> list:
        wanted = set(keys)
        items = [m for m in self.chat._items if m.kind == "message" and m.key in wanted]
        if not 1 <= len(items) <= 100 or len(items) != len(wanted):
            self.chat.toast.emit("消息已变化，请重新选择（最多 100 条）", True)
            return []
        return items

    @Slot("QVariantList", result=bool)
    def deleteSelected(self, keys: list) -> bool:
        items = self._selected(keys)
        if not items:
            return False
        if any(not m.history_id or m.state != "accepted" for m in items):
            self.chat.toast.emit("请选择已收发完成的聊天记录", True)
            return False
        self.chat.worker.submit("hide_history", conv=self.chat.currentConv, ids=[m.history_id for m in items])
        return True

    def _entries(self, keys: list) -> list[dict]:
        chat = self.chat
        conv = chat.currentConv
        if not conv or chat._secret(conv):
            chat.toast.emit("私密聊天不支持收藏或转发", True)
            return []
        entries = []
        for item in self._selected(keys):
            a = item.attachment or {}
            media = str(a.get("media") or ("file" if a else ""))
            if item.state != "accepted" or media in {"call", "voice"} or not a.get("can_save", True):
                chat.toast.emit("请选择已收发完成的文字、图片、视频或文件", True)
                return []
            if a and not (a.get("id") or a.get("file_id") or a.get("path")):
                chat.toast.emit("附件不在本机", True)
                return []
            entries.append({
                "id": uuid.uuid4().hex, "conv": conv, "source": chat.conv_title(conv),
                "sender": chat._display(item.sender), "date": time.strftime("%Y-%m-%d %H:%M", time.localtime(item.ts)),
                "text": item.body, "media": media, "name": a.get("name", ""), "mime": a.get("mime", ""),
                "path": "" if a.get("encrypted") else a.get("path", ""), "size": a.get("size", 0),
                "digest": a.get("sha256", ""),
                "cacheId": a.get("id") or a.get("file_id") or "",
            })
        return entries

    @Slot("QVariantList", result=bool)
    def collect(self, keys: list) -> bool:
        entries = self._entries(keys)
        if not entries:
            return False
        self.chat.worker.submit("favorites_add", items=entries)
        return True

    def _favorite(self, item_id: str) -> dict | None:
        return next((f for f in self._favorites if f["id"] == item_id), None)

    @Slot(str)
    def openFavorite(self, item_id: str) -> None:
        entry = self._favorite(item_id)
        if not entry:
            return
        if entry.get("cacheId") and entry["media"] == "image":
            self.chat.worker.submit("open_image", id=entry["cacheId"], title=entry["name"])
        elif entry.get("cacheId") and entry["media"] == "video":
            self.chat.worker.submit("materialize_video", file_id=entry["cacheId"], title=entry["name"])
        else:
            self.chat.openPath(entry.get("path", ""))

    @Slot("QVariantList", "QVariantList", bool, str, result=bool)
    def forward(self, keys: list, targets: list, merge: bool, favorite_id: str) -> bool:
        entries = [self._favorite(favorite_id)] if favorite_id else self._entries(keys)
        if not entries or not all(entries):
            return False
        targets = list(dict.fromkeys(targets))
        allowed = {t["name"] for t in self.recipients}
        if not 1 <= len(targets) <= 9 or not allowed.issuperset(targets):
            self.chat.toast.emit("请重新选择好友或群聊", True)
            return False
        for entry in entries:
            if self.chat._secret(entry.get("conv", "")):
                self.chat.toast.emit("私密聊天不能转发", True)
                return False
            if entry["media"] not in {"", "note"}:
                if merge:
                    self.chat.toast.emit("含有附件时请逐条转发", True)
                    return False
                if not entry["cacheId"] and not Path(entry["path"]).is_file():
                    self.chat.toast.emit("文件不在本机", True)
                    return False
        if merge:
            transcript = "\n\n".join(f"{e['sender']}  {e['date']}\n{e['text']}" for e in entries)
            entries = [{"media": "", "text": f"【{entries[0]['source']}的聊天记录】\n\n{transcript}"}]
        if any(len(e["text"].encode()) > 48 * 1024 for e in entries):
            self.chat.toast.emit("消息过长，请分批转发", True)
            return False
        for target in targets:
            self.chat._restore_chat(target)
            for entry in entries:
                local_id = uuid.uuid4().hex
                text = entry["text"]
                attachment = None
                if entry["media"] in {"", "note"}:
                    self.chat.worker.submit("send", conv=target, local_id=local_id, text=text)
                else:
                    attachment = {k: entry[k] for k in ("name", "mime", "media", "path", "size")}
                    forward = {"expected_digest": entry["digest"], "forward_id": entry["cacheId"],
                               "source_conv": entry["conv"]}
                    attachment["forward"] = forward
                    self.chat.worker.submit("send_file", conv=target, local_id=local_id, name=entry["name"],
                                            mime=entry["mime"], path=entry["path"], caption=text, **forward)
                if target == self.chat.currentConv:
                    self.chat.append_message(self.chat.me, text, time.time(), mine=True, state="sending",
                                             local_id=local_id, attachment=attachment)
        self.chat.toast.emit("已加入发送队列", False)
        return True
