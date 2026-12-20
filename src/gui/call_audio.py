"""通话的麦克风和扬声器。钥匙不经过这里。"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QObject, QTimer

from src.call import FRAME_BYTES

# 播放端最多攒这么多帧。网络一抖，积压的旧声音直接丢掉，不让延迟越滚越大。
MAX_QUEUED_FRAMES = 6


class CallCapture(QObject):
    """16kHz 单声道，每 40 毫秒吐一帧。

    start 会先等系统授权。马上就能判断的错误直接返回；等授权之后才出的错误
    交给 on_error。
    """

    def __init__(self) -> None:
        super().__init__()
        self._source = None
        self._io = None
        self._fmt = None
        self._buf = bytearray()
        self._on_frame: Callable[[bytes], None] | None = None
        self._token = 0

    def start(
        self,
        on_frame: Callable[[bytes], None],
        on_error: Callable[[str], None] | None = None,
    ) -> str | None:
        self.stop()
        self._on_frame = on_frame
        self._token += 1
        token = self._token
        immediate: list[str | None] = []

        def granted(ok: bool) -> None:
            if token != self._token:
                return
            from src.gui import permissions

            error = self._open() if ok else permissions.denied_text(permissions.MICROPHONE)
            if not immediate_done:
                immediate.append(error)
            elif error and on_error is not None:
                on_error(error)

        from src.gui import permissions

        immediate_done = False
        permissions.request(permissions.MICROPHONE, granted)
        immediate_done = True
        return immediate[0] if immediate else None

    def _open(self) -> str | None:
        try:
            from src.gui.mic import open_microphone
        except Exception:
            return "这台电脑还不能录音"
        opened = open_microphone()
        if isinstance(opened, str):
            return opened
        source, io, fmt = opened
        self._fmt = fmt
        self._source = source
        self._io = io
        self._buf = bytearray()
        io.readyRead.connect(self._pull)
        return None

    def _pull(self) -> None:
        io = self._io
        if io is None:
            return
        chunk = io.readAll()
        raw = bytes(chunk.data()) if hasattr(chunk, "data") else bytes(chunk)
        fmt = self._fmt
        if fmt is not None:
            from src.gui.mic import to_voice_pcm

            raw = to_voice_pcm(raw, fmt)
        if not raw:
            return
        self._buf.extend(raw)
        if len(self._buf) % 2:
            self._buf = self._buf[:-1]
        callback = self._on_frame
        while len(self._buf) >= FRAME_BYTES and callback is not None:
            frame = bytes(self._buf[:FRAME_BYTES])
            del self._buf[:FRAME_BYTES]
            callback(frame)

    def stop(self) -> None:
        self._token += 1
        io = self._io
        self._io = None
        self._on_frame = None
        source = self._source
        self._source = None
        self._buf = bytearray()
        if source is not None:
            source.stop()
        if io is not None:
            try:
                io.readyRead.disconnect(self._pull)
            except Exception:
                pass


class CallPlayback(QObject):
    """先攒两帧再开播，短抖动不把声音撕开；积压太多就丢旧帧保持低延迟。"""

    def __init__(self) -> None:
        super().__init__()
        self._sink = None
        self._io = None
        self._fmt = None
        self._pending: list[bytes] = []
        self._started = False
        self._timer = QTimer(self)
        self._timer.setInterval(10)
        self._timer.timeout.connect(self._drain)

    def start(self) -> str | None:
        self.stop()
        try:
            from PySide6.QtMultimedia import QAudioSink, QMediaDevices
        except Exception:
            return "没有找到扬声器"
        from src.gui.mic import audio_ok, output_format

        device = QMediaDevices.defaultAudioOutput()
        if device.isNull():
            outputs = QMediaDevices.audioOutputs()
            if not outputs:
                return "没有找到扬声器"
            device = outputs[0]
        fmt = output_format(device)
        sink = QAudioSink(device, fmt, self)
        frame_ms = 40
        bytes_per_ms = max(1, fmt.bytesForDuration(1000) or 1)
        sink.setBufferSize(max(sink.bufferSize(), bytes_per_ms * frame_ms * 4))
        io = sink.start()
        if io is None or not audio_ok(sink.error()):
            sink.stop()
            return "没有找到扬声器"
        self._sink = sink
        self._io = io
        self._fmt = fmt
        self._pending = []
        self._started = False
        self._timer.start()
        return None

    def push(self, pcm: bytes) -> None:
        if not pcm or self._sink is None:
            return
        from src.gui.mic import from_voice_pcm

        self._pending.append(from_voice_pcm(bytes(pcm), self._fmt))
        if len(self._pending) > MAX_QUEUED_FRAMES:
            del self._pending[: len(self._pending) - 2]
        if not self._started and len(self._pending) >= 2:
            self._started = True
        if self._started:
            self._drain()

    def _drain(self) -> None:
        io = self._io
        if io is None or not self._started:
            return
        while self._pending:
            frame = self._pending[0]
            try:
                written = int(io.write(frame))
            except Exception:
                return
            if written <= 0:
                return
            if written >= len(frame):
                self._pending.pop(0)
                continue
            self._pending[0] = frame[written:]
            return

    def stop(self) -> None:
        self._timer.stop()
        sink = self._sink
        self._sink = None
        self._io = None
        self._pending = []
        self._started = False
        if sink is not None:
            sink.stop()
