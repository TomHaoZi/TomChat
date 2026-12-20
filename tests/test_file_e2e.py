"""联网：纯直传、群隔离、篡改、离线等待和失败重试。"""

from __future__ import annotations

import asyncio
import base64
import logging
from pathlib import Path

import pytest
import websockets

from src.attachments import (
    FILE_PLAIN_CHUNK,
    MAX_FILE_BYTES,
    attachment_root,
    parse_history_body,
)
from src.client import ChatEngine, handle_line
from src.double_ratchet import GCMError, RatchetError, RatchetState, decrypt
from src.protocol import MAX_WS_MESSAGE, ProtocolError, decode_ratchet_payload, dumps
from src.server import ChatServer
from src.store import ServerStore
from tests.test_e2e import accept_group, engine, make_friends, wait_pred

MARKER = "明文标记-不应出现在服务器-7f3a".encode() + b"\x00photo"


def test_file_direct_group_tamper_offline_and_retry(tmp_path: Path) -> None:
    asyncio.run(_all(tmp_path))


async def _all(tmp_path: Path) -> None:
    store = ServerStore(tmp_path / "server.db")
    server = ChatServer(store)
    log_buffer = _capture_server_log()
    try:
        async with websockets.serve(
            server.handler, "127.0.0.1", 0, max_size=MAX_WS_MESSAGE, compression=None
        ) as srv:
            uri = f"ws://127.0.0.1:{srv.sockets[0].getsockname()[1]}"
            alice = engine(tmp_path, "alice")
            bob = engine(tmp_path, "bob")
            carol = engine(tmp_path, "carol")
            dave = engine(tmp_path, "dave")
            await alice.connect(uri)
            await bob.connect(uri)
            await carol.connect(uri)
            await dave.connect(uri)
            await make_friends(alice, bob)
            await make_friends(alice, carol)
            await _roundtrip_and_blind(server, alice, bob, log_buffer)
            await _group_isolation(server, alice, bob, carol)
            await _retry_does_not_ratchet_twice(alice, bob)
            bob = await _video_cache(alice, bob, tmp_path)
            await alice.close()
            await bob.close()
            await carol.close()
            await dave.close()

        async with websockets.serve(
            server.handler, "127.0.0.1", 0, max_size=MAX_WS_MESSAGE, compression=None
        ) as srv:
            uri = f"ws://127.0.0.1:{srv.sockets[0].getsockname()[1]}"
            await _offline_tamper_and_delivery(tmp_path, store, uri, server)
    finally:
        logging.getLogger("e2ee-server").removeHandler(log_buffer[0])


def _capture_server_log():
    import io

    buffer = io.StringIO()
    handler = logging.StreamHandler(buffer)
    logging.getLogger("e2ee-server").addHandler(handler)
    return handler, buffer


async def _roundtrip_and_blind(server, alice, bob, log_buffer) -> None:
    frames: list[dict] = []
    original = server.on_envelope

    async def capture(ws, username, msg):
        frames.append(msg)
        await original(ws, username, msg)

    server.on_envelope = capture
    plain = MARKER + b"hello-bob"
    path = alice.store.path.parent / "note.txt"
    path.write_bytes(plain)
    alice.current_peer = "bob"
    await handle_line(alice, f"/file {path}")
    item = await wait_pred(bob, lambda incoming: incoming.kind == "file" and incoming.attachment is not None)
    assert item.sender == "alice"
    assert Path(item.attachment["path"]).read_bytes() == plain
    assert "note.txt" in item.text
    saved = attachment_root(bob.store.path)
    assert any(parse_history_body(body) for _s, body, _t in bob.store.get_history("dm:alice"))
    file_frames = [frame for frame in frames if frame.get("payload", {}).get("kind") == "file"]
    assert len(file_frames) == 1
    raw = dumps(
        {
            "type": "envelope",
            "from": file_frames[0]["from"],
            "to": file_frames[0]["to"],
            "payload": file_frames[0]["payload"],
        }
    )
    assert len(raw.encode("utf-8")) < MAX_WS_MESSAGE
    job = alice.store.list_file_jobs()[0]
    key = base64.b64decode(job["meta"]["key"])
    blob = Path(server.store.path).read_bytes()
    assert plain not in blob
    assert key not in blob
    assert job["meta"]["key"] not in raw
    text = log_buffer[1].getvalue()
    assert plain.decode("utf-8", "ignore") not in text
    assert key.hex() not in text
    assert job["meta"]["key"] not in text
    assert saved.exists()
    server.on_envelope = original

    huge = path.parent / "huge.bin"
    with huge.open("wb") as handle:
        handle.seek(MAX_FILE_BYTES)
        handle.write(b"x")
    before = server.store.conn.execute("SELECT COUNT(*) FROM blobs").fetchone()[0]
    with pytest.raises(ProtocolError, match="8GiB"):
        await alice.send_file(str(huge), peer="bob")
    after = server.store.conn.execute("SELECT COUNT(*) FROM blobs").fetchone()[0]
    assert after == before


async def _group_isolation(server, alice, bob, carol) -> None:
    await alice.create_group("文件组", ["bob", "carol"])
    await accept_group(bob, "文件组", alice)
    await accept_group(carol, "文件组", alice, bob)
    frames: list[dict] = []
    original = server.on_envelope

    async def capture(ws, username, msg):
        frames.append(msg)
        await original(ws, username, msg)

    server.on_envelope = capture
    plain = b"group-same-plain" + MARKER
    await alice.send_file(data=plain, filename="same.txt", mime="text/plain", group="文件组")
    bob_item = await wait_pred(
        bob,
        lambda incoming: incoming.kind == "file"
        and bool(incoming.attachment)
        and incoming.attachment.get("name") == "same.txt",
    )
    carol_item = await wait_pred(
        carol,
        lambda incoming: incoming.kind == "file"
        and bool(incoming.attachment)
        and incoming.attachment.get("name") == "same.txt",
    )
    assert Path(bob_item.attachment["path"]).read_bytes() == plain
    assert Path(carol_item.attachment["path"]).read_bytes() == plain
    file_frames = [frame for frame in frames if frame.get("payload", {}).get("kind") == "file"]
    assert {frame["to"] for frame in file_frames} == {"bob", "carol"}
    bob_frame = next(frame for frame in file_frames if frame["to"] == "bob")
    message, _init = decode_ratchet_payload(bob_frame["payload"])
    probe = RatchetState.from_record(carol.sessions["alice"].to_record())
    with pytest.raises((GCMError, RatchetError)):
        decrypt(probe, message)
    frames.clear()
    await carol.drop_connection()
    await wait_pred(alice, lambda _: "carol" not in alice.online_users)
    path = alice.store.path.parent / "snapshot.bin"
    path.write_bytes(plain)
    await alice.send_file(str(path), group="文件组", local_id="partial-group")
    job = alice.store.load_file_job("partial-group")
    assert job["received_by"] == ["bob"] and job["waiting"] and not job["uploaded"]
    path.write_bytes(b"changed after sending")
    retried = asyncio.Event()
    alice.on_file_retry = lambda job, error: retried.set() if job == "partial-group" and not error else None
    await carol.connect(alice._uri)
    await asyncio.wait_for(retried.wait(), 5)
    alice.on_file_retry = None
    job = alice.store.load_file_job("partial-group")
    assert job["uploaded"] and job["received_by"] == ["bob", "carol"]
    for recipient in (bob, carol):
        item = await wait_pred(recipient, lambda incoming: incoming.kind == "file")
        assert Path(item.attachment["path"]).read_bytes() == plain
    assert [f["to"] for f in frames if f["payload"].get("kind") == "file"] == ["bob", "carol"]
    server.on_envelope = original


async def _retry_does_not_ratchet_twice(alice, bob) -> None:
    await alice.send_text("先建立会话", peer="bob")
    await wait_pred(bob, lambda incoming: incoming.text == "先建立会话")
    before = alice.sessions["bob"].ns
    original = alice.request
    seen = {"n": 0}

    async def flaky(obj, *expect):
        if obj.get("type") == "envelope":
            seen["n"] += 1
            if seen["n"] == 1:
                raise ProtocolError("断线")
        return await original(obj, *expect)

    alice.request = flaky
    try:
        with pytest.raises(ProtocolError, match="断线"):
            await alice.send_file(
                data=b"retry-me",
                filename="retry.txt",
                peer="bob",
                local_id="retry-job",
            )
    finally:
        alice.request = original
    assert alice.sessions["bob"].ns == before + 1
    await alice.send_file(local_id="retry-job", peer="bob")
    item = await wait_pred(
        bob,
        lambda incoming: incoming.kind == "file"
        and bool(incoming.attachment)
        and incoming.attachment.get("name") == "retry.txt",
    )
    assert Path(item.attachment["path"]).read_bytes() == b"retry-me"
    names = [
        body
        for _sender, body, _ts in bob.store.get_history("dm:alice")
        if "retry.txt" in body
    ]
    assert len(names) == 1


async def _video_cache(alice, bob, tmp_path: Path):
    plain = b"VIDEO" + MARKER + b"\x00" * 80
    await alice.send_file(
        data=plain,
        filename="clip.mp4",
        mime="video/mp4",
        peer="bob",
        local_id="clip-job",
    )
    item = await wait_pred(
        bob,
        lambda incoming: incoming.kind == "file"
        and bool(incoming.attachment)
        and incoming.attachment.get("name") == "clip.mp4",
    )
    assert item.attachment["encrypted"] is True
    assert item.attachment.get("saved") is False
    file_id = str(item.attachment.get("file_id") or item.attachment.get("id"))
    cache = attachment_root(bob.store.path) / "cipher" / file_id
    assert cache.is_dir()
    stored = (cache / "chunks.bin").read_bytes()
    assert MARKER not in stored
    plain_copy = attachment_root(bob.store.path) / "files" / file_id
    assert not plain_copy.exists()
    opened = Path(await bob.materialize_video(file_id))
    assert opened.read_bytes() == plain
    packed = tmp_path / "clip.evideo"
    await bob.export_video(file_id, str(packed))
    raw = packed.read_bytes()
    assert raw.startswith(b"ECV1")
    assert MARKER not in raw
    saved = bob.store.load_file_cache(file_id)
    assert saved is not None
    assert saved["key"] not in raw.decode("ascii", "ignore")
    history = [
        body
        for _sender, body, _ts in bob.store.get_history("dm:alice")
        if "clip.mp4" in body
    ]
    assert history and saved["key"] not in history[0]
    saved_copy = tmp_path / "saved-clip.mp4"
    history_before = bob.store.get_history("dm:alice")
    bob.save_attachment("dm:alice", history[0], str(saved_copy))
    assert saved_copy.read_bytes() == plain
    assert bob.store.get_history("dm:alice") == history_before
    sender_id = alice.store.load_file_job("clip-job")["meta"]["id"]
    sender_cache = attachment_root(alice.store.path) / "cipher" / sender_id
    sender_bytes = b"".join(path.read_bytes() for path in sender_cache.iterdir())
    assert MARKER not in sender_bytes
    db = bob.store.path
    await bob.close()
    reopened = ChatEngine.open("bob", "password123", str(db))
    again = Path(await reopened.materialize_video(file_id))
    assert again.read_bytes() == plain
    return reopened


async def _offline_tamper_and_delivery(
    tmp_path: Path, store: ServerStore, uri: str, server: ChatServer
) -> None:
    alice = ChatEngine.open("alice", "password123", str(tmp_path / "alice.db"))
    dave = ChatEngine.open("dave", "password123", str(tmp_path / "dave.db"))
    await alice.connect(uri)
    await dave.connect(uri)
    good = b"offline-ok-plain"
    swapped = b"A" * FILE_PLAIN_CHUNK + b"B" * FILE_PLAIN_CHUNK
    traffic: list[str] = []
    dispatch = server.dispatch

    async def capture(ws, username, msg):
        traffic.append(msg["type"])
        return await dispatch(ws, username, msg)

    server.dispatch = capture
    retried = asyncio.Event()
    alice.on_file_retry = lambda job, error: retried.set() if job == "later-job" and not error else None
    await alice.send_file(data=good, filename="later.bin", peer="bob", local_id="later-job")
    job = alice.store.load_file_job("later-job")
    assert job["waiting"] and not job["uploaded"] and not job["enveloped"]
    assert any(row[0] == "later-job" and row[3] == "sending" for row in alice.store.pending_message_statuses())
    bob = ChatEngine.open("bob", "password123", str(tmp_path / "bob.db"))
    await bob.connect(uri)
    received = await wait_pred(bob, lambda item: item.kind == "file")
    assert Path(received.attachment["path"]).read_bytes() == good
    await asyncio.wait_for(retried.wait(), 3)
    assert alice.store.load_file_job("later-job")["received_by"] == ["bob"]
    assert not any(row[0] == "later-job" for row in alice.store.pending_message_statuses())

    reader = alice._cipher_reader

    def damaged_reader(record):
        read = reader(record)

        def tamper(index):
            if record["local_id"] == "swap-job":
                return read(1 - index)
            chunk = bytearray(read(index))
            chunk[0] ^= 0x5A
            return bytes(chunk)

        tamper.close = read.close
        return tamper

    alice._cipher_reader = damaged_reader
    try:
        for ident, data in (("swap", swapped), ("flip", MARKER)):
            with pytest.raises(ProtocolError, match="直传未确认"):
                await alice.send_file(data=data, filename=ident + ".bin", peer="bob", local_id=ident + "-job")
            await wait_pred(bob, lambda item: item.kind == "file_abort")
            assert not alice.store.load_file_job(ident + "-job")["uploaded"]
    finally:
        alice._cipher_reader = reader
    raw_db = Path(store.path).read_bytes()
    assert MARKER not in raw_db and good not in raw_db
    assert not (tmp_path / "server.blobs").exists()
    assert not any(typ.startswith("blob_") for typ in traffic)
    assert server.store.conn.execute("SELECT COUNT(*) FROM blobs").fetchone()[0] == 0
    for typ in ("blob_begin", "blob_chunk", "blob_finish", "blob_fetch", "blob_done"):
        with pytest.raises(ProtocolError, match="仅支持 P2P"):
            await dave.request({"type": typ, "id": job["meta"]["id"], "idx": 0})
    await dave.close()
    rows = bob.store.get_history("dm:alice")
    parsed = [parse_history_body(body) for _sender, body, _ts in rows]
    names = [item["name"] for item in parsed if item]
    assert "later.bin" in names
    assert "swap.bin" not in names and "flip.bin" not in names
    root = attachment_root(bob.store.path)
    assert not list(root.rglob("*.part"))
    assert not list(root.rglob("swap.bin"))
    assert not list(root.rglob("flip.bin"))
    await alice.send_file(local_id="flip-job", peer="bob")
    recovered = await wait_pred(bob, lambda item: item.kind == "file")
    assert Path(recovered.attachment["path"]).read_bytes() == MARKER
    assert sum("flip.bin" in body for _, body, _ in bob.store.get_history("dm:alice")) == 1
    await alice.close()
    await bob.close()


def test_file_offer_stays_ahead_of_later_text(tmp_path: Path) -> None:
    asyncio.run(_file_then_text(tmp_path))


async def _file_then_text(tmp_path: Path) -> None:
    store = ServerStore(tmp_path / "server.db")
    server = ChatServer(store)
    async with websockets.serve(
        server.handler, "127.0.0.1", 0, max_size=MAX_WS_MESSAGE, compression=None
    ) as srv:
        uri = f"ws://127.0.0.1:{srv.sockets[0].getsockname()[1]}"
        alice = engine(tmp_path, "alice")
        bob = engine(tmp_path, "bob")
        await alice.connect(uri)
        await bob.connect(uri)
        await make_friends(alice, bob)
        payload = b"order-marker-" + (b"x" * (256 * 1024))
        history = await alice.send_file(
            data=payload,
            filename="order.bin",
            mime="application/octet-stream",
            peer="bob",
            local_id="order-1",
            until_offered=True,
        )
        assert history
        await alice.send_text("文件后面的字", peer="bob")
        seen: list[str] = []
        deadline = asyncio.get_event_loop().time() + 12
        while asyncio.get_event_loop().time() < deadline and not (
            "file" in seen and "text" in seen
        ):
            item = await wait_pred(
                bob,
                lambda incoming: incoming.kind in {"file", "file_progress", "chat"}
                or incoming.text == "文件后面的字",
                timeout=8,
            )
            if item.kind in {"file", "file_progress"} and "file" not in seen:
                seen.append("file")
            elif item.text == "文件后面的字" and "text" not in seen:
                seen.append("text")
        assert seen[:2] == ["file", "text"]
        await alice.wait_outgoing_file("order-1")
        await alice.close()
        await bob.close()


def test_blocked_direct_never_relays_and_windows_binary_retry(tmp_path, monkeypatch):
    import os
    from src.direct_file import DirectFileOffer

    async def scenario():
        server = ChatServer(ServerStore(tmp_path / "server.db"))
        dispatch = server.dispatch
        traffic = []

        async def capture(ws, username, msg):
            traffic.append(msg["type"])
            return await dispatch(ws, username, msg)

        server.dispatch = capture
        async with websockets.serve(server.handler, "127.0.0.1", 0, max_size=MAX_WS_MESSAGE) as srv:
            uri = f"ws://127.0.0.1:{srv.sockets[0].getsockname()[1]}"
            alice = engine(tmp_path, "alice")
            bob = engine(tmp_path, "bob")
            await alice.connect(uri)
            await bob.connect(uri)
            await make_friends(alice, bob)
            raw = bytes(range(256)) * 8193 + b"\r\n\x1a\x00"
            original = DirectFileOffer.info
            waiting = DirectFileOffer.wait_for

            def blocked(self):
                return dict(original(self), tcp=["127.0.0.1:1"], udp=[])

            async def short_wait(self, recipients):
                return await waiting(self, recipients, grace=0.4)

            with monkeypatch.context() as patch:
                patch.setattr(DirectFileOffer, "info", blocked)
                patch.setattr(DirectFileOffer, "wait_for", short_wait)
                with pytest.raises(ProtocolError, match="直传未确认"):
                    await alice.send_file(data=raw, filename="CON .bin", peer="bob", local_id="blocked")
                await wait_pred(bob, lambda item: item.kind == "file_abort")
                assert not alice._direct_offers and not bob._direct_pulls
                assert not list(attachment_root(bob.store.path).rglob("*.part"))
            sent, received = [], []
            alice.on_file_progress = lambda _, done, total: sent.append((done, total))
            bob.on_file_progress = lambda _, done, total: received.append((done, total))
            with monkeypatch.context() as patch:
                patch.delattr(os, "pread", raising=False)
                patch.delattr(os, "pwrite", raising=False)
                await alice.send_file(peer="bob", local_id="blocked")
                item = await wait_pred(bob, lambda item: item.kind == "file")
                path = Path(item.attachment["path"])
                assert path.name.startswith("_") and path.read_bytes() == raw
                await alice.send_file(data=raw, filename="跨平台.mp4", peer="bob")
                video = await wait_pred(bob, lambda item: item.kind == "file")
                assert Path(await bob.materialize_video(video.attachment["id"])).read_bytes() == raw
            for updates in (sent, received):
                assert len(updates) >= 4 and updates[-1] == (len(raw), len(raw))
            assert not any(typ.startswith("blob_") for typ in traffic)
            await alice.close()
            await bob.close()

    asyncio.run(scenario())
