"""地址拼装和低时延套接字参数。"""

from src.transport import connect_kwargs, serve_kwargs, websocket_uri


def test_websocket_uri_lan_and_tunnel() -> None:
    assert websocket_uri("127.0.0.1", 8765) == "ws://127.0.0.1:8765"
    assert websocket_uri("192.168.0.180", 8765) == "ws://192.168.0.180:8765"
    assert websocket_uri("192.168.0.180:8765", 1) == "ws://192.168.0.180:8765"
    assert websocket_uri("wss://chat.example.com") == "wss://chat.example.com"
    assert websocket_uri("https://demo.trycloudflare.com") == "wss://demo.trycloudflare.com"
    assert websocket_uri("demo.trycloudflare.com", 8765) == "wss://demo.trycloudflare.com"
    assert websocket_uri("demo.trycloudflare.com", 443) == "wss://demo.trycloudflare.com"
    assert websocket_uri("chat.example.com", 443) == "wss://chat.example.com"
    assert websocket_uri("chat.example.com", 80) == "ws://chat.example.com"
    assert websocket_uri("::1", 8765) == "ws://[::1]:8765"
    assert websocket_uri("[::1]:8765", 1) == "ws://[::1]:8765"
    assert websocket_uri("abcd.lhr.life", 8765) == "wss://abcd.lhr.life"


def test_low_latency_socket_flags() -> None:
    serve = serve_kwargs()
    connect = connect_kwargs()
    assert serve["compression"] is None
    assert connect["compression"] is None
    assert serve["write_limit"] >= 64 * 1024
    assert connect["write_limit"] >= 64 * 1024
    if "proxy" in connect:
        assert connect["proxy"] is None
