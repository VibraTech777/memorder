from memorder.discovery import scan_claude, scan_opencode

AGENT = "---\nname: {}\ndescription: d\n---\nbody\n"
OC = "~/.config/opencode"


def agents(box, scan, active=True):
    return [box.rel(n) for n in scan.agents.nodes if n.active is active]


def test_claude_agents(box):
    box.write("~/.claude/agents/a.md", AGENT.format("a"))
    box.write("~/work/.claude/agents/sub/b.md", AGENT.format("b"))
    box.write(".claude/agents/a.md", AGENT.format("a"))
    box.write(".claude/agents/broken.md", "no header\n")
    scan = scan_claude(box.env())
    assert agents(box, scan) == ["~/work/.claude/agents/sub/b.md", "~/work/proj/.claude/agents/a.md"]
    assert agents(box, scan, active=False) == ["~/.claude/agents/a.md", "~/work/proj/.claude/agents/broken.md"]
    assert box.loaded(scan) == []  # never part of the launch order


def test_claude_agents_stop_at_repository_root(box):
    (box.project / ".git").mkdir()
    box.write("~/work/.claude/agents/b.md", AGENT.format("b"))
    assert scan_claude(box.env()).agents.nodes == []


def test_opencode_agents(box):
    box.write(f"{OC}/agents/reviewer.md")
    box.write(f"{OC}/agents/team/doc.md")
    box.write(f"{OC}/modes/plan.md")
    box.write(".opencode/agent/reviewer.md")
    scan = scan_opencode(box.env())
    assert agents(box, scan) == [
        f"{OC}/agents/team/doc.md",
        f"{OC}/modes/plan.md",
        "~/work/proj/.opencode/agent/reviewer.md",
    ]
    assert agents(box, scan, active=False) == [f"{OC}/agents/reviewer.md"]
    assert "agent: team/doc" in scan.agents.nodes[1].notes
    assert box.loaded(scan) == []


def test_opencode_disabled_project_keeps_global_agents(box):
    box.write(f"{OC}/agents/a.md")
    box.write(".opencode/agents/b.md")
    scan = scan_opencode(box.env(OPENCODE_DISABLE_PROJECT_CONFIG="1"))
    assert agents(box, scan) == [f"{OC}/agents/a.md"]
