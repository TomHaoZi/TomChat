"""打包用的 macOS minos 检查。"""

from __future__ import annotations

import importlib.util
from pathlib import Path


def _load():
    path = Path(__file__).resolve().parents[1] / "packaging" / "check_macos_minos.py"
    spec = importlib.util.spec_from_file_location("tomchat_check_macos_minos", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_parse_version_orders_macos_releases() -> None:
    parse_version = _load().parse_version
    assert parse_version("12.0") < parse_version("14.0") < parse_version("14.4")
    assert parse_version("14.4") < parse_version("15.0")


def test_qt_binding_filter_matches_pyside_paths() -> None:
    is_qt_binding = _load().is_qt_binding
    app = Path("/tmp/TomChat.app")
    assert is_qt_binding(app / "Contents/Frameworks/PySide6/QtCore.abi3.so", app)
    assert is_qt_binding(
        app / "Contents/Frameworks/PySide6/Qt/lib/QtCore.framework/Versions/A/QtCore",
        app,
    )
    assert is_qt_binding(app / "Contents/Frameworks/shiboken6/Shiboken.abi3.so", app)
    assert not is_qt_binding(app / "Contents/Frameworks/libssl.3.dylib", app)
    assert not is_qt_binding(
        app / "Contents/Frameworks/python3__dot__12/lib-dynload/_ssl.cpython-312-darwin.so",
        app,
    )
