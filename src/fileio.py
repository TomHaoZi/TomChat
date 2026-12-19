"""按偏移读写文件。

Windows 没有 os.pread / os.pwrite。同一文件描述符上的定位读写必须串行，
否则并发分片会互相把文件指针挪走。
"""

from __future__ import annotations

import os
import threading

_guard = threading.Lock()
_locks: dict[int, threading.Lock] = {}


def _lock_for(fd: int) -> threading.Lock:
    with _guard:
        lock = _locks.get(fd)
        if lock is None:
            lock = threading.Lock()
            _locks[fd] = lock
        return lock


def pread(fd: int, size: int, offset: int) -> bytes:
    reader = getattr(os, "pread", None)
    if reader is not None:
        return reader(fd, size, offset)
    with _lock_for(fd):
        os.lseek(fd, offset, os.SEEK_SET)
        chunks: list[bytes] = []
        got = 0
        while got < size:
            piece = os.read(fd, size - got)
            if not piece:
                break
            chunks.append(piece)
            got += len(piece)
        return b"".join(chunks)


def pwrite(fd: int, data: bytes, offset: int) -> int:
    writer = getattr(os, "pwrite", None)
    if writer is not None:
        return writer(fd, data, offset)
    payload = bytes(data)
    with _lock_for(fd):
        os.lseek(fd, offset, os.SEEK_SET)
        view = memoryview(payload)
        written = 0
        while written < len(payload):
            count = os.write(fd, view[written:])
            if count <= 0:
                break
            written += count
        return written
