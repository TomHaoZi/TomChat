"""视频通话的摄像头。只吐已经缩小的 JPEG，钥匙不经过这里。"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QBuffer, QIODevice, QObject, Qt
from PySide6.QtGui import QImage


class CallCamera(QObject):
    def __init__(self) -> None:
        super().__init__()
        self._camera = None
        self._session = None
        self._sink = None
        self._on_jpeg: Callable[[bytes], None] | None = None
        self._last = 0.0

    def start(self, on_jpeg: Callable[[bytes], None]) -> str | None:
        self.stop()
        self._on_jpeg = on_jpeg
        try:
            from PySide6.QtMultimedia import QCamera, QMediaCaptureSession, QMediaDevices, QVideoSink
        except Exception:
            return "这台电脑还不能打开摄像头"
        devices = QMediaDevices.videoInputs()
        if not devices:
            return "没有找到摄像头"
        camera = QCamera(devices[0])
        session = QMediaCaptureSession()
        sink = QVideoSink()
        session.setCamera(camera)
        session.setVideoSink(sink)
        sink.videoFrameChanged.connect(self._frame)
        camera.start()
        self._camera = camera
        self._session = session
        self._sink = sink
        return None

    def _frame(self, frame) -> None:
        callback = self._on_jpeg
        if callback is None or frame is None or not frame.isValid():
            return
        import time

        now = time.monotonic()
        if now - self._last < 0.08:
            return
        image = frame.toImage()
        if image.isNull():
            return
        image = image.convertToFormat(QImage.Format.Format_RGB32)
        scaled = image.scaled(
            320,
            240,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.FastTransformation,
        )
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        if not scaled.save(buffer, "JPEG", 42):
            return
        raw = bytes(buffer.data())
        if not raw.startswith(b"\xff\xd8"):
            return
        self._last = now
        callback(raw)

    def stop(self) -> None:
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
