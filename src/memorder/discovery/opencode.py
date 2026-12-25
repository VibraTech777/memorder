"""OpenCode V2. Reference: https://opencode.ai/docs/rules/ and the source code:

- packages/core/src/config/plugin/instruction.ts (order: global, project, instructions)
- packages/core/src/config/discovery.ts et config.ts (configuration files)
- packages/core/src/project.ts (project root)

Remote (organization, wellknown) and MDM configurations are not read: no network.
"""

from __future__ import annotations

import os
from pathlib import Path

from ..env import Env, is_within
from ..model import Group, Node, Scan
from .agents import opencode_agents
from .commands import opencode_commands
from .config import read_settings, string_list
from .matching import glob_files
from .walk import Stop, never, walk

MAX_BYTES = 512 * 1024
CONFIG_NAMES = ("opencode.json", "opencode.jsonc")


def scan_opencode(env: Env, *, subfolders: bool = True, stop: Stop = never) -> Scan:
    return _OpenCode(env).scan(subfolders, stop)


def _truthy(value: str | None) -> bool:
    return value is not None and (value == "1" or value.lower() == "true")


class _OpenCode:
    def __init__(self, env: Env) -> None:
        self.env = env
        self.result = Scan("OpenCode")
        self.seen: set[Path] = set()
        environ = env.environ
        disable = environ.get("OPENCODE_CONFIG_PROJECT_DISABLE")
        if disable is None:
            disable = environ.get("OPENCODE_DISABLE_PROJECT_CONFIG")
        self.project = not _truthy(disable)
        self.claude = not (
            _truthy(environ.get("OPENCODE_DISABLE_CLAUDE_CODE"))
            or _truthy(environ.get("OPENCODE_DISABLE_CLAUDE_CODE_PROMPT"))
        )
        if custom := environ.get("OPENCODE_CONFIG_DIR"):
            self.config_dir = env.expand_user(custom)
        else:
            xdg = environ.get("XDG_CONFIG_HOME")
            self.config_dir = (Path(xdg) if xdg else env.home / ".config") / "opencode"
        self.root = env.repo_root() or env.cwd
        self.names = ["AGENTS.md", "CLAUDE.md"] if self.claude else ["AGENTS.md"]

    def node(self, path: Path, label: str | None = None, disabled: str | None = None) -> Node | None:
        if not path.is_file():
            return None
        real = path.resolve()
        if real in self.seen:
            return None
        node = Node(label or path.name, path=path)
        if not disabled and path.stat().st_size > MAX_BYTES:
            disabled = "over 512 KiB, skipped"
        if disabled:
            node.active, node.notes = False, [disabled]
        else:
            self.seen.add(real)
        return node

    def first_of(self, paths: list[Path], labels: list[str]) -> list[Node]:
        """The first readable file is loaded; the others are shown as superseded."""
        nodes: list[Node] = []
        winner: str | None = None
        for path, label in zip(paths, labels):
            reason = f"ignored: {winner} takes precedence" if winner else None
            if node := self.node(path, label, reason):
                nodes.append(node)
                if node.active:
                    winner = label
        return nodes

    def global_scope(self) -> None:
        paths = [self.config_dir / "AGENTS.md"]
        if self.claude:
            paths.append(self.env.home / ".claude" / "CLAUDE.md")
        nodes = self.first_of(paths, [self.env.short(p) for p in paths])
        for node in nodes:
            if node.active and node.path.name == "CLAUDE.md":
                node.notes.append("fallback: there is no global AGENTS.md")
        self.result.groups.append(Group("Global", nodes))

    def project_dirs(self) -> list[Path]:
        """From the current directory to home; outside home, to the project root."""
        stop = self.env.home if is_within(self.env.cwd, self.env.home) else self.root
        dirs = []
        for directory in [self.env.cwd, *self.env.cwd.parents]:
            dirs.append(directory)
            if directory == stop:
                break
        return dirs

    def project_scope(self) -> None:
        if not self.project:
            return
        for directory in self.project_dirs():
            paths = [directory / name for name in self.names]
            nodes = self.first_of(paths, self.names)
            for node in nodes:
                if node.active and node.path.name == "CLAUDE.md":
                    node.notes.append("fallback: there is no AGENTS.md here")
            self.result.groups.append(Group(f"Project · {self.env.short(directory)}", nodes))

    # --- configuration --------------------------------------------------------

    def config_files(self) -> list[Path]:
        """Lowest to highest precedence: the order `instructions` are concatenated in."""
        env = self.env
        system = env.etc / "opencode"
        files = [self.config_dir / n for n in CONFIG_NAMES]
        if explicit := env.environ.get("OPENCODE_CONFIG"):
            files.append(env.cwd / env.expand_user(explicit))
        if self.project:
            skipped = {self.config_dir.resolve(), system.resolve()}
            if env.cwd.resolve() in skipped:
                dirs = [env.cwd]
            else:
                dirs = [d for d in [env.cwd, *env.cwd.parents] if is_within(d, env.fs_root)]
            dirs.reverse()
            global_files = {f.resolve() for f in files[:2]} | {(system / n).resolve() for n in CONFIG_NAMES}
            files += [d / n for d in dirs for n in CONFIG_NAMES if (d / n).resolve() not in global_files]
            files += [d / ".opencode" / n for d in dirs for n in CONFIG_NAMES]
        return files

    def config_dirs(self) -> list[Path]:
        """Folders that may hold agents, lowest precedence first."""
        dirs = [self.config_dir]
        if self.project:
            chain = [d for d in [self.env.cwd, *self.env.cwd.parents] if is_within(d, self.env.fs_root)]
            dirs += [d / ".opencode" for d in reversed(chain)]
        return [*dirs, self.env.etc / "opencode"]

    def documents(self) -> list[dict]:
        """Every configuration document, lowest precedence first."""
        environ = dict(self.env.environ)
        warnings = self.result.warnings
        documents = [read_settings(f, warnings, environ) for f in self.config_files()]
        if content := environ.get("OPENCODE_CONFIG_CONTENT"):
            from .config import parse_jsonc

            try:
                data = parse_jsonc(content)
                documents.append(data if isinstance(data, dict) else {})
            except ValueError:
                warnings.append("Unreadable OPENCODE_CONFIG_CONTENT")
        system = self.env.etc / "opencode"
        documents += [read_settings(system / n, warnings, environ) for n in CONFIG_NAMES]
        return documents

    def sources(self) -> list[str]:
        documents = self.documents()
        return list(dict.fromkeys(s for d in documents for s in string_list(d.get("instructions"))))

    def match(self, source: str) -> list[Path]:
        expanded = str(self.env.expand_user(source))
        if os.path.isabs(expanded):
            found = glob_files(expanded, self.env.cwd)
        elif self.project:
            found = []
            for directory in [self.env.cwd, *self.env.cwd.parents]:
                found += glob_files(expanded, directory)
                if directory == self.root:
                    break
        else:
            found = glob_files(expanded, self.config_dir)
        return sorted(found, key=str)

    def configured_scope(self) -> None:
        group = Group("Instructions (config)")
        for source in self.sources():
            if source.startswith(("http://", "https://")):
                text = f"URL declared in the configuration, never downloaded by memorder:\n\n{source}\n"
                group.nodes.append(Node(source, inline=text, notes=["URL"]))
                continue
            found = self.match(source)
            if not found:
                group.nodes.append(Node(source, active=False, notes=["no file"]))
            for path in found:
                if node := self.node(path, self.env.short(path)):
                    group.nodes.append(node)
        self.result.groups.append(group)

    # --- memory written by the agent ----------------------------------------------

    def memory_enabled(self) -> bool:
        """The experimental `home_memory` flag, off by default in releases."""
        flags = [f.strip() for f in self.env.environ.get("OPENCODE_FLAGS", "").split(",")]
        if "-home_memory" in flags:
            return False
        if "home_memory" in flags or "all" in flags:
            return True
        blocks = [d["experimental"] for d in self.documents() if isinstance(d.get("experimental"), dict)]
        if blocks and "home_memory" in blocks[-1]:
            return blocks[-1]["home_memory"] is True
        switches = [b["all_flags"] for b in blocks if "all_flags" in b]
        return bool(switches) and switches[-1] is True

    def memory(self) -> None:
        data = self.env.environ.get("XDG_DATA_HOME")
        root = (Path(data) if data else self.env.home / ".local" / "share") / "opencode" / "files" / "memory"
        files = sorted(p for p in root.rglob("*.md") if p.is_file())
        if not files:
            return
        enabled = self.memory_enabled()
        note = "memory, read when useful" if enabled else "memory is off (home_memory flag)"
        for path in files:
            node = Node(self.env.short(path), path=path, active=enabled, notes=[note])
            self.result.on_demand.nodes.append(node)

    def subdirectories(self, stop: Stop) -> None:
        """Loaded when the agent reads a file or lists a directory below the current one."""
        launch = set(self.seen)
        for root, _, files in walk(self.env, stop):
            if not set(self.names).intersection(files):
                continue
            directory = Path(root)
            if directory == self.env.cwd:
                continue
            paths = [directory / name for name in self.names]
            self.seen = set(launch)
            self.result.on_demand.nodes += [
                n for n in self.first_of(paths, [self.env.short(p) for p in paths]) if n.active
            ]

    def scan(self, subfolders: bool, stop: Stop) -> Scan:
        self.global_scope()
        self.project_scope()
        self.configured_scope()
        if subfolders:
            self.subdirectories(stop)
        self.memory()
        self.result.agents.nodes = opencode_agents(self.env, self.config_dirs())
        self.result.commands.nodes = opencode_commands(self.env, self.config_dirs())
        return self.result.finish()
