"""文件的用户直连。

文件钥匙仍只放在棘轮信封里。双方交换公网映射后互相打洞，
密文分片只通过 TCP 或 UDP 直传，连不上时通知调用方重试，不经聊天服务器。
跨网的 UDP 分片按链路能过的大小切开，避免大包在公网上被丢掉。
"""

from __future__ import annotations

import asyncio
import errno
import hashlib
import hmac
import ipaddress
import os
import socket
import struct
import time
from collections import deque
from collections.abc import Awaitable, Callable

from src.netif import bind_physical, global_ipv6
from src.direct_call import local_ipv4, parse_candidate, parse_stun_mapped, stun_request, STUN_SERVERS

FILE_MAGIC = b"ECF1"
FILE_MAGIC_V2 = b"ECF2"
TCP_READY = b"EFR2"
TCP_ACK = b"EFA2"
TCP_BATCH = 768 * 1024
PUNCH_MAGIC = b"EFP1"
DATA_MAGIC = b"EFD3"
STATUS_MAGIC = b"EFS2"
HELLO_MAGIC = b"EFH1"
UDP_FIN = b"EFF1"
TOKEN_LEN = 16
# 对方的地址要经服务器转一圈才到，隧道慢的时候一两秒不够。
CONNECT_WAIT = 6.0
STALL_WAIT = 15.0
UDP_WAIT = 6.0
TCP_WAIT = 0.35
TCP_BUFFER = 4 * 1024 * 1024
# 公网 IPv6 的往返比局域网长，握手多给一点时间。
TCP_V6_WAIT = 1.0
# 1200 字节的分片加上头仍小于 1280，走 VPN、PPPoE 也不会被拆包丢掉。
FRAG_PAYLOAD = 1200
CHUNK_LIMIT = 8 * 1024 * 1024 + 64
DATA_HEADER = 4 + 16 + 4 + 2 + 2 + 4
STATUS_HEADER = 4 + 16 + 4 + 4 + 4 + 2
STATUS_BUDGET = 1200
START_RATE = 4 * 1024 * 1024
MIN_RATE = 256 * 1024
MAX_RATE = 400 * 1024 * 1024
MAX_WINDOW_BYTES = 32 * 1024 * 1024

ChunkReader = Callable[[int], bytes]
BatchWriter = Callable[[list[tuple[int, bytes]]], Awaitable[None]]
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
    result = {"token": token, "tcp": tcp, "udp": udp}
    if value.get("tcp_ack") is True:
        result["tcp_ack"] = True
    return result


def clean_peer_candidates(value: object) -> list[str]:
    return _clean_candidates(value)


def parse_any_candidate(token: str) -> tuple[str, int] | None:
    """IPv4 写成 a.b.c.d:port，IPv6 写成 [addr]:port。"""
    if not token.startswith("["):
        parsed = parse_candidate(token) if len(token) <= 21 and token.isascii() else None
        if parsed is None:
            return None
        try:
            ip = ipaddress.IPv4Address(parsed[0])
        except ValueError:
            return None
        if ip.is_multicast or ip.is_unspecified or ip.is_reserved:
            return None
        return str(ip), parsed[1]
    host, sep, port_text = token[1:].partition("]:")
    if not sep or len(port_text) > 5 or not port_text.isascii() or not port_text.isdigit():
        return None
    try:
        address = ipaddress.IPv6Address(host)
    except ValueError:
        return None
    port = int(port_text)
    if not address.is_global or not 1 <= port <= 65535:
        return None
    return str(address), port


def format_candidate(host: str, port: int) -> str:
    return f"[{host}]:{port}" if ":" in host else f"{host}:{port}"


def _clean_candidates(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    found: list[str] = []
    for item in value[:16]:
        if not isinstance(item, str):
            continue
        parsed = parse_any_candidate(item)
        if parsed is None:
            continue
        token = format_candidate(*parsed)
        if token not in found:
            found.append(token)
    return found


async def _send_stun(sock: socket.socket, tid: bytes) -> None:
    # 即使是非阻塞套接字，sendto(hostname) 也会在事件循环里同步查 DNS。
    packet = stun_request(tid)

    async def probe(host: str, port: int) -> None:
        try:
            addresses = await asyncio.get_running_loop().getaddrinfo(
                host, port, family=socket.AF_INET, type=socket.SOCK_DGRAM
            )
            if addresses and sock.fileno() >= 0:
                sock.sendto(packet, addresses[0][4])
        except OSError:
            pass

    await asyncio.gather(*(probe(host, port) for host, port in STUN_SERVERS))


def _udp_socket() -> socket.socket:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        bind_physical(sock)
        sock.bind(("0.0.0.0", 0))
        sock.setblocking(False)
        _tune(sock)
        return sock
    except OSError:
        sock.close()
        raise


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


def _now_ms() -> int:
    return int(time.monotonic() * 1000) & 0xFFFFFFFF


def pack_status(
    file_id: bytes,
    base: int,
    highest: int,
    echo: int,
    entries: list[tuple[int, int, bytes]],
) -> bytes:
    """收方的回执：base 之前全收齐；之后列出已收齐（count=0）或收了一部分的分片位图。"""
    body = bytearray()
    used = 0
    for index, count, bitmap in entries:
        item = struct.pack("!IH", index, count) + (bitmap if count else b"")
        if STATUS_HEADER + len(body) + len(item) > STATUS_BUDGET:
            break
        body += item
        used += 1
    return (
        STATUS_MAGIC
        + file_id
        + struct.pack("!IIIH", base, highest, echo, used)
        + bytes(body)
    )


def unpack_status(data: bytes, file_id: bytes):
    if not data.startswith(STATUS_MAGIC) or len(data) < STATUS_HEADER or data[4:20] != file_id:
        return None
    base, highest, echo, count = struct.unpack("!IIIH", data[20:STATUS_HEADER])
    pos = STATUS_HEADER
    entries: list[tuple[int, int, bytes]] = []
    for _ in range(count):
        if pos + 6 > len(data):
            return None
        index, frags = struct.unpack("!IH", data[pos : pos + 6])
        pos += 6
        size = (frags + 7) // 8 if frags else 0
        if pos + size > len(data):
            return None
        entries.append((index, frags, data[pos : pos + size]))
        pos += size
    return base, highest, echo, entries


def _bitmap(have: dict[int, bytes], count: int) -> bytes:
    bits = bytearray((count + 7) // 8)
    for frag in have:
        if 0 <= frag < count:
            bits[frag >> 3] |= 1 << (frag & 7)
    return bytes(bits)


def _bit(bitmap: bytes, frag: int) -> bool:
    byte = frag >> 3
    return byte < len(bitmap) and bool(bitmap[byte] & (1 << (frag & 7)))


class _Outgoing:
    __slots__ = ("parts", "acked", "last_sent", "waiting", "size")

    def __init__(self, parts: list[bytes]) -> None:
        self.parts = parts
        self.acked: set[int] = set()
        self.last_sent = 0.0
        self.waiting = 0
        self.size = sum(len(part) for part in parts)

    @property
    def queued(self) -> bool:
        return self.waiting > 0


class UdpSender:
    """按分片确认、按速率发包的 UDP 发送端。

    收方每十几毫秒回一个位图，发方只补发真正缺的分片；
    没丢包就逐步提速，丢包就降速，不会把对方的网络灌爆。
    """

    def __init__(
        self,
        sock: socket.socket,
        peer: tuple[str, int],
        file_id: bytes,
        chunks: int,
        read_chunk: ChunkReader,
        on_progress: Callable[[], None] | None = None,
    ) -> None:
        self.sock = sock
        self.peer = peer
        self.file_id = file_id
        self.chunks = chunks
        self.read_chunk = read_chunk
        self.on_progress = on_progress
        self.done: set[int] = set()
        self.base = 0
        self.next_new = 0
        self.inflight: dict[int, _Outgoing] = {}
        self.queue: deque[tuple[int, int]] = deque()
        self.rate = float(START_RATE)
        self.tokens = 0.0
        self.srtt = 0.08
        self.last_echo = None
        self.last_progress = time.monotonic()
        self.inflight_bytes = 0
        # 按实际送达速率定速：随机丢包不降速，只有送达跟不上发送才收。
        self.startup = True
        self.flat_rounds = 0
        self.round_start = time.monotonic()
        self.round_acked = 0
        self.round_sent = 0
        self.round_resent = 0
        self.samples: deque[tuple[float, float]] = deque()
        self.best = 0.0
        self.last_probe = 0.0

    def _window_bytes(self) -> int:
        wanted = int(self.rate * max(self.srtt, 0.02) * 2.5)
        return max(512 * 1024, min(MAX_WINDOW_BYTES, wanted))

    async def _load_more(self) -> None:
        while self.next_new < self.chunks and self.inflight_bytes < self._window_bytes():
            index = self.next_new
            self.next_new += 1
            if index in self.done:
                continue
            read = asyncio.create_task(asyncio.to_thread(self.read_chunk, index))
            try:
                blob = await asyncio.shield(read)
            except asyncio.CancelledError:
                await asyncio.gather(read, return_exceptions=True)
                raise
            item = _Outgoing(_fragments(blob))
            self.inflight[index] = item
            self.inflight_bytes += item.size
            self._enqueue(index, range(len(item.parts)))

    def _enqueue(self, index: int, frags) -> None:
        item = self.inflight.get(index)
        if item is None:
            return
        resend = item.last_sent > 0
        for frag in frags:
            if frag not in item.acked:
                self.queue.append((index, frag))
                item.waiting += 1
                if resend:
                    self.round_resent += 1

    def _finish_chunk(self, index: int) -> None:
        if index in self.done:
            return
        self.done.add(index)
        item = self.inflight.pop(index, None)
        if item is not None:
            self.inflight_bytes -= item.size
            self.round_acked += item.size - sum(len(item.parts[f]) for f in item.acked)
        while self.base in self.done:
            self.base += 1
        self.last_progress = time.monotonic()
        if self.on_progress is not None:
            self.on_progress()

    def _end_round(self, now: float) -> None:
        span = now - self.round_start
        if span < max(self.srtt, 0.03):
            return
        delivered = self.round_acked / span
        self.samples.append((now, delivered))
        while self.samples and now - self.samples[0][0] > 2.0:
            self.samples.popleft()
        previous = self.best
        self.best = max(rate for _t, rate in self.samples)
        if self.startup:
            if self.best > previous * 1.25:
                self.flat_rounds = 0
            else:
                self.flat_rounds += 1
                if self.flat_rounds >= 3:
                    self.startup = False
        gain = 2.0 if self.startup else 1.25
        target = max(MIN_RATE, self.best * gain)
        if self.startup:
            target = max(target, self.rate * 1.5)
        heavy = self.round_sent and self.round_resent > self.round_sent * 0.3
        if heavy:
            target = min(target, self.rate * 0.8)
        self.rate = min(MAX_RATE, max(MIN_RATE, target))
        self.round_start = now
        self.round_acked = 0
        self.round_sent = 0
        self.round_resent = 0

    def _on_status(self, status, now: float) -> None:
        base, highest, echo, entries = status
        # 空闲时的周期回执重复上次时间戳，不能将空闲时间反复计入 RTT。
        if echo and echo != self.last_echo:
            self.last_echo = echo
            sample = ((_now_ms() - echo) & 0xFFFFFFFF) / 1000.0
            if 0 < sample < 5:
                self.srtt = self.srtt * 0.85 + sample * 0.15
        for index in [item for item in self.inflight if item < base]:
            self._finish_chunk(index)
        last_listed = base - 1
        listed: set[int] = set()
        resend_after = self.srtt * 1.5 + 0.01
        for index, count, bitmap in entries:
            last_listed = max(last_listed, index)
            listed.add(index)
            if count == 0:
                if index in self.inflight:
                    self._finish_chunk(index)
                continue
            item = self.inflight.get(index)
            if item is None:
                continue
            for frag in range(min(count, len(item.parts))):
                if frag not in item.acked and _bit(bitmap, frag):
                    item.acked.add(frag)
                    self.round_acked += len(item.parts[frag])
                    self.last_progress = now
            if not item.queued and now - item.last_sent > resend_after:
                missing = [f for f in range(len(item.parts)) if f not in item.acked]
                if missing:
                    self._enqueue(index, missing)
        horizon = min(last_listed, highest)
        for index, item in self.inflight.items():
            if index > horizon or index in listed or item.queued:
                continue
            if now - item.last_sent > resend_after:
                self._enqueue(index, range(len(item.parts)))
        self._end_round(now)

    def _drain(self, now: float) -> None:
        while True:
            try:
                data, addr = self.sock.recvfrom(2048)
            except (BlockingIOError, InterruptedError):
                return
            except OSError:
                return
            if (addr[0], int(addr[1])) != self.peer:
                continue
            status = unpack_status(data, self.file_id)
            if status is not None:
                self._on_status(status, now)

    def _timeouts(self, now: float) -> None:
        limit = min(2.0, max(0.25, self.srtt * 4))
        # 整块（尤其最后一块）全丢时，收端会持续回相同位图，不能当作进展。
        if now - self.last_progress < limit or now - self.last_probe < limit:
            return
        self.last_probe = now
        self.rate = max(MIN_RATE, self.rate * 0.5)
        for index, item in self.inflight.items():
            if not item.queued and now - item.last_sent > limit:
                self._enqueue(index, range(len(item.parts)))

    def _send(self, now: float, elapsed: float) -> int:
        self.tokens = min(self.tokens + self.rate * elapsed, max(64 * 1024, self.rate * 0.004))
        sent = 0
        stamp = _now_ms()
        while self.queue and self.tokens > 0 and sent < 128:
            index, frag = self.queue.popleft()
            item = self.inflight.get(index)
            if item is None:
                continue
            item.waiting = max(0, item.waiting - 1)
            if frag in item.acked or frag >= len(item.parts):
                continue
            packet = (
                DATA_MAGIC
                + self.file_id
                + struct.pack("!IHHI", index, frag, len(item.parts), stamp)
                + item.parts[frag]
            )
            try:
                self.sock.sendto(packet, self.peer)
            except OSError as exc:
                if not isinstance(exc, (BlockingIOError, InterruptedError)) and exc.errno not in (errno.ENOBUFS, 10055):
                    raise
                self.queue.appendleft((index, frag))
                item.waiting += 1
                break
            item.last_sent = now
            self.tokens -= len(packet)
            sent += 1
        self.round_sent += sent
        return sent

    async def run(self) -> bool:
        last = time.monotonic()
        while len(self.done) < self.chunks:
            now = time.monotonic()
            if now - self.last_progress > STALL_WAIT:
                return False
            self._drain(now)
            await self._load_more()
            self._timeouts(now)
            sent = self._send(now, now - last)
            last = now
            await asyncio.sleep(0 if sent else 0.001)
        try:
            self.sock.sendto(UDP_FIN + self.file_id, self.peer)
        except OSError:
            pass
        return True


class UdpReceiver:
    """收方：拼分片、回位图、按顺序交给写盘任务。"""

    def __init__(
        self,
        sock: socket.socket,
        peer: tuple[str, int],
        file_id: bytes,
        token: bytes,
        chunks: int,
        write_chunk: ChunkWriter,
        take_other: Callable[[bytes], bool] | None = None,
        finalize: Callable[[], None] | None = None,
    ) -> None:
        self.sock = sock
        self.peer = peer
        self.file_id = file_id
        self.hello = HELLO_MAGIC + file_id + token
        self.chunks = chunks
        self.write_chunk = write_chunk
        self.take_other = take_other
        self.finalize = finalize
        self.parts: dict[int, dict[int, bytes]] = {}
        self.counts: dict[int, int] = {}
        self.done: set[int] = set()
        self.base = 0
        self.highest = 0
        self.echo = 0
        self.dirty = False
        self.last_status = 0.0
        self.last_data = time.monotonic()
        self.got_data = False
        self.writes: asyncio.Queue = asyncio.Queue()
        self.pending_bytes = 0
        self.write_error: BaseException | None = None

    async def _writer(self) -> None:
        while True:
            item = await self.writes.get()
            if item is None:
                return
            index, blob = item
            try:
                result = self.write_chunk(index, blob)
                if asyncio.iscoroutine(result):
                    await result
                self.pending_bytes -= len(blob)
            except BaseException as exc:
                self.write_error = exc
                return

    def accept(self, data: bytes) -> None:
        if not data.startswith(DATA_MAGIC) or len(data) < DATA_HEADER or data[4:20] != self.file_id:
            return
        index, frag, count, stamp = struct.unpack("!IHHI", data[20:DATA_HEADER])
        if index >= self.chunks or count < 1 or frag >= count:
            return
        self.got_data = True
        self.last_data = time.monotonic()
        self.echo = stamp
        self.highest = max(self.highest, index)
        self.dirty = True
        if index < self.base or index in self.done:
            return
        piece = data[DATA_HEADER:]
        if (len(piece) > FRAG_PAYLOAD or count > (CHUNK_LIMIT + FRAG_PAYLOAD - 1) // FRAG_PAYLOAD
                or self.counts.get(index, count) != count):
            raise OSError("直连分片无效")
        bucket = self.parts.setdefault(index, {})
        bucket[frag] = piece
        self.counts[index] = count
        if len(bucket) < count:
            return
        blob = b"".join(bucket[item] for item in range(count))
        if not blob or len(blob) > CHUNK_LIMIT:
            raise OSError("直连分片无效")
        self.parts.pop(index, None)
        self.counts.pop(index, None)
        self.done.add(index)
        while self.base in self.done:
            self.done.discard(self.base)
            self.base += 1
        self.pending_bytes += len(blob)
        self.writes.put_nowait((index, blob))

    def status(self) -> bytes:
        entries: list[tuple[int, int, bytes]] = []
        for index in sorted(set(self.done) | set(self.parts)):
            if index < self.base:
                continue
            if index in self.done:
                entries.append((index, 0, b""))
            else:
                count = self.counts.get(index, 0)
                entries.append((index, count, _bitmap(self.parts[index], count)))
        return pack_status(self.file_id, self.base, self.highest, self.echo, entries)

    def _send_status(self, now: float) -> None:
        try:
            self.sock.sendto(self.status(), self.peer)
        except OSError:
            pass
        self.last_status = now
        self.dirty = False

    async def _linger(self) -> None:
        """最后的回执可能丢了。收完后再守一会儿，发方补发就再回一次。"""
        until = time.monotonic() + 0.4
        while time.monotonic() < until:
            answered = False
            while True:
                try:
                    data, _addr = self.sock.recvfrom(DATA_HEADER + FRAG_PAYLOAD + 64)
                except (BlockingIOError, InterruptedError, OSError):
                    break
                if _addr != self.peer:
                    continue
                if data == UDP_FIN + self.file_id:
                    return
                if data.startswith(DATA_MAGIC) and not answered:
                    self._send_status(time.monotonic())
                    answered = True
            await asyncio.sleep(0.01)

    async def run(self, first: bytes = b"") -> None:
        writer = asyncio.create_task(self._writer())
        try:
            if first:
                self.accept(first)
            last_hello = 0.0
            while self.base < self.chunks:
                if self.write_error is not None:
                    raise self.write_error
                now = time.monotonic()
                if now - self.last_data > STALL_WAIT:
                    raise OSError("直连中断")
                if not self.got_data and now - last_hello > 0.05:
                    try:
                        self.sock.sendto(self.hello, self.peer)
                    except OSError:
                        pass
                    last_hello = now
                drained = 0
                while drained < 512 and self.pending_bytes < MAX_WINDOW_BYTES:
                    try:
                        data, _addr = self.sock.recvfrom(DATA_HEADER + FRAG_PAYLOAD + 64)
                    except (BlockingIOError, InterruptedError):
                        break
                    except OSError:
                        break
                    drained += 1
                    if self.take_other is not None and self.take_other(data):
                        continue
                    if _addr == self.peer:
                        self.accept(data)
                if self.base == self.chunks:
                    break
                if (self.dirty and now - self.last_status > 0.01) or now - self.last_status > 0.05:
                    self._send_status(now)
                if drained == 0:
                    await asyncio.sleep(0.001)
                elif drained >= 512:
                    await asyncio.sleep(0)
            self.writes.put_nowait(None)
            await writer
            if self.write_error is not None:
                raise self.write_error
            if self.finalize is not None:
                self.finalize()
            self._send_status(time.monotonic())
            await self._linger()
        finally:
            if not writer.done():
                writer.cancel()
                await asyncio.gather(writer, return_exceptions=True)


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
        self._tasks: set[asyncio.Task] = set()
        self._tcp_candidates: list[str] = []
        self._udp_candidates: list[str] = []
        self.on_progress: Callable[[int], None] | None = None
        self._udp: socket.socket | None = None
        self._udp_peer: tuple[str, int] | None = None
        self._udp_targets: list[tuple[str, int]] = []
        self._stun_tid = b""
        self._closed = False
        self._failed = False
        self._serving_udp = False
        self._udp_mapped = ""
        self.tcp_port = 0
        self._tcp_v6 = False
        self.udp_port = 0
        self._progress_at = time.monotonic()
        self.on_mapped: Callable[[str], None] | None = None

    def info(self) -> dict:
        udp = self._udp_candidates.copy()
        if self._udp_mapped and self._udp_mapped not in udp:
            udp.append(self._udp_mapped)
        return {"token": self.token.hex(), "tcp": self._tcp_candidates.copy(), "udp": udp, "tcp_ack": True}

    def _spawn(self, coro) -> None:
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._finished)

    def _finished(self, task: asyncio.Task) -> None:
        self._tasks.discard(task)
        if not task.cancelled() and task.exception() is not None:
            self._failed = True

    def add_peer(self, candidates: list[str]) -> None:
        for item in candidates:
            parsed = parse_candidate(item)
            if parsed is not None and parsed not in self._udp_targets:
                self._udp_targets.append(parsed)
        self._punch()

    async def start(self) -> None:
        listener = None
        try:
            listener, self._tcp_v6 = _dual_stack_listener()
            self._server = await asyncio.start_server(
                lambda r, w: self._spawn(self._on_tcp(r, w)), sock=listener
            )
            self.tcp_port = int(self._server.sockets[0].getsockname()[1])
        except OSError:
            if self._server is None and listener is not None:
                listener.close()
        try:
            self._udp = _udp_socket()
        except OSError:
            if self._server is None:
                raise
        else:
            self.udp_port = int(self._udp.getsockname()[1])
            if os.environ.get("TOMCHAT_DISABLE_STUN") != "1":
                self._stun_tid = os.urandom(12)
                self._spawn(_send_stun(self._udp, self._stun_tid))
        ips = await asyncio.to_thread(local_ipv4)
        if self.tcp_port:
            self._tcp_candidates = [format_candidate(ip, self.tcp_port) for ip in ips]
            if self._tcp_v6:
                self._tcp_candidates += [format_candidate(ip, self.tcp_port) for ip in await asyncio.to_thread(global_ipv6)]
        if self.udp_port:
            self._udp_candidates = [format_candidate(ip, self.udp_port) for ip in ips]

    async def wait_for(self, recipients: int, grace: float = CONNECT_WAIT) -> bool:
        deadline = time.monotonic() + grace
        while not self._closed:
            self._drain_udp()
            if self.completed >= recipients:
                return True
            now = time.monotonic()
            if self.active <= 0 and (self._failed or now >= deadline):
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
        # Python 3.12 的 wait_closed 会等待已接受的连接，先中止正在阻塞的读写。
        tasks = list(self._tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if server is not None:
            await server.wait_closed()
        if self._udp is not None:
            try:
                self._udp.close()
            except OSError:
                pass
            self._udp = None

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
                    self._serving_udp = True
                    self.active += 1
                    self._progress_at = time.monotonic()
                    self._spawn(self._serve_udp(self._udp_peer))
                    return
        self._punch()

    def _read_batch(self, start: int) -> tuple[int, bytes]:
        # 不改变旧版的逐块帧格式；限制一次预读的字节数和分片数。
        frames = []
        size = 0
        for index in range(start, min(start + 16, self.chunks)):
            blob = self.read_chunk(index)
            frames.extend((struct.pack("!II", index, len(blob)), blob))
            size += len(blob)
            if size >= TCP_BATCH:
                break
        return start + len(frames) // 2, b"".join(frames)

    async def _on_tcp(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        serving = False
        success = False
        ahead = None
        try:
            async with asyncio.timeout(4):
                hello = await reader.readexactly(20)
                if hello[:4] not in (FILE_MAGIC, FILE_MAGIC_V2) or hello[4:] != self.file_id:
                    return
                ack = hello[:4] == FILE_MAGIC_V2
                if ack:
                    writer.write(TCP_READY)
                    await writer.drain()
                if not hmac.compare_digest(await reader.readexactly(TOKEN_LEN), self.token):
                    return
            self.active += 1
            serving = True
            self._progress_at = time.monotonic()
            sock = writer.get_extra_info("socket")
            if sock is not None:
                try:
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, TCP_BUFFER)
                except OSError:
                    pass
            index = 0
            if self.chunks:
                ahead = asyncio.create_task(asyncio.to_thread(self._read_batch, 0))
            while index < self.chunks:
                index, frames = await asyncio.shield(ahead)
                ahead = (asyncio.create_task(asyncio.to_thread(self._read_batch, index))
                         if index < self.chunks else None)
                writer.write(frames)
                await writer.drain()
                self._progress_at = time.monotonic()
                if self.on_progress:
                    self.on_progress(index)
            writer.write(struct.pack("!II", 0xFFFFFFFF, 0))
            await writer.drain()
            if ack and await asyncio.wait_for(reader.readexactly(4), STALL_WAIT) != TCP_ACK:
                return
            self.completed += 1
            success = True
        except (OSError, asyncio.IncompleteReadError):
            return
        finally:
            if serving:
                self.active -= 1
                if not success:
                    self._failed = True
            if self._closed or (serving and not success):
                writer.transport.abort()
            writer.close()
            if ahead is not None:
                await asyncio.gather(ahead, return_exceptions=True)
            try:
                await writer.wait_closed()
            except OSError:
                pass

    async def _serve_udp(self, peer: tuple[str, int]) -> None:
        sock = self._udp
        try:
            if sock is None or self._closed:
                return

            def progressed() -> None:
                self._progress_at = time.monotonic()
                if self.on_progress:
                    self.on_progress(len(sender.done))

            sender = UdpSender(sock, peer, self.file_id, self.chunks, self.read_chunk, progressed)
            try:
                ok = await sender.run()
            except OSError:
                ok = False
            if ok:
                self.completed += 1
            else:
                self._failed = True
        finally:
            self._serving_udp = False
            self.active = max(0, self.active - 1)
            self._udp_peer = None


class DirectFilePull:
    """先并行探测 TCP，只有需要 UDP 打洞时才交换接收方地址。"""

    def __init__(
        self, direct: dict, file_id: bytes, key: bytes, chunks: int, write_chunk: ChunkWriter,
        *, write_batch: BatchWriter | None = None, finalize: Callable[[], None] | None = None,
    ) -> None:
        self.write_batch = write_batch
        self.finalize = finalize
        self._stun_task: asyncio.Task | None = None
        self._local: list[str] = []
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
        found = [f"{ip}:{port}" for ip in self._local]
        if self.mapped and self.mapped not in found:
            found.append(self.mapped)
        return found

    def update_sender(self, direct: dict) -> None:
        cleaned = clean_direct(direct)
        if cleaned is None or cleaned["token"] != self.direct["token"]:
            return
        self.direct = cleaned

    async def start(self) -> None:
        if file_token(self.key, self.file_id) != self.token:
            raise OSError("直连校验失败")

    async def run(self) -> None:
        while True:
            tcp = self.direct.get("tcp") or []
            ack = self.direct.get("tcp_ack") is True
            stream = await _race_tcp(tcp, self.file_id, ack)
            if stream is not None:
                await _receive_tcp(
                    stream, self.file_id, self.token, self.chunks, self.write_chunk,
                    ack=ack, write_batch=self.write_batch, finalize=self.finalize,
                )
                return
            if tcp != self.direct.get("tcp", []):
                continue
            if not self.direct.get("udp"):
                raise OSError("直连没有打通")
            if self.sock is None:
                self.sock = _udp_socket()
                if os.environ.get("TOMCHAT_DISABLE_STUN") != "1":
                    self._stun_tid = os.urandom(12)
                    self._stun_task = asyncio.create_task(_send_stun(self.sock, self._stun_tid))
                self._local = await asyncio.to_thread(local_ipv4)
            if self.on_mapped is not None:
                self.on_mapped("")
            if await self._receive_udp(tcp):
                return

    def close(self) -> None:
        if self._stun_task is not None:
            self._stun_task.cancel()
        if self.sock is not None:
            self.sock.close()
            self.sock = None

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

    async def _receive_udp(self, attempted_tcp: list[str]) -> bool:
        sock = self.sock
        if sock is None:
            raise OSError("没有直连地址")
        punch = PUNCH_MAGIC + self.file_id + hmac.new(self.key, PUNCH_MAGIC + self.file_id, hashlib.sha256).digest()[:16]
        peer: tuple[str, int] | None = None
        deadline = time.monotonic() + UDP_WAIT
        while peer is None and time.monotonic() < deadline:
            # 重发信封里的监听地址可能已失效。收到新端口后立即重试 TCP。
            if attempted_tcp != self.direct.get("tcp", []):
                return False
            targets = self._targets()
            if not targets:
                await asyncio.sleep(0.02)
                continue
            for target in targets:
                try:
                    # 只探测候选地址，避免发送端在另一条路径提前开始发文件。
                    sock.sendto(punch, target)
                except OSError:
                    continue
            try:
                data, addr = sock.recvfrom(2048)
            except (BlockingIOError, ConnectionResetError, ConnectionRefusedError):
                # Windows 把任一候选端口不可达报告给下一次 recvfrom（WSAECONNRESET）。
                await asyncio.sleep(0.01)
                continue
            if self._take_stun(data):
                continue
            if hmac.compare_digest(data, punch):
                peer = (addr[0], int(addr[1]))
        if peer is None:
            raise OSError("直连没有打通")
        await self._finish_udp(peer, b"")
        return True

    async def _finish_udp(self, peer: tuple[str, int], first: bytes) -> None:
        sock = self.sock
        if sock is None:
            raise OSError("直连没有打通")
        receiver = UdpReceiver(
            sock,
            peer,
            self.file_id,
            self.token,
            self.chunks,
            self.write_chunk,
            take_other=self._take_stun,
            finalize=self.finalize,
        )
        await receiver.run(first)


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


def _dual_stack_listener() -> tuple[socket.socket, bool]:
    """同一个端口同时收 IPv4 和 IPv6。系统不支持 IPv6 时只听 IPv4。"""
    try:
        sock = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
        try:
            sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
            sock.bind(("::", 0))
        except OSError:
            sock.close()
            raise
    except OSError:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.bind(("0.0.0.0", 0))
        sock.listen(16)
        sock.setblocking(False)
        return sock, False
    sock.listen(16)
    sock.setblocking(False)
    return sock, True


def _tcp_order(candidates: list[str]) -> list[str]:
    """本机、局域网最快，其次公网 IPv6，最后才是公网 IPv4。"""

    def rank(item: str) -> int:
        if item.startswith("127."):
            return 0
        if item.startswith("["):
            return 2
        parsed = parse_candidate(item)
        if parsed is not None:
            try:
                if ipaddress.IPv4Address(parsed[0]).is_private:
                    return 1
            except ValueError:
                pass
        return 3

    return sorted(candidates, key=rank)


async def _connect_physical(target: tuple[str, int]):
    family = socket.AF_INET6 if ":" in target[0] else socket.AF_INET
    sock = socket.socket(family, socket.SOCK_STREAM)
    try:
        if not target[0].startswith("127."):
            bind_physical(sock)
        sock.setblocking(False)
        await asyncio.get_running_loop().sock_connect(sock, target)
        return await asyncio.open_connection(sock=sock, limit=TCP_BATCH)
    except BaseException:
        sock.close()
        raise


async def _race_tcp(candidates: list[str], file_id: bytes, ack: bool):
    # 无法从 /24 判断两台设备能否互通。并行连各地址，只允许胜出的连接拉文件。
    async def connect(target):
        writer = None
        try:
            wait = TCP_V6_WAIT if ":" in target[0] else TCP_WAIT
            async with asyncio.timeout(wait):
                reader, writer = await _connect_physical(target)
                if ack:
                    writer.write(FILE_MAGIC_V2 + file_id)
                    await writer.drain()
                    if await reader.readexactly(4) != TCP_READY:
                        raise OSError("直连应答无效")
                return reader, writer
        except BaseException:
            if writer is not None:
                writer.close()
            raise

    tasks = [asyncio.create_task(connect(addr)) for item in _tcp_order(candidates)
             if (addr := parse_any_candidate(item)) is not None]
    winner = None
    try:
        for result in asyncio.as_completed(tasks):
            try:
                winner = await result
                return winner
            except (OSError, asyncio.IncompleteReadError):
                continue
        return None
    finally:
        for task in tasks:
            task.cancel()
        for stream in await asyncio.gather(*tasks, return_exceptions=True):
            if isinstance(stream, tuple) and stream is not winner:
                stream[1].close()


async def _receive_tcp(
    stream: tuple[asyncio.StreamReader, asyncio.StreamWriter],
    file_id: bytes,
    token: bytes,
    chunks: int,
    write_chunk: ChunkWriter,
    *,
    ack: bool,
    write_batch: BatchWriter | None,
    finalize: Callable[[], None] | None,
) -> None:
    reader, writer = stream
    sock = writer.get_extra_info("socket")
    if sock is not None:
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, TCP_BUFFER)
        except OSError:
            pass
    try:
        writer.write(token if ack else FILE_MAGIC + file_id + token)
        await writer.drain()
        batch = []
        size = 0
        for expected in range(chunks):
            # 只限制无进展的时间，慢线路上的大文件没有总时限。
            async with asyncio.timeout(STALL_WAIT):
                index, length = struct.unpack("!II", await reader.readexactly(8))
                if index != expected or not 0 < length <= CHUNK_LIMIT:
                    raise OSError("直连分片无效")
                blob = await reader.readexactly(length)
            if write_batch is None:
                result = write_chunk(index, blob)
                if asyncio.iscoroutine(result):
                    await result
            else:
                batch.append((index, blob))
                size += length
                if size >= TCP_BATCH or len(batch) >= 16 or expected + 1 == chunks:
                    await write_batch(batch)
                    batch = []
                    size = 0
        if ack:
            end = await asyncio.wait_for(reader.readexactly(8), STALL_WAIT)
            if end != struct.pack("!II", 0xFFFFFFFF, 0):
                raise OSError("直连文件不完整")
        if finalize is not None:
            finalize()
        if ack:
            writer.write(TCP_ACK)
            await writer.drain()
    finally:
        writer.close()
        try:
            await writer.wait_closed()
        except OSError:
            pass
