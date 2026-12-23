import json

import pytest

from memorder.discovery import scan_opencode

P = "~/work/proj"
G = "~/.config/opencode"


def config(box, path, *instructions):
    box.write(path, json.dumps({"instructions": list(instructions)}))


def test_order_global_nearest_first_then_instructions(box):
    for path in [f"{G}/AGENTS.md", "~/AGENTS.md", "~/work/AGENTS.md", "AGENTS.md", "extra.md"]:
        box.write(path)
    config(box, "opencode.json", "extra.md")
    assert box.loaded(scan_opencode(box.env())) == [
        f"{G}/AGENTS.md",
        f"{P}/AGENTS.md",
        "~/work/AGENTS.md",
        "~/AGENTS.md",
        f"{P}/extra.md",
    ]


def test_global_falls_back_to_claude_md(box):
    box.write("~/.claude/CLAUDE.md")
    assert box.loaded(scan_opencode(box.env())) == ["~/.claude/CLAUDE.md"]
    box.write(f"{G}/AGENTS.md")
    scan = scan_opencode(box.env())
    assert box.loaded(scan) == [f"{G}/AGENTS.md"]
    assert not box.node(scan, "~/.claude/CLAUDE.md").active


def test_each_directory_picks_agents_then_claude(box):
    box.write("~/work/CLAUDE.md")
    box.write("AGENTS.md")
    box.write("CLAUDE.md")
    assert box.loaded(scan_opencode(box.env())) == [f"{P}/AGENTS.md", "~/work/CLAUDE.md"]


def test_climbs_above_repo_root_up_to_home(box):
    (box.project / ".git").mkdir()
    box.write("~/work/AGENTS.md")
    assert box.loaded(scan_opencode(box.env())) == ["~/work/AGENTS.md"]


def test_outside_home_stops_at_project_root(box):
    (box.root / "srv/repo/.git").mkdir(parents=True)
    box.write("/srv/AGENTS.md")
    box.write("/srv/repo/AGENTS.md")
    box.write("/srv/repo/a/AGENTS.md")
    assert box.loaded(scan_opencode(box.env(cwd="/srv/repo/a"))) == [
        "srv/repo/a/AGENTS.md",
        "srv/repo/AGENTS.md",
    ]


def test_outside_home_without_repo_reads_cwd_only(box):
    box.write("/srv/AGENTS.md")
    box.write("/srv/a/AGENTS.md")
    assert box.loaded(scan_opencode(box.env(cwd="/srv/a"))) == ["srv/a/AGENTS.md"]


def test_config_order_and_dedup(box):
    for name in ["g", "explicit", "far", "near", "dot", "content", "system"]:
        box.write(f"~/i/{name}.md")
    config(box, "/etc/opencode/opencode.json", "~/i/system.md")
    config(box, f"{G}/opencode.json", "~/i/g.md")
    config(box, "~/custom.json", "~/i/explicit.md")
    config(box, "~/work/opencode.json", "~/i/far.md", "~/i/g.md")
    box.write("opencode.jsonc", '// comment\n{"instructions": ["~/i/near.md",],}\n')
    config(box, ".opencode/opencode.json", "~/i/dot.md")
    env = box.env(
        OPENCODE_CONFIG=str(box.home / "custom.json"),
        OPENCODE_CONFIG_CONTENT='{"instructions": ["~/i/content.md"]}',
    )
    assert box.loaded(scan_opencode(env)) == [
        f"~/i/{n}.md" for n in ["g", "explicit", "far", "near", "dot", "content", "system"]
    ]


def test_instruction_globs_urls_and_env_substitution(box):
    box.write("docs/b.md")
    box.write("docs/a.md")
    box.write("~/x/e.md")
    config(box, "opencode.json", "docs/*.md", "https://example.com/r.md", "{env:EXTRA}/e.md", "nope.md")
    scan = scan_opencode(box.env(EXTRA=str(box.home / "x")))
    assert box.loaded(scan) == [
        f"{P}/docs/a.md",
        f"{P}/docs/b.md",
        "https://example.com/r.md",
        "~/x/e.md",
    ]
    assert [n.notes for n in scan.walk() if not n.active] == [["no file"]]


def test_relative_instructions_search_up_to_repo_root(box):
    (box.project / ".git").mkdir()
    box.write("R.md")
    box.write("a/R.md")
    box.write("~/work/R.md")
    config(box, "opencode.json", "R.md")
    assert box.loaded(scan_opencode(box.env(cwd="a"))) == [f"{P}/R.md", f"{P}/a/R.md"]


@pytest.mark.parametrize("name", ["OPENCODE_DISABLE_CLAUDE_CODE", "OPENCODE_DISABLE_CLAUDE_CODE_PROMPT"])
def test_disable_claude(box, name):
    box.write("~/.claude/CLAUDE.md")
    box.write("CLAUDE.md")
    assert box.loaded(scan_opencode(box.env(**{name: "1"}))) == []


def test_disable_project_config(box):
    box.write(f"{G}/AGENTS.md")
    box.write(f"{G}/rel.md")
    box.write("AGENTS.md")
    box.write("rel.md")
    config(box, f"{G}/opencode.json", "rel.md")
    env = box.env(OPENCODE_DISABLE_PROJECT_CONFIG="true")
    assert box.loaded(scan_opencode(env)) == [f"{G}/AGENTS.md", f"{G}/rel.md"]


def test_config_dir_variables(box):
    box.write("~/x/opencode/AGENTS.md")
    assert box.loaded(scan_opencode(box.env(XDG_CONFIG_HOME=str(box.home / "x")))) == ["~/x/opencode/AGENTS.md"]
    env = box.env(OPENCODE_CONFIG_DIR=str(box.home / "x/opencode"))
    assert box.loaded(scan_opencode(env)) == ["~/x/opencode/AGENTS.md"]


def test_subdirectories_are_on_demand_and_imports_ignored(box):
    box.write("AGENTS.md", "@other.md\n")
    box.write("other.md")
    box.write("sub/CLAUDE.md")
    box.write("node_modules/p/AGENTS.md")
    scan = scan_opencode(box.env())
    assert box.loaded(scan) == [f"{P}/AGENTS.md"]
    assert box.lazy(scan) == [f"{P}/sub/CLAUDE.md"]


def test_large_file_is_skipped(box):
    box.write("AGENTS.md", "x" * (512 * 1024 + 1))
    box.write("CLAUDE.md")
    assert box.loaded(scan_opencode(box.env())) == [f"{P}/CLAUDE.md"]
