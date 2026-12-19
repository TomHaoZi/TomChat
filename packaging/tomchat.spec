# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec: macOS 产出 TomChat.app，Windows 产出 TomChat.exe。"""

import sys
from pathlib import Path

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
if PUBLIC_URI.is_file():
    datas.append((str(PUBLIC_URI), "packaging"))
for discovery_file in DISCOVERY_FILES:
    if discovery_file.is_file():
        datas.append((str(discovery_file), "packaging"))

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
    binaries=[],
    datas=datas,
    hiddenimports=[
        "src.gui.app",
        "src.gui.main_window",
        "src.gui.login_dialog",
        "PySide6.QtMultimedia",
        "PySide6.QtMultimediaWidgets",
        "PySide6.QtSvg",
        "rich",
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
            "CFBundleShortVersionString": "1.0.0",
            "NSHighResolutionCapable": True,
            "NSMicrophoneUsageDescription": "TomChat 需要麦克风来发送语音和通话。",
            "LSMinimumSystemVersion": "12.0",
        },
    )
