"""Custom agents (OpenCode "agents", Claude Code "subagents").

Their prompt is not loaded at launch: it is used when the agent is called.
Claude Code: https://code.claude.com/docs/en/sub-agents
OpenCode: https://opencode.ai/docs/agents/ and packages/core/src/config/plugin/agent.ts
"""

from __future__ import annotations

import os
import re
from pathlib import Path

import yaml

from ..env import Env, is_within
from ..model import Node
from .matching import IGNORED_DIRS


def markdown_files(directory: Path, *, recursive: bool = True) -> list[Path]:
    found: list[Path] = []
    for root, dirs, files in os.walk(directory):
        dirs[:] = [d for d in dirs if d not in IGNORED_DIRS] if recursive else []
        found += [Path(root, f) for f in files if f.endswith(".md")]
    return sorted(p for p in found if p.is_file())


def frontmatter(path: Path) -> dict | None:
    """The YAML header, {} without one, None if it cannot be read."""
    try:
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        match = re.match(r"---[ \t]*\r?\n(.*?)^---[ \t]*\r?$", text, re.S | re.M)
        data = yaml.safe_load(match.group(1)) if match else {}
    except (OSError, yaml.YAMLError):
        return None
    return data if isinstance(data, dict) else {}


def mark_overridden(env: Env, ranked: list[tuple[str, Node]]) -> None:
    """`ranked`: lowest priority first. Same name: the last one wins."""
    winners: dict[str, Node] = {}
    for name, node in reversed(ranked):
        if not node.active:
            continue
        if name in winners:
            node.active = False
            node.notes.append(f"overridden by {env.short(winners[name].path)}")
        else:
            winners[name] = node


def claude_agents(env: Env, user_dir: Path, repo: Path | None) -> list[Node]:
    project = []
    for directory in env.ancestors():  # closest first, up to the repository root
        if directory != env.home:  # ~/.claude is the personal scope
            project.append(directory / ".claude" / "agents")
        if directory == repo:
            break
    folders = [user_dir / "agents", *reversed(project), env.etc / "claude-code" / ".claude" / "agents"]
    ranked: list[tuple[str, Node]] = []
    seen: set[Path] = set()
    for folder in folders:
        for path in markdown_files(folder):
            if path.resolve() in seen:
                continue
            seen.add(path.resolve())
            data = frontmatter(path)
            name = data.get("name") if data else None
            problem = None
            if data is None:
                problem = "skipped: invalid frontmatter"
            elif not isinstance(name, str) or not data.get("description"):
                problem = "skipped: needs a name and a description"
            node = Node(env.short(path), path=path, active=not problem, notes=[problem] if problem else [])
            if not problem:
                node.notes.append(f"agent: {name}")
            ranked.append((str(name), node))
    mark_overridden(env, ranked)
    return [node for _, node in ranked]


def opencode_agents(env: Env, config_dirs: list[Path]) -> list[Node]:
    """`config_dirs`: lowest priority first."""
    ranked: list[tuple[str, Node]] = []
    seen: set[Path] = set()
    for config in config_dirs:
        for kind, recursive in (("agent", True), ("agents", True), ("mode", False), ("modes", False)):
            for path in markdown_files(config / kind, recursive=recursive):
                if path.resolve() in seen:
                    continue
                seen.add(path.resolve())
                data = frontmatter(path) or {}
                name = data.get("name")
                if not isinstance(name, str):
                    name = path.relative_to(config / kind).with_suffix("").as_posix()
                node = Node(env.short(path), path=path, notes=[f"agent: {name}"])
                if data.get("disable") or data.get("disabled"):
                    node.active = False
                    node.notes.append("disabled")
                ranked.append((name, node))
    mark_overridden(env, ranked)
    return [node for _, node in ranked]
