#!/usr/bin/env python3
"""确认包内 Qt / PySide6 / shiboken 的 minos 不高于 Info.plist。

本机 Python 或 openssl 轮子的 minos 可能高于声明值（例如在较新的
macOS 上打包时），那些不在这里检查。启动闪退的直接原因是 Qt 框架和
PySide 绑定库的 minos 高于运行系统。
"""

from __future__ import annotations

import plistlib
import re
import subprocess
import sys
from pathlib import Path


def parse_version(text: str) -> tuple[int, ...]:
    return tuple(int(part) for part in text.split(".") if part.isdigit())


def is_qt_binding(path: Path, app: Path) -> bool:
    rel = path.relative_to(app).as_posix()
    markers = (
        "/PySide6/",
        "/shiboken6/",
        "/Qt/lib/",
        "/Qt/plugins/",
        "libpyside6",
        "libshiboken6",
        "Shiboken.abi3",
    )
    if any(marker in rel for marker in markers):
        return True
    if path.suffix == ".abi3.so" and "PySide6" in rel:
        return True
    return False


def mach_o_paths(app: Path) -> list[Path]:
    paths: list[Path] = []
    root = app / "Contents"
    for path in root.rglob("*"):
        if not path.is_file() or path.is_symlink():
            continue
        if not is_qt_binding(path, app):
            continue
        if path.suffix in {".so", ".dylib"}:
            paths.append(path)
            continue
        if path.suffix == "" and "Versions" in path.parts and path.name[0].isupper():
            paths.append(path)
    return paths


def minos_values(path: Path) -> list[str]:
    try:
        out = subprocess.check_output(
            ["otool", "-l", str(path)],
            text=True,
            stderr=subprocess.DEVNULL,
        )
    except subprocess.CalledProcessError:
        return []
    return re.findall(r"^\s*minos\s+([0-9.]+)\s*$", out, flags=re.M)


def main() -> int:
    if len(sys.argv) != 2:
        print("用法: check_macos_minos.py TomChat.app", file=sys.stderr)
        return 2
    app = Path(sys.argv[1]).resolve()
    plist_path = app / "Contents" / "Info.plist"
    if not plist_path.is_file():
        print(f"找不到 {plist_path}", file=sys.stderr)
        return 1
    with plist_path.open("rb") as handle:
        plist = plistlib.load(handle)
    declared = str(plist.get("LSMinimumSystemVersion") or "").strip()
    if not declared:
        print("Info.plist 缺少 LSMinimumSystemVersion", file=sys.stderr)
        return 1
    limit = parse_version(declared)
    offenders: list[str] = []
    scanned = 0
    highest = ("0.0", parse_version("0.0"), "")
    for path in mach_o_paths(app):
        values = minos_values(path)
        if not values:
            continue
        scanned += 1
        for value in values:
            version = parse_version(value)
            if version > highest[1]:
                highest = (value, version, str(path.relative_to(app)))
            if version > limit:
                offenders.append(f"{path.relative_to(app)} minos={value} > {declared}")
    if scanned == 0:
        print("没有扫到 Qt/PySide 相关的 Mach-O", file=sys.stderr)
        return 1
    print(
        f"LSMinimumSystemVersion={declared} 已检查 {scanned} 个 Qt/PySide 文件；"
        f"最高 minos={highest[0]} ({highest[2]})"
    )
    if offenders:
        print("以下 Qt/PySide 文件的最低系统版本高于 Info.plist：", file=sys.stderr)
        for line in offenders[:40]:
            print(f"  {line}", file=sys.stderr)
        if len(offenders) > 40:
            print(f"  …另有 {len(offenders) - 40} 处", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
