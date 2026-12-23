"""Folder explorer used to place the (virtual) agent."""

from __future__ import annotations

import os
from pathlib import Path

from rich.text import Text
from textual.binding import Binding
from textual.widgets import Tree
from textual.widgets.tree import TreeNode

from ..discovery.matching import IGNORED_DIRS
from ..env import Env, is_within

_HINTS = ("CLAUDE.md", "CLAUDE.local.md", "AGENTS.md", ".claude")


class FolderTree(Tree[Path | None]):
    """Starts at home (or / when launched elsewhere). A row with no data goes one level up."""

    BINDINGS = [Binding("space", "toggle_node", "Open/close")]

    def __init__(self, env: Env, **options) -> None:
        base = env.home if is_within(env.cwd, env.home) else env.fs_root
        super().__init__("", data=base, **options)
        self.env = env
        self.agent = env.cwd
        self.auto_expand = False
        self.guide_depth = 2
        self._loaded: set[Path] = set()

    def on_mount(self) -> None:
        self._rebase(self.root.data)

    def go_up(self) -> None:
        self._rebase(self.root.data.parent)

    def _rebase(self, base: Path) -> None:
        self.reset("", data=base)
        self._loaded.clear()
        self.root.set_label(self._label(base))
        if base != self.env.fs_root:
            self.root.add_leaf(Text(".. (go up)", style="dim"))
        self.place(self.agent)

    def on_tree_node_expanded(self, event: Tree.NodeExpanded) -> None:
        self._load(event.node)

    def _label(self, path: Path) -> Text:
        name = self.env.short(path) if path == self.root.data else path.name
        here = path == self.agent
        text = Text("◉ " if here else "")
        text.append(name)
        if path != self.env.fs_root and any(os.path.exists(path / hint) for hint in _HINTS):
            text.append(" •", style="yellow")  # has instruction files
        if here:
            text.append("  ← agent")
            text.stylize("bold reverse")
        return text

    def _load(self, node: TreeNode[Path]) -> None:
        directory = node.data
        if directory in self._loaded:
            return
        self._loaded.add(directory)
        try:
            with os.scandir(directory) as entries:
                folders = [Path(e.path) for e in entries if e.is_dir()]
        except OSError:
            folders = []
        for folder in sorted(folders, key=lambda p: p.name.lower()):
            hidden = folder.name.startswith(".") or folder.name in IGNORED_DIRS
            if not hidden or is_within(self.agent, folder):
                node.add(self._label(folder), data=folder, allow_expand=True)

    def _child(self, node: TreeNode[Path], path: Path) -> TreeNode[Path] | None:
        return next((child for child in node.children if child.data == path), None)

    def place(self, path: Path) -> None:
        """Put the agent in `path`, opening the folders that lead to it."""
        previous, self.agent = self.agent, path
        node, current = self.root, self.root.data
        parts = path.relative_to(current).parts if is_within(path, current) else ()
        for part in parts:
            self._load(node)
            node.expand()
            current = current / part
            child = self._child(node, current)
            if child is None:
                child = node.add(self._label(current), data=current)
            node = child
        self._load(node)
        node.expand()
        pending = [self.root]
        while pending:
            row = pending.pop()
            if row.data in (previous, path):
                row.set_label(self._label(row.data))
            pending.extend(row.children)
        if is_within(path, self.root.data):
            self.call_after_refresh(self.move_cursor, node)
