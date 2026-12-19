"""通话中的屏幕分享。

抓当前鼠标所在的屏幕，缩成还能看清文字的 JPEG。
分享时不在本机再画一遍屏幕，避免画面一层套一层。
"""

from __future__ import annotations

import sys
import time
from collections.abc import Callable

from PySide6.QtCore import QBuffer, QIODevice, QObject, QTimer, Qt
from PySide6.QtGui import QCursor, QGuiApplication, QImage

from src.call import MAX_CALL_VIDEO_BYTES

SCREEN_EDGE = 1280
SCREEN_INTERVAL_MS = 120


def screen_permission_error() -> str | None:
    """macOS 没开屏幕录制时，抓到的会是黑屏。先向系统要权限。"""
    if sys.platform != "darwin":
        return None
    try:
        import ctypes

        core = ctypes.cdll.LoadLibrary(
            "/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics"
        )
        core.CGPreflightScreenCaptureAccess.restype = ctypes.c_bool
        if core.CGPreflightScreenCaptureAccess():
            return None
        core.CGRequestScreenCaptureAccess.restype = ctypes.c_bool
        if core.CGRequestScreenCaptureAccess():
            return None
    except Exception:
        return None
    return "请在系统设置的隐私与安全性里允许 TomChat 录制屏幕，然后重新打开 TomChat"


def encode_screen_jpeg(image: QImage, limit: int = MAX_CALL_VIDEO_BYTES) -> bytes:
    """把屏幕收成对方能看清的 JPEG，并保证不超过通话帧上限。"""
    if image.isNull():
        return b""
    rgb = image.convertToFormat(QImage.Format.Format_RGB32)
    width = max(1, rgb.width())
    height = max(1, rgb.height())
    scale = min(1.0, SCREEN_EDGE / max(width, height))
    if scale < 1.0:
        rgb = rgb.scaled(
            max(1, int(width * scale)),
            max(1, int(height * scale)),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
    for quality in (62, 50, 40, 32):
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        if not rgb.save(buffer, "JPEG", quality):
            continue
        raw = bytes(buffer.data())
        if raw.startswith(b"\xff\xd8") and len(raw) <= limit:
            return raw
    smaller = rgb.scaled(
        max(1, rgb.width() * 3 // 4),
        max(1, rgb.height() * 3 // 4),
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if smaller.save(buffer, "JPEG", 36):
        raw = bytes(buffer.data())
        if raw.startswith(b"\xff\xd8") and len(raw) <= limit:
            return raw
    return b""


class CallScreen(QObject):
    def __init__(self) -> None:
        super().__init__()
        self._timer = QTimer(self)
        self._timer.setInterval(SCREEN_INTERVAL_MS)
        self._timer.timeout.connect(self._grab)
        self._on_jpeg: Callable[[bytes], None] | None = None
        self._screen = None
        self._busy = False
        self.sharing = False

    def start(self, on_jpeg: Callable[[bytes], None]) -> str | None:
        self.stop()
        denied = screen_permission_error()
        if denied:
            return denied
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        if screen is None:
            return "没有找到可以分享的屏幕"
        probe = screen.grabWindow(0)
        if probe.isNull():
            return "屏幕抓取失败"
        self._screen = screen
        self._on_jpeg = on_jpeg
        self.sharing = True
        self._grab()
        if not self.sharing:
            return "屏幕分享没有开始"
        self._timer.start()
        return None

    def stop(self) -> None:
        self._timer.stop()
        self._on_jpeg = None
        self._screen = None
        self._busy = False
        self.sharing = False

    def _grab(self) -> None:
        callback = self._on_jpeg
        screen = self._screen
        if callback is None or screen is None or self._busy:
            return
        self._busy = True
        started = time.monotonic()
        try:
            grabbed = screen.grabWindow(0)
            if grabbed.isNull():
                return
            raw = encode_screen_jpeg(grabbed.toImage())
            if raw:
                callback(raw)
        finally:
            self._busy = False
            del started
