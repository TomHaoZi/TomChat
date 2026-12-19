"""桌面客户端默认连树莓派，并在局域网失败时准备公网地址。"""

from src.endpoints import connection_uris, default_host, is_pi_target
from src.paths import user_db_path


def test_default_host_is_the_pi() -> None:
    assert default_host() == "192.168.0.8"
    assert is_pi_target("192.168.0.8")
    assert is_pi_target("tomchat.local")
    assert not is_pi_target("127.0.0.1")
    assert not is_pi_target("192.168.0.80")
    assert not is_pi_target("192.168.0.8", 9000)


def test_pi_connection_prefers_lan(monkeypatch) -> None:
    monkeypatch.setenv("TOMCHAT_PUBLIC_URI", "wss://example.lhr.life")
    uris = connection_uris("192.168.0.8", 8765)
    assert uris[0] == "ws://192.168.0.8:8765"
    assert uris[1] == "wss://example.lhr.life"


def test_custom_server_is_not_rewritten() -> None:
    assert connection_uris("127.0.0.1", 8765) == ["ws://127.0.0.1:8765"]


def test_frozen_db_path_uses_app_dir(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("TOMCHAT_DATA_DIR", str(tmp_path))
    assert user_db_path("alice") == str(tmp_path / "alice.db")


def test_frozen_db_path_separates_username_case(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("TOMCHAT_DATA_DIR", str(tmp_path))
    monkeypatch.setattr("src.paths.frozen", lambda: True)
    lower = user_db_path("alice")
    upper = user_db_path("Alice")
    assert lower != upper
    assert lower.endswith(".db") and upper.endswith(".db")
