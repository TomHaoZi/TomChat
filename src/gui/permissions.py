"""麦克风和摄像头的系统授权。

macOS 第一次用麦克风或摄像头时会弹窗，必须等用户点了"允许"才能打开设备，
否则打开的是一段静音或黑屏。PySide6 6.9 的 requestPermission 只接受
"对象 + 该对象的方法"，传 lambda 会直接抛错，所以这里用一个常驻对象转一下。
"""

from __future__ import annotations

import sys
from collections.abc import Callable

from PySide6.QtCore import QCoreApplication, QObject, Qt, Slot

MICROPHONE = "microphone"
CAMERA = "camera"


def _permission(kind: str):
    try:
        if kind == CAMERA:
            from PySide6.QtCore import QCameraPermission

            return QCameraPermission()
        from PySide6.QtCore import QMicrophonePermission

        return QMicrophonePermission()
    except Exception:
        return None


class _Requests(QObject):
    def __init__(self) -> None:
        super().__init__()
        self._waiting: dict[str, list[Callable[[bool], None]]] = {}

    def ask(self, kind: str, done: Callable[[bool], None]) -> None:
        app = QCoreApplication.instance()
        permission = _permission(kind)
        if app is None or permission is None or not hasattr(Qt, "PermissionStatus"):
            done(True)
            return
        try:
            status = app.checkPermission(permission)
        except Exception:
            done(True)
            return
        if status == Qt.PermissionStatus.Granted:
            done(True)
            return
        if status == Qt.PermissionStatus.Denied:
            done(False)
            return
        waiting = self._waiting.setdefault(kind, [])
        waiting.append(done)
        if len(waiting) > 1:
            return
        slot = self._camera_done if kind == CAMERA else self._microphone_done
        try:
            app.requestPermission(permission, self, slot)
        except Exception:
            self._finish(kind, True)

    @Slot(object)
    def _microphone_done(self, permission) -> None:
        self._finish(MICROPHONE, _granted(permission, MICROPHONE))

    @Slot(object)
    def _camera_done(self, permission) -> None:
        self._finish(CAMERA, _granted(permission, CAMERA))

    def _finish(self, kind: str, ok: bool) -> None:
        for done in self._waiting.pop(kind, []):
            try:
                done(ok)
            except Exception:
                pass


def _granted(permission, kind: str) -> bool:
    app = QCoreApplication.instance()
    try:
        status = permission.status()
    except Exception:
        try:
            status = app.checkPermission(_permission(kind)) if app else None
        except Exception:
            return True
    return status != Qt.PermissionStatus.Denied


_requests: _Requests | None = None


def request(kind: str, done: Callable[[bool], None] | None = None) -> None:
    """授权有结果后调用 done(是否允许)。已经允许或不需要授权时会立刻调用。"""
    global _requests
    if _requests is None:
        _requests = _Requests()
    _requests.ask(kind, done or (lambda _ok: None))


def status(kind: str) -> str:
    """返回 granted / denied / undetermined。"""
    app = QCoreApplication.instance()
    permission = _permission(kind)
    if app is None or permission is None or not hasattr(Qt, "PermissionStatus"):
        return "granted"
    try:
        value = app.checkPermission(permission)
    except Exception:
        return "granted"
    if value == Qt.PermissionStatus.Denied:
        return "denied"
    if value == Qt.PermissionStatus.Undetermined:
        return "undetermined"
    return "granted"


def denied_text(kind: str) -> str:
    name = "摄像头" if kind == CAMERA else "麦克风"
    if sys.platform == "darwin":
        return f"请在 系统设置 › 隐私与安全性 › {name} 里允许 TomChat"
    return f"系统没有允许 TomChat 使用{name}"
