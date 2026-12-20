"""用刚生成的压缩包覆盖临时旧版，验证启动回执和重新打开。"""

import os
import plistlib
import subprocess
import sys
import tempfile
from pathlib import Path

from src.mac_update import APP_NAME, BUNDLE_ID, _launch, install
from src.version import APP_VERSION


def stop(process: subprocess.Popen) -> None:
    process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def check(package: Path) -> None:
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        os.environ["TOMCHAT_DATA_DIR"] = str(root / "data")
        target = root / "Applications" / APP_NAME
        exe = target / "Contents/MacOS/TomChat"
        exe.parent.mkdir(parents=True)
        exe.write_text("#!/bin/sh\nexit 1\n")
        exe.chmod(0o755)
        (target / "Contents/Info.plist").write_bytes(plistlib.dumps({
            "CFBundleIdentifier": BUNDLE_ID,
            "CFBundleExecutable": "TomChat",
            "CFBundleShortVersionString": "0.0.0",
        }))
        stop(install(package, target, APP_VERSION))
        subprocess.run([exe, "--self-check"], check=True, timeout=150)
        stop(_launch(target, APP_VERSION))
        print(f"macOS 覆盖更新、窗口回执和重启通过：{APP_VERSION}")


if __name__ == "__main__":
    check(Path(sys.argv[1]).resolve())
