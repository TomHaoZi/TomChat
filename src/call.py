"""一对一语音通话。

信令走双棘轮信封，通话钥匙只出现在内层 JSON 里。
接通之后的声音不逐步推进棘轮：每帧用这把通话钥匙做 AES-256-GCM。
"""

from __future__ import annotations

import base64
import time
from dataclasses import dataclass, field

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from src.protocol import ProtocolError, validate_username

CALL_MAGIC = b"ECC1"
CALL_ID_LEN = 16
CALL_KEY_LEN = 32
MAX_CALL_CIPHER = 2048
SAMPLE_RATE = 16000
FRAME_MS = 40
FRAME_BYTES = SAMPLE_RATE * 2 * FRAME_MS // 1000
INVITE_TTL = 45
RING_TIMEOUT = 45
CALLEE_TIMEOUT = 50
CALL_OPS = frozenset({"invite", "accept", "reject", "cancel", "hangup", "busy", "candidates"})
CALL_MEDIA = frozenset({"audio", "video"})
MAX_CALL_PAYLOAD = 1400
CALL_VIDEO_PIECE = 1150
MAX_CALL_VIDEO_BYTES = 140_000
MAX_CALL_VIDEO_PIECES = 160


@dataclass
class CallSession:
    call_id: bytes
    peer: str
    key: bytes
    role: str
    phase: str
    direction: int
    started: float | None = None
    send_seq: int = 0
    recv_seen: set[int] = field(default_factory=set)
    media: str = "audio"
    path: str = ""
    peer_cands: list[str] = field(default_factory=list)


CALL_NOTE_TAG = "\x01call:"


def encode_call_note(outgoing: bool, media: str, text: str) -> str:
    media = "video" if media == "video" else "audio"
    return f"{CALL_NOTE_TAG}{'out' if outgoing else 'in'}:{media}|{text}"


def decode_call_note(body: str) -> tuple[bool, str, str] | None:
    """返回 (是否我打出去的, audio/video, 显示文字)；不是通话记录时返回 None。"""
    if not isinstance(body, str) or not body.startswith(CALL_NOTE_TAG):
        return None
    head, sep, text = body[len(CALL_NOTE_TAG):].partition("|")
    direction, _, media = head.partition(":")
    if not sep or direction not in {"out", "in"} or media not in CALL_MEDIA:
        return None
    return direction == "out", media, text


def plain_call_note(body: str) -> str:
    note = decode_call_note(body)
    return note[2] if note else body


def call_note_preview(body: str) -> str | None:
    note = decode_call_note(body)
    if note is None:
        return None
    return "[视频通话]" if note[1] == "video" else "[语音通话]"


def format_call_clock(seconds: int) -> str:
    total = max(0, int(seconds))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def elapsed_seconds(started: float | None, now: float | None = None) -> int:
    if not started:
        return 0
    current = time.time() if now is None else now
    return max(0, int(current - started))


def invite_is_fresh(ts: int, now: float | None = None) -> bool:
    current = time.time() if now is None else now
    delta = current - ts
    return -30 <= delta <= INVITE_TTL


def parse_call_body(raw: object) -> dict[str, object]:
    """棘轮内层已经解开之后，再核对通话信令的形状。"""
    if not isinstance(raw, dict):
        raise ValueError
    op = raw.get("op")
    if op not in CALL_OPS:
        raise ValueError
    call_id = raw.get("id")
    if (
        not isinstance(call_id, str)
        or len(call_id) != 32
        or any(ch not in "0123456789abcdef" for ch in call_id)
    ):
        raise ValueError
    ts = raw.get("ts")
    if isinstance(ts, bool) or not isinstance(ts, int) or not 0 <= ts <= 4_000_000_000:
        raise ValueError
    key = None
    if op == "invite":
        encoded = raw.get("key")
        if not isinstance(encoded, str):
            raise ValueError
        try:
            key = base64.b64decode(encoded, validate=True)
        except Exception as exc:
            raise ValueError from exc
        if len(key) != CALL_KEY_LEN:
            raise ValueError
    elif "key" in raw:
        raise ValueError
    media = raw.get("media", "audio")
    if media not in CALL_MEDIA:
        raise ValueError
    if op != "invite" and "media" in raw:
        raise ValueError
    cands = _clean_candidates(raw.get("cands"))
    if op not in {"invite", "accept", "candidates"} and "cands" in raw:
        raise ValueError
    if op == "candidates" and not cands:
        raise ValueError
    return {
        "op": op,
        "id": bytes.fromhex(call_id),
        "ts": ts,
        "key": key,
        "media": media,
        "cands": cands,
    }


def _clean_candidates(raw: object) -> list[str]:
    if raw is None:
        return []
    if not isinstance(raw, list) or len(raw) > 8:
        raise ValueError
    cleaned: list[str] = []
    for item in raw:
        if not isinstance(item, str) or item.count(":") != 1:
            raise ValueError
        host, port_text = item.split(":")
        if not host or len(host) > 45 or not port_text.isdigit():
            raise ValueError
        port = int(port_text)
        if not 1 <= port <= 65535:
            raise ValueError
        if any(ch not in "0123456789abcdefABCDEF.:" for ch in host):
            raise ValueError
        token = f"{host}:{port}"
        if token not in cleaned:
            cleaned.append(token)
    return cleaned


def pack_call_frame(
    sender: str,
    recipient: str,
    call_id: bytes,
    direction: int,
    seq: int,
    ciphertext: bytes,
) -> bytes:
    validate_username(sender)
    validate_username(recipient)
    if (
        not isinstance(call_id, (bytes, bytearray))
        or len(call_id) != CALL_ID_LEN
        or direction not in (0, 1)
        or isinstance(seq, bool)
        or not isinstance(seq, int)
        or not 0 <= seq <= 0xFFFFFFFF
        or not isinstance(ciphertext, (bytes, bytearray))
        or not 16 <= len(ciphertext) <= MAX_CALL_CIPHER
    ):
        raise ProtocolError("通话帧无效")
    left = sender.encode("ascii")
    right = recipient.encode("ascii")
    return b"".join(
        (
            CALL_MAGIC,
            bytes([len(left)]),
            left,
            bytes([len(right)]),
            right,
            bytes(call_id),
            bytes([direction]),
            seq.to_bytes(4, "big"),
            bytes(ciphertext),
        )
    )


def unpack_call_frame(
    raw: bytes | bytearray,
) -> tuple[str, str, bytes, int, int, bytes] | None:
    """魔数对不上就返回 None，让附件帧继续走原来的 ECB1。"""
    if not isinstance(raw, (bytes, bytearray)) or len(raw) < 4 or bytes(raw[:4]) != CALL_MAGIC:
        return None
    data = bytes(raw)
    pos = 4

    def take(n: int) -> bytes | None:
        nonlocal pos
        if n < 0 or pos + n > len(data):
            return None
        chunk = data[pos : pos + n]
        pos += n
        return chunk

    first = take(1)
    if first is None or not 3 <= first[0] <= 20:
        return None
    sender_b = take(first[0])
    second = take(1)
    if sender_b is None or second is None or not 3 <= second[0] <= 20:
        return None
    recipient_b = take(second[0])
    call_id = take(CALL_ID_LEN)
    direction_b = take(1)
    seq_b = take(4)
    if recipient_b is None or call_id is None or direction_b is None or seq_b is None:
        return None
    ciphertext = data[pos:]
    if not 16 <= len(ciphertext) <= MAX_CALL_CIPHER:
        return None
    try:
        sender = sender_b.decode("ascii")
        recipient = recipient_b.decode("ascii")
        validate_username(sender)
        validate_username(recipient)
    except (UnicodeDecodeError, ProtocolError):
        return None
    direction = direction_b[0]
    if direction not in (0, 1):
        return None
    return sender, recipient, call_id, direction, int.from_bytes(seq_b, "big"), ciphertext


def _nonce(direction: int, seq: int) -> bytes:
    return bytes([direction]) + seq.to_bytes(11, "big")


def _aad(call_id: bytes, direction: int, seq: int) -> bytes:
    return call_id + bytes([direction]) + seq.to_bytes(4, "big")


def seal_payload(key: bytes, call_id: bytes, direction: int, seq: int, payload: bytes) -> bytes:
    if (
        len(key) != CALL_KEY_LEN
        or len(call_id) != CALL_ID_LEN
        or direction not in (0, 1)
        or isinstance(seq, bool)
        or not isinstance(seq, int)
        or not 0 <= seq <= 0xFFFFFFFF
        or not isinstance(payload, (bytes, bytearray))
        or not 1 <= len(payload) <= MAX_CALL_PAYLOAD
    ):
        raise ProtocolError("通话帧无效")
    return AESGCM(key).encrypt(_nonce(direction, seq), bytes(payload), _aad(call_id, direction, seq))


def open_payload(key: bytes, call_id: bytes, direction: int, seq: int, ciphertext: bytes) -> bytes:
    if (
        len(key) != CALL_KEY_LEN
        or len(call_id) != CALL_ID_LEN
        or direction not in (0, 1)
        or isinstance(seq, bool)
        or not isinstance(seq, int)
        or not 0 <= seq <= 0xFFFFFFFF
        or not isinstance(ciphertext, (bytes, bytearray))
    ):
        raise ProtocolError("通话帧校验失败")
    try:
        plain = AESGCM(key).decrypt(
            _nonce(direction, seq), bytes(ciphertext), _aad(call_id, direction, seq)
        )
    except Exception as exc:
        raise ProtocolError("通话帧校验失败") from exc
    if not 1 <= len(plain) <= MAX_CALL_PAYLOAD:
        raise ProtocolError("通话帧校验失败")
    return plain


def seal_frame(key: bytes, call_id: bytes, direction: int, seq: int, pcm: bytes) -> bytes:
    if (
        len(key) != CALL_KEY_LEN
        or len(call_id) != CALL_ID_LEN
        or direction not in (0, 1)
        or isinstance(seq, bool)
        or not isinstance(seq, int)
        or not 0 <= seq <= 0xFFFFFFFF
        or not isinstance(pcm, (bytes, bytearray))
        or len(pcm) > FRAME_BYTES
        or len(pcm) % 2
    ):
        raise ProtocolError("通话音频帧无效")
    return seal_payload(key, call_id, direction, seq, bytes(pcm))


def open_frame(key: bytes, call_id: bytes, direction: int, seq: int, ciphertext: bytes) -> bytes:
    if (
        len(key) != CALL_KEY_LEN
        or len(call_id) != CALL_ID_LEN
        or direction not in (0, 1)
        or isinstance(seq, bool)
        or not isinstance(seq, int)
        or not 0 <= seq <= 0xFFFFFFFF
        or not isinstance(ciphertext, (bytes, bytearray))
    ):
        raise ProtocolError("通话帧校验失败")
    plain = open_payload(key, call_id, direction, seq, ciphertext)
    if len(plain) > FRAME_BYTES or len(plain) % 2:
        raise ProtocolError("通话帧校验失败")
    return plain
