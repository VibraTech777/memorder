import json
import os

import pytest

from memorder.discovery import scan_claude

P = "~/work/proj"


def settings(box, path, **data):
    box.write(path, json.dumps(data))


def mode(box, value):
    settings(
        box,
        "~/.claude/settings.json",
        pluginConfigs={"cc-plugin-agents-md@builtin": {"options": {"instructionFiles": value}}},
    )


def approve(box):
    settings(box, "~/.claude.json", projects={str(box.project): {"hasClaudeMdExternalIncludesApproved": True}})


def test_full_order(box):
    for path in [
        "/etc/claude-code/CLAUDE.md",
        "~/.claude/CLAUDE.md",
        "~/.claude/rules/u.md",
        "~/work/CLAUDE.md",
        "~/work/CLAUDE.local.md",
        "CLAUDE.md",
        ".claude/CLAUDE.md",
        ".claude/rules/r.md",
        "CLAUDE.local.md",
    ]:
        box.write(path)
    assert box.loaded(scan_claude(box.env())) == [
        "etc/claude-code/CLAUDE.md",
        "~/.claude/CLAUDE.md",
        "~/.claude/rules/u.md",
        "~/work/CLAUDE.md",
        "~/work/CLAUDE.local.md",
        f"{P}/CLAUDE.md",
        f"{P}/.claude/CLAUDE.md",
        f"{P}/.claude/rules/r.md",
        f"{P}/CLAUDE.local.md",
    ]


def test_filesystem_root_is_skipped(box):
    box.write("/CLAUDE.md")
    assert box.loaded(scan_claude(box.env())) == []


def test_managed_claude_md_key(box):
    settings(box, "/etc/claude-code/managed-settings.json", claudeMd="Always test.")
    scan = scan_claude(box.env())
    assert scan.groups[0].nodes[0].inline == "Always test."


def test_config_dir_replaces_dot_claude(box):
    box.write("~/.claude/CLAUDE.md")
    box.write("~/.claude/rules/old.md")
    box.write("~/cfg/CLAUDE.md")
    box.write("~/cfg/rules/new.md")
    env = box.env(CLAUDE_CONFIG_DIR=str(box.home / "cfg"))
    assert box.loaded(scan_claude(env)) == ["~/cfg/CLAUDE.md", "~/cfg/rules/new.md"]


def test_rules_keep_filesystem_order_and_recurse(box):
    for name in ["b", "a", "z", "sub/c"]:
        box.write(f".claude/rules/{name}.md")

    def listing(directory):
        for entry in os.scandir(directory):
            if entry.is_dir():
                yield from listing(entry.path)
            else:
                yield str(entry.path)

    scan = scan_claude(box.env())
    assert [str(n.path) for n in scan.loaded()] == list(listing(box.project / ".claude/rules"))


def test_path_rules_are_on_demand(box):
    box.write(".claude/rules/api.md", '---\npaths:\n  - "src/**/*.ts"\n---\nAPI\n')
    box.write("~/.claude/rules/py.md", '---\npaths: "**/*.py, *.pyi"\n---\nPy\n')
    box.write(".claude/rules/bad.md", "---\npaths: [\n---\nx\n")
    scan = scan_claude(box.env())
    assert box.loaded(scan) == [f"{P}/.claude/rules/bad.md"]
    assert sorted(box.lazy(scan)) == ["~/.claude/rules/py.md", f"{P}/.claude/rules/api.md"]
    assert "paths: **/*.py, *.pyi" in box.node(scan, "~/.claude/rules/py.md").notes


def test_subdirectories_are_on_demand(box):
    box.write("sub/CLAUDE.md")
    box.write("sub/.claude/rules/s.md")
    for ignored in ["node_modules", ".git", ".venv"]:
        box.write(f"{ignored}/p/CLAUDE.md")
    scan = scan_claude(box.env())
    assert box.loaded(scan) == []
    assert box.lazy(scan) == [f"{P}/sub/CLAUDE.md", f"{P}/sub/.claude/rules/s.md"]


def test_home_below_launch_directory_is_still_scanned(box):
    box.write("~/CLAUDE.md")
    box.write("~/.claude/CLAUDE.md")
    scan = scan_claude(box.env(cwd="/home"))
    assert box.lazy(scan) == ["~/CLAUDE.md"]


# --- AGENTS.md ----------------------------------------------------------------


def test_agents_fallback(box):
    box.write("AGENTS.md")
    box.write(".claude/AGENTS.md")
    box.write("~/.claude/CLAUDE.md")  # does not count
    box.write(".claude/rules/r.md")  # does not count
    assert box.loaded(scan_claude(box.env())) == [
        "~/.claude/CLAUDE.md",
        f"{P}/.claude/rules/r.md",
        f"{P}/AGENTS.md",
        f"{P}/.claude/AGENTS.md",
    ]


@pytest.mark.parametrize("blocker", ["CLAUDE.md", ".claude/CLAUDE.md", "~/work/CLAUDE.local.md"])
def test_agents_ignored_when_claude_md_exists(box, blocker):
    box.write("AGENTS.md")
    box.write(blocker)
    scan = scan_claude(box.env())
    node = box.node(scan, "AGENTS.md")
    assert not node.active and node.number is None


def test_excluded_claude_md_does_not_hide_agents(box):
    box.write("AGENTS.md")
    box.write("CLAUDE.md")
    settings(box, ".claude/settings.local.json", claudeMdExcludes=["**/CLAUDE.md"])
    assert box.loaded(scan_claude(box.env())) == [f"{P}/AGENTS.md"]


def test_mode_both_orders_per_directory(box):
    mode(box, "claude-md-and-agents-md")
    for path in ["~/work/CLAUDE.local.md", "~/work/AGENTS.md", "CLAUDE.md", "CLAUDE.local.md", "AGENTS.md"]:
        box.write(path)
    assert box.loaded(scan_claude(box.env())) == [
        "~/work/CLAUDE.local.md",
        "~/work/AGENTS.md",
        f"{P}/CLAUDE.md",
        f"{P}/CLAUDE.local.md",
        f"{P}/AGENTS.md",
    ]


def test_mode_both_reads_imported_agents_once(box):
    mode(box, "claude-md-and-agents-md")
    box.write("CLAUDE.md", "@AGENTS.md\n")
    box.write("AGENTS.md")
    assert box.loaded(scan_claude(box.env())) == [f"{P}/CLAUDE.md", f"{P}/AGENTS.md"]


def test_mode_claude_md_only(box):
    mode(box, "claude-md")
    box.write("AGENTS.md")
    assert box.loaded(scan_claude(box.env())) == []


def test_mode_managed_only(box):
    mode(box, "managed-only")
    for path in ["/etc/claude-code/CLAUDE.md", "~/.claude/CLAUDE.md", "CLAUDE.md", "sub/CLAUDE.md"]:
        box.write(path)
    scan = scan_claude(box.env())
    assert box.loaded(scan) == ["etc/claude-code/CLAUDE.md"]
    assert box.lazy(scan) == [f"{P}/sub/CLAUDE.md"]


def test_mode_ignored_in_project_settings(box):
    settings(
        box,
        ".claude/settings.json",
        pluginConfigs={"cc-plugin-agents-md@builtin": {"options": {"instructionFiles": "claude-md"}}},
    )
    box.write("AGENTS.md")
    assert box.loaded(scan_claude(box.env())) == [f"{P}/AGENTS.md"]


# --- imports ------------------------------------------------------------------


def test_imports_are_children_relative_to_importer(box):
    box.write("CLAUDE.md", "See @docs/a.md then @b.md.\n@c.md\n")
    box.write("docs/a.md", "@d.md\n")
    box.write("docs/d.md")
    box.write("c.md")
    scan = scan_claude(box.env())
    assert box.loaded(scan) == [f"{P}/CLAUDE.md", f"{P}/docs/a.md", f"{P}/docs/d.md", f"{P}/c.md"]
    assert [c.label for c in box.node(scan, "CLAUDE.md").children][0] == "@docs/a.md"


def test_import_depth_is_four(box):
    box.write("CLAUDE.md", "@1.md\n")
    for i in range(1, 6):
        box.write(f"{i}.md", f"@{i + 1}.md\n")
    box.write("6.md")
    scan = scan_claude(box.env())
    assert [n.path.name for n in scan.loaded()] == ["CLAUDE.md", "1.md", "2.md", "3.md", "4.md"]
    assert not box.node(scan, "5.md").active


def test_imports_skip_code_and_handle_spaces(box):
    box.write(
        "CLAUDE.md",
        "`@no1.md` and ``@no2.md``\n\n```\n@no3.md\n```\n\n    @no4.md\n\n<!-- @no5.md -->\n\n"
        "- list @My\\ Docs/a.md\n\nmail: a@no6.md et @__init__.md\n",
    )
    for i in range(1, 7):
        box.write(f"no{i}.md")
    box.write("My Docs/a.md")
    box.write("__init__.md")
    assert box.loaded(scan_claude(box.env())) == [
        f"{P}/CLAUDE.md",
        f"{P}/My Docs/a.md",
        f"{P}/__init__.md",
    ]


def test_import_cycle(box):
    box.write("CLAUDE.md", "@a.md\n")
    box.write("a.md", "@CLAUDE.md\n")
    scan = scan_claude(box.env())
    cycle = box.node(scan, "a.md").children[0]
    assert not cycle.active and cycle.notes == ["import cycle"]


def test_external_import_needs_approval(box):
    box.write("CLAUDE.md", "@~/shared.md\n")
    box.write("~/work/CLAUDE.md", "@up.md\n")
    box.write("~/work/up.md")
    box.write("~/shared.md")
    scan = scan_claude(box.env())
    assert box.loaded(scan) == ["~/work/CLAUDE.md", f"{P}/CLAUDE.md"]
    assert box.node(scan, "~/shared.md").notes == ["external import not approved"]
    approve(box)
    assert box.loaded(scan_claude(box.env())) == [
        "~/work/CLAUDE.md",
        "~/work/up.md",
        f"{P}/CLAUDE.md",
        "~/shared.md",
    ]


def test_user_imports_are_trusted(box):
    box.write("~/.claude/CLAUDE.md", "@~/shared.md\n")
    box.write("~/shared.md")
    assert box.loaded(scan_claude(box.env())) == ["~/.claude/CLAUDE.md", "~/shared.md"]


def test_symlinked_file_imports_from_its_target(box):
    box.write("real/r.md", "@x.md\n")
    box.write("real/x.md")
    box.write("x.md")
    (box.project / "CLAUDE.md").symlink_to("real/r.md")
    assert box.loaded(scan_claude(box.env())) == [f"{P}/CLAUDE.md", f"{P}/real/x.md"]


def test_external_symlinked_rule(box):
    box.write("~/shared/s.md")
    box.write("~/shared/p.md", '---\npaths: "*.ts"\n---\n')
    (box.project / ".claude/rules").mkdir(parents=True)
    (box.project / ".claude/rules/shared").symlink_to(box.home / "shared")
    assert box.loaded(scan_claude(box.env())) == []
    approve(box)
    scan = scan_claude(box.env())
    assert box.loaded(scan) == [f"{P}/.claude/rules/shared/s.md"]
    assert box.lazy(scan) == []


# --- exclusions ---------------------------------------------------------------


def test_excludes_merge_layers_and_spare_managed(box):
    box.write("/etc/claude-code/CLAUDE.md")
    box.write("~/work/CLAUDE.md")
    box.write("CLAUDE.md")
    box.write(".claude/rules/r.md")
    settings(box, "~/.claude/settings.json", claudeMdExcludes=["**/work/CLAUDE.md"])
    settings(box, ".claude/settings.json", claudeMdExcludes=[f"{box.project}/.claude/rules/**", "**/etc/**"])
    scan = scan_claude(box.env())
    assert box.loaded(scan) == ["etc/claude-code/CLAUDE.md", f"{P}/CLAUDE.md"]
    assert box.node(scan, "~/work/CLAUDE.md").notes == ["excluded by claudeMdExcludes"]


def test_local_settings_read_from_repo_root(box):
    (box.project / ".git").mkdir()
    settings(box, ".claude/settings.local.json", claudeMdExcludes=["**/CLAUDE.md"])
    box.write("sub/CLAUDE.md")
    scan = scan_claude(box.env(cwd="sub"))
    assert box.loaded(scan) == []
