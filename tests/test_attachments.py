"""分块 AES-256-GCM：对调、篡改、摘要和 8GiB 上限。"""

import base64
import hashlib
import os
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from src.fileio import pwrite
from src.attachments import clean_name
from src.attachments import (
    FILE_PLAIN_CHUNK,
    MAX_FILE_BYTES,
    AttachmentError,
    chunk_aad,
    chunk_nonce,
    read_cipher_chunk,
    decrypt_chunk,
    expected_chunks,
    export_cipher_pack,
    hash_file,
    history_body,
    materialize_plain,
    meta_from_dict,
    meta_to_dict,
    open_bytes,
    parse_history_body,
    preview_text,
    seal_bytes,
    seal_path,
)
from src.protocol import MAX_BLOB_FRAME, MAX_WS_MESSAGE, pack_blob_frame, unpack_blob_frame
from src.store import ServerStore


def test_roundtrip_and_history_omits_key() -> None:
    plain = "图片里的句子".encode() + b"\x00\xff" * 100
    sealed = seal_bytes(plain, "照片.png", "image/png")
    assert open_bytes(sealed.meta, sealed.chunks) == plain
    again = seal_bytes(plain, "照片.png", "image/png")
    assert again.meta.key != sealed.meta.key
    assert again.meta.file_id != sealed.meta.file_id
    body = history_body(
        name=sealed.meta.name,
        mime=sealed.meta.mime,
        size=sealed.meta.size,
        sha256=sealed.meta.sha256,
        rel_path=f"files/{sealed.meta.file_id.hex()}/{sealed.meta.name}",
        caption="说明",
    )
    record = parse_history_body(body)
    assert record is not None
    assert "key" not in record
    assert sealed.meta.key not in body.encode()
    assert preview_text(body).startswith("说明")
    assert "图片" in preview_text(body)


def test_tamper_swap_and_digest() -> None:
    plain = b"A" * FILE_PLAIN_CHUNK + b"B" * FILE_PLAIN_CHUNK
    sealed = seal_bytes(plain, "two.bin", "application/octet-stream")
    assert len(sealed.chunks) == 2
    flipped = bytearray(sealed.chunks[0])
    flipped[0] ^= 0x5A
    broken = [bytes(flipped), sealed.chunks[1]]
    try:
        open_bytes(sealed.meta, broken)
    except AttachmentError as exc:
        assert "GCM" in str(exc)
    else:
        raise AssertionError("改一个密文字节后仍解开了")
    try:
        open_bytes(sealed.meta, [sealed.chunks[1], sealed.chunks[0]])
    except AttachmentError:
        pass
    else:
        raise AssertionError("对调两块后仍解开了")
    forged = meta_from_dict(meta_to_dict(sealed.meta))
    forged.sha256 = b"\x11" * 32
    try:
        open_bytes(forged, sealed.chunks)
    except AttachmentError as exc:
        assert "摘要" in str(exc)
    else:
        raise AssertionError("换掉摘要后仍解开了")


def test_over_8gib_is_rejected(tmp_path: Path) -> None:
    assert MAX_FILE_BYTES == 8 * 1024 * 1024 * 1024
    assert FILE_PLAIN_CHUNK == 48 * 1024
    try:
        expected_chunks(MAX_FILE_BYTES + 1)
    except AttachmentError as exc:
        assert "8GiB" in str(exc)
    else:
        raise AssertionError("超过 8GiB 仍被接受")
    huge = tmp_path / "huge.bin"
    with huge.open("wb") as handle:
        handle.seek(MAX_FILE_BYTES)
        handle.write(b"x")
    try:
        seal_path(huge, tmp_path / "cipher", "huge.bin")
    except AttachmentError as exc:
        assert "8GiB" in str(exc)
    else:
        raise AssertionError("超过 8GiB 仍被加密")
    assert not (tmp_path / "cipher").exists()


def test_video_cache_roundtrip_hides_plaintext(tmp_path: Path) -> None:
    marker = "明文标记-视频缓存".encode()
    plain = marker + b"V" * 40
    src = tmp_path / "clip.mp4"
    src.write_bytes(plain)
    meta = seal_path(src, tmp_path / "cache", "clip.mp4", "video/mp4")
    folder = tmp_path / "cache" / meta.file_id.hex()
    stored = (folder / "chunks.bin").read_bytes()
    assert not (folder / "0").exists()
    assert marker not in stored
    assert meta.key not in stored
    opened = tmp_path / "play.mp4"
    materialize_plain(meta, folder, opened)
    assert opened.read_bytes() == plain
    packed = tmp_path / "clip.evideo"
    export_cipher_pack(folder, meta, packed)
    raw = packed.read_bytes()
    assert raw.startswith(b"ECV1")
    assert marker not in raw
    assert meta.key not in raw
    body = history_body(
        name=meta.name,
        mime=meta.mime,
        size=meta.size,
        sha256=meta.sha256,
        rel_path=f"cache/{meta.file_id.hex()}",
        caption="",
        store="cipher",
    )
    record = parse_history_body(body)
    assert record is not None and record["store"] == "cipher"
    assert meta.key not in body.encode()
    packed_path = folder / "chunks.bin"
    flipped = bytearray(packed_path.read_bytes())
    flipped[0] ^= 0x5A
    packed_path.write_bytes(bytes(flipped))
    try:
        materialize_plain(meta, folder, tmp_path / "bad.mp4")
    except AttachmentError as exc:
        assert "GCM" in str(exc)
    else:
        raise AssertionError("改一个密文字节后仍解开了缓存")


def test_stream_roundtrip_and_blob_frame_fits(tmp_path: Path) -> None:
    plain = b"V" * (FILE_PLAIN_CHUNK + 17)
    src = tmp_path / "clip.bin"
    src.write_bytes(plain)
    meta = seal_path(src, tmp_path / "cipher", "clip.mp4", "video/mp4")
    assert meta.chunks == 2
    dest = tmp_path / "out.bin"
    with dest.open("wb") as handle:
        handle.truncate(meta.size)
        for index in range(meta.chunks):
            ciphertext = read_cipher_chunk(tmp_path / "cipher" / meta.file_id.hex(), meta, index)
            piece = decrypt_chunk(meta, index, ciphertext)
            handle.seek(index * FILE_PLAIN_CHUNK)
            handle.write(piece)
    assert hash_file(dest) == meta.sha256
    assert dest.read_bytes() == plain
    first = read_cipher_chunk(tmp_path / "cipher" / meta.file_id.hex(), meta, 0)
    raw = pack_blob_frame("U", "a" * 32, meta.file_id.hex(), 0, first)
    assert len(raw) <= MAX_BLOB_FRAME
    parsed = unpack_blob_frame(raw)
    assert parsed is not None
    kind, request_id, file_id, index, payload = parsed
    assert (kind, request_id, file_id, index, payload) == ("U", "a" * 32, meta.file_id.hex(), 0, first)
    assert meta.chunks == expected_chunks(len(plain))


def test_legacy_eight_mib_chunks_still_open() -> None:
    plain = b"L" * (64 * 1024)
    file_id = bytes.fromhex("11" * 16)
    key = b"k" * 32
    prefix = b"n" * 8
    cipher = AESGCM(key).encrypt(chunk_nonce(prefix, 0), plain, chunk_aad(file_id, 0, 1))
    meta = meta_from_dict(
        {
            "id": file_id.hex(),
            "key": base64.b64encode(key).decode(),
            "nonce": base64.b64encode(prefix).decode(),
            "sha256": base64.b64encode(hashlib.sha256(plain).digest()).decode(),
            "size": len(plain),
            "chunks": 1,
            "name": "legacy.bin",
            "mime": "application/octet-stream",
        }
    )
    assert meta.chunks == 1
    assert open_bytes(meta, [cipher]) == plain


def test_new_chunks_are_stored_densely(tmp_path: Path) -> None:
    store = ServerStore(tmp_path / "server.db")
    plain = b"N" * (FILE_PLAIN_CHUNK + 20)
    sealed = seal_bytes(plain, "dense.bin", "application/octet-stream")
    blob_id = sealed.meta.file_id.hex()
    store.blob_begin(blob_id, "alice", sealed.meta.size, sealed.meta.chunks, ["bob"])
    for index, piece in enumerate(sealed.chunks):
        store.blob_put_chunk(blob_id, index, piece)
        assert store.blob_chunk(blob_id, index) == piece
    data = tmp_path / "server.blobs" / blob_id / "data"
    assert data.stat().st_size == sum(len(piece) for piece in sealed.chunks)
    store.close()


def test_sparse_new_chunks_written_before_dense_layout_still_read(tmp_path: Path) -> None:
    store = ServerStore(tmp_path / "server.db")
    plain = b"S" * (FILE_PLAIN_CHUNK + 20)
    sealed = seal_bytes(plain, "sparse.bin", "application/octet-stream")
    blob_id = sealed.meta.file_id.hex()
    store.blob_begin(blob_id, "alice", sealed.meta.size, sealed.meta.chunks, ["bob"])
    directory = tmp_path / "server.blobs" / blob_id
    directory.mkdir(parents=True)
    stride = 8 * 1024 * 1024 + 16
    fd = os.open(directory / "data", os.O_CREAT | os.O_RDWR, 0o600)
    try:
        for index, piece in enumerate(sealed.chunks):
            pwrite(fd, piece, index * stride)
            store.conn.execute(
                "INSERT INTO blob_chunks(blob_id, idx, data) VALUES(?,?,?)",
                (blob_id, index, b""),
            )
        store.conn.commit()
    finally:
        os.close(fd)
    for index, piece in enumerate(sealed.chunks):
        assert store.blob_chunk(blob_id, index) == piece
    store.close()


def test_windows_hostile_names_are_rewritten() -> None:
    assert clean_name("a:b?.txt") == "a_b_.txt"
    assert clean_name("CON.txt").startswith("_")
    assert "/" not in clean_name("../secret.txt")

