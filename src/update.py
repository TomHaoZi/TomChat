"""软件内更新。

安装过一次之后，程序自己查看有没有新版本，下载安装包并替换当前程序。
下载内容必须对上发布时写好的 SHA-256，对不上就丢掉。
"""

from __future__ import annotations

import hashlib
import json
import os
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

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
    return {
        "version": str(data.get("version")),
        "notes": str(data.get("notes") or "有新版本"),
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
    if sys.platform == "darwin" and exe.parent.name == "MacOS":
        return exe.parents[2]
    return exe


def apply_update(package: Path) -> None:
    target = frozen_install()
    if target is None:
        raise RuntimeError("请先安装 TomChat，再在软件里更新")
    if sys.platform == "win32":
        # 安装包要管理员权限，直接 Popen 会报 740（需要提升权限）。
        # runas 会弹出 UAC 确认，用户点「是」后静默安装并重新打开。
        os.startfile(  # type: ignore[attr-defined]
            str(package),
            "runas",
            "/VERYSILENT /NORESTART /CLOSEAPPLICATIONS /SUPPRESSMSGBOXES",
        )
        return
    if sys.platform != "darwin":
        raise RuntimeError("这个系统还不能在软件里更新")
    script = Path(tempfile.gettempdir()) / "tomchat-update.sh"
    script.write_text(
        "#!/bin/bash\n"
        "set -euo pipefail\n"
        "APP=\"$1\"\n"
        "ZIP=\"$2\"\n"
        "PID=\"$3\"\n"
        "while kill -0 \"$PID\" 2>/dev/null; do sleep 0.2; done\n"
        "TMP=\"$(mktemp -d)\"\n"
        "ditto -x -k \"$ZIP\" \"$TMP\"\n"
        "FOUND=\"$(find \"$TMP\" -name TomChat.app -maxdepth 3 | head -n 1)\"\n"
        "test -n \"$FOUND\"\n"
        "rm -rf \"$APP\"\n"
        "ditto \"$FOUND\" \"$APP\"\n"
        "xattr -dr com.apple.quarantine \"$APP\" || true\n"
        "open \"$APP\"\n",
        encoding="utf-8",
    )
    script.chmod(0o755)
    subprocess.Popen(
        ["/bin/bash", str(script), str(target), str(package), str(os.getpid())],
        close_fds=True,
        start_new_session=True,
    )
