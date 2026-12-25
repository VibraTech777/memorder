"""Usual places where a new instruction file can be created."""

from __future__ import annotations

from pathlib import Path

from ..env import Env
from .claude import memory_dir


def suggestions(env: Env, agent: str) -> list[Path]:
    """Standard locations that do not exist yet, in load order. `agent`: "claude" or "opencode"."""
    cwd = env.cwd
    if agent == "claude":
        custom = env.environ.get("CLAUDE_CONFIG_DIR")
        user = env.expand_user(custom) if custom else env.home / ".claude"
        paths = [
            user / "CLAUDE.md",
            user / "rules" / "new-rule.md",
            cwd / "CLAUDE.md",
            cwd / ".claude" / "CLAUDE.md",
            cwd / ".claude" / "rules" / "new-rule.md",
            cwd / "CLAUDE.local.md",
            cwd / "AGENTS.md",
            memory_dir(env) / "MEMORY.md",
            user / "agents" / "new-agent.md",
            cwd / ".claude" / "agents" / "new-agent.md",
            user / "commands" / "new-command.md",
            cwd / ".claude" / "commands" / "new-command.md",
        ]
    else:
        if custom := env.environ.get("OPENCODE_CONFIG_DIR"):
            config = env.expand_user(custom)
        else:
            xdg = env.environ.get("XDG_CONFIG_HOME")
            config = (Path(xdg) if xdg else env.home / ".config") / "opencode"
        paths = [
            config / "AGENTS.md",
            cwd / "AGENTS.md",
            cwd / "CLAUDE.md",
            config / "agents" / "new-agent.md",
            cwd / ".opencode" / "agents" / "new-agent.md",
            config / "commands" / "new-command.md",
            cwd / ".opencode" / "commands" / "new-command.md",
        ]
    return [p for p in dict.fromkeys(paths) if not p.exists()]
