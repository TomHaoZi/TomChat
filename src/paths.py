"""桌面客户端的数据目录。源码运行仍用仓库里的 data/，打包后写到系统应用目录。"""

from __future__ import annotations

import hashlib
import os
import sys
from pathlib import Path


def frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def app_data_dir() -> Path:
    override = os.environ.get("TOMCHAT_DATA_DIR", "").strip()
    if override:
        path = Path(override)
    elif not frozen():
        path = Path("data")
    elif sys.platform == "darwin":
        path = Path.home() / "Library" / "Application Support" / "TomChat"
    elif sys.platform == "win32":
        root = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        path = Path(root) / "TomChat"
    else:
        path = Path.home() / ".local" / "share" / "TomChat"
    path.mkdir(parents=True, exist_ok=True)
    if os.name == "posix":
        path.chmod(0o700)
    return path


def user_db_path(username: str) -> str:
    safe = "".join(ch for ch in username.strip() if ch.isalnum() or ch == "_") or "user"
    if frozen():
        digest = hashlib.sha256(username.strip().encode("utf-8")).hexdigest()[:10]
        name = f"{safe.lower()}-{digest}.db"
    else:
        name = f"{safe}.db"
    path = app_data_dir() / name
    if path.exists() and os.name == "posix":
        path.chmod(0o600)
        for suffix in ("-wal", "-shm"):
            sidecar = Path(str(path) + suffix)
            if sidecar.exists():
                sidecar.chmod(0o600)
    return str(path)


def resource_path(*parts: str) -> Path:
    if frozen():
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    else:
        base = Path(__file__).resolve().parent.parent
    return base.joinpath(*parts)
