"""桌面客户端的数据目录。源码运行仍用仓库里的 data/，打包后写到系统应用目录。"""

from __future__ import annotations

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
    return path


def user_db_path(username: str) -> str:
    safe = "".join(ch for ch in username.strip() if ch.isalnum() or ch == "_") or "user"
    return str(app_data_dir() / f"{safe}.db")


def resource_path(*parts: str) -> Path:
    if frozen():
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    else:
        base = Path(__file__).resolve().parent.parent
    return base.joinpath(*parts)
