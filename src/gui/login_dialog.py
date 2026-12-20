"""登录与本地保险库解锁。"""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPaintEvent
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from src import PROJECT_NAME
from src.endpoints import default_host, default_port
from src.gui.engine_worker import ConnectionConfig
from src.gui.icons import paint_icon
from src.gui.theme import PALETTES, stylesheet, system_theme_name
from src.gui.widgets import ui_font
from src.paths import user_db_path


class _Logo(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setFixedSize(64, 64)

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        parent = self.parent()
        theme = getattr(parent, "_theme", system_theme_name())
        painter.setBrush(QColor(PALETTES[theme].accent))
        painter.drawRoundedRect(QRectF(0, 0, 64, 64), 14, 14)
        paint_icon(painter, "send", QRectF(18, 18, 28, 28), "#FFFFFF", self.devicePixelRatioF())


class LoginDialog(QDialog):
    connectRequested = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(PROJECT_NAME)
        self.setMinimumSize(420, 560)
        self.resize(480, 640)
        self._theme = system_theme_name()
        self.setStyleSheet(stylesheet(self._theme))
        self._port = default_port()
        from PySide6.QtGui import QGuiApplication

        QGuiApplication.styleHints().colorSchemeChanged.connect(self._follow_system)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addStretch(1)
        column = QWidget()
        column.setFixedWidth(300)
        card_layout = QVBoxLayout(column)
        card_layout.setContentsMargins(0, 0, 0, 0)
        card_layout.setSpacing(12)

        self.logo = _Logo()
        card_layout.addWidget(self.logo, alignment=Qt.AlignmentFlag.AlignHCenter)

        title = QLabel("TomChat")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setObjectName("title")
        title.setFont(ui_font(22, QFont.Weight.DemiBold))
        card_layout.addWidget(title)

        self.subtitle = QLabel("用自己的账号登录")
        self.subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.subtitle.setObjectName("secondary")
        self.subtitle.setFont(ui_font(13))
        card_layout.addWidget(self.subtitle)
        card_layout.addSpacing(8)

        self.username = QLineEdit()
        self.username.setPlaceholderText("用户名")
        self.username.setFixedHeight(32)
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.password.setPlaceholderText("口令")
        self.password.setFixedHeight(32)
        self.confirm = QLineEdit()
        self.confirm.setEchoMode(QLineEdit.EchoMode.Password)
        self.confirm.setPlaceholderText("再输入一次口令")
        self.confirm.setFixedHeight(32)
        self.confirm.hide()
        reveal_row = QHBoxLayout()
        reveal_row.setContentsMargins(0, 0, 0, 0)
        self.show_password = QPushButton("显示口令")
        self.show_password.setObjectName("linkButton")
        self.show_password.setCursor(Qt.CursorShape.PointingHandCursor)
        self.show_password.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.show_password.setFlat(True)
        self.show_password.clicked.connect(self._toggle_password)
        reveal_row.addStretch(1)
        reveal_row.addWidget(self.show_password)

        self.host = QLineEdit(default_host())
        self.host.setPlaceholderText("地址")
        self.host.setFixedHeight(32)
        self.host.hide()
        self.server_toggle = QPushButton("连接设置")
        self.server_toggle.setObjectName("linkButton")
        self.server_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.server_toggle.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.server_toggle.setFlat(True)
        self.server_toggle.clicked.connect(self._toggle_server)

        card_layout.addWidget(self.username)
        card_layout.addWidget(self.password)
        card_layout.addWidget(self.confirm)
        card_layout.addLayout(reveal_row)
        card_layout.addWidget(self.server_toggle, alignment=Qt.AlignmentFlag.AlignLeft)
        card_layout.addWidget(self.host)

        self.status = QLabel("")
        self.status.setObjectName("secondary")
        self.status.setWordWrap(True)
        card_layout.addWidget(self.status)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setTextVisible(False)
        self.progress.hide()
        card_layout.addWidget(self.progress)
        self.connect_button = QPushButton("登录")
        self.connect_button.setObjectName("primary")
        self.connect_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.connect_button.setFixedHeight(32)
        self.connect_button.clicked.connect(self._submit)
        card_layout.addWidget(self.connect_button)
        self.mode_toggle = QPushButton("没有账号，去注册")
        self.mode_toggle.setObjectName("linkButton")
        self.mode_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mode_toggle.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.mode_toggle.setFlat(True)
        self.mode_toggle.clicked.connect(self._toggle_mode)
        card_layout.addWidget(self.mode_toggle, alignment=Qt.AlignmentFlag.AlignHCenter)
        self._registering = False
        self.password.returnPressed.connect(self._submit)
        self.confirm.returnPressed.connect(self._submit)
        self.username.returnPressed.connect(self.password.setFocus)
        self.host.returnPressed.connect(self._submit)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(column)
        row.addStretch(1)
        root.addLayout(row)
        root.addStretch(1)

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(PALETTES[self._theme].bg))
        painter.end()

    def _toggle_mode(self) -> None:
        self._registering = not self._registering
        self.confirm.setVisible(self._registering)
        self.subtitle.setText("注册一个新账号" if self._registering else "用自己的账号登录")
        self.connect_button.setText("注册" if self._registering else "登录")
        self.mode_toggle.setText("已有账号，去登录" if self._registering else "没有账号，去注册")
        self.status.setText("")
        self.password.setPlaceholderText("设置口令" if self._registering else "口令")

    def show_register(self) -> None:
        if not self._registering:
            self._toggle_mode()

    def _toggle_password(self) -> None:
        hidden = self.password.echoMode() == QLineEdit.EchoMode.Password
        self.password.setEchoMode(QLineEdit.EchoMode.Normal if hidden else QLineEdit.EchoMode.Password)
        self.show_password.setText("隐藏口令" if hidden else "显示口令")

    def _toggle_server(self) -> None:
        shown = self.host.isHidden()
        self.host.setVisible(shown)
        self.server_toggle.setText("收起连接设置" if shown else "连接设置")
        if shown:
            self.host.setFocus()

    def _endpoint(self) -> tuple[str, int]:
        text = self.host.text().strip() or default_host()
        port = self._port
        if "://" not in text and text.count(":") == 1 and not text.startswith("["):
            name, maybe = text.rsplit(":", 1)
            if name and maybe.isdigit():
                return name, int(maybe)
        return text, port

    def _submit(self) -> None:
        username = self.username.text().strip()
        password = self.password.text()
        if not username or not password:
            self.set_error("请输入用户名和口令")
            return
        if self._registering:
            from src.protocol import ProtocolError, validate_username

            try:
                validate_username(username)
            except ProtocolError as exc:
                self.set_error(str(exc))
                return
            if len(password) < 6:
                self.set_error("口令至少 6 位")
                return
            if password != self.confirm.text():
                self.set_error("两次口令不一致")
                return
        host, port = self._endpoint()
        config = ConnectionConfig(
            username=username,
            password=password,
            host=host,
            port=port,
            db_path=user_db_path(username),
            intent="register" if self._registering else "login",
        )
        self.set_busy(True, "正在注册…" if self._registering else "正在连接…")
        self.connectRequested.emit(config)

    def set_busy(self, busy: bool, text: str = "") -> None:
        self.connect_button.setEnabled(not busy)
        self.mode_toggle.setEnabled(not busy)
        self.progress.setVisible(busy)
        if text:
            self.status.setText(text)
            self.status.setStyleSheet("")

    def set_error(self, text: str) -> None:
        self.set_busy(False)
        self.status.setText(text)
        self.status.setStyleSheet(f"color:{PALETTES[self._theme].danger}")

    def _follow_system(self, _scheme: object = None) -> None:
        self._theme = system_theme_name()
        self.setStyleSheet(stylesheet(self._theme))
        self.logo.update()
        self.update()
