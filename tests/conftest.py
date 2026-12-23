"""Fake filesystem: everything lives under tmp_path, nothing comes from the machine."""

from __future__ import annotations

from pathlib import Path

import pytest

from memorder.env import Env


class Sandbox:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.home = root / "home" / "u"
        self.project = self.home / "work" / "proj"
        self.project.mkdir(parents=True)

    def write(self, path: str | Path, content: str = "x\n") -> Path:
        """Relative path: under the project. "~/": under the fake home. "/": under the fake root."""
        path = self.path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content.encode())
        return path

    def path(self, path: str | Path) -> Path:
        text = str(path)
        if text.startswith(str(self.root)):
            return Path(text)
        if text.startswith("~/"):
            return self.home / text[2:]
        if text.startswith("/"):
            return self.root / text[1:]
        return self.project / text

    def env(self, cwd: str | Path | None = None, **environ: str) -> Env:
        return Env(
            home=self.home,
            cwd=self.path(cwd) if cwd else self.project,
            environ=environ,
            fs_root=self.root,
        )

    def loaded(self, scan) -> list[str]:
        """Files loaded at launch, as paths relative to the fake root."""
        return [self.rel(n) for n in scan.loaded()]

    def lazy(self, scan) -> list[str]:
        return [self.rel(n) for n in scan.on_demand.walk() if n.active]

    def rel(self, node) -> str:
        if node.path is None:
            return node.label
        return str(node.path.relative_to(self.root)).replace("home/u/", "~/")

    def node(self, scan, path: str):
        wanted = self.path(path)
        for node in [*scan.walk(), *scan.on_demand.walk()]:
            if node.path == wanted:
                return node
        raise AssertionError(f"{path} is missing from the scan")


@pytest.fixture
def box(tmp_path: Path) -> Sandbox:
    return Sandbox(tmp_path.resolve())
