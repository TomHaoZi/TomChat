"""软件内更新只接受更高版本，并且安装包必须通过校验。"""

import hashlib
from pathlib import Path

from src.update import available_update, download_package, is_newer, parse_version
from src.version import APP_VERSION


def test_version_order() -> None:
    assert parse_version("1.1.0") > parse_version("1.0.9")
    assert is_newer("1.2.0", "1.1.0")
    assert not is_newer(APP_VERSION, APP_VERSION)
    assert not is_newer("1.0.0", "1.1.0")


def test_manifest_requires_newer_version_and_hash() -> None:
    current = {
        "version": APP_VERSION,
        "windows": {"name": "TomChat-Setup.exe", "sha256": "a" * 64},
        "macos": {"name": "TomChat-macOS.zip", "sha256": "b" * 64},
    }
    assert available_update(current) is None
    newer = dict(current)
    newer["version"] = "9.0.0"
    found = available_update(newer)
    assert found is not None
    assert found["version"] == "9.0.0"


def test_fetch_manifest_keeps_the_newest_copy(monkeypatch) -> None:
    from src import update

    payloads = {
        update.MANIFEST_URLS[0]: b'{"version":"1.1.0"}',
        update.MANIFEST_URLS[1]: b'{"version":"1.2.1"}',
    }

    def fake_fetch(url: str, timeout: float = 12) -> bytes:
        del timeout
        for base, payload in payloads.items():
            if url.startswith(base):
                return payload
        raise OSError("offline")

    monkeypatch.setattr(update, "_fetch", fake_fetch)
    assert update.fetch_manifest()["version"] == "1.2.1"


def test_missing_manifest_is_not_reported_as_latest(monkeypatch) -> None:
    from src import update

    def fail(url: str, timeout: float = 12) -> bytes:
        del url, timeout
        raise OSError("offline")

    monkeypatch.setattr(update, "_fetch", fail)
    try:
        update.fetch_manifest()
    except update.UpdateCheckError as exc:
        assert "检查不到" in str(exc)
    else:
        raise AssertionError("清单取不到时被当成了最新版本")


def test_prepare_https_uses_bundled_certificates(monkeypatch) -> None:
    from src import update

    monkeypatch.delenv("SSL_CERT_FILE", raising=False)
    chosen = update.prepare_https()
    assert chosen.endswith("cacert.pem")
    assert Path(chosen).is_file()


def test_windows_update_still_uses_elevated_installer(tmp_path, monkeypatch):
    from src import update

    calls = []
    monkeypatch.setattr(update.sys, "platform", "win32")
    monkeypatch.setattr(update, "frozen_install", lambda: tmp_path / "TomChat.exe")
    monkeypatch.setattr(update.tempfile, "gettempdir", lambda: str(tmp_path))
    monkeypatch.setattr(update, "_fetch", lambda url, timeout: b"installer")
    monkeypatch.setattr(update.os, "startfile", lambda *args: calls.append(args), raising=False)
    entry = {"version": "9.0.0", "name": "TomChat-Setup.exe", "sha256": hashlib.sha256(b"installer").hexdigest()}
    update.install_update(entry, lambda status: None)
    (path, verb, args), = calls
    assert Path(path).read_bytes() == b"installer"
    assert verb == "runas" and "/CLOSEAPPLICATIONS" in args


def test_download_rejects_wrong_hash(tmp_path: Path, monkeypatch) -> None:
    payload = b"tomchat-update"
    monkeypatch.setattr("src.update._fetch", lambda url, timeout=4: payload)
    update = {
        "name": "TomChat-Setup.exe",
        "sha256": hashlib.sha256(b"other").hexdigest(),
    }
    try:
        download_package(update, tmp_path / "TomChat-Setup.exe")
    except RuntimeError as exc:
        assert "校验失败" in str(exc)
    else:
        raise AssertionError("错误的更新包被收下了")
    update["sha256"] = hashlib.sha256(payload).hexdigest()
    download_package(update, tmp_path / "TomChat-Setup.exe")
    assert (tmp_path / "TomChat-Setup.exe").read_bytes() == payload
