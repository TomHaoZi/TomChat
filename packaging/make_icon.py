"""生成 TomChat 应用图标。"""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.gui.icons import paint_icon


def render(size: int) -> QImage:
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#3390EC"))
    margin = size * 0.06
    painter.drawEllipse(QRectF(margin, margin, size - 2 * margin, size - 2 * margin))
    inset = size * 0.28
    paint_icon(painter, "send", QRectF(inset, inset, size - 2 * inset, size - 2 * inset), "#FFFFFF", 1.0)
    painter.end()
    return image


def main() -> int:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "packaging/icon.png")
    out.parent.mkdir(parents=True, exist_ok=True)
    app = QApplication.instance() or QApplication([])
    image = render(1024)
    if not image.save(str(out), "PNG"):
        raise SystemExit(f"无法写入 {out}")
    del app
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
