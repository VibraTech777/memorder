from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .env import Env


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="memorder",
        description="Show and edit Claude Code and OpenCode instruction files, "
        "in the order they are loaded.",
    )
    parser.add_argument("directory", nargs="?", default=".", help="directory you would start the agent from")
    args = parser.parse_args(argv)
    cwd = Path(args.directory)
    if not cwd.is_dir():
        sys.exit(f"memorder: '{args.directory}' is not a directory")

    from .ui.app import MemorderApp

    MemorderApp(Env.from_system(cwd)).run()
