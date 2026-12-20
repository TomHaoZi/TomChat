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
    from PySide6.QtCore import QEvent
    from PySide6.QtQml import QQmlEngine, QQmlExpression
    from PySide6.QtWidgets import QApplication

    from src.gui.quick.app import AppBridge, build_engine
    from src.gui.quick.images import TomImages

    app = QApplication.instance() or QApplication([sys.argv[0]])
    images = TomImages()
    bridge = AppBridge(images)
    engine = build_engine(app, bridge, images)
    try:
        if not engine.rootObjects():
            return False
        root = engine.rootObjects()[0]
        probe = QQmlExpression(QQmlEngine.contextForObject(root), root, "Theme.layout.reduceMotion")
        value, undefined = probe.evaluate()
        if probe.hasError() or undefined or not isinstance(value, bool):
            raise RuntimeError(f"QtCore.Settings 不可用：{probe.error().toString()}")
        return True
    finally:
        # QML 绑定销毁之前，必须保持 app 上下文对象有效。
        engine.deleteLater()
        app.sendPostedEvents(engine, QEvent.DeferredDelete)


def _bundled_modules() -> list[str]:
    base = Path(getattr(sys, "_MEIPASS", ROOT))
    listing = base / "packaging" / "bundled-modules.txt"
    if not listing.is_file():
        return []
    return [line.strip() for line in listing.read_text(encoding="utf-8").splitlines() if line.strip()]


def _media_backend_ok() -> bool:
    """FFmpeg 多媒体插件漏打包时，语音、视频和通话都会没反应。"""
    from PySide6.QtMultimedia import QMediaPlayer

    return QMediaPlayer().isAvailable()


def _self_check() -> int:
    """逐项检查安装包是否完整。任何一项失败都返回非零，发布流程会拦下这个包。"""
    import importlib
    import os
    import traceback

    failures: list[str] = []

    def check(name: str, step) -> None:
        try:
            if step() is False:
                failures.append(f"{name}: 失败")
        except BaseException:
            failures.append(f"{name}:\n{traceback.format_exc()}")

    def modules() -> bool:
        names = _bundled_modules()
        if not names:
            failures.append("模块清单: 安装包里没有 bundled-modules.txt")
            return True
        for name in names:
            check(f"导入 {name}", lambda name=name: importlib.import_module(name) and None)
        return True

    def https() -> bool:
        from src.update import fetch_manifest, prepare_https

        prepare_https()
        return bool(fetch_manifest().get("version"))

    check("加密模块", lambda: importlib.import_module("cryptography.hazmat.bindings._rust") is not None)
    check("全部模块", modules)
    check("版本号", lambda: bool(importlib.import_module("src.version").APP_VERSION))
    check("Qt Quick 界面", _quick_loads)
    check("音视频插件", _media_backend_ok)
    if os.environ.get("TOMCHAT_SELF_CHECK_OFFLINE") != "1":
        check("更新清单", https)

    report = "自检通过" if not failures else "自检失败\n\n" + "\n\n".join(failures)
    target = os.environ.get("TOMCHAT_SELF_CHECK_LOG")
    if target:
        Path(target).write_text(report + "\n", encoding="utf-8")
    if sys.stderr is not None:
        print(report, file=sys.stderr)
    return 0 if not failures else 1


if __name__ == "__main__":
    from src.update import prepare_https

    prepare_https()
    if "--self-check" in sys.argv:
        raise SystemExit(_self_check())
    from src.gui.app import run

    raise SystemExit(run())
