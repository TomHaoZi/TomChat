"""同一台机器上，文件密文可以不经过服务器直接送达。"""

import asyncio
import hashlib
import hmac

from src.direct_file import DirectFileOffer, file_token, receive_direct


def test_local_direct_file_roundtrip() -> None:
    asyncio.run(_roundtrip())


async def _roundtrip() -> None:
    key = b"k" * 32
    file_id = b"f" * 16
    chunks = [b"cipher-one", b"cipher-two-longer"]
    offer = DirectFileOffer(file_id, key, len(chunks), lambda index: chunks[index])
    await offer.start()
    got: dict[int, bytes] = {}

    async def write(index: int, blob: bytes) -> None:
        got[index] = blob

    waiter = asyncio.create_task(offer.wait_for(1, grace=2.0))
    await receive_direct(offer.info(), file_id, key, len(chunks), write)
    assert await waiter
    await offer.close()
    assert got == {0: chunks[0], 1: chunks[1]}
    assert file_token(key, file_id) == hmac.new(key, b"tomchat-file" + file_id, hashlib.sha256).digest()[:16]


def test_direct_file_splits_chunks_for_the_public_path() -> None:
    asyncio.run(_fragmented())


async def _fragmented() -> None:
    key = b"k" * 32
    file_id = b"f" * 16
    chunks = [b"a" * 2500, b"b" * 1800]
    offer = DirectFileOffer(file_id, key, len(chunks), lambda index: chunks[index])
    await offer.start()
    got: dict[int, bytes] = {}

    async def write(index: int, blob: bytes) -> None:
        got[index] = blob

    waiter = asyncio.create_task(offer.wait_for(1, grace=3.0))
    # 只走 UDP，模拟跨网时 TCP 地址不可达。
    info = offer.info()
    info["tcp"] = []
    await receive_direct(info, file_id, key, len(chunks), write)
    assert await waiter
    await offer.close()
    assert got == {0: chunks[0], 1: chunks[1]}


def test_direct_udp_finishes_full_file_chunks_quickly() -> None:
    asyncio.run(_full_chunks())


async def _full_chunks() -> None:
    import time

    key = b"k" * 32
    file_id = b"f" * 16
    chunks = [bytes([index]) * (48 * 1024) for index in range(4)]
    offer = DirectFileOffer(file_id, key, len(chunks), lambda index: chunks[index])
    await offer.start()
    got: dict[int, bytes] = {}

    async def write(index: int, blob: bytes) -> None:
        got[index] = blob

    info = offer.info()
    info["tcp"] = []
    waiter = asyncio.create_task(offer.wait_for(1, grace=4.0))
    started = time.monotonic()
    await receive_direct(info, file_id, key, len(chunks), write)
    assert await waiter
    await offer.close()
    assert got == {index: chunks[index] for index in range(4)}
    assert time.monotonic() - started < 2.0


def test_direct_udp_moves_big_file_fast() -> None:
    asyncio.run(_big_file(loss=0.0, size_mb=12, limit=4.0))


def test_direct_udp_survives_packet_loss() -> None:
    asyncio.run(_big_file(loss=0.05, size_mb=3, limit=4.0))


def test_direct_udp_survives_heavy_loss() -> None:
    asyncio.run(_big_file(loss=0.15, size_mb=2, limit=10.0))


async def _big_file(loss: float, size_mb: int, limit: float) -> None:
    import os
    import random
    import socket
    import time

    key = b"k" * 32
    file_id = b"g" * 16
    piece = 48 * 1024
    count = size_mb * 1024 * 1024 // piece
    chunks = [os.urandom(piece) for _ in range(count)]
    offer = DirectFileOffer(file_id, key, len(chunks), lambda index: chunks[index])
    await offer.start()
    info = offer.info()
    info["tcp"] = []
    proxy_task = None
    if loss:
        proxy = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        proxy.bind(("127.0.0.1", 0))
        proxy.setblocking(False)
        sender_addr = ("127.0.0.1", offer.udp_port)
        rng = random.Random(7)

        async def relay() -> None:
            receiver_addr = None
            while True:
                try:
                    data, addr = proxy.recvfrom(4096)
                except BlockingIOError:
                    await asyncio.sleep(0.0005)
                    continue
                except OSError:
                    return
                if rng.random() < loss:
                    continue
                if addr == sender_addr:
                    if receiver_addr is not None:
                        proxy.sendto(data, receiver_addr)
                else:
                    receiver_addr = addr
                    proxy.sendto(data, sender_addr)

        proxy_task = asyncio.create_task(relay())
        info["udp"] = [f"127.0.0.1:{proxy.getsockname()[1]}"]
    got: dict[int, bytes] = {}

    async def write(index: int, blob: bytes) -> None:
        got[index] = blob

    waiter = asyncio.create_task(offer.wait_for(1, grace=4.0))
    started = time.monotonic()
    await receive_direct(info, file_id, key, len(chunks), write)
    elapsed = time.monotonic() - started
    assert await waiter
    await offer.close()
    if proxy_task is not None:
        proxy_task.cancel()
        proxy.close()
    assert len(got) == len(chunks)
    assert all(got[index] == chunks[index] for index in range(len(chunks)))
    assert elapsed < limit, elapsed


def test_direct_file_waits_for_slow_receiver() -> None:
    asyncio.run(_slow_receiver())


async def _slow_receiver() -> None:
    key = b"k" * 32
    file_id = b"f" * 16
    chunks = [b"cipher-one", b"cipher-two-longer", b"cipher-three"]
    offer = DirectFileOffer(file_id, key, len(chunks), lambda index: chunks[index])
    await offer.start()
    got: dict[int, bytes] = {}

    async def write(index: int, blob: bytes) -> None:
        got[index] = blob

    waiter = asyncio.create_task(offer.wait_for(1, grace=6.0))
    await asyncio.sleep(2.2)
    await receive_direct(offer.info(), file_id, key, len(chunks), write)
    assert await waiter
    await offer.close()
    assert got == {0: chunks[0], 1: chunks[1], 2: chunks[2]}


def test_ipv6_candidates_are_kept_and_tried_after_lan() -> None:
    from src.direct_file import _clean_candidates, _tcp_order, parse_any_candidate

    assert parse_any_candidate("[240e:b8f:bd52:b601::100c]:5000") == ("240e:b8f:bd52:b601::100c", 5000)
    assert parse_any_candidate("[fe80::1]:5000") is None
    assert parse_any_candidate("[240e::1]:0") is None
    cleaned = _clean_candidates(["[240e:0b8f::1]:7", "192.168.0.3:9", "garbage"])
    assert cleaned == ["[240e:b8f::1]:7", "192.168.0.3:9"]
    assert _tcp_order(["8.8.8.8:1", "[240e::1]:2", "192.168.0.2:3", "127.0.0.1:4"]) == [
        "127.0.0.1:4",
        "192.168.0.2:3",
        "[240e::1]:2",
        "8.8.8.8:1",
    ]
