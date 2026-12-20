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
from collections import deque
from collections.abc import Awaitable, Callable

from src.netif import bind_physical, global_ipv6
from src.direct_call import local_ipv4, parse_candidate, parse_stun_mapped, stun_request, STUN_SERVERS

FILE_MAGIC = b"ECF1"
PUNCH_MAGIC = b"EFP1"
DATA_MAGIC = b"EFD3"
STATUS_MAGIC = b"EFS2"
HELLO_MAGIC = b"EFH1"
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


def parse_any_candidate(token: str) -> tuple[str, int] | None:
    """IPv4 写成 a.b.c.d:port，IPv6 写成 [addr]:port。"""
    if not token.startswith("["):
        return parse_candidate(token)
    host, sep, port_text = token[1:].partition("]:")
    if not sep or not port_text.isdigit():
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
    """同一台机器和同一局域网才先试 TCP。外网的内网地址连过去只会空等。

    公网 IPv6 不经过 NAT，自己也有公网 IPv6 时值得直接连。
    """
    if host.startswith("127."):
        return True
    if ":" in host:
        return bool(global_ipv6())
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
        self.last_status = time.monotonic()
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
            blob = await asyncio.to_thread(self.read_chunk, index)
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
        self.last_status = now
        sample = ((_now_ms() - echo) & 0xFFFFFFFF) / 1000.0
        if 0 < sample < 5:
            self.srtt = self.srtt * 0.85 + sample * 0.15
        for index in [item for item in self.inflight if item < base]:
            self._finish_chunk(index)
        for index in range(self.base, min(base, self.chunks)):
            self._finish_chunk(index)
        last_listed = base - 1
        listed: set[int] = set()
        resend_after = self.srtt * 1.5 + 0.01
        for index, count, bitmap in entries:
            last_listed = max(last_listed, index)
            listed.add(index)
            if count == 0:
                self._finish_chunk(index)
                continue
            item = self.inflight.get(index)
            if item is None:
                continue
            for frag in range(min(count, len(item.parts))):
                if frag not in item.acked and _bit(bitmap, frag):
                    item.acked.add(frag)
                    self.round_acked += len(item.parts[frag])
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
        limit = max(0.25, self.srtt * 4)
        if now - self.last_status < limit or now - self.last_probe < limit:
            return
        self.last_probe = now
        self.rate = max(MIN_RATE, self.rate * 0.5)
        for index, item in self.inflight.items():
            if not item.queued and now - item.last_sent > limit:
                self._enqueue(index, range(len(item.parts)))
                break

    def _send(self, now: float, elapsed: float) -> int:
        self.tokens = min(self.tokens + self.rate * elapsed, max(64 * 1024, self.rate * 0.004))
        sent = 0
        stamp = _now_ms()
        while self.queue and self.tokens > 0:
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
            except (BlockingIOError, InterruptedError):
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
    ) -> None:
        self.sock = sock
        self.peer = peer
        self.file_id = file_id
        self.hello = HELLO_MAGIC + file_id + token
        self.chunks = chunks
        self.write_chunk = write_chunk
        self.take_other = take_other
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
        if len(piece) > FRAG_PAYLOAD:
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
                while drained < 512:
                    try:
                        data, _addr = self.sock.recvfrom(DATA_HEADER + FRAG_PAYLOAD + 64)
                    except (BlockingIOError, InterruptedError):
                        break
                    except OSError:
                        break
                    drained += 1
                    if self.take_other is not None and self.take_other(data):
                        continue
                    self.accept(data)
                if (self.dirty and now - self.last_status > 0.01) or now - self.last_status > 0.05:
                    self._send_status(now)
                if drained == 0:
                    await asyncio.sleep(0.001)
                elif drained >= 512:
                    await asyncio.sleep(0)
            self._send_status(time.monotonic())
            self.writes.put_nowait(None)
            await self._linger()
            await writer
            if self.write_error is not None:
                raise self.write_error
        finally:
            if not writer.done():
                writer.cancel()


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
        self._tcp_v6 = False
        self.udp_port = 0
        self._progress_at = time.monotonic()
        self.on_mapped: Callable[[str], None] | None = None

    def info(self) -> dict:
        tcp = [f"{ip}:{self.tcp_port}" for ip in local_ipv4()] if self.tcp_port else []
        if self.tcp_port and self._tcp_v6:
            tcp += [format_candidate(ip, self.tcp_port) for ip in global_ipv6()]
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
        listener, self._tcp_v6 = _dual_stack_listener()
        self._server = await asyncio.start_server(self._on_tcp, sock=listener)
        sock = self._server.sockets[0]
        self.tcp_port = int(sock.getsockname()[1])
        udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        bind_physical(udp)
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
                    self._serving_udp = True
                    self.active += 1
                    asyncio.get_running_loop().create_task(self._serve_udp(self._udp_peer))
                    return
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
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, TCP_BUFFER)
                except OSError:
                    pass
            # 读盘和发送并行：这一块在路上时，下一块已经在读了。
            ahead = asyncio.ensure_future(asyncio.to_thread(self.read_chunk, 0)) if self.chunks else None
            try:
                for index in range(self.chunks):
                    blob = await ahead
                    ahead = (
                        asyncio.ensure_future(asyncio.to_thread(self.read_chunk, index + 1))
                        if index + 1 < self.chunks
                        else None
                    )
                    writer.write(struct.pack("!II", index, len(blob)) + blob)
                    await writer.drain()
                    self._progress_at = time.monotonic()
            finally:
                if ahead is not None:
                    ahead.cancel()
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

    async def _serve_udp(self, peer: tuple[str, int]) -> None:
        sock = self._udp
        try:
            if sock is None or self._closed:
                return

            def progressed() -> None:
                self._progress_at = time.monotonic()

            sender = UdpSender(sock, peer, self.file_id, self.chunks, self.read_chunk, progressed)
            try:
                ok = await sender.run()
            except OSError:
                ok = False
            if ok:
                self.completed += 1
        finally:
            self._serving_udp = False
            self.active = max(0, self.active - 1)
            self._udp_peer = None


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
        bind_physical(sock)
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
        for candidate in _tcp_order(self.direct.get("tcp") or []):
            parsed = parse_any_candidate(candidate)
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
        receiver = UdpReceiver(
            sock,
            peer,
            self.file_id,
            self.token,
            self.chunks,
            self.write_chunk,
            take_other=self._take_stun,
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
        bind_physical(sock)
        sock.setblocking(False)
        await asyncio.get_running_loop().sock_connect(sock, target)
    except BaseException:
        sock.close()
        raise
    return await asyncio.open_connection(sock=sock)


async def _receive_tcp(
    target: tuple[str, int],
    file_id: bytes,
    token: bytes,
    chunks: int,
    write_chunk: ChunkWriter,
) -> None:
    wait = TCP_V6_WAIT if ":" in target[0] else TCP_WAIT
    reader, writer = await asyncio.wait_for(_connect_physical(target), timeout=wait)
    sock = writer.get_extra_info("socket")
    if sock is not None:
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, TCP_BUFFER)
        except OSError:
            pass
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
