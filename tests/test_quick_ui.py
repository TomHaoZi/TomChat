"""Qt Quick 界面的离屏冒烟测试：QML 能加载、没有绑定报错，控制器行为正确。"""

import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")

import pytest
from PySide6.QtCore import QObject, QtMsgType, Signal, qInstallMessageHandler
from PySide6.QtWidgets import QApplication

from src.call import call_note_preview, encode_call_note
from src.gui.quick import app as quick_app
from src.gui.quick.controller import ChatController
from src.gui.quick.images import TomImages


class FakeWorker(QObject):
    ready = Signal(object)
    snapshot = Signal(object)
    incoming = Signal(object)
    historyReady = Signal(str, object)
    searchReady = Signal(object)
    messageState = Signal(str, str, str)
    fileProgress = Signal(str, int, int)
    actionResult = Signal(str, bool, object)
    connectionChanged = Signal(bool, str)
    fatalError = Signal(str)
    callState = Signal(object)
    callAudio = Signal(object)
    callVideo = Signal(object)
    roomState = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self.commands: list[tuple[str, dict]] = []

    def submit(self, action: str, **payload) -> None:
        self.commands.append((action, payload))

    def push_call_audio(self, pcm: bytes) -> None:
        self.commands.append(("push_call_audio", {}))

    def push_call_video(self, jpeg: bytes) -> None:
        self.commands.append(("push_call_video", {}))

    def stop_async(self) -> None:
        pass

    def isRunning(self) -> bool:
        return False

    def wait(self, _timeout: int = 0) -> bool:
        return True


def snapshot() -> dict:
    now = time.time()
    return {
        "username": "alice",
        "connected": True,
        "online": ["alice", "bob"],
        "profile": {"display_name": "爱丽丝", "bio": "", "avatar": "preset:2"},
        "privacy": {"require_approval": True, "show_online": True, "searchable": True, "moments_visibility": "friends"},
        "friends": [
            {"username": "bob", "display_name": "Bob", "avatar": ""},
            {"username": "carol", "display_name": "卡罗", "avatar": ""},
        ],
        "incoming": [{"username": "dave", "display_name": "Dave", "greeting": "我是 Dave"}],
        "groups": {"三人组": ["alice", "bob", "carol"]},
        "sessions": {"bob": 2},
        "recent": [{"conv": "dm:bob", "sender": "bob", "body": "你好爱丽丝", "ts": now}],
        "unread": {"dm:bob": 2},
        "pending": [],
        "moments": [
            {
                "id": "m1",
                "author": "bob",
                "display_name": "Bob",
                "avatar": "",
                "body": "今天天气不错",
                "image": "",
                "visibility": "friends",
                "created": now - 120,
                "likes": ["alice"],
                "like_people": [{"username": "alice", "display_name": "爱丽丝"}],
                "liked": True,
                "comments": [{"id": "c1", "author": "carol", "display_name": "卡罗", "body": "是的", "reply_name": ""}],
                "mine": False,
            }
        ],
        "dropbox": [{"name": "报告.pdf", "size": 2048, "created": now, "peer": "bob", "direction": "in", "path": ""}],
        "current_conv": "",
    }


@pytest.fixture()
def qt():
    return QApplication.instance() or QApplication([])


@pytest.fixture()
def qml_messages():
    messages: list[str] = []

    def handler(kind, context, text):
        if kind in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg):
            messages.append(text)

    previous = qInstallMessageHandler(handler)
    yield messages
    qInstallMessageHandler(previous)


def _pump(qt, seconds: float = 0.2) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        qt.processEvents()
        time.sleep(0.01)


def _qml_problems(messages: list[str]) -> list[str]:
    return [m for m in messages if ".qml" in m or "QML" in m or "qrc:" in m]


def _logged_in(qt, monkeypatch):
    monkeypatch.setattr(ChatController, "_run_update_check", lambda self, manual=False: None)
    images = TomImages()
    bridge = quick_app.AppBridge(images)
    engine = quick_app.build_engine(qt, bridge, images)
    assert engine.rootObjects()
    worker = FakeWorker()
    bridge._worker = worker  # type: ignore[assignment]
    bridge._ready(snapshot())
    _pump(qt)
    return engine, bridge, worker


def test_login_window_loads_without_qml_errors(qt, qml_messages) -> None:
    images = TomImages()
    bridge = quick_app.AppBridge(images)
    engine = quick_app.build_engine(qt, bridge, images)
    _pump(qt)
    assert engine.rootObjects()
    assert not bridge.loggedIn
    bridge.connectAccount("", "", "", "", False)
    assert bridge.error == "请输入账号和密码"
    bridge.connectAccount("bob", "123", "123", "", True)
    assert "6" in bridge.error
    assert _qml_problems(qml_messages) == []


def test_main_window_pages_render_without_qml_errors(qt, qml_messages, monkeypatch) -> None:
    engine, bridge, worker = _logged_in(qt, monkeypatch)
    chat = bridge.chat
    assert chat is not None
    assert chat.conversationModel.rowCount() >= 2
    chat.openConversation("dm:bob")
    _pump(qt)
    assert ("history", {"conv": "dm:bob"}) in worker.commands
    now = time.time()
    worker.historyReady.emit(
        "dm:bob",
        [
            {"sender": "bob", "body": "你好爱丽丝", "ts": now - 60},
            {"sender": "alice", "body": "你好", "ts": now - 30},
            {
                "sender": "bob",
                "body": "",
                "ts": now - 10,
                "attachment": {"name": "a.zip", "size": 1000, "mime": "application/zip", "media": "file", "path": ""},
            },
            {
                "sender": "bob",
                "body": "",
                "ts": now - 5,
                "attachment": {"name": "语音", "media": "voice", "duration_ms": 3000, "peaks": [0.2, 0.5], "file_id": "v1"},
            },
            {"sender": "系统", "body": "bob 加入了群聊", "ts": now - 2},
            {"sender": "系统", "body": encode_call_note(True, "video", "通话时长 01:05"), "ts": now - 1},
            {"sender": "系统", "body": encode_call_note(False, "audio", "对方已取消"), "ts": now - 0.5},
        ],
    )
    _pump(qt)
    assert chat.messageModel.rowCount() >= 5
    calls = [row for row in chat.messageModel.rows if row.get("media") == "call"]
    assert [(row["mine"], row["fileName"], row["body"], row["sender"]) for row in calls] == [
        (True, "video", "通话时长 01:05", "alice"),
        (False, "audio", "对方已取消", "bob"),
    ]
    assert all(not row["canSave"] for row in calls)
    assert chat.sendText("第三条")
    _pump(qt)
    assert any(cmd == "send" for cmd, _ in worker.commands)
    for page in (1, 2, 3, 4, 0):
        chat.showPage(page)
        _pump(qt, 0.1)
    chat.pickContact("dm:bob")
    _pump(qt, 0.1)
    chat.pickContact("new")
    _pump(qt, 0.1)
    worker.callState.emit({"phase": "outgoing", "peer": "bob", "role": "caller", "media": "video", "started": None, "path": ""})
    _pump(qt, 0.1)
    worker.callState.emit({"phase": "idle", "peer": "", "role": "", "started": None})
    _pump(qt, 0.1)
    chat.toast.emit("测试提示", False)
    _pump(qt, 0.1)
    assert _qml_problems(qml_messages) == []
    bridge.logout()
    _pump(qt)
    assert not bridge.loggedIn


def test_incoming_message_bumps_unread_for_other_conversation(qt, monkeypatch) -> None:
    _engine, bridge, worker = _logged_in(qt, monkeypatch)
    chat = bridge.chat
    chat.openConversation("group:三人组")
    worker.incoming.emit({"kind": "chat", "sender": "bob", "text": "在吗", "conv": "dm:bob"})
    _pump(qt, 0.05)
    assert chat.unread["dm:bob"] == 3
    row = chat.conversationModel.get_row("dm:bob")
    assert row is not None and row["unread"] == 3
    chat.markRead("dm:bob")
    assert chat.conversationModel.get_row("dm:bob")["unread"] == 0


def test_call_note_round_trip_and_preview() -> None:
    from src.call import decode_call_note, plain_call_note

    body = encode_call_note(True, "video", "通话时长 00:13")
    assert decode_call_note(body) == (True, "video", "通话时长 00:13")
    assert plain_call_note(body) == "通话时长 00:13"
    assert call_note_preview(body) == "[视频通话]"
    assert call_note_preview(encode_call_note(False, "audio", "未接听")) == "[语音通话]"
    assert decode_call_note("通话时长 00:13") is None
    assert plain_call_note("普通消息") == "普通消息"
