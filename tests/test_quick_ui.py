"""Qt Quick 界面的离屏冒烟测试：QML 能加载、没有绑定报错，控制器行为正确。"""

import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")

import pytest
from PySide6.QtCore import QEvent, QObject, QPoint, Qt, QtMsgType, Signal, qInstallMessageHandler
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest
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
        qt.sendPostedEvents(None, QEvent.DeferredDelete)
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


@pytest.fixture()
def desktop(qt, monkeypatch, qml_messages):
    engine, bridge, worker = _logged_in(qt, monkeypatch)
    win = next(w for w in qt.topLevelWindows() if w.objectName() == "mainWindow" and QQmlEngine.contextForObject(w).engine() == engine)
    assert win.isVisible()
    settings, _ = QQmlExpression(QQmlEngine.contextForObject(win), win, "Theme.layout").evaluate()
    defaults = {"listWidth": 252, "composerHeight": 164, "reduceMotion": False}
    saved = {k: settings.property(k) for k in defaults}
    try:
        for key, value in defaults.items():
            settings.setProperty(key, value)
        win.resize(1000, 680)
        bridge.chat.openConversation("dm:bob")
        _pump(qt)
        yield win, bridge.chat, worker, settings
    finally:
        for key, value in saved.items():
            settings.setProperty(key, value)
        bridge.logout()
        _pump(qt, 0.1)
        engine.deleteLater()
        qt.sendPostedEvents(engine, QEvent.DeferredDelete)
    assert not _qml_problems(qml_messages)


def _visual(item, name):
    if item.objectName() == name:
        return item
    for child in item.childItems():
        match = _visual(child, name)
        if match:
            return match
    return None


def _center(win, name: str) -> QPoint:
    item = win.findChild(QQuickItem, name) or _visual(win.contentItem(), name)
    assert item and item.isVisible() and item.isEnabled(), name
    return item.mapToScene(item.boundingRect().center()).toPoint()


def test_update_failure_keeps_old_window_and_allows_retry(qt, desktop, monkeypatch):
    import threading

    win, chat, _, _ = desktop
    release = threading.Event()
    calls = []

    def fail(update, progress):
        calls.append(update["version"])
        progress("正在验证安装…")
        release.wait(3)
        raise RuntimeError("新版启动失败，已还原")

    monkeypatch.setattr("src.update.install_update", fail)
    chat._show_update_result({"version": "9.0.0"}, "", True)
    settings = next(
        w for w in qt.topLevelWindows() if w.title() == "设置" and QQmlEngine.contextForObject(w)
        and QQmlEngine.contextForObject(w).engine() == QQmlEngine.contextForObject(win).engine()
    )
    settings.setProperty("section", 2)
    settings.show()
    _pump(qt)
    button = settings.findChild(QQuickItem, "installUpdate")
    QTest.mouseClick(settings, Qt.LeftButton, pos=_center(settings, "installUpdate"))
    _pump(qt)
    try:
        assert chat.update["busy"] and not button.isEnabled()
        assert chat.update["status"] == "正在验证安装…"
        chat.installUpdate()
        assert calls == ["9.0.0"]
        assert not win.close()
    finally:
        release.set()
    _pump(qt)
    assert win.isVisible() and button.isEnabled() and chat.update["error"]
    assert settings.findChild(QQuickItem, "updateStatus").property("text") == "新版启动失败，已还原"
    settings.close()


def test_compact_drawer_search_and_drafts(qt, desktop, tmp_path) -> None:
    win, chat, worker, _ = desktop
    sidebar = win.findChild(QQuickItem, "conversationSidebar")
    editor = win.findChild(QQuickItem, "chatInput")
    assert sidebar.isVisible() and editor.hasActiveFocus()
    editor.setProperty("text", "给 Bob 的草稿")
    attachment = tmp_path / "private.txt"
    attachment.write_text("bob only")
    chat.stagePath(str(attachment))
    assert chat.compose["staged"]
    win.resize(520, 480)
    _pump(qt, 0.3)
    assert not sidebar.isVisible() and win.property("compact")
    QTest.mouseClick(win, Qt.LeftButton, pos=_center(win, "showConversations"))
    _pump(qt, 0.3)
    assert sidebar.isVisible() and sidebar.x() == 0
    QTest.keyClick(win, Qt.Key_Return)
    assert chat.compose["staged"] and not editor.isEnabled()
    QTest.keyClick(win, Qt.Key_F, Qt.ControlModifier)
    _pump(qt, 0.1)
    QTest.keyClick(win, Qt.Key_C)
    assert chat.searching and chat.conversationModel.get(0)["key"] == "dm:carol"
    QTest.keyClick(win, Qt.Key_Return)
    _pump(qt, 0.3)
    assert not sidebar.isVisible() and not chat.searching
    assert chat.currentConv == "dm:carol" and not chat.compose["staged"]
    assert editor.property("text") == ""
    QTest.keyClick(win, Qt.Key_X)
    QTest.keyClick(win, Qt.Key_F, Qt.ControlModifier)
    _pump(qt, 0.3)
    QTest.keyClick(win, Qt.Key_B)
    QTest.keyClick(win, Qt.Key_Return)
    _pump(qt, 0.3)
    assert chat.currentConv == "dm:bob" and editor.property("text") == "给 Bob 的草稿"
    assert not any(cmd == "send" for cmd, _ in worker.commands)
    win.resize(1000, 680)
    _pump(qt)
    assert sidebar.isVisible() and sidebar.width() == 252
    chat.openConversation("dm:carol")
    assert editor.property("text") == "x"


def test_compact_contact_search_and_back(qt, desktop) -> None:
    win, chat, worker, _ = desktop
    win.resize(520, 480)
    _pump(qt, 0.3)
    QTest.mouseClick(win, Qt.LeftButton, pos=_center(win, "navContacts"))
    _pump(qt, 0.3)
    QTest.mouseClick(win, Qt.LeftButton, pos=_center(win, "addContact"))
    _pump(qt, 0.3)
    search = win.findChild(QQuickItem, "contactSearch")
    assert search.isVisible() and search.hasActiveFocus()
    QTest.keyClick(win, Qt.Key_D)
    QTest.keyClick(win, Qt.Key_Return)
    _pump(qt, 0.3)
    assert ("search_users", {"query": "d"}) in worker.commands
    assert chat.contactQuery == "d" and chat.contactPick == "new" and not search.isVisible()
    QTest.mouseClick(win, Qt.LeftButton, pos=_center(win, "showContacts"))
    _pump(qt, 0.3)
    assert search.isVisible() and search.property("text") == "d"


def test_chat_history_search_jump_and_resize(qt, desktop) -> None:
    win, chat, worker, _ = desktop
    now = time.time()
    rows = [{"sender": "bob", "body": "target" if i == 4 else f"消息 {i}", "ts": now - 60 + i} for i in range(60)]
    worker.historyReady.emit("dm:bob", rows)
    _pump(qt)
    messages = win.findChild(QQuickItem, "chatMessages")
    history = win.findChild(QObject, "chatHistory")
    assert messages.property("nearBottom")
    QTest.mouseClick(win, Qt.LeftButton, pos=_center(win, "chatHistoryButton"))
    _pump(qt, 0.3)
    assert history.property("opened")
    QTest.keyClick(win, Qt.Key_T)
    _pump(qt)
    hits = history.property("results").toVariant()
    assert [hit["label"] for hit in hits] == ["target"]
    QTest.keyClick(win, Qt.Key_Return)
    _pump(qt)
    assert not history.property("visible") and not messages.property("nearBottom")
    win.resize(560, 610)
    worker.incoming.emit({"kind": "chat", "sender": "bob", "text": "新消息", "conv": "dm:bob"})
    _pump(qt, 0.3)
    assert not messages.property("nearBottom")
    assert win.findChild(QQuickItem, "chatPane").property("pending") == 1
    QTest.mouseClick(win, Qt.LeftButton, pos=_center(win, "chatHistoryButton"))
    _pump(qt, 0.3)
    assert history.property("opened") and win.findChild(QQuickItem, "historySearch").property("text") == ""
    chat.openConversation("dm:carol")
    _pump(qt)
    assert not history.property("visible")


def test_multiselect_forward_and_local_favorites(qt, desktop) -> None:
    win, chat, worker, _ = desktop
    now = time.time()
    worker.historyReady.emit("dm:bob", [
        {"sender": "bob", "body": "第一条", "ts": now - 2, "history_id": 17},
        {"sender": "bob", "body": "第二条", "ts": now - 1, "history_id": 18},
    ])
    _pump(qt)
    pane = win.findChild(QQuickItem, "chatPane")
    messages = win.findChild(QQuickItem, "chatMessages")
    QTest.mouseClick(win, Qt.RightButton, pos=messages.mapToScene(QPoint(92, 68)).toPoint())
    _pump(qt)
    QTest.mouseClick(win, Qt.LeftButton, pos=_center(win, "selectMessages"))
    _pump(qt)
    QTest.mouseClick(win, Qt.LeftButton, pos=messages.mapToScene(QPoint(92, 122)).toPoint())
    _pump(qt)
    keys = pane.property("selectedKeys").toVariant()
    assert len(keys) == 2
    QTest.mouseClick(win, Qt.LeftButton, pos=_center(win, "batchAction1"))
    _pump(qt)
    recipients = win.findChild(QQuickItem, "recipientList")
    QTest.mouseClick(win, Qt.LeftButton, pos=recipients.mapToScene(QPoint(70, 78)).toPoint())
    _pump(qt)
    assert chat.currentConv == "dm:bob" and not any(a == "send" for a, _ in worker.commands)
    QTest.mouseClick(win, Qt.LeftButton, pos=_center(win, "confirmRecipients"))
    _pump(qt)
    sent = [p for a, p in worker.commands if a == "send"]
    assert len(sent) == 1 and sent[0]["conv"] == "dm:carol"
    assert sent[0]["text"].index("第一条") < sent[0]["text"].index("第二条")
    assert not pane.property("selecting")
    assert chat.actions.collect(keys)
    action, payload = worker.commands[-1]
    assert action == "favorites_add"
    worker.actionResult.emit(action, True, payload["items"])
    QTest.mouseClick(win, Qt.LeftButton, pos=_center(win, "navFavorites"))
    _pump(qt)
    assert win.findChild(QQuickItem, "favoritesList").property("count") == 2
    assert chat.actions.saveNote("本机笔记")
    note = worker.commands[-1][1]["items"][0]
    worker.actionResult.emit("favorites_add", True, [note] + payload["items"])
    QTest.mouseClick(win, Qt.LeftButton, pos=_center(win, "favoriteTabs1"))
    _pump(qt)
    assert win.findChild(QQuickItem, "favoritesList").property("count") == 1
    assert chat.actions.forward([], ["group:三人组"], False, note["id"])
    assert worker.commands[-1][1]["text"] == "本机笔记"
    assert chat.actions.deleteSelected(keys)
    action, payload = worker.commands[-1]
    assert (action, payload) == ("hide_history", {"conv": "dm:bob", "ids": [17, 18]})
    worker.actionResult.emit(action, True, payload)
    assert not chat.messageModel.rows and len(chat.actions.favorites) == 3


def test_repeated_file_delivery_keeps_separate_messages(qt, desktop) -> None:
    _, chat, worker, _ = desktop
    attachment = {"name": "a.txt", "sha256": "same", "path": "/tmp/a.txt", "media": "file"}
    for i in (1, 2):
        event = {"sender": "bob", "conv": "dm:bob", "local_id": f"receive:{i}", "attachment": attachment}
        worker.incoming.emit(dict(event, kind="file_progress"))
        worker.incoming.emit(dict(event, kind="file", history_id=i))
    assert [item.history_id for item in chat._items] == [1, 2]
    chat.deleteMessage(chat._items[-1].key)
    assert worker.commands[-1] == ("hide_history", {"conv": "dm:bob", "ids": [2]})
    worker.actionResult.emit("hide_history", True, worker.commands[-1][1])
    assert [item.history_id for item in chat._items] == [1]


def test_group_mention_picks_member_before_sending(qt, desktop) -> None:
    win, chat, worker, _ = desktop
    chat.openConversation("group:三人组")
    _pump(qt)
    editor = win.findChild(QQuickItem, "chatInput")
    QTest.keyClick(win, Qt.Key_At)
    _pump(qt)
    panel = win.findChild(QObject, "mentionPanel")
    assert panel.property("visible")
    QTest.keyClick(win, Qt.Key_C)
    QTest.keyClick(win, Qt.Key_Return)
    _pump(qt)
    assert not panel.property("visible") and editor.property("text") == "@卡罗 "
    assert not any(a == "send" for a, _ in worker.commands)
    QTest.keyClick(win, Qt.Key_Return)
    assert worker.commands[-1][0] == "send" and worker.commands[-1][1]["text"].strip() == "@卡罗"


def test_history_categories_and_privacy(qt, desktop) -> None:
    win, chat, worker, _ = desktop
    worker.historyReady.emit("dm:bob", [
        {"sender": "bob", "body": "https://example.org"},
        {"sender": "bob", "body": "", "attachment": {"name": "report.pdf", "media": "file"}},
        {"sender": "系统", "body": encode_call_note(True, "audio", "通话时长 01:05")},
    ])
    _pump(qt)
    QTest.mouseClick(win, Qt.LeftButton, pos=_center(win, "chatHistoryButton"))
    _pump(qt, 0.3)
    history = win.findChild(QObject, "chatHistory")
    for tab, text in [(2, "report.pdf"), (3, "https://example.org"), (5, "通话时长")]:
        QTest.mouseClick(win, Qt.LeftButton, pos=_center(win, f"historyTabs{tab}"))
        _pump(qt, 0.05)
        results = history.property("results").toVariant()
        assert len(results) == 1 and text in results[0]["label"]
    keys = [row["key"] for row in chat.messageModel.rows if row["kind"] == "message"]
    assert not chat.actions.forward(keys, ["dm:carol"], False, "")
    assert not chat.actions.forward(keys[:1], ["dm:stranger"], False, "")
    chat.data["conversation_privacy"] = {"dm:bob": "high"}
    assert not chat.actions.collect(keys[:1])
    assert not chat.actions.forward(keys[:1], ["dm:carol"], False, "")
    assert not any(a in {"send", "send_file", "favorites_add"} for a, _ in worker.commands)


def test_hide_and_restore_muted_conversation(desktop) -> None:
    win, chat, worker, _ = desktop
    chat.markUnread("dm:bob")
    assert chat.unreadTotal == 1
    chat.toggleMute("dm:bob")
    assert chat.unreadTotal == 0
    chat.hideConversation("dm:bob")
    assert not chat.currentConv and not chat.conversationModel.get_row("dm:bob")
    worker.snapshot.emit(snapshot())
    assert not chat.conversationModel.get_row("dm:bob")
    worker.incoming.emit({"sender": "bob", "text": "未读消息", "conv": "dm:bob"})
    assert chat.unreadTotal == 0 and chat.conversationModel.get_row("dm:bob")["unread"] == 1
    chat.markAllRead()
    assert chat.conversationModel.get_row("dm:bob")["unread"] == 0


def test_splitters_drag_reset_and_reduced_motion(qt, desktop) -> None:
    win, _, _, settings = desktop
    settings.setProperty("reduceMotion", True)
    for grip, target, dimension, delta in [
        ("sidebarGrip", "conversationSidebar", "width", QPoint(62, 0)),
        ("composerGrip", "composer", "height", QPoint(0, -62)),
    ]:
        item = win.findChild(QQuickItem, target)
        before = item.property(dimension)
        start = _center(win, grip)
        QTest.mousePress(win, Qt.LeftButton, pos=start)
        QTest.mouseMove(win, start + delta, 20)
        _pump(qt, 0.08)
        assert item.property(dimension) == pytest.approx(before + 62, abs=1)
        QTest.mouseRelease(win, Qt.LeftButton, pos=start + delta)
        QTest.mouseDClick(win, Qt.LeftButton, pos=_center(win, grip))
        _pump(qt, 0.08)
        assert item.property(dimension) == before
    QTest.keyClick(win, Qt.Key_S, Qt.ControlModifier | Qt.ShiftModifier)
    _pump(qt, 0.05)
    assert not win.findChild(QQuickItem, "conversationSidebar").isVisible()


def test_call_note_round_trip_and_preview() -> None:
    from src.call import decode_call_note, plain_call_note

    body = encode_call_note(True, "video", "通话时长 00:13")
    assert decode_call_note(body) == (True, "video", "通话时长 00:13")
    assert plain_call_note(body) == "通话时长 00:13"
    assert call_note_preview(body) == "[视频通话]"
    assert call_note_preview(encode_call_note(False, "audio", "未接听")) == "[语音通话]"
    assert decode_call_note("通话时长 00:13") is None
    assert plain_call_note("普通消息") == "普通消息"
