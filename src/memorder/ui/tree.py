"""Reading list of one agent."""

from __future__ import annotations

from pathlib import Path

from rich.text import Text
from textual.widgets import Tree
from textual.widgets.tree import TreeNode

from ..env import Env
from ..model import Node, Scan


def label(node: Node, name: str, reader: str | None) -> Text:
    text = Text()
    if node.number is not None:
        text.append(f"{node.number:>2}. ", style="bold")
    text.append(name)
    if reader:
        text.append(f"  [{reader}]", style="cyan" if reader == "both agents" else "magenta")
    if node.notes:
        text.append(f"  ({'; '.join(node.notes)})", style="italic")
    if node.number is None:
        text.stylize("dim")
    return text


class FileTree(Tree[Node]):
    def __init__(self, **options) -> None:
        super().__init__("", **options)
        self.show_root = False
        self.auto_expand = False  # selecting a file does not collapse its imports

    def scanning(self) -> None:
        self.clear()
        self.root.add_leaf(Text("Scanning...", style="italic"))

    def find(self, path: Path) -> TreeNode | None:
        """First row showing `path`."""
        pending = list(self.root.children)
        while pending:
            row = pending.pop(0)
            if row.data and row.data.path == path:
                return row
            pending[:0] = row.children
        return None

    def fill(self, env: Env, scan: Scan, other: Scan, *, pending: bool = False) -> None:
        """`other`: the other agent's scan, to tell who reads each file.

        `pending`: the on-demand search is still running.
        """
        cursor = self.cursor_node
        previous = cursor.data.path if cursor and cursor.data else None
        shared = {n.path.resolve() for n in other.loaded() if n.path}
        self.clear()

        def add(parent: TreeNode, node: Node, top: bool) -> None:
            name = env.short(node.path) if top and node.path else node.label
            reader = None
            if node.number is not None and node.path:
                reader = "both agents" if node.path.resolve() in shared else f"{scan.agent} only"
            if not node.children:
                parent.add_leaf(label(node, name, reader), data=node)
                return
            branch = parent.add(label(node, name, reader), data=node, expand=True)
            for child in node.children:
                add(branch, child, False)

        for group in scan.groups:
            branch = self.root.add(Text(group.title, style="bold"), expand=True)
            for node in group.nodes:
                add(branch, node, True)
        if pending:
            self.root.add_leaf(Text("Searching subfolders...", style="italic"))
        elif scan.on_demand.nodes:
            branch = self.root.add(Text("Later, on demand", style="dim bold"), expand=True)
            for node in scan.on_demand.nodes:
                add(branch, node, True)
        for group in (scan.agents, scan.commands):
            if group.nodes:
                branch = self.root.add(Text(group.title, style="bold"), expand=True)
                for node in group.nodes:
                    add(branch, node, True)
        for warning in scan.warnings:
            self.root.add_leaf(Text(f"⚠ {warning}", style="yellow"))
        if not self.root.children:
            self.root.add_leaf(Text("No instruction files", style="dim"))
        if previous and (row := self.find(previous)):
            self.call_after_refresh(self.move_cursor, row)
