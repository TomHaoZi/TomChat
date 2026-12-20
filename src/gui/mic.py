"""打开麦克风。

电脑上的麦克风经常不接受 16kHz。这里改用设备自己支持的格式，
再收成语音消息和通话需要的 16kHz 单声道。
"""

from __future__ import annotations

import array
import sys

from PySide6.QtCore import QCoreApplication, Qt
from PySide6.QtMultimedia import QAudio, QAudioFormat, QAudioSource, QMediaDevices

VOICE_RATE = 16000


def audio_ok(error) -> bool:
    """PySide6 里 Error.NoError 和 error() 的返回值用 != 比较会误判。"""
    value = getattr(error, "value", error)
    try:
        return int(value) == 0
    except (TypeError, ValueError):
        return False


def request_microphone(done=None) -> None:
    from src.gui import permissions

    permissions.request(permissions.MICROPHONE, done)


def microphone_denied() -> bool:
    app = QCoreApplication.instance()
    if app is None:
        return False
    try:
        from PySide6.QtCore import QMicrophonePermission
    except Exception:
        return False
    return app.checkPermission(QMicrophonePermission()) == Qt.PermissionStatus.Denied


def open_microphone() -> tuple[QAudioSource, object, QAudioFormat] | str:
    devices = [device for device in QMediaDevices.audioInputs() if not device.isNull()]
    default = QMediaDevices.defaultAudioInput()
    ordered = []
    if not default.isNull():
        ordered.append(default)
    for device in devices:
        if device not in ordered:
            ordered.append(device)
    if not ordered:
        return _open_failure("没有找到麦克风")
    last_error = "麦克风打不开"
    for device in ordered:
        for fmt in _formats_for(device):
            source = QAudioSource(device, fmt)
            io = source.start()
            if io is None or not audio_ok(source.error()):
                source.stop()
                last_error = "麦克风打不开"
                continue
            return source, io, fmt
        if not _formats_for(device):
            last_error = "麦克风不支持录音所需的格式"
    return _open_failure(last_error)


def _open_failure(fallback: str) -> str:
    if microphone_denied():
        from src.gui import permissions

        return permissions.denied_text(permissions.MICROPHONE)
    return fallback


def _formats_for(device) -> list[QAudioFormat]:
    found: list[QAudioFormat] = []

    def add(fmt: QAudioFormat) -> None:
        if fmt.sampleRate() <= 0 or fmt.channelCount() <= 0:
            return
        key = (fmt.sampleRate(), fmt.channelCount(), fmt.sampleFormat())
        if any((item.sampleRate(), item.channelCount(), item.sampleFormat()) == key for item in found):
            return
        found.append(fmt)

    # Mac 上 isFormatSupported 对 16kHz 也说支持，打开后却一个字节都不给。
    # 所以先用设备原生格式，自己再降到 16kHz。
    preferred = device.preferredFormat()
    add(preferred)
    native = preferred.sampleRate()
    rates = [rate for rate in (native, 48000, 44100, 32000, 24000, 16000) if rate > 0]
    for rate in dict.fromkeys(rates):
        for channels in (1, 2):
            for sample in (
                QAudioFormat.SampleFormat.Int16,
                QAudioFormat.SampleFormat.Float,
                QAudioFormat.SampleFormat.Int32,
            ):
                fmt = QAudioFormat()
                fmt.setSampleRate(rate)
                fmt.setChannelCount(channels)
                fmt.setSampleFormat(sample)
                if device.isFormatSupported(fmt):
                    add(fmt)
    return found


def to_voice_pcm(raw: bytes, fmt: QAudioFormat) -> bytes:
    """把采集到的音频收成 16kHz、单声道、16 位。"""
    if not raw:
        return b""
    channels = max(1, fmt.channelCount())
    rate = fmt.sampleRate() or VOICE_RATE
    samples = _decode(raw, fmt.sampleFormat(), channels)
    if not samples:
        return b""
    if rate != VOICE_RATE:
        samples = _resample(samples, rate, VOICE_RATE)
    out = array.array("h")
    for sample in samples:
        if sample > 32767:
            sample = 32767
        elif sample < -32768:
            sample = -32768
        out.append(int(sample))
    return out.tobytes()


def output_format(device) -> QAudioFormat:
    """扬声器能接受的格式：优先 16kHz 单声道，Mac 一般只认 44.1k/48k。"""
    wanted = QAudioFormat()
    wanted.setSampleRate(VOICE_RATE)
    wanted.setChannelCount(1)
    wanted.setSampleFormat(QAudioFormat.SampleFormat.Int16)
    if device.isFormatSupported(wanted):
        return wanted
    preferred = device.preferredFormat()
    if preferred.sampleRate() > 0 and preferred.channelCount() > 0:
        return preferred
    for rate in (48000, 44100):
        for channels in (2, 1):
            for sample in (QAudioFormat.SampleFormat.Float, QAudioFormat.SampleFormat.Int16):
                fmt = QAudioFormat()
                fmt.setSampleRate(rate)
                fmt.setChannelCount(channels)
                fmt.setSampleFormat(sample)
                if device.isFormatSupported(fmt):
                    return fmt
    return wanted


def from_voice_pcm(pcm: bytes, fmt: QAudioFormat) -> bytes:
    """把 16kHz 单声道 16 位的声音转成扬声器的格式。"""
    if not pcm:
        return b""
    usable = len(pcm) - (len(pcm) % 2)
    values = array.array("h")
    values.frombytes(pcm[:usable])
    if sys.byteorder != "little":
        values.byteswap()
    rate = fmt.sampleRate() or VOICE_RATE
    channels = max(1, fmt.channelCount())
    sample_format = fmt.sampleFormat()
    if (
        rate == VOICE_RATE
        and channels == 1
        and sample_format == QAudioFormat.SampleFormat.Int16
    ):
        return pcm[:usable]
    samples = list(values)
    if rate != VOICE_RATE:
        samples = _resample(samples, VOICE_RATE, rate)
    if sample_format == QAudioFormat.SampleFormat.Float:
        out = array.array("f")
        for sample in samples:
            value = sample / 32768.0
            for _ in range(channels):
                out.append(value)
    elif sample_format == QAudioFormat.SampleFormat.Int32:
        out = array.array("i")
        for sample in samples:
            value = int(sample) * 65536
            for _ in range(channels):
                out.append(value)
    elif sample_format == QAudioFormat.SampleFormat.UInt8:
        return bytes(
            max(0, min(255, (int(sample) >> 8) + 128))
            for sample in samples
            for _ in range(channels)
        )
    else:
        out = array.array("h")
        for sample in samples:
            for _ in range(channels):
                out.append(int(sample))
    if sys.byteorder != "little":
        out.byteswap()
    return out.tobytes()


def _decode(raw: bytes, sample_format, channels: int) -> list[int]:
    if sample_format == QAudioFormat.SampleFormat.Int16:
        usable = len(raw) - (len(raw) % (2 * channels))
        values = array.array("h")
        values.frombytes(raw[:usable])
        if sys.byteorder != "little":
            values.byteswap()
        return [int(item) for item in _downmix(values, channels)]
    if sample_format == QAudioFormat.SampleFormat.Int32:
        usable = len(raw) - (len(raw) % (4 * channels))
        values = array.array("i")
        values.frombytes(raw[:usable])
        if sys.byteorder != "little":
            values.byteswap()
        mono = _downmix(values, channels)
        return [int(item / 65536) for item in mono]
    if sample_format == QAudioFormat.SampleFormat.Float:
        usable = len(raw) - (len(raw) % (4 * channels))
        values = array.array("f")
        values.frombytes(raw[:usable])
        if sys.byteorder != "little":
            values.byteswap()
        mono = _downmix(values, channels)
        return [int(max(-1.0, min(1.0, float(item))) * 32767) for item in mono]
    if sample_format == QAudioFormat.SampleFormat.UInt8:
        usable = len(raw) - (len(raw) % channels)
        values = [byte - 128 for byte in raw[:usable]]
        mono = _downmix(values, channels)
        return [int(item) * 256 for item in mono]
    return []


def _downmix(values, channels: int) -> list:
    """不取整：浮点样本在 -1..1 之间，先取整就全成了 0。"""
    if channels <= 1:
        return list(values)
    mono: list = []
    for index in range(0, len(values) - channels + 1, channels):
        total = 0
        for channel in range(channels):
            total += values[index + channel]
        mono.append(total / channels)
    return mono


def _resample(samples: list[int], src_rate: int, dst_rate: int) -> list[int]:
    if src_rate <= 0 or not samples:
        return samples
    count = max(1, int(len(samples) * dst_rate / src_rate))
    if count == len(samples):
        return samples
    out: list[int] = []
    last = len(samples) - 1
    for index in range(count):
        pos = index * src_rate / dst_rate
        left = int(pos)
        right = min(last, left + 1)
        frac = pos - left
        out.append(int(samples[left] * (1 - frac) + samples[right] * frac))
    return out
