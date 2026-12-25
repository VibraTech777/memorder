"""Right-hand pane: a status line and the file content."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Vertical
from textual.widgets import Static, TextArea

from .. import fileio
from ..env import Env
from ..model import Node


class EditorPane(Vertical):
    def __init__(self, env: Env, **options) -> None:
        super().__init__(**options)
        self.env = env
        self.node: Node | None = None
        self.document: fileio.Document | None = None

    def compose(self) -> ComposeResult:
        yield Static("Select a file", id="status", markup=False)
        yield TextArea(id="text", read_only=True, soft_wrap=True, tab_behavior="indent")

    @property
    def area(self) -> TextArea:
        return self.query_one(TextArea)

    @property
    def dirty(self) -> bool:
        return (
            self.document is not None
            and not self.document.readonly
            and self.area.text != self.document.text
        )

    def show(self, node: Node) -> None:
        self.node, self.document = node, None
        text, problem = node.inline or "", None
        if node.path:
            try:
                self.document = fileio.load(node.path)
                text = self.document.text
            except (OSError, fileio.SaveError) as error:
                problem = f"Unreadable: {error}"
        self.area.load_text(text)
        self.area.read_only = self.document is None or bool(self.document.readonly)
        self.refresh_status(problem)

    def clear(self) -> None:
        self.node, self.document = None, None
        self.area.load_text("")
        self.area.read_only = True
        self.query_one("#status", Static).update("Select a file")

    def adopt(self, document: fileio.Document) -> None:
        """After saving: keep the cursor and undo history."""
        self.document = document
        self.refresh_status()

    def refresh_status(self, problem: str | None = None) -> None:
        node = self.node
        if node is None:
            return
        parts = [self.env.short(node.path) if node.path else node.label]
        if self.document:
            if self.document.path != self.document.target:
                parts.append(f"→ {self.env.short(self.document.target)}")
            if self.document.readonly:
                parts.append(f"READ-ONLY: {self.document.readonly}")
            elif self.dirty:
                parts.append("● modified")
        else:
            parts.append(problem or ("read-only" if node.inline else "no content"))
        parts.extend(node.notes)
        self.query_one("#status", Static).update("  ·  ".join(parts))

    def on_text_area_changed(self) -> None:
        self.refresh_status()
