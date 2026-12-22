from __future__ import annotations

import os
import sys

from auto_theme_scheduler.cli import main as cli_main
from auto_theme_scheduler.gui import main as gui_main


def _ensure_cli_streams() -> None:
    """Give the CLI safe output streams when the windowed exe runs as daemon.

    The packaged GUI executable has no console, so Python leaves stdout/stderr
    as None. Autostart launches that same exe with ``--cli run``; print calls
    on error paths must not fail because there is nowhere visible to write.
    """
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")


def run(argv: list[str]) -> int:
    if "--cli" in argv:
        _ensure_cli_streams()
        index = argv.index("--cli")
        return cli_main(argv[:index] + argv[index + 1 :])
    return gui_main(argv)


if __name__ == "__main__":
    raise SystemExit(run(sys.argv[1:]))
