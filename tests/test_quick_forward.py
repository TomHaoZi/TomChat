"""用三个本机账号验证桌面转发重新发起直传，不复用原文件身份。"""

import asyncio
import hashlib
from pathlib import Path

import pytest
import websockets

from src.attachments import (
    AttachmentError, FILE_PLAIN_CHUNK, LEGACY_PLAIN_CHUNK, encrypt_chunk, legacy_chunks,
    new_file_meta, open_bytes, read_cipher_chunk, reseal_cache,
)
from src.gui.engine_worker import ConnectionConfig, EngineWorker
from src.server import ChatServer
from src.store import ServerStore
from tests.test_e2e import engine, make_friends, wait_pred


@pytest.mark.parametrize("size", [0, LEGACY_PLAIN_CHUNK + FILE_PLAIN_CHUNK + 3])
def test_forward_legacy_cache_without_plaintext(tmp_path, size):
    plain = b"x" * size
    meta = new_file_meta(size, "clip.mp4")
    meta.sha256 = hashlib.sha256(plain).digest()
    meta.chunks = legacy_chunks(size)
    for i in range(meta.chunks):
        piece = plain[i * LEGACY_PLAIN_CHUNK:(i + 1) * LEGACY_PLAIN_CHUNK]
        (tmp_path / str(i)).write_bytes(encrypt_chunk(meta, i, piece))
    root = tmp_path / "cipher"
    fresh = reseal_cache(meta, tmp_path, root)
    assert fresh.file_id != meta.file_id and fresh.key != meta.key
    folder = root / fresh.file_id.hex()
    assert open_bytes(fresh, [read_cipher_chunk(folder, fresh, i) for i in range(fresh.chunks)]) == plain
    meta.sha256 = bytes(32)
    with pytest.raises(AttachmentError, match="摘要不一致"):
        reseal_cache(meta, tmp_path, root)
    assert list(root.iterdir()) == [folder]


def test_forward_local_and_cached_attachments(tmp_path):
    asyncio.run(_forward(tmp_path))


async def _forward(tmp_path):
    store = ServerStore(tmp_path / "server.db")
    server = ChatServer(store)
    alice, bob, carol = [engine(tmp_path, name) for name in ("alice", "bob", "carol")]
    worker = EngineWorker(ConnectionConfig("bob", "test"))
    worker.engine = bob
    commands = []
    worker.actionResult.connect(lambda *args: commands.append(args))
    async with websockets.serve(server.handler, "127.0.0.1", 0, compression=None) as srv:
        try:
            url = f"ws://127.0.0.1:{srv.sockets[0].getsockname()[1]}"
            for client in (alice, bob, carol):
                await client.connect(url)
            await make_friends(alice, bob)
            await make_friends(bob, carol)
            await worker._handle("favorites_add", {"items": [{"id": "one", "text": "收藏内容"}]})
            assert commands[-1][2][0]["text"] == "收藏内容"
            await worker._handle("favorites_remove", {"item_id": "one"})
            assert commands[-1][2] == []
            await worker._send({"conv": "dm:carol", "local_id": "outbound", "text": "转发测试"})
            text = await wait_pred(carol, lambda m: m.kind == "chat")
            assert text.history_id == carol.store.history_rows("dm:bob", 1)[0][0]
            sent_id = next(data["history_id"] for a, ok, data in commands if a == "send" and ok)
            await worker._handle("hide_history", {"conv": "dm:carol", "ids": [sent_id]})
            assert not bob.store.search_history("转发测试")
            assert carol.store.search_history("转发测试")
            for ext in ("bin", "png", "mp4"):
                path = tmp_path / f"test.{ext}"
                plain = b"direct forward" * 12000
                path.write_bytes(plain)
                await alice.send_file(str(path), peer="bob")
                source = (await wait_pred(bob, lambda m: m.kind == "file")).attachment
                payload = dict(source_conv="dm:alice", forward_id=source["id"], path=source["path"],
                               expected_digest=source["sha256"], name=source["name"], mime=source["mime"])
                await worker._send_file(dict(payload, conv="dm:carol", local_id="forward-" + ext))
                dest = (await wait_pred(carol, lambda m: m.kind == "file")).attachment
                assert dest["name"] == path.name
                if ext == "bin":
                    assert Path(dest["path"]).read_bytes() == plain
                    Path(source["path"]).write_bytes(b"changed")
                    with pytest.raises(ValueError, match="内容已改变"):
                        await worker._forward_attachment(payload, {"peer": "carol"})
                else:
                    assert source["id"] and dest["id"] != source["id"]
                    assert carol.media_plaintext(dest["id"]) == plain
                async with asyncio.timeout(5):
                    while not any(a == "send_file" and ok and data["local_id"] == "forward-" + ext for a, ok, data in commands):
                        await asyncio.sleep(0.01)
            bob.store.set_conversation_privacy("dm:alice", "high")
            with pytest.raises(ValueError, match="私密聊天"):
                await worker._forward_attachment(payload, {"peer": "carol"})
        finally:
            for client in (alice, bob, carol):
                await client.close()
            store.close()
