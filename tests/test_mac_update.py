"""用临时目录和可控启动回执验证 Mac 更新，不触及已安装的应用。"""

import json
import os
import plistlib
import subprocess
import sys
from pathlib import Path

import pytest

from src import mac_update as mac
from src import update


def bundle(folder, version, identifier=mac.BUNDLE_ID):
    app = folder / mac.APP_NAME
    exe = app / "Contents/MacOS/TomChat"
    exe.parent.mkdir(parents=True)
    exe.write_text("#!/bin/sh\nexit 1\n")
    exe.chmod(0o755)
    (app / "Contents/Info.plist").write_bytes(plistlib.dumps({
        "CFBundleIdentifier": identifier, "CFBundleExecutable": "TomChat",
        "CFBundleShortVersionString": version,
    }))
    return app


@pytest.mark.skipif(os.name != "posix", reason="POSIX 只读卷检测")
def test_translocation_never_updates_temporary_mount(tmp_path, monkeypatch):
    transient = bundle(tmp_path / "AppTranslocation/some-id/d", "1.3.0")
    real = bundle(tmp_path / "Applications", "1.3.0")
    assert mac.install_target(real) == real
    assert mac.install_target(transient) in [Path("/Applications/TomChat.app"), Path.home() / "Applications/TomChat.app"]
    monkeypatch.setattr(update, "frozen_install", lambda: transient)
    monkeypatch.setattr(sys, "platform", "darwin")
    data = {"version": "9.1.0", "macos": {"name": "TomChat-macOS.zip", "sha256": "a" * 64}}
    assert str(mac.install_target(transient)) in update.available_update(data)["notes"]


def test_mac_requires_official_digest(monkeypatch):
    entry = {"version": "9.1.0", "name": "TomChat-macOS.zip", "sha256": "a" * 64}
    manifest = {"version": entry["version"], "macos": {"name": entry["name"], "sha256": entry["sha256"]}}
    monkeypatch.setattr(update, "_fetch", lambda url: json.dumps(manifest).encode())
    update._confirm_mac_release(entry)
    with pytest.raises(RuntimeError, match="官方"):
        update._confirm_mac_release(dict(entry, sha256="b" * 64))


@pytest.fixture
def staged(tmp_path, monkeypatch):
    target = bundle(tmp_path / "Applications", "1.3.0")

    def run(argv, **kwargs):
        if argv[0] == "/usr/bin/ditto":
            bundle(argv[-1], "1.5.1")
        else:
            assert argv[0] == "/usr/bin/codesign" and kwargs["check"]

    monkeypatch.setattr(subprocess, "run", run)
    return tmp_path / "update.zip", target


@pytest.mark.skipif(sys.platform != "darwin", reason="Darwin renamex_np")
@pytest.mark.parametrize("existing", [True, False])
def test_atomic_install_and_startup_rollback(staged, monkeypatch, existing):
    package, target = staged
    if not existing:
        target = target.parent / "New" / mac.APP_NAME

    def reject(app, version):
        assert app == target and mac._version(app) == version
        raise TimeoutError()

    monkeypatch.setattr(mac, "_launch", reject)
    with pytest.raises(RuntimeError, match="已还原"):
        mac.install(package, target, "1.5.1")
    if existing:
        assert mac._version(target) == "1.3.0"
    else:
        assert not target.exists()
    monkeypatch.setattr(mac, "_launch", lambda app, version: mac._version(app))
    assert mac.install(package, target, "1.5.1") == "1.5.1"
    assert mac._version(target) == "1.5.1"
    assert not list(target.parent.glob(".tomchat-update-*"))


def test_mismatch_or_wrong_target_never_replaces(staged, tmp_path):
    package, target = staged
    with pytest.raises(RuntimeError, match="版本与清单"):
        mac.install(package, target, "1.5.2")
    assert mac._version(target) == "1.3.0"
    other = bundle(tmp_path / "Other", "1.2.0", "other.app")
    with pytest.raises(RuntimeError, match="应用标识"):
        mac.install(package, other, "1.5.1")
    assert other.is_dir()
    newer = bundle(tmp_path / "Newer", "2.0.0")
    with pytest.raises(RuntimeError, match="更高版本"):
        mac.install(package, newer, "1.5.1")
    assert mac._version(newer) == "2.0.0"


def test_permission_denied_never_launches(staged, monkeypatch):
    package, target = staged

    def denied(*args, **kwargs):
        raise PermissionError()

    monkeypatch.setattr(mac, "_move", denied)
    monkeypatch.setattr(mac, "_launch", lambda *args: pytest.fail("不应启动"))
    with pytest.raises(PermissionError):
        mac.install(package, target, "1.5.1")
    assert mac._version(target) == "1.3.0"


@pytest.mark.skipif(sys.platform != "darwin", reason="Darwin renamex_np")
def test_failed_rollback_retains_old_bundle(staged, monkeypatch):
    package, target = staged
    move = mac._move

    def deny_rollback(src, dst, *, swap):
        if src == target:
            raise PermissionError()
        move(src, dst, swap=swap)

    def fail(*args):
        raise TimeoutError()

    monkeypatch.setattr(mac, "_move", deny_rollback)
    monkeypatch.setattr(mac, "_launch", fail)
    with pytest.raises(RuntimeError, match="无法自动还原") as error:
        mac.install(package, target, "1.5.1")
    backup, = target.parent.glob(".tomchat-update-*")
    assert str(backup) in str(error.value)
    assert mac._version(backup / mac.APP_NAME) == "1.3.0"


@pytest.mark.skipif(os.name != "posix", reason="POSIX 文件描述符")
@pytest.mark.parametrize("reply", ["1.5.0", "1.5.1"])
def test_child_wrong_version_or_early_exit(tmp_path, reply):
    app = bundle(tmp_path, "1.5.1")
    exe = app / "Contents/MacOS/TomChat"
    exe.write_text(
        f"#!{sys.executable}\nimport os\n"
        f"os.write(int(os.environ['TOMCHAT_UPDATE_READY_FD']), b'{reply}')\n"
    )
    with pytest.raises(RuntimeError, match="立即退出" if reply == "1.5.1" else "未能正常启动"):
        mac._launch(app, "1.5.1")


@pytest.mark.skipif(os.name != "posix", reason="POSIX 文件描述符")
def test_child_must_report_running_version(tmp_path):
    app = bundle(tmp_path, "1.5.1")
    with pytest.raises(RuntimeError, match="未能正常启动"):
        mac._launch(app, "1.5.1")
