"""在独立 QThread 内运行 ChatEngine、asyncio、SQLite 与 WebSocket。"""

from __future__ import annotations

import asyncio
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from PySide6.QtCore import QThread, Signal

from src.attachments import attachment_root, attachment_view, preview_text
from src.client import (
    IMAGE_PREVIEW_LIMIT,
    ChatEngine,
    engine_loop_factory,
    restore_account_vault,
    split_dm_conv,
)
from src.endpoints import default_host, default_port, remember_connected_uri, resolve_connection_uris
from src.paths import user_db_path
from src.protocol import ProtocolError, fingerprint
from src.transport import websocket_uri
from src.room.session import RoomSession
from src.voice import wav_to_pcm


@dataclass(frozen=True)
class ConnectionConfig:
    username: str
    password: str
    host: str = default_host()
    port: int = default_port()
    db_path: str = ""
    intent: str = "auto"

    @property
    def uri(self) -> str:
        return websocket_uri(self.host, self.port)


class EngineWorker(QThread):
    ready = Signal(object)
    snapshot = Signal(object)
    incoming = Signal(object)
    historyReady = Signal(str, object)
    searchReady = Signal(object)
    messageState = Signal(str, str, str)
    fileProgress = Signal(str, "qlonglong", "qlonglong")
    actionResult = Signal(str, bool, object)
    connectionChanged = Signal(bool, str)
    fatalError = Signal(str)
    callState = Signal(object)
    callAudio = Signal(object)
    callVideo = Signal(object)
    roomState = Signal(object)

    def __init__(self, config: ConnectionConfig) -> None:
        super().__init__()
        self.config = config
        self._loop: asyncio.AbstractEventLoop | None = None
        self._commands: asyncio.Queue[tuple[str, dict[str, Any]]] | None = None
        self._pending: list[tuple[str, dict[str, Any]]] = []
        self._pending_lock = threading.Lock()
        self._stopping = False
        self.engine: ChatEngine | None = None
        self.room: RoomSession | None = None

    def submit(self, action: str, **payload: Any) -> None:
        item = (action, payload)
        loop = self._loop
        queue = self._commands
        if loop is not None and queue is not None and loop.is_running():
            loop.call_soon_threadsafe(queue.put_nowait, item)
            return
        with self._pending_lock:
            self._pending.append(item)

    def stop_async(self) -> None:
        self.submit("stop")

    def run(self) -> None:
        try:
            asyncio.run(self._main(), loop_factory=engine_loop_factory())
        except Exception as exc:
            self.fatalError.emit(str(exc))

    async def _main(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._commands = asyncio.Queue()
        with self._pending_lock:
            for item in self._pending:
                self._commands.put_nowait(item)
            self._pending.clear()
        try:
            await self._open_engine()
            self.ready.emit(self._snapshot())
            inbox_task = asyncio.create_task(self._pump_inbox())
            commands_task = asyncio.create_task(self._pump_commands())
            await commands_task
            inbox_task.cancel()
            await asyncio.gather(inbox_task, return_exceptions=True)
        finally:
            if self.room is not None:
                await self.room.leave()
                self.room = None
            if self.engine is not None:
                await self.engine.close()
                self.engine = None
            self.connectionChanged.emit(False, "已退出")

    async def _connect_engine(self, engine: ChatEngine, config: ConnectionConfig) -> None:
        last_error: Exception | None = None
        for round_index in range(4):
            if round_index:
                self.connectionChanged.emit(False, "还没连上，正在重新查找服务器…")
                await asyncio.sleep(0.25)
            uris = await asyncio.to_thread(
                resolve_connection_uris, config.host, config.port, refresh=round_index > 0
            )
            for index, uri in enumerate(uris):
                try:
                    if index or round_index:
                        self.connectionChanged.emit(False, "正在改连当前服务器…")
                    await engine.connect(uri, intent=config.intent, defer_sync=True)
                    remember_connected_uri(uri)
                    return
                except ProtocolError:
                    await engine.drop_connection()
                    raise
                except Exception as exc:
                    last_error = exc
                    await engine.drop_connection()
        if last_error is not None:
            raise last_error
        raise RuntimeError("连不上服务器")

    async def _restore_account(self, config: ConnectionConfig, db_path: str) -> None:
        last_error: Exception | None = None
        for round_index in range(4):
            if round_index:
                self.connectionChanged.emit(False, "还没连上，正在重新查找服务器…")
                await asyncio.sleep(0.25)
            uris = await asyncio.to_thread(
                resolve_connection_uris, config.host, config.port, refresh=round_index > 0
            )
            for uri in uris:
                try:
                    await restore_account_vault(uri, config.username, config.password, db_path)
                    remember_connected_uri(uri)
                    return
                except ProtocolError:
                    self._discard_db(db_path)
                    raise
                except Exception as exc:
                    last_error = exc
                    self._discard_db(db_path)
        if last_error is not None:
            raise last_error
        raise RuntimeError("连不上服务器")

    def _discard_db(self, db_path: str) -> None:
        from pathlib import Path

        for suffix in ("", "-wal", "-shm"):
            Path(db_path + suffix).unlink(missing_ok=True)

    async def _open_engine(self) -> None:
        config = self.config
        db_path = config.db_path or user_db_path(config.username)
        from pathlib import Path

        from src.store import ClientStore

        existed = False
        if Path(db_path).is_file():
            probe = ClientStore(db_path)
            existed = probe.exists()
            probe.conn.close()
        restored = False
        if config.intent in {"login", "auto"} and not existed:
            self.connectionChanged.emit(False, "正在从服务器取回这个账号…")
            try:
                await self._restore_account(config, db_path)
                restored = True
                existed = True
            except ProtocolError as exc:
                # auto：服务器上还没有这个账号时，下面照常注册新账号。
                if config.intent != "auto" or "不存在" not in str(exc):
                    raise
        if config.intent == "register" and existed:
            raise RuntimeError("这台电脑已经有这个账号，请直接登录")
        self.connectionChanged.emit(False, "正在注册…" if config.intent == "register" else "正在解锁本地保险库…")
        try:
            engine = ChatEngine.open(config.username, config.password, db_path)
        except Exception:
            if (config.intent == "register" and not existed) or restored:
                self._discard_db(db_path)
            raise
        engine.on_file_progress = self._emit_file_progress
        engine.on_file_retry = self._on_file_retry
        engine.on_call = self._emit_call_state
        engine.on_call_audio = self._emit_call_audio
        engine.on_call_video = self._emit_call_video
        self.room = RoomSession(engine.username, engine.request, self._emit_room)

        async def on_room(msg: dict[str, Any]) -> None:
            session = self.room
            if session is not None:
                await session.handle_server(msg)

        engine.on_room = on_room
        self.engine = engine
        outbox_before = set(engine.store.list_outbox_peers())
        self.connectionChanged.emit(False, "正在连接树莓派…")
        try:
            await self._connect_engine(engine, config)
        except Exception:
            await engine.close()
            self.engine = None
            if (config.intent == "register" and not existed) or restored:
                self._discard_db(db_path)
            raise
        outbox_after = set(engine.store.list_outbox_peers())
        for local_id, conv, _body, state, _ts in engine.store.pending_message_statuses():
            if state != "sending":
                continue
            job = engine.store.load_file_job(local_id)
            if job is not None:
                if job.get("uploaded"):
                    engine.store.update_message_status(local_id, "accepted")
                elif not job.get("waiting") and not engine.outgoing_file_pending(local_id):
                    engine.store.update_message_status(local_id, "failed")
                continue
            peer = split_dm_conv(conv)[0] if conv.startswith("dm:") else None
            recovered = (
                peer in outbox_before and peer not in outbox_after
            ) or (
                conv.startswith("group:") and bool(outbox_before) and not outbox_after
            )
            engine.store.update_message_status(
                local_id, "accepted" if recovered else "failed"
            )
        self.connectionChanged.emit(True, "端到端加密连接已建立")

    def _snapshot(self) -> dict[str, Any]:
        assert self.engine is not None
        engine = self.engine
        recent = [
            {
                "conv": conv,
                "sender": sender,
                "body": preview_text(body),
                "ts": ts,
            }
            for conv, sender, body, ts in engine.store.recent_messages()
        ]
        sessions = {
            peer: state.dh_ratchet_count for peer, state in engine.sessions.items()
        }
        fingerprints = {
            peer: " ".join(fingerprint(keys[0]).split()[:8])
            for peer, keys in engine.peer_keys.items()
        }
        return {
            "username": engine.username,
            "connected": engine.connected,
            "online": sorted(engine.online_users),
            "groups": dict(engine.groups),
            "conversation_privacy": engine.store.load_conversation_privacy(),
            "sessions": sessions,
            "threads": dict(engine.threads),
            "fingerprints": fingerprints,
            "recent": recent,
            "unread": engine.store.load_unread(),
            "theme": engine.store.load_ui_value("theme", "system"),
            "rooms": engine.store.load_ui_value("rooms", ""),
            "reduce_motion": engine.store.load_ui_value("reduce_motion", "0") == "1",
            "current_conv": engine.store.load_ui_value("current_conv"),
            "pins": engine.store.load_ui_value("pins", ""),
            "mutes": engine.store.load_ui_value("mutes", ""),
            "hidden": engine.store.load_ui_value("hidden", ""),
            "hidden_chats": engine.store.load_ui_value("hidden_chats", ""),
            "pending": [
                {
                    "local_id": row[0],
                    "conv": row[1],
                    "body": row[2],
                    "state": row[3],
                    "ts": row[4],
                    "attachment": attachment_view(engine.store.path, row[2]),
                }
                for row in engine.store.pending_message_statuses()
            ],
            "friends": list(engine.friends),
            "incoming": list(engine.incoming_requests),
            "outgoing": list(engine.outgoing_requests),
            "blocked": list(engine.blocked_users),
            "rejected": list(engine.rejected_requests),
            "profile": dict(engine.profile),
            "privacy": dict(engine.privacy),
            "moments": list(engine.moments),
            "dropbox": engine.store.list_dropbox(),
            "group_incoming": list(engine.group_incoming),
            "group_outgoing": list(engine.group_outgoing),
            "group_requests": list(engine.group_requests),
            "group_joining": list(engine.group_joining),
        }

    def _emit_file_progress(self, local_id: str, done: int, total: int) -> None:
        self.fileProgress.emit(str(local_id), int(done), int(total))

    def _emit_call_state(self, state: dict[str, Any]) -> None:
        self.callState.emit(dict(state))

    def _emit_call_audio(self, pcm: bytes) -> None:
        self.callAudio.emit(bytes(pcm))

    def _emit_call_video(self, jpeg: bytes) -> None:
        self.callVideo.emit(bytes(jpeg))

    def _emit_room(self, view: dict[str, Any]) -> None:
        self.roomState.emit(dict(view))

    def push_call_audio(self, pcm: bytes) -> None:
        loop = self._loop
        engine = self.engine
        if loop is None or engine is None or not loop.is_running():
            return
        loop.call_soon_threadsafe(engine.offer_call_audio, bytes(pcm))

    def push_call_video(self, jpeg: bytes) -> None:
        loop = self._loop
        engine = self.engine
        if loop is None or engine is None or not loop.is_running():
            return
        loop.call_soon_threadsafe(engine.offer_call_video, bytes(jpeg))

    async def _pump_inbox(self) -> None:
        while not self._stopping:
            assert self.engine is not None
            item = await self.engine.inbox.get()
            self.incoming.emit(asdict(item))
            if item.kind == "sys" and item.error == "连接断开":
                self.connectionChanged.emit(False, "连接断开，正在重连…")
                await self._reconnect()
            self.snapshot.emit(self._snapshot())

    async def _reconnect(self) -> None:
        if self.room is not None:
            await self.room.leave()
            self.room = None
        old = self.engine
        if old is not None:
            await old.close()
            # 关闭时写下的通话记录等提示还在旧收件箱里，先交给界面。
            while not old.inbox.empty():
                item = old.inbox.get_nowait()
                if not (item.kind == "sys" and item.error == "连接断开"):
                    self.incoming.emit(asdict(item))
        attempt = 0
        while not self._stopping:
            attempt += 1
            try:
                if attempt > 1:
                    await asyncio.sleep(min(15, 0.8 * (2 ** min(attempt - 2, 4))))
                await self._open_engine()
                self.connectionChanged.emit(True, "已重新连接")
                return
            except ProtocolError as exc:
                self.fatalError.emit(str(exc))
                return
            except Exception:
                self.connectionChanged.emit(False, "连接断开，正在重新查找服务器…")

    async def _pump_commands(self) -> None:
        assert self._commands is not None
        queues: dict[str, asyncio.Queue] = {}
        workers: set[asyncio.Task] = set()

        async def send_queue(conv: str, queue: asyncio.Queue) -> None:
            # 同一会话仍先发文件信封再发文字，准备大文件不阻塞其它会话或界面命令。
            try:
                while not queue.empty():
                    action, payload = queue.get_nowait()
                    try:
                        await self._handle(action, payload)
                    except Exception as exc:
                        local_id = str(payload.get("local_id", ""))
                        if self.engine is not None:
                            self.engine.store.update_message_status(local_id, "failed")
                        self.messageState.emit(local_id, "failed", str(exc))
            finally:
                queues.pop(conv, None)

        try:
            while True:
                action, payload = await self._commands.get()
                if action == "stop":
                    self._stopping = True
                    return
                if action in {"send", "send_file", "send_voice"}:
                    conv = str(payload.get("conv", ""))
                    if conv not in queues:
                        queues[conv] = asyncio.Queue()
                        task = asyncio.create_task(send_queue(conv, queues[conv]))
                        workers.add(task)
                        task.add_done_callback(workers.discard)
                    queues[conv].put_nowait((action, payload))
                    continue
                try:
                    await self._handle(action, payload)
                except Exception as exc:
                    self.actionResult.emit(action, False, str(exc))
        finally:
            for worker in workers:
                worker.cancel()
            await asyncio.gather(*workers, return_exceptions=True)

    async def _handle(self, action: str, payload: dict[str, Any]) -> None:
        assert self.engine is not None
        engine = self.engine
        if action == "history":
            conv = str(payload["conv"])
            rows = []
            for row_id, sender, body, ts in engine.store.history_rows(conv, limit=1000):
                row: dict[str, Any] = {"history_id": row_id, "sender": sender, "body": body, "ts": ts}
                view = attachment_view(engine.store.path, body)
                if view is not None:
                    row["attachment"] = self._decorate_attachment(conv, view)
                rows.append(row)
            self.historyReady.emit(conv, rows)
        elif action == "hide_history":
            engine.store.hide_history(payload["conv"], payload["ids"])
            self.actionResult.emit(action, True, payload)
            self.snapshot.emit(self._snapshot())
        elif action == "search":
            rows = [
                {
                    "id": row[0],
                    "conv": row[1],
                    "sender": row[2],
                    "body": preview_text(row[3]),
                    "ts": row[4],
                }
                for row in engine.store.search_history(
                    str(payload.get("query", "")),
                    payload.get("conv"),
                    limit=80,
                )
            ]
            self.searchReady.emit(rows)
        elif action == "send":
            await self._send(payload)
        elif action == "send_file":
            await self._send_file(payload)
        elif action == "send_voice":
            await self._send_voice(payload)
        elif action == "call_invite":
            await engine.call_invite(str(payload["peer"]), video=bool(payload.get("video")))
            self.actionResult.emit(action, True, engine.call_view())
        elif action == "call_accept":
            await engine.call_accept()
            self.actionResult.emit(action, True, engine.call_view())
        elif action == "call_reject":
            await engine.call_reject()
            self.actionResult.emit(action, True, engine.call_view())
        elif action == "call_hangup":
            await engine.call_hangup()
            self.actionResult.emit(action, True, engine.call_view())
        elif action == "open_chat":
            username = str(payload["username"])
            await engine.fetch_user(username)
            self.actionResult.emit(action, True, username)
            self.snapshot.emit(self._snapshot())
        elif action == "create_thread":
            username = str(payload["username"])
            level = str(payload.get("level") or "low")
            if level not in {"low", "high"}:
                level = "low"
            await engine.fetch_user(username)
            conv = engine.create_thread(username, level)
            note = "新聊天已创建，对方也会在列表里看到"
            try:
                await engine.announce_thread(conv)
            except Exception:
                engine.last_error = "聊天已创建，通知将在下次连接重试"
                note = "聊天已在本机创建。通知对方会在下次连上时重试"
            self.actionResult.emit(action, True, {"conv": conv, "note": note})
            self.snapshot.emit(self._snapshot())
        elif action == "save_attachment":
            saved_path = engine.save_attachment(
                str(payload.get("conv") or ""),
                str(payload.get("body") or ""),
                str(payload.get("dest") or ""),
                blob_id=str(payload.get("id") or "") or None,
                mime=str(payload.get("mime") or "") or None,
            )
            self.actionResult.emit(action, True, saved_path)
        elif action == "open_image":
            raw = engine.media_plaintext(str(payload.get("id") or ""))
            self.actionResult.emit(
                action,
                True,
                {"title": str(payload.get("title") or "图片"), "data": raw},
            )
        elif action == "open_voice":
            raw = engine.media_plaintext(str(payload.get("id") or ""))
            pcm, rate = wav_to_pcm(raw)
            self.actionResult.emit(
                action,
                True,
                {
                    "pcm": pcm,
                    "rate": rate,
                    "id": str(payload.get("id") or ""),
                    "token": str(payload.get("token") or ""),
                },
            )
        elif action == "fingerprint":
            username = str(payload["username"])
            if username == engine.username:
                key = engine.identity.ik_sign_pub
            else:
                key, *_ = await engine.fetch_user(username)
            self.actionResult.emit(
                action, True, {"username": username, "fingerprint": fingerprint(key)}
            )
        elif action == "users":
            result = await engine.list_users()
            self.actionResult.emit(action, True, result)
        elif action == "create_group":
            await engine.create_group(
                str(payload["name"]), list(payload.get("members", []))
            )
            self.actionResult.emit(action, True, str(payload["name"]))
            self.snapshot.emit(self._snapshot())
        elif action == "mark_read":
            unread = dict(payload.get("unread", {}))
            engine.store.save_unread(unread)
        elif action in {"favorites_list", "favorites_add", "favorites_remove"}:
            if action == "favorites_add":
                engine.store.save_favorites(payload["items"])
            elif action == "favorites_remove":
                engine.store.remove_favorite(payload["item_id"])
            self.actionResult.emit(action, True, engine.store.list_favorites())
        elif action == "set_ui":
            for key, value in payload.items():
                engine.store.save_ui_value(str(key), str(value))
        elif action == "refresh":
            self.snapshot.emit(self._snapshot())
        elif action == "refresh_social":
            await engine.refresh_social()
            self.actionResult.emit(action, True, "")
            self.snapshot.emit(self._snapshot())
        elif action == "friend_request":
            await engine.friend_request(
                str(payload["username"]), str(payload.get("greeting") or "")
            )
            self.actionResult.emit(action, True, str(payload["username"]))
            self.snapshot.emit(self._snapshot())
        elif action == "friend_respond":
            await engine.friend_respond(
                str(payload["username"]), bool(payload.get("accept"))
            )
            self.actionResult.emit(action, True, str(payload["username"]))
            self.snapshot.emit(self._snapshot())
        elif action == "friend_remove":
            await engine.friend_remove(str(payload["username"]))
            self.actionResult.emit(action, True, str(payload["username"]))
            self.snapshot.emit(self._snapshot())
        elif action == "friend_block":
            await engine.friend_block(str(payload["username"]))
            self.actionResult.emit(action, True, str(payload["username"]))
            self.snapshot.emit(self._snapshot())
        elif action == "search_users":
            found = await engine.search_users(str(payload.get("query") or ""))
            self.actionResult.emit(action, True, found)
        elif action == "search_groups":
            found = await engine.search_groups(str(payload.get("query") or ""))
            self.actionResult.emit(action, True, found)
        elif action == "group_respond":
            await engine.respond_group(str(payload["group"]), bool(payload.get("accept")))
            note = "已同意入群" if payload.get("accept") else "已拒绝入群"
            self.actionResult.emit(action, True, note)
            self.snapshot.emit(self._snapshot())
        elif action == "group_approve":
            await engine.approve_group(
                str(payload["group"]),
                str(payload["username"]),
                bool(payload.get("accept")),
            )
            note = "已同意入群" if payload.get("accept") else "已拒绝入群"
            self.actionResult.emit(action, True, note)
            self.snapshot.emit(self._snapshot())
        elif action == "group_join":
            await engine.request_group(str(payload["group"]))
            self.actionResult.emit(action, True, "已申请加入，等待对方同意")
            self.snapshot.emit(self._snapshot())
        elif action == "group_deny":
            await engine.approve_group(str(payload["group"]), str(payload["username"]), False)
            self.actionResult.emit(action, True, "已拒绝入群")
            self.snapshot.emit(self._snapshot())
        elif action == "profile_set":
            saved = await engine.profile_set(
                str(payload.get("display_name") or ""),
                str(payload.get("bio") or ""),
                str(payload.get("avatar") or ""),
            )
            self.actionResult.emit(action, True, saved)
            self.snapshot.emit(self._snapshot())
        elif action == "privacy_set":
            saved = await engine.privacy_set(
                require_approval=bool(payload.get("require_approval", True)),
                moments_visibility=str(payload.get("moments_visibility") or "friends"),
                show_online=bool(payload.get("show_online", True)),
                searchable=bool(payload.get("searchable", True)),
            )
            self.actionResult.emit(action, True, saved)
            self.snapshot.emit(self._snapshot())
        elif action == "moment_post":
            await engine.moment_post(
                str(payload.get("body") or ""),
                str(payload.get("image") or ""),
                str(payload.get("visibility") or "friends"),
            )
            self.actionResult.emit(action, True, "")
            self.snapshot.emit(self._snapshot())
        elif action == "moment_delete":
            await engine.moment_delete(str(payload["id"]))
            self.actionResult.emit(action, True, str(payload["id"]))
            self.snapshot.emit(self._snapshot())
        elif action == "moment_like":
            await engine.moment_like(str(payload["id"]))
            self.actionResult.emit(action, True, str(payload["id"]))
            self.snapshot.emit(self._snapshot())
        elif action == "moment_comment":
            await engine.moment_comment(
                str(payload["id"]),
                str(payload.get("body") or ""),
                str(payload.get("reply_to") or ""),
            )
            self.actionResult.emit(action, True, str(payload["id"]))
            self.snapshot.emit(self._snapshot())
        elif action == "materialize_video":
            path = await engine.materialize_video(str(payload.get("file_id") or ""))
            self.actionResult.emit(
                action,
                True,
                {
                    "path": path,
                    "file_id": str(payload.get("file_id") or ""),
                    "title": str(payload.get("title") or "视频"),
                },
            )
        elif action == "export_video":
            await engine.export_video(str(payload.get("file_id") or ""), str(payload.get("dest") or ""))
            self.actionResult.emit(action, True, "加密副本已保存")
        elif action == "room_create":
            session = self._room()
            await session.create(str(payload.get("room") or ""))
            self.actionResult.emit(action, True, session.view())
        elif action == "room_join":
            session = self._room()
            await session.join(str(payload.get("room") or ""))
            self.actionResult.emit(action, True, session.view())
        elif action == "room_leave":
            session = self._room()
            await session.leave()
            self.actionResult.emit(action, True, session.view())
        elif action == "room_send":
            session = self._room()
            await session.send_text(str(payload.get("text") or ""))
            self.actionResult.emit(action, True, session.view())
        elif action == "room_typing":
            session = self._room()
            await session.set_typing(bool(payload.get("on")))
        else:
            raise ValueError(f"未知 GUI 操作：{action}")

    def _room(self) -> RoomSession:
        if self.room is None:
            raise RuntimeError("会议室还没准备好")
        return self.room

    def _decorate_attachment(self, conv: str, view: dict[str, Any]) -> dict[str, Any]:
        assert self.engine is not None
        view["can_save"] = self.engine._media_save_allowed(conv, str(view.get("mime") or ""))
        if view.get("media") == "voice":
            view["can_save"] = False
        if (
            view.get("media") == "image"
            and view.get("id")
            and not view.get("saved", True)
            and int(view.get("size") or 0) <= IMAGE_PREVIEW_LIMIT
        ):
            try:
                view["data"] = self.engine.media_plaintext(str(view["id"]))
            except Exception:
                view["data"] = b""
        return view

    async def _send(self, payload: dict[str, Any]) -> None:
        assert self.engine is not None
        engine = self.engine
        local_id = str(payload["local_id"])
        conv = str(payload["conv"])
        text = str(payload["text"])
        engine.store.save_message_status(local_id, conv, text, "sending")
        if conv.startswith("dm:"):
            peer, _tid = split_dm_conv(conv)
            history_id = await engine.send_text(text, peer=peer, conv=conv)
        elif conv.startswith("group:"):
            history_id = await engine.send_text(text, group=conv[6:])
        else:
            raise ValueError("会话 ID 无效")
        engine.store.update_message_status(local_id, "accepted")
        self.actionResult.emit("send", True, {"local_id": local_id, "history_id": history_id})
        self.messageState.emit(local_id, "accepted", "")
        self.snapshot.emit(self._snapshot())

    async def _send_file(self, payload: dict[str, Any]) -> None:
        assert self.engine is not None
        engine = self.engine
        local_id = str(payload["local_id"])
        conv = str(payload["conv"])
        caption = str(payload.get("caption") or "")
        label = caption or str(payload.get("name") or "文件")
        engine.store.save_message_status(local_id, conv, label, "sending")
        kwargs: dict[str, Any] = {
            "caption": caption,
            "local_id": local_id,
            "filename": payload.get("name") or None,
            "mime": payload.get("mime") or None,
        }
        if conv.startswith("dm:"):
            peer, _tid = split_dm_conv(conv)
            kwargs["peer"] = peer
            kwargs["conv"] = conv
        elif conv.startswith("group:"):
            kwargs["group"] = conv[6:]
        else:
            raise ValueError("会话 ID 无效")
        kwargs["until_offered"] = True
        if payload.get("source_conv") and engine.store.load_file_job(local_id) is None:
            history = await self._forward_attachment(payload, kwargs)
        else:
            history = await engine.send_file(payload.get("path") or None, **kwargs)
        if engine.outgoing_file_pending(local_id):
            asyncio.create_task(self._finish_offered_file("send_file", local_id, conv))
            self.snapshot.emit(self._snapshot())
            return
        self._accept_sent_file("send_file", local_id, conv, history)

    async def _forward_attachment(self, payload: dict[str, Any], kwargs: dict[str, Any]) -> str:
        assert self.engine is not None
        engine = self.engine
        if engine.store.get_conversation_privacy(payload["source_conv"]) == "high":
            raise ValueError("私密聊天不能转发")
        digest = payload.get("expected_digest")
        if not digest:
            raise ValueError("缺少原文件摘要，请重新打开聊天后再转发")
        if not payload.get("forward_id"):
            path = Path(payload["path"]).resolve()
            files = (attachment_root(engine.store.path) / "files").resolve()
            if files not in path.parents or not path.is_file():
                raise ValueError("文件已移除或内容已改变，无法转发")
            return await engine.send_file(str(path), expected_digest=digest, **kwargs)
        meta = engine._load_media_record(payload["forward_id"])
        if meta.sha256.hex() != digest or meta.mime != payload["mime"] or meta.name != payload["name"]:
            raise ValueError("媒体与原始记录不匹配")
        return await engine.send_file(cached_media=meta, expected_digest=digest, **kwargs)

    async def _send_voice(self, payload: dict[str, Any]) -> None:
        assert self.engine is not None
        engine = self.engine
        local_id = str(payload["local_id"])
        conv = str(payload["conv"])
        wav = payload.get("wav")
        if not isinstance(wav, (bytes, bytearray)) or not wav:
            raise ValueError("语音无效")
        engine.store.save_message_status(local_id, conv, "语音", "sending")
        kwargs: dict[str, Any] = {"local_id": local_id}
        if conv.startswith("dm:"):
            peer, _tid = split_dm_conv(conv)
            kwargs["peer"] = peer
            kwargs["conv"] = conv
        elif conv.startswith("group:"):
            kwargs["group"] = conv[6:]
        else:
            raise ValueError("会话 ID 无效")
        kwargs["until_offered"] = True
        history = await engine.send_voice(bytes(wav), **kwargs)
        if engine.outgoing_file_pending(local_id):
            asyncio.create_task(self._finish_offered_file("send_voice", local_id, conv))
            self.snapshot.emit(self._snapshot())
            return
        self._accept_sent_file("send_voice", local_id, conv, history)

    def _on_file_retry(self, local_id: str, error: str) -> None:
        if self.engine is None:
            return
        job = self.engine.store.load_file_job(local_id)
        if error:
            self.engine.store.update_message_status(local_id, "failed")
            self.messageState.emit(local_id, "failed", error)
        elif job is not None:
            action = "send_voice" if job.get("voice") else "send_file"
            self._accept_sent_file(action, local_id, job["conv"], job["history"])

    def _accept_sent_file(self, action: str, local_id: str, conv: str, history: object) -> None:
        assert self.engine is not None
        engine = self.engine
        job = engine.store.load_file_job(local_id)
        if job and not job.get("uploaded"):
            self.snapshot.emit(self._snapshot())
            return
        engine.store.update_message_status(local_id, "accepted")
        self.messageState.emit(local_id, "accepted", "")
        view = attachment_view(engine.store.path, history) if isinstance(history, str) else None
        if isinstance(view, dict):
            view = self._decorate_attachment(conv, view)
        self.actionResult.emit(action, True, {
            "local_id": local_id, "attachment": view, "history_id": (job or {}).get("history_id", 0),
        })
        self.snapshot.emit(self._snapshot())

    async def _finish_offered_file(self, action: str, local_id: str, conv: str) -> None:
        engine = self.engine
        if engine is None:
            return
        try:
            await engine.wait_outgoing_file(local_id)
        except Exception as exc:
            engine.store.update_message_status(local_id, "failed")
            self.messageState.emit(local_id, "failed", str(exc))
            return
        job = engine.store.load_file_job(local_id)
        history = str(job.get("history") or "") if isinstance(job, dict) else ""
        self._accept_sent_file(action, local_id, conv, history)

