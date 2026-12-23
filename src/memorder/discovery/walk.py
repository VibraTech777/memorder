"""Walk the folders below the launch directory."""

from __future__ import annotations

import os
from collections.abc import Callable, Iterator

from ..env import Env
from .matching import IGNORED_DIRS

Stop = Callable[[], bool]
# Virtual filesystems, only skipped right under the filesystem root.
_VIRTUAL = frozenset({"proc", "sys", "dev"})


def never() -> bool:
    return False


def walk(env: Env, stop: Stop) -> Iterator[tuple[str, list[str], list[str]]]:
    """os.walk with sorted folders, ignored ones removed. The caller may prune `dirs` further."""
    top = str(env.fs_root)
    for root, dirs, files in os.walk(env.cwd):
        if stop():
            return
        skipped = IGNORED_DIRS | _VIRTUAL if root == top else IGNORED_DIRS
        dirs[:] = sorted(d for d in dirs if d not in skipped)
        yield root, dirs, files
