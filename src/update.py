"""软件内更新。

安装过一次之后，程序自己查看有没有新版本，下载安装包并替换当前程序。
下载内容必须对上发布时写好的 SHA-256，对不上就丢掉。
"""

from __future__ import annotations

import hashlib
import logging
import json
import os
import ssl
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable

from src.version import APP_VERSION

RELEASE_BASE = "https://github.com/TomHaoZi/TomChat/releases/download/desktop"
MANIFEST_URLS = (
    f"{RELEASE_BASE}/update.json",
    "https://ghproxy.net/https://github.com/TomHaoZi/TomChat/releases/download/desktop/update.json",
    "https://cdn.jsdelivr.net/gh/TomHaoZi/TomChat@main/packaging/update.json",
    "https://raw.githubusercontent.com/TomHaoZi/TomChat/main/packaging/update.json",
)
PACKAGE_MIRRORS = (
    "",
    "https://ghproxy.net/",
)


def parse_version(text: str) -> tuple[int, ...]:
    parts = []
    for item in str(text or "").strip().split("."):
        if not item.isdigit():
            return ()
        parts.append(int(item))
    return tuple(parts)


def is_newer(remote: str, local: str = APP_VERSION) -> bool:
    left = parse_version(remote)
    right = parse_version(local)
    return bool(left) and bool(right) and left > right


class UpdateCheckError(Exception):
    """清单一个都没取到。不能把这种情况说成已经是最新版本。"""


def prepare_https() -> str:
    """打包后的 Mac 程序找不到系统证书时，改用随应用带上的证书。"""
    current = os.environ.get("SSL_CERT_FILE", "")
    if current and Path(current).is_file():
        return current
    for candidate in _cert_candidates():
        if candidate.is_file():
            os.environ["SSL_CERT_FILE"] = str(candidate)
            return str(candidate)
    return ""


def _cert_candidates() -> list[Path]:
    found: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        found.append(Path(meipass) / "packaging" / "cacert.pem")
        found.append(Path(meipass) / "cacert.pem")
    if getattr(sys, "frozen", False):
        exe = Path(sys.executable).resolve()
        found.append(exe.parent.parent / "Resources" / "packaging" / "cacert.pem")
        found.append(exe.parent.parent / "Frameworks" / "packaging" / "cacert.pem")
    found.append(Path(__file__).resolve().parent.parent / "packaging" / "cacert.pem")
    if sys.platform == "darwin":
        found.append(Path("/etc/ssl/cert.pem"))
        found.append(Path("/private/etc/ssl/cert.pem"))
    return found


def _ssl_context() -> ssl.SSLContext:
    cafile = prepare_https()
    if cafile:
        return ssl.create_default_context(cafile=cafile)
    return ssl.create_default_context()


def _fetch(url: str, timeout: float = 12) -> bytes:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "TomChat", "Cache-Control": "no-cache"},
    )
    with urllib.request.urlopen(request, timeout=timeout, context=_ssl_context()) as response:
        return response.read()


def fetch_manifest() -> dict[str, Any]:
    best: dict[str, Any] | None = None
    stamp = str(int(time.time()))
    for url in MANIFEST_URLS:
        query = "&" if "?" in url else "?"
        try:
            data = json.loads(_fetch(f"{url}{query}t={stamp}").decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError, UnicodeError, ssl.SSLError):
            continue
        if not isinstance(data, dict) or not parse_version(str(data.get("version") or "")):
            continue
        if best is None or parse_version(str(data.get("version"))) > parse_version(str(best.get("version"))):
            best = data
    if best is None:
        raise UpdateCheckError("暂时检查不到更新")
    return best


def available_update(manifest: dict[str, Any] | None = None) -> dict[str, Any] | None:
    data = fetch_manifest() if manifest is None else manifest
    if not data or not is_newer(str(data.get("version") or "")):
        return None
    platform = "macos" if sys.platform == "darwin" else "windows" if sys.platform == "win32" else ""
    package = data.get(platform)
    if not platform or not isinstance(package, dict):
        return None
    name = str(package.get("name") or "")
    digest = str(package.get("sha256") or "").lower()
    if not name or len(digest) != 64:
        return None
    notes = str(data.get("notes") or "有新版本")
    if platform == "macos" and (running := frozen_install()):
        from src.mac_update import install_target

        target = install_target(running)
        if target != running:
            notes = f"当前在只读位置运行。更新将安装到 {target}，以后请从该位置打开。"
    return {
        "version": str(data.get("version")),
        "notes": notes,
        "name": name,
        "sha256": digest,
        "platform": platform,
    }


def download_package(update: dict[str, Any], dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    last_error: Exception | None = None
    for prefix in PACKAGE_MIRRORS:
        url = prefix + f"{RELEASE_BASE}/{update['name']}"
        try:
            payload = _fetch(url, timeout=180)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_error = exc
            continue
        digest = hashlib.sha256(payload).hexdigest()
        if digest != update["sha256"]:
            last_error = RuntimeError("更新包校验失败")
            continue
        dest.write_bytes(payload)
        return
    raise RuntimeError(str(last_error) if last_error else "更新包下载失败")


def frozen_install() -> Path | None:
    if not getattr(sys, "frozen", False):
        return None
    exe = Path(sys.executable).resolve()
    if sys.platform == "darwin":
        if exe.parent.name != "MacOS" or exe.parent.parent.name != "Contents" or exe.parents[2].suffix != ".app":
            return None
        return exe.parents[2]
    return exe


def _confirm_mac_release(update: dict[str, Any]) -> None:
    # 镜像可提供下载加速，但不能单独决定要在本机启动哪个程序。
    for url in (MANIFEST_URLS[0], MANIFEST_URLS[-1]):
        try:
            data = json.loads(_fetch(f"{url}?t={int(time.time())}"))
        except (OSError, urllib.error.URLError, ValueError):
            continue
        if not isinstance(data, dict) or data.get("version") != update["version"]:
            continue
        mac = data.get("macos")
        if (isinstance(mac, dict) and mac.get("name") == update["name"] == "TomChat-macOS.zip"
                and mac.get("sha256") == update["sha256"]):
            return
    raise RuntimeError("无法核实官方更新包，请重新检查更新后再试。")


def install_update(update: dict[str, Any], status: Callable[[str], None]) -> None:
    target = frozen_install()
    if target is None:
        raise RuntimeError("请先安装 TomChat，再在软件里更新")
    if not is_newer(update["version"]):
        raise RuntimeError("更新版本无效，请重新检查更新")
    if sys.platform == "win32":
        package = Path(tempfile.gettempdir()) / "TomChat-Setup.exe"
        download_package(update, package)
        # 安装器要在本进程退出后继续读取文件。
        os.startfile(  # type: ignore[attr-defined]
            str(package), "runas", "/VERYSILENT /NORESTART /CLOSEAPPLICATIONS /SUPPRESSMSGBOXES",
        )
        return
    if sys.platform != "darwin":
        raise RuntimeError("这个系统还不能在软件里更新")
    from src.mac_update import install, install_target

    target = install_target(target)
    try:
        _confirm_mac_release(update)
        with tempfile.TemporaryDirectory(prefix="tomchat-download-", ignore_cleanup_errors=True) as folder:
            package = Path(folder) / "TomChat-macOS.zip"
            download_package(update, package)
            status("正在安装并验证新版本，请稍候…")
            install(package, target, update["version"])
    except Exception as exc:
        logging.getLogger("tomchat.update").exception("Mac 更新未完成：%s", target)
        if isinstance(exc, PermissionError):
            raise RuntimeError(f"没有权限更新 {target}。请用 Finder 将新版拖入「应用程序」替换旧版。") from exc
        if not isinstance(exc, RuntimeError):
            raise RuntimeError("更新未完成。请检查磁盘空间和安装权限，或手动安装新版。") from exc
        raise
