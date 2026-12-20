"""QML 里用 image://tc/... 取图：图标、头像、聊天图片、通话画面。"""

from __future__ import annotations

import base64
import hashlib
import threading

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtQuick import QQuickImageProvider
from PySide6.QtSvg import QSvgRenderer

from src.gui.quick.wxicons import svg_source

MAX_BLOBS = 400


class TomImages(QQuickImageProvider):
    def __init__(self) -> None:
        super().__init__(QQuickImageProvider.ImageType.Image)
        self._lock = threading.Lock()
        self._blobs: dict[str, bytes] = {}
        self._frames: dict[str, QImage] = {}

    def put_blob(self, data: bytes) -> str:
        """存一张图，返回 QML 能用的地址。同样的内容只存一份。"""
        if not data:
            return ""
        token = hashlib.sha1(data).hexdigest()
        with self._lock:
            if token not in self._blobs:
                if len(self._blobs) >= MAX_BLOBS:
                    self._blobs.pop(next(iter(self._blobs)))
                self._blobs[token] = bytes(data)
        return f"image://tc/blob/{token}"

    def put_avatar(self, token: str) -> str:
        text = str(token or "")
        if not text.startswith("jpeg:"):
            return ""
        try:
            raw = base64.b64decode(text[5:], validate=True)
        except Exception:
            return ""
        return self.put_blob(raw)

    def put_frame(self, name: str, image: QImage) -> None:
        with self._lock:
            self._frames[name] = image

    def put_frame_jpeg(self, name: str, jpeg: bytes) -> bool:
        image = QImage()
        if not image.loadFromData(jpeg, "JPEG"):
            return False
        self.put_frame(name, image)
        return True

    def frame_size(self, name: str) -> tuple[int, int]:
        with self._lock:
            image = self._frames.get(name)
        if image is None or image.isNull():
            return 0, 0
        return image.width(), image.height()

    def clear_frame(self, name: str) -> None:
        with self._lock:
            self._frames.pop(name, None)

    def requestImage(self, ident: str, size: QSize, requested: QSize) -> QImage:
        kind, _sep, rest = ident.partition("/")
        image = QImage()
        if kind == "icon":
            image = self._icon(rest, requested)
        elif kind == "blob":
            token = rest.split("?", 1)[0]
            with self._lock:
                data = self._blobs.get(token)
            if data:
                image.loadFromData(QByteArray(data))
        elif kind == "frame":
            name = rest.split("/", 1)[0]
            with self._lock:
                frame = self._frames.get(name)
            if frame is not None:
                image = frame.copy()
        if image.isNull():
            image = QImage(1, 1, QImage.Format.Format_ARGB32_Premultiplied)
            image.fill(Qt.GlobalColor.transparent)
        if size is not None:
            size.setWidth(image.width())
            size.setHeight(image.height())
        return image

    def _icon(self, rest: str, requested: QSize) -> QImage:
        name, _sep, color = rest.partition("/")
        color = "#" + color.lstrip("#") if color else "#000000"
        edge = max(requested.width(), requested.height(), 24) if requested.isValid() else 48
        try:
            svg = svg_source(name, color)
        except Exception:
            return QImage()
        renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
        image = QImage(edge, edge, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        renderer.render(painter, QRectF(0, 0, edge, edge))
        painter.end()
        return image


AVATAR_COLORS = (
    "#E17076",
    "#7BC862",
    "#E5CA77",
    "#65AADD",
    "#EE7AAE",
    "#A695E7",
    "#6EC9CB",
    "#FAA774",
)


def avatar_color(name: str, avatar: str = "") -> str:
    token = str(avatar or "")
    if token.startswith("preset:"):
        try:
            index = int(token.split(":", 1)[1])
        except ValueError:
            index = -1
        if 0 <= index < len(AVATAR_COLORS):
            return AVATAR_COLORS[index]
    digest = hashlib.sha256((name or "?").encode("utf-8")).digest()
    return AVATAR_COLORS[digest[0] % len(AVATAR_COLORS)]


def avatar_text(name: str, group: bool = False) -> str:
    text = (name or "?").strip()
    if group:
        return text[:1] or "群"
    return text[:1].upper() or "?"


def color_hex(color: str) -> str:
    return QColor(color).name().lstrip("#")
