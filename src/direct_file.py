"""文件的用户直连。

文件钥匙仍只放在棘轮信封里。双方交换公网映射后互相打洞，
能连上就直接传密文分片，不再经过服务器。连不上时由调用方改走原来的转发。
跨网的 UDP 分片按链路能过的大小切开，避免大包在公网上被丢掉。
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import ipaddress
import os
import socket
import struct
import time
from collections.abc import Awaitable, Callable

from src.direct_call import local_ipv4, parse_candidate, parse_stun_mapped, stun_request, STUN_SERVERS

FILE_MAGIC = b"ECF1"
PUNCH_MAGIC = b"EFP1"
DATA_MAGIC = b"EFD2"
ACK_MAGIC = b"EFA1"
HELLO_MAGIC = b"EFH1"
TOKEN_LEN = 16
CONNECT_WAIT = 2.5
STALL_WAIT = 30.0
UDP_WAIT = 2.0
TCP_WAIT = 0.35
FRAG_PAYLOAD = 1000
FRAG_WINDOW = 48
CHUNK_LIMIT = 8 * 1024 * 1024 + 64
DATA_HEADER = 4 + 16 + 8

ChunkReader = Callable[[int], bytes]
ChunkWriter = Callable[[int, bytes], Awaitable[None] | None]


def file_token(key: bytes, file_id: bytes) -> bytes:
    return hmac.new(key, b"tomchat-file" + file_id, hashlib.sha256).digest()[:TOKEN_LEN]


def clean_direct(value: object) -> dict | None:
    if not isinstance(value, dict):
        return None
    token = str(value.get("token") or "")
    if len(token) != TOKEN_LEN * 2:
        return None
    try:
        bytes.fromhex(token)
    except ValueError:
        return None
    tcp = _clean_candidates(value.get("tcp"))
    udp = _clean_candidates(value.get("udp"))
    if not tcp and not udp:
        return None
    return {"token": token, "tcp": tcp, "udp": udp}


def clean_peer_candidates(value: object) -> list[str]:
    return _clean_candidates(value)


def _clean_candidates(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    found: list[str] = []
    for item in value[:12]:
        if not isinstance(item, str):
            continue
        parsed = parse_candidate(item)
        if parsed is None:
            continue
        token = f"{parsed[0]}:{parsed[1]}"
        if token not in found:
            found.append(token)
    return found


def local_networks() -> list[ipaddress.IPv4Network]:
    networks: list[ipaddress.IPv4Network] = []
    for ip in local_ipv4():
        if ip.startswith("127."):
            continue
        try:
            networks.append(ipaddress.IPv4Network(f"{ip}/24", strict=False))
        except ValueError:
            continue
    return networks


def tcp_worth_trying(host: str) -> bool:
    """同一台机器和同一局域网才先试 TCP。外网的内网地址连过去只会空等。"""
    if host.startswith("127."):
        return True
    try:
        address = ipaddress.IPv4Address(host)
    except ValueError:
        return False
    if address.is_private or address.is_link_local:
        return any(address in network for network in local_networks())
    return True


def _tune(sock: socket.socket) -> None:
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1024 * 1024)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 1024 * 1024)
    except OSError:
        pass


def _fragments(blob: bytes) -> list[bytes]:
    if not blob:
        return [b""]
    return [blob[offset : offset + FRAG_PAYLOAD] for offset in range(0, len(blob), FRAG_PAYLOAD)]


class DirectFileOffer:
    """发送方同时听 TCP、并用 UDP 打洞。每个收件人各自拉完整份密文。"""

    def __init__(self, file_id: bytes, key: bytes, chunks: int, read_chunk: ChunkReader) -> None:
        self.file_id = file_id
        self.key = key
        self.chunks = chunks
        self.read_chunk = read_chunk
        self.token = file_token(key, file_id)
        self.completed = 0
        self.active = 0
        self._server: asyncio.AbstractServer | None = None
        self._udp: socket.socket | None = None
        self._udp_peer: tuple[str, int] | None = None
        self._udp_targets: list[tuple[str, int]] = []
        self._stun_tid = b""
        self._closed = False
        self._serving_udp = False
        self._udp_mapped = ""
        self.tcp_port = 0
        self.udp_port = 0
        self._progress_at = time.monotonic()
        self.on_mapped: Callable[[str], None] | None = None
        self._cache: dict[int, bytes] = {}

    def info(self) -> dict:
        tcp = [f"{ip}:{self.tcp_port}" for ip in local_ipv4()] if self.tcp_port else []
        udp = [f"{ip}:{self.udp_port}" for ip in local_ipv4()] if self.udp_port else []
        if self._udp_mapped and self._udp_mapped not in udp:
            udp.append(self._udp_mapped)
        return {"token": self.token.hex(), "tcp": tcp, "udp": udp}

    def add_peer(self, candidates: list[str]) -> None:
        for item in candidates:
            parsed = parse_candidate(item)
            if parsed is not None and parsed not in self._udp_targets:
                self._udp_targets.append(parsed)
        self._punch()

    async def start(self) -> None:
        self._server = await asyncio.start_server(self._on_tcp, "0.0.0.0", 0)
        sock = self._server.sockets[0]
        self.tcp_port = int(sock.getsockname()[1])
        udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        udp.bind(("0.0.0.0", 0))
        udp.setblocking(False)
        _tune(udp)
        self._udp = udp
        self.udp_port = int(udp.getsockname()[1])
        self._begin_stun()

    async def wait_for(self, recipients: int, grace: float = CONNECT_WAIT) -> bool:
        deadline = time.monotonic() + grace
        while not self._closed:
            self._drain_udp()
            if self.completed >= recipients:
                return True
            now = time.monotonic()
            if self.active <= 0 and now >= deadline:
                return self.completed >= recipients
            if self.active > 0 and now - self._progress_at >= STALL_WAIT:
                return False
            await asyncio.sleep(0.01)
        return self.completed >= recipients

    async def close(self) -> None:
        self._closed = True
        server = self._server
        self._server = None
        if server is not None:
            server.close()
            await server.wait_closed()
        if self._udp is not None:
            try:
                self._udp.close()
            except OSError:
                pass
            self._udp = None

    def _begin_stun(self) -> None:
        if self._udp is None or os.environ.get("TOMCHAT_DISABLE_STUN") == "1":
            return
        self._stun_tid = os.urandom(12)
        packet = stun_request(self._stun_tid)
        for host, port in STUN_SERVERS:
            try:
                self._udp.sendto(packet, (host, port))
            except OSError:
                continue

    def _punch_packet(self) -> bytes:
        mac = hmac.new(self.key, PUNCH_MAGIC + self.file_id, hashlib.sha256).digest()[:16]
        return PUNCH_MAGIC + self.file_id + mac

    def _punch(self) -> None:
        sock = self._udp
        if sock is None:
            return
        packet = self._punch_packet()
        for target in list(self._udp_targets):
            try:
                sock.sendto(packet, target)
            except OSError:
                continue

    def _drain_udp(self) -> None:
        sock = self._udp
        if sock is None or self._serving_udp:
            return
        while True:
            try:
                data, addr = sock.recvfrom(2048)
            except BlockingIOError:
                break
            except OSError:
                return
            if self._stun_tid:
                mapped = parse_stun_mapped(data, self._stun_tid)
                if mapped:
                    self._udp_mapped = mapped
                    self._stun_tid = b""
                    callback = self.on_mapped
                    if callback is not None:
                        callback(mapped)
                    continue
            if data.startswith(PUNCH_MAGIC) and len(data) == 4 + 16 + 16:
                mac = data[20:]
                expect = hmac.new(self.key, PUNCH_MAGIC + self.file_id, hashlib.sha256).digest()[:16]
                if data[4:20] == self.file_id and hmac.compare_digest(mac, expect):
                    self._udp_peer = (addr[0], int(addr[1]))
                    try:
                        sock.sendto(self._punch_packet(), self._udp_peer)
                    except OSError:
                        pass
                continue
            if data.startswith(HELLO_MAGIC) and len(data) == 4 + 16 + TOKEN_LEN:
                if data[4:20] == self.file_id and hmac.compare_digest(data[20:], self.token):
                    self._udp_peer = (addr[0], int(addr[1]))
                    asyncio.get_running_loop().create_task(self._serve_udp(self._udp_peer))
        self._punch()

    async def _on_tcp(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.active += 1
        try:
            hello = await asyncio.wait_for(reader.readexactly(4 + 16 + TOKEN_LEN), timeout=4)
            if (
                not hello.startswith(FILE_MAGIC)
                or hello[4:20] != self.file_id
                or not hmac.compare_digest(hello[20:], self.token)
            ):
                return
            sock = writer.get_extra_info("socket")
            if sock is not None:
                try:
                    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 1024 * 1024)
                except OSError:
                    pass
            for index in range(self.chunks):
                blob = await asyncio.to_thread(self.read_chunk, index)
                writer.write(struct.pack("!II", index, len(blob)) + blob)
                await writer.drain()
                self._progress_at = time.monotonic()
            writer.write(struct.pack("!II", 0xFFFFFFFF, 0))
            await writer.drain()
            self.completed += 1
        except Exception:
            return
        finally:
            self.active = max(0, self.active - 1)
            writer.close()
            try:
                await writer.wait_closed()
            except Exception:
                pass

    def _chunk(self, index: int) -> bytes:
        cached = self._cache.get(index)
        if cached is None:
            cached = self.read_chunk(index)
            self._cache[index] = cached
        return cached

    async def _serve_udp(self, peer: tuple[str, int]) -> None:
        sock = self._udp
        if sock is None or self._closed:
            return
        self.active += 1
        self._serving_udp = True
        try:
            acked: set[int] = set()
            pending = list(range(self.chunks))
            offset = {index: 0 for index in pending}
            cursor = 0
            last_send = 0.0
            last_ack = time.monotonic()
            deadline = time.monotonic() + max(30.0, self.chunks * 0.2)
            while pending and time.monotonic() < deadline and not self._closed:
                before = len(acked)
                self._collect_acks(acked)
                if len(acked) != before:
                    last_ack = time.monotonic()
                pending = [index for index in pending if index not in acked]
                if not pending:
                    break
                now = time.monotonic()
                if now - last_ack >= 0.08:
                    for index in pending:
                        offset[index] = 0
                    last_ack = now
                if now - last_send >= 0.002:
                    sent = 0
                    idle = 0
                    while sent < FRAG_WINDOW and pending and idle < len(pending):
                        index = pending[cursor % len(pending)]
                        parts = _fragments(await asyncio.to_thread(self._chunk, index))
                        frag = offset.get(index, 0)
                        if frag >= len(parts):
                            cursor += 1
                            idle += 1
                            continue
                        idle = 0
                        piece = parts[frag]
                        packet = (
                            DATA_MAGIC
                            + self.file_id
                            + struct.pack("!IHH", index, frag, len(parts))
                            + piece
                        )
                        try:
                            sock.sendto(packet, peer)
                        except OSError:
                            return
                        offset[index] = frag + 1
                        sent += 1
                        self._progress_at = time.monotonic()
                    last_send = now
                await asyncio.sleep(0.001)
            if not pending:
                self.completed += 1
        finally:
            self._serving_udp = False
            self.active = max(0, self.active - 1)
            self._udp_peer = None

    def _collect_acks(self, acked: set[int]) -> None:
        sock = self._udp
        if sock is None:
            return
        while True:
            try:
                data, _addr = sock.recvfrom(2048)
            except BlockingIOError:
                return
            except OSError:
                return
            if data.startswith(ACK_MAGIC) and len(data) == 4 + 16 + 4 and data[4:20] == self.file_id:
                acked.add(struct.unpack("!I", data[20:24])[0])
                self._progress_at = time.monotonic()


class DirectFilePull:
    """接收方先把自己的地址告诉发送方，再和对方互相打洞。"""

    def __init__(self, direct: dict, file_id: bytes, key: bytes, chunks: int, write_chunk: ChunkWriter) -> None:
        self.direct = dict(direct)
        self.file_id = file_id
        self.key = key
        self.chunks = chunks
        self.write_chunk = write_chunk
        self.token = bytes.fromhex(str(direct["token"]))
        self.sock: socket.socket | None = None
        self.mapped = ""
        self._stun_tid = b""
        self.on_mapped: Callable[[str], None] | None = None

    def candidates(self) -> list[str]:
        if self.sock is None:
            return []
        port = int(self.sock.getsockname()[1])
        found = [f"{ip}:{port}" for ip in local_ipv4()]
        if self.mapped and self.mapped not in found:
            found.append(self.mapped)
        return found

    def update_sender(self, direct: dict) -> None:
        cleaned = clean_direct(direct)
        if cleaned is None:
            return
        self.direct = cleaned

    async def start(self) -> None:
        if file_token(self.key, self.file_id) != self.token:
            raise OSError("直连校验失败")
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.bind(("0.0.0.0", 0))
        sock.setblocking(False)
        _tune(sock)
        self.sock = sock
        if os.environ.get("TOMCHAT_DISABLE_STUN") != "1":
            self._stun_tid = os.urandom(12)
            packet = stun_request(self._stun_tid)
            for host, port in STUN_SERVERS:
                try:
                    sock.sendto(packet, (host, port))
                except OSError:
                    continue

    async def run(self) -> None:
        tcp_error: Exception | None = None
        for candidate in self.direct.get("tcp") or []:
            parsed = parse_candidate(candidate)
            if parsed is None or not tcp_worth_trying(parsed[0]):
                continue
            try:
                await asyncio.wait_for(
                    _receive_tcp(parsed, self.file_id, self.token, self.chunks, self.write_chunk),
                    timeout=max(30.0, self.chunks * 0.05),
                )
                return
            except Exception as exc:
                tcp_error = exc
                continue
        try:
            await self._receive_udp()
        except Exception as exc:
            if tcp_error is not None:
                raise tcp_error from exc
            raise

    def close(self) -> None:
        sock = self.sock
        self.sock = None
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass

    def _targets(self) -> list[tuple[str, int]]:
        targets: list[tuple[str, int]] = []
        for item in self.direct.get("udp") or []:
            parsed = parse_candidate(item)
            if parsed is not None and parsed not in targets:
                targets.append(parsed)
        return targets

    def _take_stun(self, data: bytes) -> bool:
        if not self._stun_tid:
            return False
        mapped = parse_stun_mapped(data, self._stun_tid)
        if not mapped:
            return False
        self.mapped = mapped
        self._stun_tid = b""
        callback = self.on_mapped
        if callback is not None:
            callback(mapped)
        return True

    async def _receive_udp(self) -> None:
        sock = self.sock
        if sock is None:
            raise OSError("没有直连地址")
        punch = PUNCH_MAGIC + self.file_id + hmac.new(self.key, PUNCH_MAGIC + self.file_id, hashlib.sha256).digest()[:16]
        hello = HELLO_MAGIC + self.file_id + self.token
        peer: tuple[str, int] | None = None
        deadline = time.monotonic() + UDP_WAIT
        while peer is None and time.monotonic() < deadline:
            targets = self._targets()
            if not targets:
                await asyncio.sleep(0.02)
                continue
            for target in targets:
                try:
                    sock.sendto(punch, target)
                    sock.sendto(hello, target)
                except OSError:
                    continue
            try:
                data, addr = sock.recvfrom(2048)
            except BlockingIOError:
                await asyncio.sleep(0.01)
                continue
            if self._take_stun(data):
                continue
            if data.startswith(PUNCH_MAGIC) and len(data) >= 20 and data[4:20] == self.file_id:
                peer = (addr[0], int(addr[1]))
                sock.sendto(hello, peer)
            elif data.startswith(DATA_MAGIC) and len(data) >= DATA_HEADER and data[4:20] == self.file_id:
                peer = (addr[0], int(addr[1]))
                await self._finish_udp(peer, data)
                return
        if peer is None:
            raise OSError("直连没有打通")
        await self._finish_udp(peer, b"")

    async def _finish_udp(self, peer: tuple[str, int], first: bytes) -> None:
        sock = self.sock
        if sock is None:
            raise OSError("直连没有打通")
        hello = HELLO_MAGIC + self.file_id + self.token
        parts: dict[int, dict[int, bytes]] = {}
        need: dict[int, int] = {}
        done: set[int] = set()
        end = time.monotonic() + max(30.0, self.chunks * 0.2)
        pending_first = first

        async def accept(data: bytes) -> None:
            if not data.startswith(DATA_MAGIC) or data[4:20] != self.file_id or len(data) < DATA_HEADER:
                return
            index, frag, count = struct.unpack("!IHH", data[20:28])
            if index >= self.chunks or count < 1 or frag >= count or index in done:
                if index < self.chunks and index in done:
                    sock.sendto(ACK_MAGIC + self.file_id + struct.pack("!I", index), peer)
                return
            piece = data[DATA_HEADER:]
            if len(piece) > FRAG_PAYLOAD:
                raise OSError("直连分片无效")
            bucket = parts.setdefault(index, {})
            bucket[frag] = piece
            need[index] = count
            if len(bucket) < count:
                return
            blob = b"".join(bucket[item] for item in range(count))
            if not blob or len(blob) > CHUNK_LIMIT:
                raise OSError("直连分片无效")
            result = self.write_chunk(index, blob)
            if asyncio.iscoroutine(result):
                await result
            done.add(index)
            parts.pop(index, None)
            sock.sendto(ACK_MAGIC + self.file_id + struct.pack("!I", index), peer)

        if pending_first:
            await accept(pending_first)
        while len(done) < self.chunks and time.monotonic() < end:
            try:
                sock.sendto(hello, peer)
            except OSError:
                pass
            drained = 0
            while drained < 64:
                try:
                    data, _addr = sock.recvfrom(DATA_HEADER + FRAG_PAYLOAD + 32)
                except BlockingIOError:
                    break
                drained += 1
                if self._take_stun(data):
                    continue
                await accept(data)
            if drained == 0:
                await asyncio.sleep(0.001)
        if len(done) != self.chunks:
            raise OSError("直连文件不完整")


async def receive_direct(
    direct: dict,
    file_id: bytes,
    key: bytes,
    chunks: int,
    write_chunk: ChunkWriter,
) -> None:
    pull = DirectFilePull(direct, file_id, key, chunks, write_chunk)
    await pull.start()
    try:
        await pull.run()
    finally:
        pull.close()


async def _receive_tcp(
    target: tuple[str, int],
    file_id: bytes,
    token: bytes,
    chunks: int,
    write_chunk: ChunkWriter,
) -> None:
    reader, writer = await asyncio.wait_for(asyncio.open_connection(target[0], target[1]), timeout=TCP_WAIT)
    try:
        writer.write(FILE_MAGIC + file_id + token)
        await writer.drain()
        seen = 0
        while seen < chunks:
            header = await reader.readexactly(8)
            index, length = struct.unpack("!II", header)
            if index == 0xFFFFFFFF:
                break
            if index >= chunks or length <= 0 or length > CHUNK_LIMIT:
                raise OSError("直连分片无效")
            blob = await reader.readexactly(length)
            result = write_chunk(index, blob)
            if asyncio.iscoroutine(result):
                await result
            seen += 1
        if seen != chunks:
            raise OSError("直连文件不完整")
    finally:
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass
