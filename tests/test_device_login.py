"""同一账号换一台电脑后，用原来的用户名和口令登录。"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
import websockets

from src.client import ChatEngine, restore_account_vault
from src.protocol import ProtocolError
from src.server import ChatServer
from src.store import ClientStore, ServerStore


def test_same_account_logs_in_on_another_computer(tmp_path: Path) -> None:
    asyncio.run(_same_account(tmp_path))


async def _same_account(tmp_path: Path) -> None:
    store = ServerStore(tmp_path / "server.db")
    server = ChatServer(store)
    async with websockets.serve(server.handler, "127.0.0.1", 0, max_size=64 * 1024) as srv:
        uri = f"ws://127.0.0.1:{srv.sockets[0].getsockname()[1]}"
        first = ChatEngine.open("tom", "password123", str(tmp_path / "first.db"))
        await first.connect(uri, intent="register")
        public = first.identity.ik_sign_pub
        await first.close()

        second_db = tmp_path / "second.db"
        await restore_account_vault(uri, "tom", "password123", str(second_db))
        second = ChatEngine.open("tom", "password123", str(second_db))
        assert second.identity.ik_sign_pub == public
        await second.connect(uri, intent="login")
        assert second.connected
        await second.close()

        with pytest.raises(ProtocolError, match="口令不对"):
            await restore_account_vault(uri, "tom", "wrong-password", str(tmp_path / "wrong.db"))
        assert not (tmp_path / "wrong.db").exists()


def test_old_account_needs_one_login_on_original_computer(tmp_path: Path) -> None:
    asyncio.run(_old_account(tmp_path))


async def _old_account(tmp_path: Path) -> None:
    store = ServerStore(tmp_path / "server.db")
    server = ChatServer(store)
    async with websockets.serve(server.handler, "127.0.0.1", 0, max_size=64 * 1024) as srv:
        uri = f"ws://127.0.0.1:{srv.sockets[0].getsockname()[1]}"
        first = ChatEngine.open("tom", "password123", str(tmp_path / "first.db"))
        await first.connect(uri, intent="register")
        await first.close()
        store.conn.execute("DELETE FROM identity_backups WHERE username='tom'")
        store.conn.commit()

        with pytest.raises(ProtocolError, match="原来的电脑"):
            await restore_account_vault(uri, "tom", "password123", str(tmp_path / "second.db"))

        again = ChatEngine.open("tom", "password123", str(tmp_path / "first.db"))
        await again.connect(uri, intent="login")
        await again.close()
        await restore_account_vault(uri, "tom", "password123", str(tmp_path / "second.db"))
        second = ChatEngine.open("tom", "password123", str(tmp_path / "second.db"))
        await second.connect(uri, intent="login")
        await second.close()
