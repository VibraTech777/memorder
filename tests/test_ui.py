"""The interface, driven without a terminal."""

import asyncio
import threading

from textual.widgets import Input, OptionList, Static, TextArea

from memorder.discovery import scan_all
from memorder.ui.app import MemorderApp
from memorder.ui.dialogs import Choice, NewFile
from memorder.ui.folders import FolderTree
from memorder.ui.tree import FileTree


def drive(box, scenario):
    async def main():
        app = MemorderApp(box.env())
        async with app.run_test(size=(120, 40)) as pilot:
            await app.workers.wait_for_complete()
            await pilot.pause()
            await scenario(app, pilot)

    asyncio.run(main())


async def select(app, pilot, name):
    tree = app.query_one("#claude-tree", FileTree)

    def find(node):
        if node.data and node.data.path.name == name:
            return node
        return next((found for child in node.children if (found := find(child))), None)

    tree.select_node(find(tree.root))
    await pilot.pause()


def test_edit_and_save(box):
    path = box.write("CLAUDE.md", "one\n")

    async def scenario(app, pilot):
        await select(app, pilot, "CLAUDE.md")
        app.query_one(TextArea).focus()
        await pilot.press("r", "ctrl+s")  # "r" is typed into the editor
        assert path.read_text() == "rone\n"
        assert not app.editor.dirty

    drive(box, scenario)


def test_switching_file_asks_first(box):
    a = box.write("CLAUDE.md", "a\n")
    box.write("CLAUDE.local.md", "b\n")

    async def scenario(app, pilot):
        await select(app, pilot, "CLAUDE.md")
        app.editor.area.insert("z")
        await select(app, pilot, "CLAUDE.local.md")
        assert isinstance(app.screen, Choice)
        await pilot.press("escape")
        assert app.editor.area.text == "za\n"
        await select(app, pilot, "CLAUDE.local.md")
        await pilot.click("#discard")
        await pilot.pause()
        assert app.editor.area.text == "b\n"
        assert a.read_text() == "a\n"

    drive(box, scenario)


def test_quit_asks_and_can_save(box):
    path = box.write("CLAUDE.md", "a\n")

    async def scenario(app, pilot):
        await select(app, pilot, "CLAUDE.md")
        app.editor.area.insert("z")
        await pilot.press("ctrl+q")
        assert isinstance(app.screen, Choice)
        await pilot.click("#save")
        await pilot.pause()
        assert path.read_text() == "za\n"

    drive(box, scenario)


def test_conflict_warns_before_overwriting(box):
    path = box.write("CLAUDE.md", "a\n")

    async def scenario(app, pilot):
        await select(app, pilot, "CLAUDE.md")
        app.editor.area.insert("z")
        path.write_text("elsewhere\n")
        await pilot.press("ctrl+s")
        assert isinstance(app.screen, Choice)
        assert path.read_text() == "elsewhere\n"
        await pilot.click("#overwrite")
        await pilot.pause()
        assert path.read_text() == "za\n"

    drive(box, scenario)


def test_rescan_finds_new_files(box):
    box.write("CLAUDE.md")

    async def scenario(app, pilot):
        box.write("CLAUDE.local.md")
        await pilot.press("r")
        await app.workers.wait_for_complete()
        await pilot.pause()
        await select(app, pilot, "CLAUDE.local.md")
        assert app.editor.node.number == 2

    drive(box, scenario)


def test_selecting_a_file_keeps_its_imports_visible(box):
    box.write("CLAUDE.md", "@a.md\n")
    box.write("a.md")

    async def scenario(app, pilot):
        await select(app, pilot, "CLAUDE.md")
        tree = app.query_one("#claude-tree", FileTree)
        assert tree.cursor_node.is_expanded

    drive(box, scenario)


def rows(tree):
    pending = list(tree.root.children)
    while pending:
        row = pending.pop(0)
        yield row
        pending[:0] = row.children


def test_rows_are_in_load_order_from_the_top(box):
    for path in ["~/.claude/CLAUDE.md", "~/work/CLAUDE.md", "CLAUDE.local.md", ".claude/rules/r.md"]:
        box.write(path)
    box.write("CLAUDE.md", "@a.md @b.md\n")
    box.write("a.md", "@c.md\n")
    box.write("b.md")
    box.write("c.md")

    async def scenario(app, pilot):
        tree = app.query_one("#claude-tree", FileTree)
        visible = [tree.get_node_at_line(i) for i in range(tree.last_line + 1)]
        numbers = [r.data.number for r in visible if r.data and r.data.number]
        assert numbers == list(range(1, 9))  # nothing hidden, nothing out of order

    drive(box, scenario)


def test_scanning_message(box, monkeypatch):
    release = threading.Event()

    def slow_scan(env, **options):
        release.wait(5)
        return scan_all(env, **options)

    monkeypatch.setattr("memorder.ui.app.scan_all", slow_scan)

    async def main():
        app = MemorderApp(box.env())
        async with app.run_test() as pilot:
            await pilot.pause()
            tree = app.query_one("#claude-tree", FileTree)
            assert [str(r.label) for r in rows(tree)] == ["Scanning..."]
            release.set()
            await app.workers.wait_for_complete()
            await pilot.pause()
            assert "Scanning..." not in [str(r.label) for r in rows(tree)]

    asyncio.run(main())


async def new_file(app, pilot, value):
    await pilot.press("n")
    assert isinstance(app.screen, NewFile)
    app.screen.query_one(Input).value = value
    await pilot.click("#create")
    await pilot.pause()
    await app.workers.wait_for_complete()
    await pilot.pause()


def test_create_a_file_then_edit_it(box):
    async def scenario(app, pilot):
        await new_file(app, pilot, ".claude/rules/new-rule.md")
        path = box.path(".claude/rules/new-rule.md")
        assert path.read_text() == ""
        assert app.editor.node.number == 1
        await pilot.press("h", "i", "ctrl+s")
        assert path.read_text() == "hi"

    drive(box, scenario)


def test_picking_a_suggestion_fills_the_path(box):
    async def scenario(app, pilot):
        await pilot.press("n")
        options = app.screen.query_one(OptionList)
        options.focus()
        await pilot.press("enter")
        assert app.screen.query_one(Input).value == "~/.claude/CLAUDE.md"
        await pilot.press("enter")
        await pilot.pause()
        assert box.path("~/.claude/CLAUDE.md").is_file()

    drive(box, scenario)


def test_create_never_overwrites(box):
    path = box.write("CLAUDE.md", "keep me\n")

    async def scenario(app, pilot):
        await new_file(app, pilot, "CLAUDE.md")
        assert path.read_text() == "keep me\n"

    drive(box, scenario)


async def settle(app, pilot):
    await pilot.pause()
    await app.workers.wait_for_complete()
    await pilot.pause()


def test_moving_the_agent_updates_the_reading_list(box):
    box.write("CLAUDE.md")
    box.write("sub/CLAUDE.md")

    async def scenario(app, pilot):
        tree = app.query_one("#claude-tree", FileTree)
        assert tree.find(box.path("sub/CLAUDE.md")).data.number is None
        folders = app.query_one(FolderTree)
        sub = next(c for c in folders.cursor_node.children if c.data == box.path("sub"))
        folders.select_node(sub)
        await settle(app, pilot)
        assert app.env.cwd == box.path("sub") == folders.agent
        assert tree.find(box.path("sub/CLAUDE.md")).data.number == 2
        summary = str(app.query_one("#claude-summary", Static).render())
        assert "started in ~/work/proj/sub reads 2 files" in summary
        assert "← agent" in str(folders.cursor_node.label)

    drive(box, scenario)


def test_each_file_says_who_reads_it(box):
    box.write("~/.claude/CLAUDE.md")
    box.write("CLAUDE.local.md")

    async def scenario(app, pilot):
        claude = app.query_one("#claude-tree", FileTree)
        shared = str(claude.find(box.path("~/.claude/CLAUDE.md")).label)
        assert "[both agents]" in shared and "~/.claude/CLAUDE.md" in shared
        assert "[Claude Code only]" in str(claude.find(box.path("CLAUDE.local.md")).label)
        opencode = app.query_one("#opencode-tree", FileTree)
        assert "fallback" in str(opencode.find(box.path("~/.claude/CLAUDE.md")).label)

    drive(box, scenario)


def test_folder_explorer_starts_at_home_and_can_go_up(box):
    async def scenario(app, pilot):
        folders = app.query_one(FolderTree)
        assert folders.root.data == box.home
        assert folders.cursor_node.data == box.project
        folders.select_node(folders.root.children[0])  # ".. (go up)"
        await settle(app, pilot)
        assert folders.root.data == box.home.parent
        assert app.env.cwd == box.project  # going up does not move the agent
        assert folders.cursor_node.data == box.project

    drive(box, scenario)


def test_delete_asks_first(box):
    path = box.write("CLAUDE.md")

    async def scenario(app, pilot):
        await select(app, pilot, "CLAUDE.md")
        await pilot.press("d")
        assert isinstance(app.screen, Choice)
        await pilot.press("enter")  # "Cancel" has the focus
        await pilot.pause()
        assert path.is_file()
        await pilot.press("d")
        await pilot.click("#delete")
        await settle(app, pilot)
        assert not path.exists()
        assert app.editor.node is None and app.editor.area.text == ""
        assert app.query_one("#claude-tree", FileTree).find(path) is None

    drive(box, scenario)


def test_d_in_the_editor_is_just_a_letter(box):
    path = box.write("CLAUDE.md", "x")

    async def scenario(app, pilot):
        await select(app, pilot, "CLAUDE.md")
        app.editor.area.focus()
        await pilot.press("d")
        assert not isinstance(app.screen, Choice)
        assert app.editor.area.text == "dx" and path.is_file()

    drive(box, scenario)
