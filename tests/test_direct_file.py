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
