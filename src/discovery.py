"""找到树莓派当前的公网地址。穿透域名会变，客户端只认签名过的地址。"""

from __future__ import annotations

import base64
import json
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import Iterable
from urllib.parse import urlparse

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from src.paths import app_data_dir, resource_path
from src.transport import websocket_uri

DISCOVERY_TOPIC = "tomchat-haozi-endpoint"
NTFY_POLL = f"https://ntfy.sh/{DISCOVERY_TOPIC}/json?poll=1&since=12h"
GITHUB_ENDPOINTS = (
    "https://cdn.jsdelivr.net/gh/TomHaoZi/TomChat@main/packaging/endpoint.txt",
    "https://api.github.com/repos/TomHaoZi/TomChat/contents/packaging/endpoint.txt?ref=main",
    "https://raw.githubusercontent.com/TomHaoZi/TomChat/main/packaging/endpoint.txt",
)
ALLOWED_SUFFIXES = (
    ".lhr.life",
    ".localhost.run",
    ".trycloudflare.com",
    ".tunnl.gg",
)
CACHE_NAME = "public-uri.txt"
FETCH_TIMEOUT = 2
MAX_AGE_SECONDS = 7 * 24 * 3600


def _read_resource(name: str) -> str:
    path = resource_path("packaging", name)
    if not path.is_file():
        return ""
    return path.read_text(encoding="utf-8-sig").strip()


def discovery_public_key() -> bytes:
    text = _read_resource("discovery-key.txt")
    if not text:
        return b""
    return base64.b64decode(text.splitlines()[0].strip())


def canonical_payload(url: str, ts: int) -> bytes:
    return f"tomchat-endpoint-v1\n{int(ts)}\n{url.strip()}\n".encode("utf-8")


def normalize_public_url(url: str) -> str:
    raw = (url or "").strip()
    if not raw:
        return ""
    if raw.startswith("wss://"):
        raw = "https://" + raw[6:]
    elif raw.startswith("ws://"):
        return ""
    if not raw.startswith("https://"):
        raw = "https://" + raw
    parsed = urlparse(raw)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not host:
        return ""
    if not any(host.endswith(suffix) for suffix in ALLOWED_SUFFIXES):
        return ""
    return f"https://{host}"


def verify_announcement(message: str, public_key: bytes | None = None) -> str:
    """签名正确时返回 https 地址，否则返回空字符串。"""
    key_bytes = discovery_public_key() if public_key is None else public_key
    if not key_bytes or not message:
        return ""
    try:
        data = json.loads(message)
        url = normalize_public_url(str(data.get("url") or ""))
        ts = int(data.get("ts"))
        sig = base64.b64decode(str(data.get("sig") or ""), validate=True)
    except Exception:
        return ""
    if not url or ts <= 0:
        return ""
    if abs(int(time.time()) - ts) > MAX_AGE_SECONDS:
        return ""
    try:
        Ed25519PublicKey.from_public_bytes(key_bytes).verify(sig, canonical_payload(url, ts))
    except (InvalidSignature, ValueError):
        return ""
    return url


def _fetch(url: str) -> str:
    headers = {"User-Agent": "TomChat"}
    if "api.github.com" in url:
        headers["Accept"] = "application/vnd.github.raw"
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=FETCH_TIMEOUT) as response:
        return response.read().decode("utf-8", "replace")


def fetch_signed_url(public_key: bytes | None = None) -> str:
    try:
        body = _fetch(NTFY_POLL)
    except (urllib.error.URLError, TimeoutError, OSError):
        return ""
    newest_ts = -1
    newest_url = ""
    for line in body.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get("event") != "message":
            continue
        message = str(event.get("message") or "")
        url = verify_announcement(message, public_key)
        if not url:
            continue
        try:
            ts = int(json.loads(message).get("ts"))
        except Exception:
            continue
        if ts >= newest_ts:
            newest_ts = ts
            newest_url = url
    return newest_url


def _github_one(url: str) -> str:
    try:
        text = _fetch(url)
    except (urllib.error.URLError, TimeoutError, OSError):
        return ""
    return normalize_public_url(text.splitlines()[0] if text else "")


def fetch_github_urls() -> list[str]:
    found: list[str] = []
    with ThreadPoolExecutor(max_workers=len(GITHUB_ENDPOINTS)) as pool:
        for clean in pool.map(_github_one, GITHUB_ENDPOINTS):
            if clean and clean not in found:
                found.append(clean)
    return found


def fetch_github_url() -> str:
    urls = fetch_github_urls()
    return urls[0] if urls else ""


def cached_public_url() -> str:
    path = app_data_dir() / CACHE_NAME
    if not path.is_file():
        return ""
    try:
        return normalize_public_url(path.read_text(encoding="utf-8").strip())
    except OSError:
        return ""


def remember_public_url(url: str) -> None:
    clean = normalize_public_url(url)
    if not clean:
        return
    path = app_data_dir() / CACHE_NAME
    try:
        path.write_text(clean + "\n", encoding="utf-8")
    except OSError:
        return


def public_url_responds(url: str, timeout: float = 3) -> bool:
    clean = normalize_public_url(url)
    if not clean:
        return False
    request = urllib.request.Request(clean, method="GET", headers={"User-Agent": "TomChat"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status == 426
    except urllib.error.HTTPError as exc:
        return exc.code == 426
    except (urllib.error.URLError, TimeoutError, OSError):
        return False


def known_public_urls() -> list[str]:
    """本机已经知道的公网地址，不访问网络。"""
    ordered: list[str] = []
    for url in (cached_public_url(), normalize_public_url(_read_resource("endpoint.txt"))):
        if url and url not in ordered:
            ordered.append(url)
    return ordered


def published_public_urls() -> list[str]:
    """按新鲜程度返回公网地址。还能打开的排在前面。"""
    with ThreadPoolExecutor(max_workers=2) as pool:
        signed_future = pool.submit(fetch_signed_url)
        github_future = pool.submit(fetch_github_urls)
        signed = signed_future.result()
        github = github_future.result()
    ordered: list[str] = []
    candidates = [signed, cached_public_url(), *github, _read_resource("endpoint.txt")]
    for url in candidates:
        clean = normalize_public_url(url)
        if clean and clean not in ordered:
            ordered.append(clean)
    if not ordered:
        return []
    with ThreadPoolExecutor(max_workers=len(ordered)) as pool:
        flags = list(pool.map(lambda url: public_url_responds(url, timeout=0.8), ordered))
    live = [url for url, ok in zip(ordered, flags) if ok]
    rest = [url for url, ok in zip(ordered, flags) if not ok]
    return live + rest


def public_websocket_uris(urls: Iterable[str] | None = None) -> list[str]:
    found = list(urls) if urls is not None else published_public_urls()
    uris: list[str] = []
    for url in found:
        uri = websocket_uri(url)
        if uri and uri not in uris:
            uris.append(uri)
    return uris
