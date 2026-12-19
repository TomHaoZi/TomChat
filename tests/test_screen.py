"""屏幕分享的画面要能看清，并且能放进通话帧。"""

from PySide6.QtGui import QColor, QImage, QPainter

from src.call import MAX_CALL_VIDEO_BYTES, MAX_CALL_VIDEO_PIECES, CALL_VIDEO_PIECE
from src.gui.call_screen import encode_screen_jpeg


def test_screen_frame_stays_readable_and_fits_call() -> None:
    import sys

    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication(sys.argv)
    image = QImage(1600, 900, QImage.Format.Format_RGB32)
    image.fill(QColor("#F4F7FB"))
    painter = QPainter(image)
    painter.fillRect(40, 40, 520, 36, QColor("#1C2733"))
    painter.end()
    raw = encode_screen_jpeg(image)
    assert raw.startswith(b"\xff\xd8")
    assert 0 < len(raw) <= MAX_CALL_VIDEO_BYTES
    pieces = (len(raw) + CALL_VIDEO_PIECE - 1) // CALL_VIDEO_PIECE
    assert 1 <= pieces <= MAX_CALL_VIDEO_PIECES
    decoded = QImage.fromData(raw, "JPEG")
    assert not decoded.isNull()
    assert decoded.width() >= 960
    assert decoded.height() >= 500
