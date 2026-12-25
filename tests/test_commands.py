from memorder.discovery import scan_claude, scan_opencode

OC = "~/.config/opencode"


def commands(box, scan, active=True):
    return [box.rel(n) for n in scan.commands.nodes if n.active is active]


def test_claude_commands(box):
    box.write("~/.claude/commands/deploy.md")
    box.write(".claude/commands/deploy.md")
    box.write(".claude/commands/front/component.md")
    box.write(".claude/commands/review.md")
    box.write("~/.claude/skills/review/SKILL.md")
    scan = scan_claude(box.env())
    assert commands(box, scan) == ["~/work/proj/.claude/commands/front/component.md", "~/.claude/commands/deploy.md"]
    assert commands(box, scan, active=False) == [
        "~/work/proj/.claude/commands/deploy.md",
        "~/work/proj/.claude/commands/review.md",
    ]
    assert scan.commands.nodes[1].notes == ["/front:component"]
    assert box.loaded(scan) == []


def test_opencode_commands(box):
    box.write(f"{OC}/commands/test.md")
    box.write(f"{OC}/command/git/sync.md")
    box.write(".opencode/commands/test.md")
    scan = scan_opencode(box.env())
    assert commands(box, scan) == [f"{OC}/command/git/sync.md", "~/work/proj/.opencode/commands/test.md"]
    assert commands(box, scan, active=False) == [f"{OC}/commands/test.md"]
    assert "/git/sync" in scan.commands.nodes[0].notes
    assert box.loaded(scan) == []


def test_config_dir_hides_dot_claude(box):
    box.write("~/.claude/commands/a.md")
    box.write("~/.claude/agents/a.md")
    scan = scan_claude(box.env(CLAUDE_CONFIG_DIR=str(box.home / "cfg")))
    assert scan.commands.nodes == [] and scan.agents.nodes == []
