# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec: macOS 产出 TomChat.app，Windows 产出 TomChat.exe。"""

import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_dynamic_libs, collect_submodules

ROOT = Path(SPECPATH).resolve().parent
ICON_PNG = ROOT / "packaging" / "icon.png"
ICON_ICNS = ROOT / "packaging" / "TomChat.icns"
ICON_ICO = ROOT / "packaging" / "TomChat.ico"
PUBLIC_URI = ROOT / "packaging" / "public-uri.txt"
DISCOVERY_FILES = (
    ROOT / "packaging" / "discovery-key.txt",
    ROOT / "packaging" / "endpoint.txt",
)

datas = []
CACERT = ROOT / "packaging" / "cacert.pem"
if CACERT.is_file():
    datas.append((str(CACERT), "packaging"))
if PUBLIC_URI.is_file():
    datas.append((str(PUBLIC_URI), "packaging"))
for discovery_file in DISCOVERY_FILES:
    if discovery_file.is_file():
        datas.append((str(discovery_file), "packaging"))
datas.append((str(ROOT / "src" / "gui" / "quick" / "qml"), "src/gui/quick/qml"))

# 自检会逐个导入这份清单，漏打包的模块在发布前就会暴露出来。
# 只在终端版里用、依赖 macOS/Linux 专有模块（termios）的，不进 Windows 包。
UNIX_ONLY = {"src.ui"}
SRC_MODULES = sorted(
    name
    for name in (
        ".".join(path.relative_to(ROOT).with_suffix("").parts).removesuffix(".__init__")
        for path in (ROOT / "src").rglob("*.py")
        if "__pycache__" not in path.parts
    )
    if not (sys.platform == "win32" and name in UNIX_ONLY)
)
MODULE_LIST = ROOT / "build" / "bundled-modules.txt"
MODULE_LIST.parent.mkdir(parents=True, exist_ok=True)
MODULE_LIST.write_text("\n".join(SRC_MODULES) + "\n", encoding="utf-8")
datas.append((str(MODULE_LIST), "packaging"))

# Windows 上 cryptography 的 _rust.pyd 依赖这些 DLL。
# Python 3.15 的 abi3t 扩展还要 python3t.dll，它在 abi3t-compat 目录里。
binaries = []
binaries += collect_dynamic_libs("av")
binaries += collect_dynamic_libs("pylibsrtp")
binaries += collect_dynamic_libs("cryptography")
if sys.platform == "win32":
    seen = set()
    roots = (
        Path(sys.base_prefix),
        Path(sys.base_prefix) / "DLLs",
        Path(sys.base_prefix) / "abi3t-compat",
        Path(sys.executable).resolve().parent,
    )
    for folder in roots:
        for name in ("python3.dll", "python3t.dll"):
            path = folder / name
            key = name.lower()
            if key in seen or not path.is_file():
                continue
            seen.add(key)
            binaries.append((str(path), "."))

icon = None
if sys.platform == "darwin" and ICON_ICNS.is_file():
    icon = str(ICON_ICNS)
elif sys.platform == "win32" and ICON_ICO.is_file():
    icon = str(ICON_ICO)
elif ICON_PNG.is_file():
    icon = str(ICON_PNG)

a = Analysis(
    [str(ROOT / "packaging" / "launch.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=[
        *SRC_MODULES,
        "src.gui.app",
        "src.gui.quick.app",
        "src.gui.quick.controller",
        "src.gui.quick.models",
        "src.gui.quick.images",
        "src.gui.quick.audio",
        "src.gui.quick.wxicons",
        "src.gui.permissions",
        "src.gui.main_window",
        "src.gui.login_dialog",
        "src.gui.room_page",
        "src.room.session",
        "src.room.mesh",
        "src.room.signaling",
        "src.room.messages",
        "src.room.ice",
        "src.gui.call_video",
        "src.gui.call_screen",
        "src.update",
        "src.version",
        "src.direct_call",
        "src.direct_file",
        "src.gui.mic",
        "src.fileio",
        "PySide6.QtMultimedia",
        "PySide6.QtMultimediaWidgets",
        "PySide6.QtSvg",
        "PySide6.QtQml",
        "PySide6.QtQuick",
        "PySide6.QtQuickControls2",
        "rich",
        *collect_submodules("aiortc"),
        *collect_submodules("aioice"),
        *collect_submodules("av"),
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="TomChat",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=icon,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="TomChat",
)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="TomChat.app",
        icon=icon,
        bundle_identifier="local.tomchat.desktop",
        info_plist={
            "CFBundleName": "TomChat",
            "CFBundleDisplayName": "TomChat",
            "CFBundleShortVersionString": "1.4.0",
            "CFBundleVersion": "1.4.0",
            "NSHighResolutionCapable": True,
            "NSLocalNetworkUsageDescription": "TomChat 需要访问局域网，以便在设备之间直接传送加密文件。",
            "NSMicrophoneUsageDescription": "TomChat 需要麦克风来发送语音和通话。",
            "NSCameraUsageDescription": "TomChat 需要摄像头来进行视频通话。",
            "NSScreenCaptureUsageDescription": "TomChat 需要录制屏幕，才能在通话中共享屏幕。",
            # 必须和打包进去的 PySide6/Qt 实际 minos 一致。见 packaging/check_macos_minos.py。
            "LSMinimumSystemVersion": "12.0",
        },
    )
