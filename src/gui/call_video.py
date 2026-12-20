"""视频通话的摄像头。只吐已经缩小的 JPEG，钥匙不经过这里。"""

from __future__ import annotations

import time
from collections.abc import Callable

from PySide6.QtCore import QBuffer, QIODevice, QObject, Qt
from PySide6.QtGui import QImage

FRAME_WIDTH = 480
FRAME_HEIGHT = 360
FRAME_INTERVAL = 1 / 15
JPEG_QUALITY = 55


def encode_frame(image: QImage) -> bytes:
    if image.isNull():
        return b""
    if image.width() > FRAME_WIDTH or image.height() > FRAME_HEIGHT:
        image = image.scaled(
            FRAME_WIDTH,
            FRAME_HEIGHT,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
    image = image.convertToFormat(QImage.Format.Format_RGB32)
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not image.save(buffer, "JPEG", JPEG_QUALITY):
        return b""
    raw = bytes(buffer.data())
    return raw if raw.startswith(b"\xff\xd8") else b""


def _pick_format(device):
    best = None
    best_score = None
    for fmt in device.videoFormats():
        size = fmt.resolution()
        if size.width() <= 0:
            continue
        score = abs(size.width() - 640) + abs(size.height() - 480)
        if fmt.maxFrameRate() < 14:
            score += 2000
        if best_score is None or score < best_score:
            best, best_score = fmt, score
    return best


class CallCamera(QObject):
    def __init__(self) -> None:
        super().__init__()
        self._camera = None
        self._session = None
        self._sink = None
        self._on_jpeg: Callable[[bytes], None] | None = None
        self._last = 0.0
        self._token = 0

    def start(
        self,
        on_jpeg: Callable[[bytes], None],
        on_error: Callable[[str], None] | None = None,
    ) -> str | None:
        self.stop()
        self._on_jpeg = on_jpeg
        self._token += 1
        token = self._token
        immediate: list[str | None] = []
        state = {"sync": True}

        def granted(ok: bool) -> None:
            if token != self._token:
                return
            from src.gui import permissions

            error = self._open() if ok else permissions.denied_text(permissions.CAMERA)
            if state["sync"]:
                immediate.append(error)
            elif error and on_error is not None:
                on_error(error)

        from src.gui import permissions

        permissions.request(permissions.CAMERA, granted)
        state["sync"] = False
        return immediate[0] if immediate else None

    def _open(self) -> str | None:
        try:
            from PySide6.QtMultimedia import QCamera, QMediaCaptureSession, QMediaDevices, QVideoSink
        except Exception:
            return "这台电脑还不能打开摄像头"
        devices = QMediaDevices.videoInputs()
        if not devices:
            return "没有找到摄像头"
        device = QMediaDevices.defaultVideoInput()
        if device.isNull():
            device = devices[0]
        camera = QCamera(device)
        fmt = _pick_format(device)
        if fmt is not None:
            camera.setCameraFormat(fmt)
        session = QMediaCaptureSession()
        sink = QVideoSink()
        session.setCamera(camera)
        session.setVideoSink(sink)
        sink.videoFrameChanged.connect(self._frame)
        camera.errorOccurred.connect(self._camera_error)
        camera.start()
        self._camera = camera
        self._session = session
        self._sink = sink
        return None

    def _camera_error(self, *_args) -> None:
        pass

    def _frame(self, frame) -> None:
        callback = self._on_jpeg
        if callback is None or frame is None or not frame.isValid():
            return
        now = time.monotonic()
        if now - self._last < FRAME_INTERVAL:
            return
        raw = encode_frame(frame.toImage())
        if not raw:
            return
        self._last = now
        callback(raw)

    def stop(self) -> None:
        self._token += 1
        camera = self._camera
        sink = self._sink
        self._camera = None
        self._session = None
        self._sink = None
        self._on_jpeg = None
        if sink is not None:
            try:
                sink.videoFrameChanged.disconnect(self._frame)
            except Exception:
                pass
        if camera is not None:
            camera.stop()
