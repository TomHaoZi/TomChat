#!/usr/bin/env python3
"""把当前穿透地址签名后发布出去。客户端用内置公钥核对，别人改不了这条地址。"""

from __future__ import annotations

import base64
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat, PublicFormat

DATA = Path(os.environ.get("TOMCHAT_DATA", "/var/lib/tomchat"))
KEY_PATH = Path(os.environ.get("TOMCHAT_SIGN_KEY", str(DATA / "endpoint-sign.key")))
TOPIC = os.environ.get("TOMCHAT_DISCOVERY_TOPIC", "tomchat-haozi-endpoint")
URL_FILES = (
    Path(os.environ.get("TOMCHAT_PUBLIC_URL_FILE", str(DATA / "public-url.txt"))),
    Path("/home/study222/tomchat-public-url.txt"),
    DATA / "public-url.txt",
)


def load_private_key() -> Ed25519PrivateKey:
    raw = KEY_PATH.read_bytes()
    if raw.startswith(b"-----"):
        key = serialization.load_pem_private_key(raw, password=None)
        if not isinstance(key, Ed25519PrivateKey):
            raise SystemExit("签名钥匙不是 Ed25519")
        return key
    return Ed25519PrivateKey.from_private_bytes(raw)


def _urls_in(path: Path) -> list[str]:
    if not path.is_file():
        return []
    found: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        text = line.strip().rstrip("/")
        if text.startswith("https://"):
            found.append(text)
    return found


def _url_is_live(url: str) -> bool:
    request = urllib.request.Request(url, method="GET", headers={"User-Agent": "TomChat"})
    try:
        with urllib.request.urlopen(request, timeout=12) as response:
            return response.status == 426
    except urllib.error.HTTPError as exc:
        return exc.code == 426
    except (urllib.error.URLError, TimeoutError, OSError):
        return False


def _local_chat_up() -> bool:
    return _url_is_live("http://127.0.0.1:8765/")


def _tunnel_active() -> bool:
    import subprocess

    try:
        result = subprocess.run(
            ["systemctl", "is-active", "--quiet", "tomchat-lhr.service"],
            check=False,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0


def current_url() -> str:
    ranked: list[tuple[float, str]] = []
    seen: set[Path] = set()
    for path in URL_FILES:
        resolved = path
        if resolved in seen or not path.is_file():
            continue
        seen.add(resolved)
        urls = _urls_in(path)
        if not urls:
            continue
        ranked.append((path.stat().st_mtime, urls[-1]))
    ranked.sort(reverse=True)
    for _, url in ranked:
        if _url_is_live(url):
            return url
    # 树莓派访问自己的公网域名可能失败，外面的下载用户仍然打得开。
    # 本机聊天服务和隧道都在时，发布最新记下的地址。
    if ranked and _local_chat_up() and _tunnel_active():
        return ranked[0][1]
    return ""


def sign_url(url: str, ts: int, key: Ed25519PrivateKey) -> str:
    payload = f"tomchat-endpoint-v1\n{ts}\n{url}\n".encode("utf-8")
    sig = base64.b64encode(key.sign(payload)).decode("ascii")
    return json.dumps({"url": url, "ts": ts, "sig": sig}, separators=(",", ":"))


def publish(body: str) -> None:
    request = urllib.request.Request(
        f"https://ntfy.sh/{TOPIC}",
        data=body.encode("utf-8"),
        method="POST",
        headers={"User-Agent": "TomChat", "Title": "TomChat"},
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            response.read()
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            raise SystemExit(75) from exc
        raise


def write_public_key() -> None:
    key = load_private_key()
    public = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    out = DATA / "discovery-key.txt"
    out.write_text(base64.b64encode(public).decode("ascii") + "\n", encoding="utf-8")
    os.chmod(out, 0o644)


def ensure_key() -> None:
    if KEY_PATH.is_file():
        return
    KEY_PATH.parent.mkdir(parents=True, exist_ok=True)
    key = Ed25519PrivateKey.generate()
    KEY_PATH.write_bytes(
        key.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
    )
    os.chmod(KEY_PATH, 0o600)


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] == "--print-public":
        ensure_key()
        write_public_key()
        print((DATA / "discovery-key.txt").read_text(encoding="utf-8").strip())
        return 0
    url = current_url()
    if not url:
        print("还没有公网地址", file=sys.stderr)
        return 1
    ensure_key()
    body = sign_url(url, int(time.time()), load_private_key())
    publish(body)
    print(url)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
