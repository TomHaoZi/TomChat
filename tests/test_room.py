"""会议室：服务器不转发正文，三端直连、去重、重连和延迟。"""

from __future__ import annotations

import asyncio
from pathlib import Path

import websockets

from src.client import ChatEngine
from src.protocol import ProtocolError
from src.room.messages import MessageLog, RoomMessage
from src.room.session import RoomSession
from src.server import ChatServer
from src.store import ServerStore


def test_message_log_dedupes_and_sorts() -> None:
    log = MessageLog()
    assert log.add(RoomMessage("bob", 2, 30, "后到"))
    assert log.add(RoomMessage("alice", 1, 10, "先到"))
    assert not log.add(RoomMessage("bob", 2, 99, "重复"))
    assert [item.text for item in log.items] == ["先到", "后到"]


def test_room_chat_stays_off_the_server(tmp_path: Path) -> None:
    asyncio.run(_room_flow(tmp_path))


async def _wait(session: RoomSession, pred, timeout: float = 12.0) -> None:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while loop.time() < deadline:
        if pred(session.view()):
            return
        await asyncio.sleep(0.05)
    raise AssertionError(session.view())


async def _room_flow(tmp_path: Path) -> None:
    store = ServerStore(tmp_path / "server.db")
    server = ChatServer(store)
    async with websockets.serve(server.handler, "127.0.0.1", 0, max_size=64 * 1024) as srv:
        uri = f"ws://127.0.0.1:{srv.sockets[0].getsockname()[1]}"
        engines = [
            ChatEngine.open(name, "password123", str(tmp_path / f"{name}.db"))
            for name in ("alice", "bob", "carol")
        ]
        sessions: list[RoomSession] = []
        try:
            for engine in engines:
                await engine.connect(uri)

                async def handler(msg, current=engine):
                    session = next(item for item in sessions if item.username == current.username)
                    await session.handle_server(msg)

                engine.on_room = handler
                sessions.append(RoomSession(engine.username, engine.request, lambda _view: None))
            alice, bob, carol = sessions
            await alice.create("ROOM01")
            await bob.join("ROOM01")
            await carol.join("ROOM01")
            await _wait(alice, lambda view: {"bob", "carol"} <= set(view["members"]))
            await _wait(bob, lambda view: all(item["state"] == "connected" for item in view["links"]))
            await _wait(carol, lambda view: all(item["state"] == "connected" for item in view["links"]))

            await alice.send_text("三端直连")
            await _wait(bob, lambda view: any(item["text"] == "三端直连" for item in view["messages"]))
            await _wait(carol, lambda view: any(item["text"] == "三端直连" for item in view["messages"]))

            raw = (tmp_path / "server.db").read_bytes()
            assert "三端直连".encode("utf-8") not in raw
            assert server.rooms["ROOM01"] == {"alice", "bob", "carol"}

            try:
                await engines[0].request(
                    {
                        "type": "room_signal",
                        "room": "ROOM01",
                        "to": "bob",
                        "kind": "ice",
                        "payload": {"text": "不该转发"},
                    },
                    "room_ok",
                )
                raise AssertionError("聊天内容不该走信令")
            except ProtocolError as exc:
                assert "聊天" in exc.message

            await _wait(alice, lambda view: any(isinstance(item.get("rtt_ms"), int) for item in view["links"]))

            await bob.mesh._restart("alice")
            await _wait(bob, lambda view: any(item["name"] == "alice" and item["state"] == "connected" for item in view["links"]))
            await bob.send_text("重连之后")
            await _wait(alice, lambda view: any(item["text"] == "重连之后" for item in view["messages"]))
        finally:
            for session in sessions:
                await session.mesh.close()
            for engine in engines:
                await engine.close()
