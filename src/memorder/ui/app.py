from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Footer, Static, TabbedContent, TabPane, Tree
from textual.worker import get_current_worker

from .. import fileio
from ..discovery import scan_all
from ..discovery.targets import suggestions
from ..env import Env
from ..model import Node, Scan
from .dialogs import Choice, NewFile
from .editor import EditorPane
from .folders import FolderTree
from .tree import FileTree


class MemorderApp(App[None]):
    TITLE = "memorder"
    ENABLE_COMMAND_PALETTE = False
    CSS = """
    #left { width: 50%; }
    #folders { height: 40%; border: round $primary; }
    #trees { height: 1fr; }
    .summary { height: auto; padding: 0 1; background: $panel; }
    #editor { width: 1fr; }
    #status { height: auto; padding: 0 1; background: $panel; }
    FileTree { height: 1fr; }
    """
    BINDINGS = [
        Binding("ctrl+s", "save", "Save", priority=True),
        Binding("ctrl+q", "quit", "Quit", priority=True),
        Binding("r", "rescan", "Rescan"),
        Binding("n", "new_file", "New file"),
        Binding("d,delete", "delete_file", "Delete file"),
    ]

    def __init__(self, env: Env) -> None:
        super().__init__()
        self.env = env

    def compose(self) -> ComposeResult:
        with Horizontal():
            with Vertical(id="left"):
                folders = FolderTree(self.env, id="folders")
                folders.border_title = "Where is the agent? Enter or click to move it"
                yield folders
                with TabbedContent(id="trees"):
                    for agent, title in (("claude", "Claude Code"), ("opencode", "OpenCode")):
                        with TabPane(title, id=agent):
                            yield Static("", id=f"{agent}-summary", classes="summary", markup=False)
                            yield FileTree(id=f"{agent}-tree")
            yield EditorPane(self.env, id="editor")
        yield Footer()

    def on_mount(self) -> None:
        self.sub_title = self.env.short(self.env.cwd)
        self.query_one("#claude-tree").focus()
        self.start_scan()

    @property
    def editor(self) -> EditorPane:
        return self.screen_stack[0].query_one(EditorPane)

    # --- scan -----------------------------------------------------------------

    def tree(self, tree_id: str) -> FileTree:
        return self.screen_stack[0].query_one(f"#{tree_id}-tree", FileTree)

    def start_scan(self, then: Callable[[], object] | None = None, *, quiet: bool = False) -> None:
        """`quiet`: keep the current lists on screen until the new ones are ready."""
        if not quiet:
            for agent in ("claude", "opencode"):
                self.tree(agent).scanning()
                self.summary(agent, "Scanning...")
        self.scan(self.env, then, quiet)

    @work(thread=True, exclusive=True)
    def scan(self, env: Env, then: Callable[[], object] | None, quiet: bool) -> None:
        worker = get_current_worker()
        try:
            if not quiet:  # what is read at launch is fast: show it first
                scans = scan_all(env, subfolders=False)
                if not worker.is_cancelled:
                    self.call_from_thread(self.show_scans, env, scans, None, True)
            scans = scan_all(env, stop=lambda: worker.is_cancelled)
        except OSError as error:
            self.call_from_thread(self.notify, f"Scan failed: {error}", severity="error")
            return
        if not worker.is_cancelled:
            self.call_from_thread(self.show_scans, env, scans, then, False)

    def summary(self, agent: str, text: str) -> None:
        self.screen_stack[0].query_one(f"#{agent}-summary", Static).update(text)

    def show_scans(
        self, env: Env, scans: list[Scan], then: Callable[[], object] | None, pending: bool
    ) -> None:
        if env is not self.env:  # the agent has moved since
            return
        claude, opencode = scans
        for agent, scan, other in (("claude", claude, opencode), ("opencode", opencode, claude)):
            self.tree(agent).fill(env, scan, other, pending=pending)
            count = len(scan.loaded())
            read = f"reads {count} file{'s' if count > 1 else ''} at launch, in this order:" if count else "reads no instruction file at launch."
            self.summary(agent, f"{scan.agent} started in {env.short(env.cwd)} {read}")
        if then:
            self.call_after_refresh(then)

    def move_agent(self, directory: Path) -> None:
        directory = directory.resolve()
        if directory == self.env.cwd or not directory.is_dir():
            return
        self.env = replace(self.env, cwd=directory)
        self.editor.env = self.env
        self.sub_title = self.env.short(directory)
        folders = self.screen_stack[0].query_one(FolderTree)
        folders.env = self.env
        folders.place(directory)
        self.start_scan()

    def action_rescan(self) -> None:
        if isinstance(self.screen, ModalScreen):
            return
        self.start_scan(lambda: self.notify("Rescanned", timeout=2))
        editor = self.editor
        if editor.node and not editor.dirty:
            editor.show(editor.node)

    # --- new file -------------------------------------------------------------

    def action_new_file(self) -> None:
        if isinstance(self.screen, ModalScreen):
            return
        agent = self.screen_stack[0].query_one(TabbedContent).active
        title = {"claude": "Claude Code", "opencode": "OpenCode"}[agent]
        choices = [self.env.short(p) for p in suggestions(self.env, agent)]

        def ask() -> None:
            self.push_screen(NewFile(title, choices), lambda value: self.create(value, agent))

        self.unless_unsaved(ask)

    def create(self, value: str | None, agent: str) -> None:
        if not value:
            return
        path = self.env.expand_user(value)
        path = Path(os.path.normpath(path if path.is_absolute() else self.env.cwd / path))
        try:
            fileio.create(path)
        except fileio.SaveError as error:
            self.notify(str(error), severity="error", markup=False)
            return
        self.editor.show(Node(path.name, path=path))
        self.editor.area.focus()

        def reveal() -> None:
            tree = self.tree(agent)
            row = tree.find(path)
            if row is None:
                self.notify(
                    "Created, but this agent does not read a file at that location.",
                    severity="warning",
                )
                return
            tree.move_cursor(row)
            if not self.editor.dirty:
                self.editor.node = row.data
                self.editor.refresh_status()

        self.start_scan(reveal, quiet=True)

    # --- delete ---------------------------------------------------------------

    def action_delete_file(self) -> None:
        # Only from a reading list, so that the highlighted file is the one meant.
        if not isinstance(self.focused, FileTree):
            return
        row = self.focused.cursor_node
        path = row.data.path if row and row.data else None
        if path is None or not (path.is_file() or path.is_symlink()):
            return
        question = f"Delete {self.env.short(path)}? This cannot be undone."
        if path.is_symlink():
            question += f" It is a link: only the link is removed, {self.env.short(path.resolve())} stays."
        if self.editor.dirty and self.editor.node.path == path:
            question += " Your unsaved changes will be lost."

        def answered(choice: str | None) -> None:
            if choice != "delete":
                return
            try:
                fileio.delete(path)
            except fileio.SaveError as error:
                self.notify(str(error), severity="error", markup=False)
                return
            if self.editor.node and self.editor.node.path == path:
                self.editor.clear()
            self.notify("Deleted", timeout=2)
            self.start_scan(quiet=True)

        self.push_screen(Choice(question, {"delete": "Delete"}), answered)

    # --- navigation -----------------------------------------------------------

    def on_tree_node_selected(self, event: Tree.NodeSelected) -> None:
        node = event.node.data
        if isinstance(event.control, FolderTree):
            if node is None:
                event.control.go_up()
            else:
                self.move_agent(node)
            return
        current = self.editor.node
        if node is None or (current and (node.path, node.inline) == (current.path, current.inline)):
            return
        self.unless_unsaved(lambda: self.editor.show(node))

    def unless_unsaved(self, then: Callable[[], object]) -> None:
        """Run `then` once unsaved changes have been dealt with."""
        if not self.editor.dirty:
            then()
            return

        def answered(choice: str | None) -> None:
            if choice == "save":
                self.save(then)
            elif choice == "discard":
                editor = self.editor
                editor.area.load_text(editor.document.text)
                then()

        name = self.env.short(self.editor.document.path)
        self.push_screen(
            Choice(
                f"Unsaved changes in {name}.",
                {"save": "Save", "discard": "Discard"},
            ),
            answered,
        )

    async def action_quit(self) -> None:
        if not isinstance(self.screen, ModalScreen):
            self.unless_unsaved(self.exit)

    # --- saving ---------------------------------------------------------------

    def action_save(self) -> None:
        if not isinstance(self.screen, ModalScreen):
            self.save()

    def save(self, then: Callable[[], object] | None = None, force: bool = False) -> None:
        editor = self.editor
        if not editor.dirty:
            if then:
                then()
            return
        try:
            document = fileio.save(editor.document, editor.area.text, force=force)
        except fileio.Conflict:
            self.ask_conflict(then)
            return
        except (OSError, fileio.SaveError) as error:
            self.notify(str(error), severity="error", markup=False)
            return
        editor.adopt(document)
        self.notify("Saved", timeout=2)
        self.start_scan(quiet=True)  # imports or `paths` may have changed
        if then:
            then()

    def ask_conflict(self, then: Callable[[], object] | None) -> None:
        def answered(choice: str | None) -> None:
            if choice == "overwrite":
                self.save(then, force=True)
            elif choice == "reload":
                self.editor.show(self.editor.node)
                if then:
                    then()

        self.push_screen(
            Choice(
                "The file changed on disk since it was opened.",
                {"overwrite": "Overwrite", "reload": "Reload (lose my changes)"},
            ),
            answered,
        )
