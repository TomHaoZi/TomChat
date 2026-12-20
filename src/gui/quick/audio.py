"""语音消息的录音和播放。录音先等系统授权，播放按扬声器支持的格式转换。"""

from __future__ import annotations

import time

from PySide6.QtCore import QObject, QTimer, Signal

from src.voice import MAX_VOICE_MS, SAMPLE_RATE, duration_ms, level_from_pcm

MAX_PCM_BYTES = SAMPLE_RATE * 2 * MAX_VOICE_MS // 1000


class VoiceRecorder(QObject):
    """16kHz 单声道。started/failed 在授权有结果后才发。"""

    started = Signal()
    failed = Signal(str)
    level = Signal(int)
    limitReached = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._pcm = bytearray()
        self._source = None
        self._io = None
        self._fmt = None
        self._token = 0
        self.levels: list[int] = []
        self.active = False
        self.hit_limit = False

    def start(self) -> None:
        self.stop()
        self._token += 1
        token = self._token
        self.active = True
        from src.gui import permissions

        def granted(ok: bool) -> None:
            if token != self._token or not self.active:
                return
            if not ok:
                self.active = False
                self.failed.emit(permissions.denied_text(permissions.MICROPHONE))
                return
            from src.gui.mic import open_microphone

            opened = open_microphone()
            if isinstance(opened, str):
                self.active = False
                self.failed.emit(opened)
                return
            source, io, fmt = opened
            self._pcm = bytearray()
            self.levels = []
            self.hit_limit = False
            self._fmt = fmt
            self._source = source
            self._io = io
            io.readyRead.connect(self._pull)
            self.started.emit()

        permissions.request(permissions.MICROPHONE, granted)

    def _pull(self) -> None:
        io = self._io
        if io is None or self.hit_limit:
            return
        chunk = io.readAll()
        raw = bytes(chunk.data()) if hasattr(chunk, "data") else bytes(chunk)
        if self._fmt is not None:
            from src.gui.mic import to_voice_pcm

            raw = to_voice_pcm(raw, self._fmt)
        if not raw:
            return
        room = MAX_PCM_BYTES - len(self._pcm)
        if len(raw) >= room:
            raw = raw[: max(0, room - (room % 2))]
            self.hit_limit = True
        if len(raw) % 2:
            raw = raw[:-1]
        if raw:
            self._pcm.extend(raw)
            value = level_from_pcm(raw)
            self.levels.append(value)
            self.levels = self.levels[-32:]
            self.level.emit(value)
        if self.hit_limit:
            self.limitReached.emit()

    def elapsed_ms(self) -> int:
        return len(self._pcm) // 2 * 1000 // SAMPLE_RATE

    def stop(self) -> bytes:
        self._token += 1
        self.active = False
        io = self._io
        if io is not None:
            try:
                self._pull()
            except Exception:
                pass
            try:
                io.readyRead.disconnect(self._pull)
            except Exception:
                pass
        self._io = None
        source = self._source
        self._source = None
        if source is not None:
            source.stop()
        pcm = bytes(self._pcm)
        self._pcm = bytearray()
        return pcm[: len(pcm) - (len(pcm) % 2)]


class VoicePlayer(QObject):
    """播放 16kHz 单声道 PCM。Mac 的扬声器通常不收 16kHz，先转成设备格式。"""

    progress = Signal(str, float)
    finished = Signal(str)
    failed = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self._sink = None
        self._buffer = None
        self._token = ""
        self._ms = 1
        self._started = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(50)
        self._timer.timeout.connect(self._poll)

    @property
    def token(self) -> str:
        return self._token

    def play(self, token: str, pcm: bytes, rate: int = SAMPLE_RATE) -> None:
        self.stop()
        try:
            from PySide6.QtCore import QBuffer, QIODevice
            from PySide6.QtMultimedia import QAudioSink, QMediaDevices
        except Exception:
            self.failed.emit("这台电脑暂时放不了语音")
            return
        from src.gui.mic import audio_ok, from_voice_pcm, output_format

        device = QMediaDevices.defaultAudioOutput()
        if device.isNull():
            self.failed.emit("没有找到扬声器")
            return
        if rate != SAMPLE_RATE:
            from src.gui.mic import _resample
            import array

            values = array.array("h")
            values.frombytes(pcm[: len(pcm) - len(pcm) % 2])
            resampled = array.array("h", (max(-32768, min(32767, v)) for v in _resample(list(values), rate, SAMPLE_RATE)))
            pcm = resampled.tobytes()
        fmt = output_format(device)
        data = from_voice_pcm(pcm, fmt)
        buffer = QBuffer(self)
        buffer.setData(data)
        if not buffer.open(QIODevice.OpenModeFlag.ReadOnly):
            self.failed.emit("语音解不开")
            return
        sink = QAudioSink(device, fmt, self)
        sink.start(buffer)
        if not audio_ok(sink.error()):
            sink.stop()
            self.failed.emit("语音播放失败")
            return
        self._sink = sink
        self._buffer = buffer
        self._token = token
        self._ms = max(1, duration_ms(pcm))
        self._started = time.monotonic()
        self._timer.start()
        self.progress.emit(token, 0.0)

    def _poll(self) -> None:
        sink = self._sink
        if sink is None:
            self._timer.stop()
            return
        from PySide6.QtMultimedia import QAudio

        from src.gui.mic import audio_ok

        try:
            idle = sink.state() == QAudio.State.IdleState
            failed = not audio_ok(sink.error())
            heard = int(sink.processedUSecs())
        except Exception:
            self.stop()
            return
        ratio = min(1.0, (heard / 1000) / self._ms)
        self.progress.emit(self._token, ratio)
        elapsed = time.monotonic() - self._started
        if failed or (idle and heard > 50_000) or elapsed * 1000 > self._ms + 1500:
            self.stop()

    def stop(self) -> None:
        self._timer.stop()
        sink = self._sink
        self._sink = None
        buffer = self._buffer
        self._buffer = None
        token = self._token
        self._token = ""
        if sink is not None:
            sink.stop()
        if buffer is not None:
            buffer.close()
        if token:
            self.finished.emit(token)
