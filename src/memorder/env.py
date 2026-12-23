"""Everything discovery reads from the machine, so tests can replace it."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path


def is_within(path: Path, directory: Path) -> bool:
    return path == directory or directory in path.parents


@dataclass(frozen=True)
class Env:
    home: Path
    cwd: Path
    environ: Mapping[str, str] = field(default_factory=dict)
    # Filesystem root: "/" for real, a temporary directory in tests.
    fs_root: Path = Path("/")

    @classmethod
    def from_system(cls, cwd: Path) -> Env:
        return cls(home=Path.home().resolve(), cwd=cwd.resolve(), environ=dict(os.environ))

    @property
    def etc(self) -> Path:
        return self.fs_root / "etc"

    def ancestors(self) -> list[Path]:
        """From the current directory upwards, filesystem root excluded."""
        chain = [self.cwd, *self.cwd.parents]
        return [d for d in chain if d != self.fs_root and is_within(d, self.fs_root)]

    def repo_root(self) -> Path | None:
        """First directory, walking up, that contains .git or .hg."""
        for directory in [self.cwd, *self.cwd.parents]:
            if not is_within(directory, self.fs_root):
                break
            if (directory / ".git").exists() or (directory / ".hg").exists():
                return directory
        return None

    def expand_user(self, value: str) -> Path:
        if value == "~":
            return self.home
        if value.startswith("~/"):
            return self.home / value[2:]
        return Path(value)

    def short(self, path: Path) -> str:
        if path == self.home:
            return "~"
        if self.home in path.parents:
            return f"~/{path.relative_to(self.home)}"
        return str(path)
