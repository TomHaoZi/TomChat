"""打包后的桌面入口。"""

import sys


def _self_check() -> int:
    from cryptography.hazmat.bindings import _rust
    from src.gui.app import run

    if _rust is None or run is None:
        return 1
    return 0


if __name__ == "__main__":
    if "--self-check" in sys.argv:
        raise SystemExit(_self_check())
    from src.gui.app import run

    raise SystemExit(run())
