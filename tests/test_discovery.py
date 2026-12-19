"""公网地址必须带树莓派签名，客户端才采用。"""

import base64
import json
import time

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from src.discovery import canonical_payload, normalize_public_url, verify_announcement
from src.endpoints import resolve_connection_uris
from src.transport import websocket_uri


def _announce(key: Ed25519PrivateKey, url: str, ts: int | None = None) -> tuple[str, bytes]:
    stamp = int(time.time()) if ts is None else ts
    sig = base64.b64encode(key.sign(canonical_payload(url, stamp))).decode("ascii")
    public = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    return json.dumps({"url": url, "ts": stamp, "sig": sig}), public


def test_signed_url_is_accepted() -> None:
    key = Ed25519PrivateKey.generate()
    message, public = _announce(key, "https://demo.lhr.life")
    assert verify_announcement(message, public) == "https://demo.lhr.life"


def test_tampered_url_is_rejected() -> None:
    key = Ed25519PrivateKey.generate()
    message, public = _announce(key, "https://demo.lhr.life")
    data = json.loads(message)
    data["url"] = "https://evil.lhr.life"
    assert verify_announcement(json.dumps(data), public) == ""


def test_unknown_host_is_rejected() -> None:
    assert normalize_public_url("https://example.com") == ""
    assert websocket_uri("chat.tunnl.gg", 8765) == "wss://chat.tunnl.gg"


def test_live_public_url_moves_ahead_of_dead_ones(monkeypatch) -> None:
    monkeypatch.setattr("src.discovery.fetch_signed_url", lambda public_key=None: "https://dead.lhr.life")
    monkeypatch.setattr("src.discovery.cached_public_url", lambda: "https://live.lhr.life")
    monkeypatch.setattr("src.discovery.fetch_github_urls", lambda: [])
    monkeypatch.setattr("src.discovery._read_resource", lambda name: "")
    monkeypatch.setattr(
        "src.discovery.public_url_responds",
        lambda url, timeout=3: url == "https://live.lhr.life",
    )
    from src.discovery import published_public_urls

    assert published_public_urls() == ["https://live.lhr.life", "https://dead.lhr.life"]


def test_later_github_mirror_can_supply_the_live_url(monkeypatch) -> None:
    monkeypatch.setattr("src.discovery.fetch_signed_url", lambda public_key=None: "https://dead.lhr.life")
    monkeypatch.setattr("src.discovery.cached_public_url", lambda: "")
    monkeypatch.setattr(
        "src.discovery.fetch_github_urls",
        lambda: ["https://stale.lhr.life", "https://live.lhr.life"],
    )
    monkeypatch.setattr("src.discovery._read_resource", lambda name: "")
    monkeypatch.setattr(
        "src.discovery.public_url_responds",
        lambda url, timeout=3: url == "https://live.lhr.life",
    )
    from src.discovery import published_public_urls

    assert published_public_urls()[0] == "https://live.lhr.life"


def test_resolve_puts_public_first_when_lan_is_down(monkeypatch) -> None:
    monkeypatch.setattr("src.endpoints.lan_reachable", lambda timeout=0.6: False)
    monkeypatch.setattr(
        "src.endpoints.public_websocket_uris",
        lambda urls=None: ["wss://fresh.lhr.life"],
    )
    monkeypatch.delenv("TOMCHAT_PUBLIC_URI", raising=False)
    uris = resolve_connection_uris("192.168.0.8", 8765, refresh=True)
    assert uris[0] == "wss://fresh.lhr.life"
    assert "ws://192.168.0.8:8765" in uris
