"""macOS 原地升级：同卷准备，原子交换，收到新版窗口的回执后才允许旧版退出。"""

from __future__ import annotations

import ctypes
import logging
import os
import plistlib
import shutil
import socket
import subprocess
import tempfile
from pathlib import Path

from src.update import parse_version
from src.version import APP_VERSION


APP_NAME = "TomChat.app"
BUNDLE_ID = "local.tomchat.desktop"
_READY_FD = "TOMCHAT_UPDATE_READY_FD"
_LOG = logging.getLogger("tomchat.update")


def install_target(running: Path) -> Path:
    if running.suffix != ".app":
        raise RuntimeError("无法识别运行中的应用。请从「应用程序」打开 TomChat。")
    # 从下载目录启动时，Gatekeeper 可能将可执行文件映射到一次性的只读卷。
    if "AppTranslocation" not in running.parts and not (os.statvfs(running).f_flag & os.ST_RDONLY):
        return running
    system = Path("/Applications") / APP_NAME
    personal = Path.home() / "Applications" / APP_NAME
    for candidate in (system, personal):
        if candidate.exists():
            return candidate
    return system if os.access(system.parent, os.W_OK) else personal


def _version(app: Path) -> str:
    executable = app / "Contents/MacOS/TomChat"
    info = app / "Contents/Info.plist"
    if (app.is_symlink() or not app.is_dir() or not executable.is_file()
            or not os.access(executable, os.X_OK) or not executable.resolve().is_relative_to(app.resolve())
            or not info.resolve().is_relative_to(app.resolve())):
        raise RuntimeError("应用不完整或位置异常，未覆盖原应用。")
    with info.open("rb") as f:
        meta = plistlib.load(f)
    version = str(meta.get("CFBundleShortVersionString", ""))
    if (meta.get("CFBundleIdentifier") != BUNDLE_ID or meta.get("CFBundleExecutable") != "TomChat"
            or not parse_version(version)):
        raise RuntimeError("应用标识或版本不正确，未覆盖原应用。")
    return version


def _move(src: Path, dst: Path, *, swap: bool) -> None:
    # Darwin renamex_np：交换两个目录，或仅在目的位置不存在时安装。
    rename = ctypes.CDLL(None, use_errno=True).renamex_np
    rename.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    if rename(os.fsencode(src), os.fsencode(dst), 0x02 if swap else 0x04):
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code), str(dst))


def notify_ready() -> None:
    fd = os.environ.pop(_READY_FD, None)
    if fd is not None:
        with socket.socket(fileno=int(fd)) as channel:
            channel.sendall(APP_VERSION.encode("ascii"))
            channel.shutdown(socket.SHUT_WR)


def _launch(target: Path, version: str) -> subprocess.Popen:
    # 直接启动已验证的可执行文件，避免 Launch Services 复用仍在运行的旧实例。
    receiver, sender = socket.socketpair()
    with receiver, sender:
        env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
        env[_READY_FD] = str(sender.fileno())
        for name in ("QT_PLUGIN_PATH", "QML2_IMPORT_PATH", "QML_IMPORT_PATH", "DYLD_LIBRARY_PATH"):
            env.pop(name, None)
        process = subprocess.Popen(
            [str(target / "Contents/MacOS/TomChat")], env=env, cwd=target.parent,
            start_new_session=True, pass_fds=(sender.fileno(),),
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        sender.close()
        try:
            receiver.settimeout(45)
            with receiver.makefile("rb") as reply:
                if reply.read(128) != version.encode("ascii"):
                    raise RuntimeError("新版本未能正常启动")
            # 首帧渲染或加载插件时仍可能闪退，此时不能丢弃旧版。
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                return process
            raise RuntimeError("新版本启动后立即退出")
        except Exception:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
            raise


def install(package: Path, target: Path, version: str) -> subprocess.Popen:
    target.parent.mkdir(parents=True, exist_ok=True)
    # 不使用 TemporaryDirectory：极端情况下交换回旧版也可能被系统阻止，必须保留备份。
    stage = Path(tempfile.mkdtemp(prefix=".tomchat-update-", dir=target.parent))
    candidate = stage / APP_NAME
    keep_backup = False
    try:
        subprocess.run(["/usr/bin/ditto", "-x", "-k", package, stage], check=True, timeout=180)
        if not parse_version(version) or _version(candidate) != version:
            raise RuntimeError("更新包版本与清单不一致，未覆盖原应用。")
        subprocess.run(["/usr/bin/codesign", "--verify", "--deep", "--strict", candidate], check=True, timeout=90)
        existing = target.exists() or target.is_symlink()
        if existing and parse_version(_version(target)) >= parse_version(version):
            raise RuntimeError(f"{target} 已有相同或更高版本，请从该位置打开。")
        _move(candidate, target, swap=existing)
        keep_backup = existing
        try:
            if _version(target) != version:
                raise RuntimeError("安装后版本不一致")
            process = _launch(target, version)
        except Exception as exc:
            try:
                _move(target, candidate, swap=existing)
            except OSError as rollback:
                raise RuntimeError(f"更新失败，无法自动还原。请检查 {target} 和 {stage}") from rollback
            keep_backup = False
            raise RuntimeError("新版启动失败，已还原，当前应用不会退出。") from exc
        keep_backup = False
        _LOG.info("新版 %s 已启动：%s", version, target)
        return process
    finally:
        if not keep_backup:
            shutil.rmtree(stage, ignore_errors=True)
