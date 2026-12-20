"""会议室的 Full-Mesh 连接。

每个成员和其他成员各建一条 RTCPeerConnection 和一条 RTCDataChannel。
用户名较小的一方发起 Offer，避免双方同时报价。连接失败后重新报价并重连。
"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Awaitable, Callable
from typing import Any

from aiortc import RTCPeerConnection, RTCSessionDescription
from aiortc.sdp import candidate_from_sdp

from src.room.ice import rtc_configuration

SignalSend = Callable[[str, str, dict[str, Any]], Awaitable[None]]
DataHandler = Callable[[str, dict[str, Any]], None]
StateHandler = Callable[[], None]


class PeerLink:
    def __init__(self, peer: str) -> None:
        self.peer = peer
        self.pc: RTCPeerConnection | None = None
        self.channel: Any = None
        self.state = "connecting"
        self.rtt_ms: int | None = None
        self.pending_ice: list[dict[str, Any]] = []
        self.restarting = False


class RoomMesh:
    def __init__(
        self,
        username: str,
        send_signal: SignalSend,
        on_data: DataHandler,
        on_state: StateHandler,
    ) -> None:
        self.username = username
        self.send_signal = send_signal
        self.on_data = on_data
        self.on_state = on_state
        self.links: dict[str, PeerLink] = {}
        self._ping_task: asyncio.Task | None = None

    def snapshot(self) -> list[dict[str, Any]]:
        rows = []
        for peer, link in sorted(self.links.items()):
            rows.append({"name": peer, "state": link.state, "rtt_ms": link.rtt_ms})
        return rows

    async def sync_members(self, members: list[str]) -> None:
        wanted = {name for name in members if name and name != self.username}
        for peer in list(self.links):
            if peer not in wanted:
                await self.drop(peer)
        for peer in sorted(wanted):
            if peer not in self.links:
                await self.connect_peer(peer)
        if self._ping_task is None or self._ping_task.done():
            self._ping_task = asyncio.create_task(self._ping_loop())

    async def connect_peer(self, peer: str) -> None:
        link = self.links.get(peer) or PeerLink(peer)
        self.links[peer] = link
        link.state = "reconnecting" if link.restarting else "connecting"
        link.rtt_ms = None
        self.on_state()
        pc = RTCPeerConnection(rtc_configuration())
        link.pc = pc

        @pc.on("connectionstatechange")
        async def _connection_state() -> None:
            if link.pc is not pc:
                return
            state = pc.connectionState
            if state in {"failed", "closed"}:
                await self._restart(peer)
            elif state == "connected" and link.channel is not None and link.channel.readyState == "open":
                link.state = "connected"
                link.restarting = False
                self.on_state()

        @pc.on("iceconnectionstatechange")
        async def _ice_state() -> None:
            if link.pc is not pc:
                return
            if pc.iceConnectionState in {"failed", "disconnected"}:
                link.state = "reconnecting"
                self.on_state()
                if pc.iceConnectionState == "failed":
                    await self._restart(peer)

        @pc.on("icecandidate")
        async def _ice(candidate: Any) -> None:
            if link.pc is not pc or candidate is None:
                return
            await self.send_signal(
                peer,
                "ice",
                {
                    "candidate": candidate.candidate,
                    "sdpMid": candidate.sdpMid,
                    "sdpMLineIndex": candidate.sdpMLineIndex,
                },
            )

        @pc.on("datachannel")
        def _channel(channel: Any) -> None:
            self._bind_channel(link, channel)

        if self.username < peer:
            channel = pc.createDataChannel("room", ordered=True)
            self._bind_channel(link, channel)
            offer = await pc.createOffer()
            await pc.setLocalDescription(offer)
            await self._wait_gathered(pc)
            local = pc.localDescription
            if local is not None:
                await self.send_signal(peer, "offer", {"type": local.type, "sdp": local.sdp})

    async def handle_signal(self, sender: str, kind: str, payload: dict[str, Any]) -> None:
        link = self.links.get(sender)
        if link is None or link.pc is None:
            await self.connect_peer(sender)
            link = self.links[sender]
        pc = link.pc
        if pc is None:
            return
        if kind == "offer" and pc.remoteDescription is not None:
            await self.drop(sender)
            await self.connect_peer(sender)
            link = self.links[sender]
            pc = link.pc
            if pc is None:
                return
        if kind == "offer":
            await pc.setRemoteDescription(
                RTCSessionDescription(sdp=str(payload.get("sdp") or ""), type="offer")
            )
            await self._flush_ice(link)
            answer = await pc.createAnswer()
            await pc.setLocalDescription(answer)
            await self._wait_gathered(pc)
            local = pc.localDescription
            if local is not None:
                await self.send_signal(sender, "answer", {"type": local.type, "sdp": local.sdp})
            return
        if kind == "answer":
            await pc.setRemoteDescription(
                RTCSessionDescription(sdp=str(payload.get("sdp") or ""), type="answer")
            )
            await self._flush_ice(link)
            return
        if kind == "ice":
            if pc.remoteDescription is None:
                link.pending_ice.append(payload)
                return
            await self._add_ice(pc, payload)

    async def send(self, payload: dict[str, Any]) -> None:
        raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        for link in self.links.values():
            channel = link.channel
            if channel is None or channel.readyState != "open":
                continue
            try:
                channel.send(raw)
            except Exception:
                link.state = "reconnecting"
                self.on_state()

    async def close(self) -> None:
        task = self._ping_task
        self._ping_task = None
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        for peer in list(self.links):
            await self.drop(peer)

    async def drop(self, peer: str) -> None:
        link = self.links.pop(peer, None)
        if link is None:
            return
        pc = link.pc
        link.pc = None
        link.channel = None
        if pc is not None:
            await pc.close()
        self.on_state()

    def _bind_channel(self, link: PeerLink, channel: Any) -> None:
        link.channel = channel

        def _open() -> None:
            if link.channel is not channel:
                return
            link.state = "connected"
            link.restarting = False
            self.on_state()

        channel.on("open", _open)
        if getattr(channel, "readyState", "") == "open":
            _open()

        @channel.on("close")
        def _close() -> None:
            if link.channel is channel:
                link.state = "reconnecting"
                self.on_state()

        @channel.on("message")
        def _message(data: Any) -> None:
            if isinstance(data, (bytes, bytearray)):
                try:
                    data = bytes(data).decode("utf-8")
                except UnicodeDecodeError:
                    return
            if not isinstance(data, str):
                return
            try:
                payload = json.loads(data)
            except json.JSONDecodeError:
                return
            if isinstance(payload, dict):
                self._accept(link, payload)

    def _accept(self, link: PeerLink, payload: dict[str, Any]) -> None:
        kind = payload.get("t")
        if kind == "ping":
            channel = link.channel
            if channel is not None and channel.readyState == "open":
                channel.send(
                    json.dumps(
                        {"t": "pong", "sent": payload.get("sent")},
                        separators=(",", ":"),
                    )
                )
            return
        if kind == "pong":
            try:
                sent = float(payload.get("sent"))
            except (TypeError, ValueError):
                return
            link.rtt_ms = max(0, int((time.time() - sent) * 1000))
            self.on_state()
            return
        self.on_data(link.peer, payload)

    async def _restart(self, peer: str) -> None:
        link = self.links.get(peer)
        if link is None or link.restarting:
            return
        link.restarting = True
        link.state = "reconnecting"
        self.on_state()
        pc = link.pc
        link.pc = None
        link.channel = None
        if pc is not None:
            await pc.close()
        await asyncio.sleep(0.2)
        if peer in self.links:
            link.restarting = True
            await self.connect_peer(peer)

    async def _flush_ice(self, link: PeerLink) -> None:
        pc = link.pc
        if pc is None:
            return
        pending = list(link.pending_ice)
        link.pending_ice.clear()
        for item in pending:
            await self._add_ice(pc, item)

    async def _add_ice(self, pc: RTCPeerConnection, payload: dict[str, Any]) -> None:
        raw = str(payload.get("candidate") or "")
        if not raw:
            return
        if not raw.startswith("candidate:"):
            raw = "candidate:" + raw
        candidate = candidate_from_sdp(raw)
        candidate.sdpMid = payload.get("sdpMid")
        candidate.sdpMLineIndex = payload.get("sdpMLineIndex")
        await pc.addIceCandidate(candidate)

    async def _wait_gathered(self, pc: RTCPeerConnection) -> None:
        if pc.iceGatheringState == "complete":
            return
        done = asyncio.get_running_loop().create_future()

        @pc.on("icegatheringstatechange")
        def _gathered() -> None:
            if pc.iceGatheringState == "complete" and not done.done():
                done.set_result(None)

        try:
            await asyncio.wait_for(done, timeout=2.5)
        except TimeoutError:
            return

    async def _ping_loop(self) -> None:
        try:
            while self.links:
                await self.send({"t": "ping", "sent": time.time()})
                await asyncio.sleep(1.0)
        except asyncio.CancelledError:
            return
