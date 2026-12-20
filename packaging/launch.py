"""打包后的桌面入口。"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _quick_loads() -> bool:
    """QML 文件或 Qt Quick 插件漏打包时，界面只会是一片空白，这里提前发现。"""
    import os

    os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")
    from PySide6.QtWidgets import QApplication

    from src.gui.quick.app import AppBridge, build_engine
    from src.gui.quick.images import TomImages

    app = QApplication.instance() or QApplication([sys.argv[0]])
    images = TomImages()
    bridge = AppBridge(images)
    engine = build_engine(app, bridge, images)
    ok = bool(engine.rootObjects())
    del engine
    return ok


def _self_check() -> int:
    from cryptography.hazmat.bindings import _rust
    from src.gui.app import run
    from src.update import available_update, fetch_manifest, prepare_https
    from src.version import APP_VERSION

    if _rust is None or run is None or available_update is None or not APP_VERSION:
        return 1
    if not _quick_loads():
        return 1
    prepare_https()
    manifest = fetch_manifest()
    if not manifest.get("version"):
        return 1
    return 0


if __name__ == "__main__":
    from src.update import prepare_https

    prepare_https()
    if "--self-check" in sys.argv:
        raise SystemExit(_self_check())
    from src.gui.app import run

    raise SystemExit(run())
