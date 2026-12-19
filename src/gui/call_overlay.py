"""语音通话浮层：去电、来电接听或挂断、通话中的时长和静音。"""

from __future__ import annotations

import time

from PySide6.QtCore import Qt, QRectF, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPixmap
from PySide6.QtWidgets import QAbstractButton, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from src.call import elapsed_seconds, format_call_clock
from src.gui.icons import paint_icon
from src.gui.theme import Palette
from src.gui.widgets import AvatarWidget, ui_font

_ANSWER = "#2FCB6A"


class CallRoundButton(QAbstractButton):
    def __init__(
        self,
        object_name: str,
        label: str,
        icon: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName(object_name)
        self.setText(label)
        self.setFixedSize(88, 112)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setStyleSheet("background:transparent; border:none;")
        self._icon = icon
        self._fill = "#FF5A5F"
        self._icon_color = "#FFFFFF"
        self._text = "#F2F6FA"
        self._rotation = 0
        self._hover = False

    def set_label(self, label: str) -> None:
        self.setText(label)
        self.update()

    def set_icon(self, icon: str) -> None:
        self._icon = icon
        self.update()

    def set_colors(self, fill: str, text: str, icon: str = "#FFFFFF", rotation: int = 0) -> None:
        self._fill = fill
        self._text = text
        self._icon_color = icon
        self._rotation = rotation
        self.update()

    def enterEvent(self, event) -> None:
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = QColor(self._fill)
        if self._hover:
            color = color.lighter(112)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawEllipse(QRectF(12, 2, 64, 64))
        painter.save()
        painter.translate(44, 34)
        painter.rotate(self._rotation)
        paint_icon(painter, self._icon, QRectF(-14, -14, 28, 28), self._icon_color, self.devicePixelRatioF())
        painter.restore()
        painter.setPen(QColor(self._text))
        painter.setFont(ui_font(13))
        painter.drawText(
            QRectF(0, 74, 88, 28),
            Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
            self.text(),
        )


class CallOverlay(QWidget):
    acceptClicked = Signal()
    rejectClicked = Signal()
    hangupClicked = Signal()
    cameraClicked = Signal()
    shareClicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("callOverlay")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._palette: Palette | None = None
        self._phase = "idle"
        self._started: float | None = None
        self._muted = False
        self._peer = ""
        self._media = "audio"
        self._path = ""
        self._camera_off = False
        self._sharing = False
        self._remote_share = False
        self._remote_share_at = 0.0

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 36, 24, 28)
        layout.setSpacing(8)
        layout.addStretch(2)

        self.remote_video = QLabel(self)
        self.remote_video.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.remote_video.setMinimumHeight(180)
        self.remote_video.hide()
        layout.addWidget(self.remote_video)
        self.local_video = QLabel(self)
        self.local_video.setObjectName("callLocalVideo")
        self.local_video.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.local_video.setStyleSheet(
            "QLabel#callLocalVideo { background:#111111; border:1px solid rgba(255,255,255,80); border-radius:8px; }"
        )
        self.local_video.hide()
        self.avatar = AvatarWidget(96, self)
        layout.addWidget(self.avatar, alignment=Qt.AlignmentFlag.AlignHCenter)
        self.name_label = QLabel("")
        self.name_label.setObjectName("callPeer")
        self.name_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_label = QLabel("")
        self.status_label.setObjectName("callStatus")
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.secure_label = QLabel("端到端加密")
        self.secure_label.setObjectName("callSecure")
        self.secure_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.name_label)
        layout.addWidget(self.status_label)
        layout.addWidget(self.secure_label)
        layout.addStretch(3)

        buttons = QHBoxLayout()
        buttons.setSpacing(28)
        buttons.addStretch(1)
        self.accept_button = CallRoundButton("callAccept", "接听", "phone")
        self.reject_button = CallRoundButton("callReject", "挂断", "phone")
        self.mute_button = CallRoundButton("callMute", "静音", "mic")
        self.camera_button = CallRoundButton("callCamera", "摄像头", "camera")
        self.share_button = CallRoundButton("callShare", "共享屏幕", "screen")
        self.hangup_button = CallRoundButton("callHangup", "挂断", "phone")
        self.accept_button.clicked.connect(lambda _checked=False: self.acceptClicked.emit())
        self.reject_button.clicked.connect(lambda _checked=False: self.rejectClicked.emit())
        self.mute_button.clicked.connect(self._toggle_mute)
        self.camera_button.clicked.connect(self._toggle_camera)
        self.share_button.clicked.connect(self._toggle_share)
        self.hangup_button.clicked.connect(lambda _checked=False: self.hangupClicked.emit())
        buttons.addWidget(self.accept_button)
        buttons.addWidget(self.mute_button)
        buttons.addWidget(self.camera_button)
        buttons.addWidget(self.share_button)
        buttons.addWidget(self.reject_button)
        buttons.addWidget(self.hangup_button)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        layout.addStretch(1)

        self._clock = QTimer(self)
        self._clock.setInterval(200)
        self._clock.timeout.connect(self._tick)
        self.hide()

    @property
    def muted(self) -> bool:
        return self._muted

    def set_muted(self, muted: bool) -> None:
        self._muted = bool(muted)
        self._paint_buttons()

    def apply_palette(self, palette: Palette) -> None:
        self._palette = palette
        self.avatar.online_color = palette.online
        self.avatar.ring = palette.bg
        self.setStyleSheet(
            f"QWidget#callOverlay {{ background:{palette.bg}; }}"
            "QLabel { background:transparent; }"
        )
        self.name_label.setFont(ui_font(22, QFont.Weight.DemiBold))
        self.name_label.setStyleSheet(f"color:{palette.text}; background:transparent;")
        self.status_label.setFont(ui_font(16))
        self.status_label.setStyleSheet(f"color:{palette.text_secondary}; background:transparent;")
        self.secure_label.setFont(ui_font(13))
        self.secure_label.setStyleSheet(f"color:{palette.text_tertiary}; background:transparent;")
        self._paint_buttons()

    def set_call(self, state: dict, palette: Palette, title: str, online: bool) -> None:
        self.apply_palette(palette)
        phase = str(state.get("phase") or "idle")
        if phase != "active":
            self._muted = False
        self._phase = phase
        self._started = state.get("started")
        self._peer = str(state.get("peer") or "")
        self._media = str(state.get("media") or "audio")
        self._path = str(state.get("path") or "")
        if phase != "active":
            self._camera_off = False
            self._sharing = False
            self._remote_share = False
            self.remote_video.hide()
            self.remote_video.clear()
            self.clear_local_video()
        elif self._media != "video" or self._camera_off or self._sharing:
            self.clear_local_video()
        self.name_label.setText(title or self._peer)
        self.avatar.set_person(self._peer or title, online=online)
        self.secure_label.setVisible(phase != "idle")
        self.accept_button.setVisible(phase == "incoming")
        self.reject_button.setVisible(phase == "incoming")
        self.mute_button.setVisible(phase == "active")
        self.camera_button.setVisible(phase == "active" and self._media == "video" and not self._sharing)
        self._place_local_video()
        self.share_button.setVisible(phase == "active")
        self.hangup_button.setVisible(phase in {"outgoing", "active"})
        if self._sharing:
            self.avatar.hide()
        else:
            self.avatar.setVisible(
                not (phase == "active" and self._media == "video" and self.remote_video.pixmap() is not None)
            )
        self._paint_buttons()
        self._tick()
        if phase == "active":
            self._clock.start()
        else:
            self._clock.stop()
        if phase == "idle":
            self.hide()
            return
        parent = self.parentWidget()
        if parent is not None:
            self.setGeometry(parent.rect())
        self.show()
        self.raise_()

    def _paint_buttons(self) -> None:
        palette = self._palette
        text = palette.text if palette is not None else "#F2F6FA"
        danger = palette.danger if palette is not None else "#FF5A5F"
        mute_fill = palette.bg_input if palette is not None else "#242F3D"
        icon = text
        if self._muted:
            mute_fill = palette.danger_bg if palette is not None else "#3F1E24"
            icon = danger
        self.accept_button.set_colors(_ANSWER, text, "#FFFFFF", 0)
        self.reject_button.set_colors(danger, text, "#FFFFFF", 135)
        self.hangup_button.set_colors(danger, text, "#FFFFFF", 135)
        self.mute_button.set_colors(mute_fill, text, icon, 0)
        self.mute_button.set_icon("mic-off" if self._muted else "mic")
        self.mute_button.set_label("取消静音" if self._muted else "静音")
        camera_fill = palette.bg_input if palette is not None else "#242F3D"
        camera_icon = text
        if self._camera_off:
            camera_fill = palette.danger_bg if palette is not None else "#3F1E24"
            camera_icon = danger
        self.camera_button.set_colors(camera_fill, text, camera_icon, 0)
        self.camera_button.set_icon("camera-off" if self._camera_off else "camera")
        self.camera_button.set_label("打开摄像头" if self._camera_off else "关闭摄像头")
        share_fill = palette.accent if palette is not None and self._sharing else (
            palette.bg_input if palette is not None else "#242F3D"
        )
        share_icon = "#FFFFFF" if self._sharing else text
        self.share_button.set_colors(share_fill, text, share_icon, 0)
        self.share_button.set_icon("screen")
        self.share_button.set_label("停止共享" if self._sharing else "共享屏幕")

    def _toggle_mute(self, _checked: bool = False) -> None:
        self._muted = not self._muted
        self._paint_buttons()

    def _toggle_camera(self, _checked: bool = False) -> None:
        self._camera_off = not self._camera_off
        if self._camera_off:
            self.clear_local_video()
        self._paint_buttons()
        self.cameraClicked.emit()

    def _toggle_share(self, _checked: bool = False) -> None:
        self.shareClicked.emit()

    def set_sharing(self, sharing: bool) -> None:
        self._sharing = bool(sharing)
        if self._sharing:
            self.remote_video.hide()
            self.avatar.hide()
            self.clear_local_video()
        self.camera_button.setVisible(self._phase == "active" and self._media == "video" and not self._sharing)
        self._paint_buttons()
        self._tick()

    @property
    def sharing(self) -> bool:
        return self._sharing

    @property
    def remote_share(self) -> bool:
        return self._remote_share

    @property
    def camera_off(self) -> bool:
        return self._camera_off

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._place_local_video()

    def clear_local_video(self) -> None:
        self.local_video.hide()
        self.local_video.clear()

    def show_local_jpeg(self, jpeg: bytes) -> None:
        if (
            self._phase != "active"
            or self._media != "video"
            or self._camera_off
            or self._sharing
        ):
            return
        image = QImage.fromData(jpeg, "JPEG")
        if image.isNull():
            return
        # 微信的本地画面是左右镜像，自己看自己时方向和照镜子一样。
        image = image.flipped(Qt.Orientation.Horizontal)
        width = min(148, max(96, self.width() // 4))
        height = width * 4 // 3
        pix = QPixmap.fromImage(image).scaled(
            width,
            height,
            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation,
        )
        self.local_video.setFixedSize(width, height)
        self.local_video.setPixmap(pix)
        self.local_video.show()
        self._place_local_video()

    def _place_local_video(self) -> None:
        if not self.local_video.isVisible():
            return
        margin = 16
        self.local_video.move(
            max(margin, self.width() - self.local_video.width() - margin),
            margin + 8,
        )
        self.local_video.raise_()

    def show_remote_jpeg(self, jpeg: bytes) -> None:
        if self._sharing:
            return
        image = QImage.fromData(jpeg, "JPEG")
        if image.isNull():
            return
        from PySide6.QtGui import QPixmap
        import time

        wide = image.width() >= 480 or image.height() >= 360
        self._remote_share = wide
        self._remote_share_at = time.monotonic()
        pix = QPixmap.fromImage(image)
        limit_h = max(280, self.height() - 220) if wide else 280
        self.remote_video.setMinimumHeight(limit_h if wide else 180)
        self.remote_video.setPixmap(
            pix.scaled(
                max(240, self.width() - 48),
                limit_h,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation if wide else Qt.TransformationMode.FastTransformation,
            )
        )
        self.remote_video.show()
        self.avatar.hide()
        if self.local_video.isVisible():
            self.local_video.raise_()
        self._tick()

    def _tick(self) -> None:
        if self._phase == "outgoing":
            self.status_label.setText("正在等待对方接听…")
        elif self._phase == "incoming":
            self.status_label.setText("邀请你视频通话" if self._media == "video" else "邀请你语音通话")
        elif self._phase == "active":
            clock = format_call_clock(elapsed_seconds(self._started, time.time()))
            if self._path == "direct":
                clock += " · 直连"
            if self._sharing:
                clock += " · 正在共享屏幕"
            elif self._remote_share:
                if time.monotonic() - self._remote_share_at > 2.0:
                    self._remote_share = False
                    self.remote_video.hide()
                    self.remote_video.clear()
                    self.avatar.show()
                else:
                    clock += " · 对方正在共享屏幕"
            self.status_label.setText(clock)
        else:
            self.status_label.setText("")
