"""通话直连：同一台机器上打洞后，媒体不再绕服务器。"""

import time

from src.direct_call import DirectCall


def test_local_punch_delivers_media_without_a_relay() -> None:
    key = b"k" * 32
    call_id = b"c" * 16
    heard: list[bytes] = []
    left = DirectCall(key, call_id, lambda _payload: None)
    right = DirectCall(key, call_id, heard.append)
    try:
        left.set_targets(right.local_candidates())
        right.set_targets(left.local_candidates())
        deadline = time.time() + 1.0
        while time.time() < deadline and not (left.ready and right.ready):
            left.punch()
            right.punch()
            left.drain()
            right.drain()
            time.sleep(0.01)
        assert left.ready and right.ready
        started = time.time()
        assert left.send_media(b"\x00\x00\x00\x01" + b"x" * 24)
        while time.time() < started + 0.5 and not heard:
            right.drain()
            time.sleep(0.005)
        assert heard
        assert time.time() - started < 0.2
    finally:
        left.close()
        right.close()


def test_one_way_reachability_is_not_treated_as_direct() -> None:
    """只有一边能收到包时，两边都不能当直连，否则就是单向通话。"""
    key = b"k" * 32
    call_id = b"d" * 16
    left = DirectCall(key, call_id, lambda _payload: None)
    right = DirectCall(key, call_id, lambda _payload: None)
    try:
        # left 能打到 right，right 的地址表是空的，回包也被丢掉。
        left.set_targets(right.local_candidates())
        real = right.sock

        class Mute:
            def sendto(self, *_args, **_kw) -> int:
                return 0

            def __getattr__(self, name):
                return getattr(real, name)

        right.sock = Mute()  # type: ignore[assignment]
        deadline = time.time() + 0.5
        while time.time() < deadline:
            left.punch()
            left.drain()
            right.drain()
            time.sleep(0.01)
        assert right.hears_peer()
        assert not right.ready
        assert not left.ready
        right.sock = real
    finally:
        left.close()
        right.close()


def test_direct_path_expires_when_peer_goes_quiet() -> None:
    from src import direct_call

    key = b"k" * 32
    call_id = b"e" * 16
    left = DirectCall(key, call_id, lambda _payload: None)
    right = DirectCall(key, call_id, lambda _payload: None)
    try:
        left.set_targets(right.local_candidates())
        right.set_targets(left.local_candidates())
        deadline = time.time() + 1.0
        while time.time() < deadline and not (left.ready and right.ready):
            left.punch()
            right.punch()
            left.drain()
            right.drain()
            time.sleep(0.01)
        assert left.ready
        left.last_heard -= direct_call.DIRECT_ALIVE + 0.1
        assert not left.ready
    finally:
        left.close()
        right.close()
