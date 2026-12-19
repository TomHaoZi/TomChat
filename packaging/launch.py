"""打包后的桌面入口。"""

import sys


def _self_check() -> int:
    from cryptography.hazmat.bindings import _rust
    from src.gui.app import run
    from src.update import available_update
    from src.version import APP_VERSION

    if _rust is None or run is None or available_update is None or not APP_VERSION:
        return 1
    return 0


if __name__ == "__main__":
    if "--self-check" in sys.argv:
        raise SystemExit(_self_check())
    from src.gui.app import run

    raise SystemExit(run())
