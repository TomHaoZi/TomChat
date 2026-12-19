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
