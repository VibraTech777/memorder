import json
import re

import pytest

from memorder.discovery import scan_claude, scan_opencode

MEMORY = "~/.local/share/opencode/files/memory"


def claude_memory(box, directory=None):
    slug = re.sub(r"[^A-Za-z0-9]", "-", str(directory or box.project))
    return f"~/.claude/projects/{slug}/memory"


def test_auto_memory_is_read_last(box):
    memory = claude_memory(box)
    box.write("~/.claude/CLAUDE.md")
    box.write("CLAUDE.local.md")
    box.write(f"{memory}/MEMORY.md", "@not-an-import.md\n")
    box.write(f"{memory}/topic.md")
    box.write(f"{memory}/not-an-import.md")
    scan = scan_claude(box.env())
    assert [n.path.name for n in scan.loaded()] == ["CLAUDE.md", "CLAUDE.local.md", "MEMORY.md"]
    assert sorted(n.path.name for n in scan.on_demand.walk()) == ["not-an-import.md", "topic.md"]


def test_auto_memory_follows_the_repository(box):
    (box.project / ".git").mkdir()
    box.write(f"{claude_memory(box)}/MEMORY.md")
    box.write("sub/x.txt")
    assert len(scan_claude(box.env(cwd="sub")).loaded()) == 1


def test_auto_memory_custom_directory_and_config_dir(box):
    box.write("~/.claude/settings.json", json.dumps({"autoMemoryDirectory": "~/mine"}))
    box.write("~/mine/MEMORY.md")
    assert box.loaded(scan_claude(box.env())) == ["~/mine/MEMORY.md"]
    slug = "work"
    box.write(f"~/cfg/projects/{slug}/memory/MEMORY.md")
    env = box.env(CLAUDE_CONFIG_DIR=str(box.home / "cfg"), CLAUDE_CODE_PROJECT_DIR_NAME=slug)
    assert box.loaded(scan_claude(env)) == [f"~/cfg/projects/{slug}/memory/MEMORY.md"]


@pytest.mark.parametrize(
    "setting, environ, active",
    [
        (False, {}, False),
        (False, {"CLAUDE_CODE_DISABLE_AUTO_MEMORY": "0"}, True),
        (True, {"CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1"}, False),
        (True, {"CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1"}, False),
    ],
)
def test_auto_memory_switches(box, setting, environ, active):
    box.write(".claude/settings.local.json", json.dumps({"autoMemoryEnabled": setting}))
    box.write(f"{claude_memory(box)}/MEMORY.md")
    assert bool(scan_claude(box.env(**environ)).loaded()) is active


def test_long_memory_index_is_flagged(box):
    box.write(f"{claude_memory(box)}/MEMORY.md", "line\n" * 201)
    assert scan_claude(box.env()).loaded()[0].notes == ["only the first 200 lines / 25 KB are loaded"]


def test_subagent_memory_is_on_demand(box):
    box.write("~/.claude/agent-memory/reviewer/MEMORY.md")
    box.write(".claude/agent-memory/helper/MEMORY.md")
    box.write(".claude/agent-memory-local/helper/MEMORY.md")
    scan = scan_claude(box.env())
    assert box.loaded(scan) == []
    assert len(box.lazy(scan)) == 3


@pytest.mark.parametrize(
    "config, environ, active",
    [
        ({}, {}, False),
        ({"experimental": {"home_memory": True}}, {}, True),
        ({"experimental": {"all_flags": True}}, {}, True),
        ({"experimental": {"home_memory": True}}, {"OPENCODE_FLAGS": "-home_memory"}, False),
        ({}, {"OPENCODE_FLAGS": "home_memory"}, True),
    ],
)
def test_opencode_memory_needs_its_flag(box, config, environ, active):
    box.write("~/.config/opencode/opencode.json", json.dumps(config))
    box.write(f"{MEMORY}/projects/app/notes.md")
    scan = scan_opencode(box.env(**environ))
    assert box.loaded(scan) == []  # never loaded at launch
    [node] = scan.on_demand.walk()
    assert node.active is active
