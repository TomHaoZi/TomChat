"""麦克风采样要能收成语音消息使用的 16kHz 单声道。"""

import array

from PySide6.QtMultimedia import QAudioFormat

from src.gui.mic import audio_ok, to_voice_pcm


def test_audio_error_zero_is_success() -> None:
    from PySide6.QtMultimedia import QAudio

    assert audio_ok(QAudio.Error.NoError)
    assert not audio_ok(QAudio.Error.OpenError)


def test_stereo_float_becomes_16k_mono() -> None:
    fmt = QAudioFormat()
    fmt.setSampleRate(48000)
    fmt.setChannelCount(2)
    fmt.setSampleFormat(QAudioFormat.SampleFormat.Float)
    samples = array.array("f")
    for _ in range(480):
        samples.extend((0.5, -0.5))
    pcm = to_voice_pcm(samples.tobytes(), fmt)
    assert len(pcm) == 160 * 2
    values = array.array("h")
    values.frombytes(pcm)
    assert max(abs(item) for item in values) < 200
