"""Qt Quick 版桌面客户端的入口：登录窗口、主窗口、通话窗口都在 QML 里。"""

from __future__ import annotations

import argparse
import logging
import logging.handlers
import os
import sys
from pathlib import Path

from PySide6.QtCore import Property, QObject, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QFont, QGuiApplication, QIcon
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtWidgets import QApplication

from src import PROJECT_NAME
from src.endpoints import default_host, default_port
from src.gui.engine_worker import ConnectionConfig, EngineWorker
from src.gui.quick.controller import ChatController
from src.gui.quick.images import TomImages
from src.paths import app_data_dir, user_db_path

QML_DIR = Path(__file__).resolve().parent / "qml"
FONT_FAMILIES = (
    "PingFang SC",
    "-apple-system",
    "Microsoft YaHei UI",
    "Microsoft YaHei",
    "Noto Sans CJK SC",
    "Segoe UI",
    "Helvetica Neue",
    "sans-serif",
)


def parse_endpoint(text: str, port: int) -> tuple[str, int]:
    value = text.strip() or default_host()
    if "://" not in value and value.count(":") == 1 and not value.startswith("["):
        name, maybe = value.rsplit(":", 1)
        if name and maybe.isdigit():
            return name, int(maybe)
    return value, port


class AppBridge(QObject):
    changed = Signal()
    chatChanged = Signal()
    loggedInChanged = Signal()

    def __init__(self, images: TomImages, port: int = 0, host: str = "") -> None:
        super().__init__()
        self.images = images
        self._port = port or default_port()
        self._host = host or default_host()
        self._busy = False
        self._status = ""
        self._error = ""
        self._worker: EngineWorker | None = None
        self._chat: ChatController | None = None
        self._logged_in = False
        self.last_username = ""

    @Property(bool, notify=changed)
    def busy(self) -> bool:
        return self._busy

    @Property(str, notify=changed)
    def status(self) -> str:
        return self._status

    @Property(str, notify=changed)
    def error(self) -> str:
        return self._error

    @Property(str, constant=True)
    def defaultHost(self) -> str:
        return self._host

    @Property(str, constant=True)
    def appName(self) -> str:
        return "TomChat"

    @Property(str, constant=True)
    def version(self) -> str:
        from src.version import APP_VERSION

        return APP_VERSION

    @Property(QObject, notify=chatChanged)
    def chat(self):
        return self._chat

    @Property(bool, notify=loggedInChanged)
    def loggedIn(self) -> bool:
        return self._logged_in

    def _set(self, *, busy: bool | None = None, status: str | None = None, error: str | None = None) -> None:
        if busy is not None:
            self._busy = busy
        if status is not None:
            self._status = status
        if error is not None:
            self._error = error
        self.changed.emit()

    @Slot(str, str, str, str, bool)
    def connectAccount(self, username: str, password: str, confirm: str, host: str, register: bool) -> None:
        username = username.strip()
        if self._worker is not None and self._worker.isRunning():
            return
        if not username or not password:
            self._set(error="请输入账号和密码")
            return
        if register:
            from src.protocol import ProtocolError, validate_username

            try:
                validate_username(username)
            except ProtocolError as exc:
                self._set(error=str(exc))
                return
            if len(password) < 6:
                self._set(error="密码至少 6 位")
                return
            if password != confirm:
                self._set(error="两次密码不一致")
                return
        name, port = parse_endpoint(host or self._host, self._port)
        self.start(
            ConnectionConfig(
                username=username,
                password=password,
                host=name,
                port=port,
                db_path=user_db_path(username),
                intent="register" if register else "login",
            )
        )

    def start(self, config: ConnectionConfig) -> None:
        self.last_username = config.username
        worker = EngineWorker(config)
        self._worker = worker
        worker.connectionChanged.connect(self._on_connection)
        worker.fatalError.connect(self._fatal)
        worker.ready.connect(self._ready)
        self._set(busy=True, error="", status="正在注册…" if config.intent == "register" else "正在登录…")
        worker.start()

    def _on_connection(self, _connected: bool, text: str) -> None:
        if self._chat is None:
            self._set(status=text)

    def _ready(self, snapshot: dict) -> None:
        assert self._worker is not None
        self._chat = ChatController(self._worker, snapshot, self.images, self)
        self._set(busy=False, status="", error="")
        self.chatChanged.emit()
        self._logged_in = True
        self.loggedInChanged.emit()
        self._chat._run_update_check(manual=False)

    def _fatal(self, text: str) -> None:
        if self._chat is None:
            worker = self._worker
            self._worker = None
            if worker is not None:
                worker.wait(2000)
            self._set(busy=False, status="", error=text)
        else:
            self._chat.toast.emit(text, True)

    @Slot()
    def cancelLogin(self) -> None:
        worker = self._worker
        if worker is not None and self._chat is None:
            worker.stop_async()
            worker.wait(3000)
            self._worker = None
        self._set(busy=False, status="")

    @Slot()
    def logout(self) -> None:
        self.shutdown()
        self._logged_in = False
        self.loggedInChanged.emit()
        self._set(busy=False, status="", error="")
        QTimer.singleShot(0, self._drop_chat)

    def _drop_chat(self) -> None:
        chat = self._chat
        self._chat = None
        self.chatChanged.emit()
        if chat is not None:
            chat.deleteLater()

    def shutdown(self) -> None:
        chat = self._chat
        if chat is not None:
            chat.shutdown()
        worker = self._worker
        self._worker = None
        if worker is not None:
            worker.stop_async()
            worker.wait(3000)


def _geometry(spec: str) -> tuple[int, int, int, int] | None:
    import re

    matched = re.fullmatch(r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)", spec.strip())
    if not matched:
        return None
    width, height, x, y = (int(part) for part in matched.groups())
    return x, y, width, height


def build_engine(app: QGuiApplication, bridge: AppBridge, images: TomImages, geometry=None) -> QQmlApplicationEngine:
    engine = QQmlApplicationEngine()
    engine.addImageProvider("tc", images)
    engine.addImportPath(str(QML_DIR))
    context = engine.rootContext()
    context.setContextProperty("app", bridge)
    context.setContextProperty("platformName", sys.platform)
    context.setContextProperty("startGeometry", list(geometry) if geometry else [])
    engine.load(QUrl.fromLocalFile(str(QML_DIR / "Main.qml")))
    return engine


def _setup_logging() -> None:
    try:
        folder = app_data_dir()
        folder.mkdir(parents=True, exist_ok=True)
        handler = logging.handlers.RotatingFileHandler(
            folder / "tomchat.log", maxBytes=1_000_000, backupCount=2, encoding="utf-8"
        )
    except OSError:
        return
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    root = logging.getLogger("tomchat")
    root.setLevel(logging.INFO)
    root.addHandler(handler)


def run(argv: list[str] | None = None) -> int:
    raw = list(sys.argv if argv is None else argv)
    _setup_logging()
    parser = argparse.ArgumentParser(description=PROJECT_NAME)
    parser.add_argument("--user", default="")
    parser.add_argument("--password", default="")
    parser.add_argument("--host", default=default_host())
    parser.add_argument("--port", type=int, default=default_port())
    parser.add_argument("--uri", default="", help="完整 ws/wss 地址，优先于 --host/--port")
    parser.add_argument("--db", default="")
    parser.add_argument("--geometry", default="")
    args, unknown = parser.parse_known_args(raw[1:])
    os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication([raw[0], *unknown])
    app.setApplicationName(PROJECT_NAME)
    app.setApplicationDisplayName("TomChat")
    app.setOrganizationName("ECDHChat")
    font = QFont()
    font.setFamilies(list(FONT_FAMILIES))
    font.setPixelSize(14)
    font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    app.setFont(font)
    icon_path = Path(__file__).resolve().parents[3] / "packaging" / "TomChat.png"
    if icon_path.is_file():
        app.setWindowIcon(QIcon(str(icon_path)))
    images = TomImages()
    bridge = AppBridge(images, args.port, args.uri.strip() or args.host)
    engine = build_engine(app, bridge, images, _geometry(args.geometry) if args.geometry else None)
    if not engine.rootObjects():
        return 1
    app._tomchat = (engine, bridge)  # type: ignore[attr-defined]
    app.aboutToQuit.connect(bridge.shutdown)
    if sys.platform == "darwin" and any(window.isVisible() for window in app.topLevelWindows()):
        from src.mac_update import notify_ready

        QTimer.singleShot(0, notify_ready)
    try:
        from src.gui import permissions

        permissions.request(permissions.MICROPHONE)
    except Exception:
        pass
    if args.user and args.password:
        bridge.start(
            ConnectionConfig(
                username=args.user.strip(),
                password=args.password,
                host=(args.uri.strip() or args.host),
                port=args.port,
                db_path=args.db or user_db_path(args.user.strip()),
            )
        )
    code = app.exec()
    app._tomchat = None  # type: ignore[attr-defined]
    del engine
    return code
