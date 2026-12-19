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
