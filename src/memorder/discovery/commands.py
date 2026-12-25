"""Custom slash commands. Their content is only used when the command is run.

Claude Code: https://code.claude.com/docs/en/skills (command files still work)
OpenCode: packages/core/src/config/plugin/command.ts
"""

from __future__ import annotations

from pathlib import Path

from ..env import Env
from ..model import Node
from .agents import mark_overridden, markdown_files


def _node(env: Env, path: Path, name: str) -> Node:
    return Node(env.short(path), path=path, notes=[f"/{name}"])


def claude_commands(env: Env, user_dir: Path, repo: Path | None) -> list[Node]:
    project = []
    for directory in env.ancestors():
        if directory != env.home:  # ~/.claude is the personal scope
            project.append(directory / ".claude")
        if directory == repo:
            break
    # Lowest priority first: project, then personal, then managed.
    roots = [*reversed(project), user_dir, env.etc / "claude-code" / ".claude"]
    ranked: list[tuple[str, Node]] = []
    seen: set[Path] = set()
    for root in dict.fromkeys(roots):
        folder = root / "commands"
        for path in markdown_files(folder):
            if path.resolve() in seen:
                continue
            seen.add(path.resolve())
            name = ":".join(path.relative_to(folder).with_suffix("").parts)
            ranked.append((name, _node(env, path, name)))
    # Two project folders may define the same name: the docs do not say which wins.
    personal = {user_dir / "commands", env.etc / "claude-code" / ".claude" / "commands"}
    winners: dict[str, Node] = {}
    for name, node in reversed(ranked):
        if name in winners:
            node.active = False
            node.notes.append(f"overridden by {env.short(winners[name].path)}")
        elif any(folder in node.path.parents for folder in personal):
            winners[name] = node
    for name, node in ranked:
        for root in roots:
            skill = root / "skills" / name / "SKILL.md"
            if node.active and skill.is_file():
                node.active = False
                node.notes.append(f"overridden by the skill {env.short(skill)}")
    return [node for _, node in ranked]


def opencode_commands(env: Env, config_dirs: list[Path]) -> list[Node]:
    """`config_dirs`: lowest priority first."""
    ranked: list[tuple[str, Node]] = []
    seen: set[Path] = set()
    for config in config_dirs:
        for kind in ("command", "commands"):
            for path in markdown_files(config / kind):
                if path.resolve() in seen:
                    continue
                seen.add(path.resolve())
                name = path.relative_to(config / kind).with_suffix("").as_posix()
                ranked.append((name, _node(env, path, name)))
    mark_overridden(env, ranked)
    return [node for _, node in ranked]
