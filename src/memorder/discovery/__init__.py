"""File discovery. This package does not depend on the interface and never writes."""

from ..env import Env
from ..model import Scan
from .walk import Stop, never
from .claude import scan_claude
from .opencode import scan_opencode


def scan_all(env: Env, *, subfolders: bool = True, stop: Stop = never) -> list[Scan]:
    """`subfolders=False` skips the (slower) on-demand search; `stop` cancels it."""
    return [scan_claude(env, subfolders=subfolders, stop=stop), scan_opencode(env, subfolders=subfolders, stop=stop)]


__all__ = ["scan_all", "scan_claude", "scan_opencode"]
