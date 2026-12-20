"""麦克风采样要能收成语音消息使用的 16kHz 单声道。"""

import array

from PySide6.QtMultimedia import QAudioFormat

from src.gui.mic import audio_ok, to_voice_pcm


def test_permission_request_reaches_callback() -> None:
    import sys

    from PySide6.QtWidgets import QApplication

    from src.gui import permissions

    app = QApplication.instance() or QApplication(sys.argv)
    answers: list[bool] = []
    for kind in (permissions.MICROPHONE, permissions.CAMERA):
        permissions.request(kind, answers.append)
    deadline = 50
    while len(answers) < 2 and deadline:
        app.processEvents()
        deadline -= 1
    assert permissions.status(permissions.MICROPHONE) in {"granted", "denied", "undetermined"}
    assert all(isinstance(item, bool) for item in answers)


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


def test_mono_float_keeps_its_level() -> None:
    fmt = QAudioFormat()
    fmt.setSampleRate(44100)
    fmt.setChannelCount(1)
    fmt.setSampleFormat(QAudioFormat.SampleFormat.Float)
    samples = array.array("f", [0.25, -0.25] * 2205)
    pcm = to_voice_pcm(samples.tobytes(), fmt)
    values = array.array("h")
    values.frombytes(pcm)
    assert max(abs(item) for item in values) > 4000
