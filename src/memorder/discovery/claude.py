"""Claude Code. Reference: https://code.claude.com/docs/en/memory

Behaviour observed with version 2.1.347, on top of the docs:
- rules are read in raw filesystem order (unsorted), subdirectories inline;
- imports come right after their file; they resolve from a symlink's target;
- an import outside the current directory is "external", even from a parent CLAUDE.md;
- an excluded CLAUDE.md does not hide AGENTS.md.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from ..env import Env, is_within
from ..model import Group, Node, Scan
from .agents import claude_agents
from .commands import claude_commands
from .config import dig, read_settings, string_list
from .imports import find_imports
from .matching import matches, read_paths
from .walk import Stop, never, walk

MAX_BYTES = 4 * 1024 * 1024
# What Claude Code keeps of a MEMORY.md index at launch.
MEMORY_LINES, MEMORY_BYTES = 200, 25_000
MAX_HOPS = 4
MODES = ("claude-md-or-agents-md", "claude-md-and-agents-md", "claude-md", "managed-only")


def scan_claude(env: Env, *, subfolders: bool = True, stop: Stop = never) -> Scan:
    return _Claude(env).scan(subfolders, stop)


def memory_dir(env: Env) -> Path:
    """Where Claude Code keeps the auto memory for this launch directory."""
    return _Claude(env).memory_dir()


class _Claude:
    def __init__(self, env: Env) -> None:
        self.env = env
        self.result = Scan("Claude Code")
        self.seen: set[Path] = set()
        warnings = self.result.warnings

        custom = env.environ.get("CLAUDE_CONFIG_DIR")
        self.config_dir = env.expand_user(custom) if custom else env.home / ".claude"
        self.custom_config = self.config_dir.resolve() != (env.home / ".claude").resolve()

        managed_dir = env.etc / "claude-code"
        managed_files = [managed_dir / "managed-settings.json"]
        managed_files += sorted((managed_dir / "managed-settings.d").glob("*.json"))
        self.managed = [read_settings(f, warnings) for f in managed_files]
        user = read_settings(self.config_dir / "settings.json", warnings)

        locals_ = [env.cwd / ".claude" / "settings.local.json"]
        repo = self._main_repo_root()
        if repo and repo not in (env.cwd, env.home):
            locals_.append(repo / ".claude" / "settings.local.json")
        project = [env.cwd / ".claude" / "settings.json", *locals_]
        project_layers = [read_settings(f, warnings) for f in dict.fromkeys(project)]
        self.by_precedence = [user, *project_layers, *self.managed]  # lowest first
        self.repo = repo
        layers = [user, *self.managed, *project_layers]
        self.excludes = [p for s in layers for p in string_list(s.get("claudeMdExcludes"))]

        self.mode = MODES[0]
        for settings in [user, *self.managed]:  # managed wins
            for plugin in ("cc-plugin-agents-md@builtin", "agents-md@builtin"):
                value = dig(settings, "pluginConfigs", plugin, "options", "instructionFiles")
                if value in MODES:
                    self.mode = value
                    break

        state_file = (self.config_dir if custom else env.home) / ".claude.json"
        projects = dig(read_settings(state_file, warnings), "projects")
        keys = {str(d) for d in (env.cwd, env.repo_root(), repo) if d}
        self.external_ok = any(
            dig(projects, key, "hasClaudeMdExternalIncludesApproved") is True for key in keys
        )

    # --- memory written by Claude -------------------------------------------------

    def setting(self, key: str) -> object:
        return next((s[key] for s in reversed(self.by_precedence) if key in s), None)

    def memory_enabled(self) -> bool:
        override = self.env.environ.get("CLAUDE_CODE_DISABLE_AUTO_MEMORY")
        if override in ("0", "1"):
            return override == "0"
        return self.setting("autoMemoryEnabled") is not False

    def memory_dir(self) -> Path:
        custom = self.setting("autoMemoryDirectory")
        if isinstance(custom, str) and self.env.expand_user(custom).is_absolute():
            return self.env.expand_user(custom)
        projects = self.config_dir / "projects"
        name = self.env.environ.get("CLAUDE_CODE_PROJECT_DIR_NAME") if self.custom_config else None
        if not name:
            name = re.sub(r"[^A-Za-z0-9]", "-", str(self.repo or self.env.cwd))
            if len(name) > 200:  # Claude Code cuts long names and appends a hash
                found = sorted(projects.glob(f"{name[:200]}*"))
                name = found[0].name if found else name[:200]
        return projects / name / "memory"

    def memory_node(self, path: Path, label: str, disabled: str | None) -> Node:
        """Memory files are read as they are: no imports."""
        node = Node(label, path=path, active=not disabled, notes=[disabled] if disabled else [])
        if path.name == "MEMORY.md" and not disabled:
            data = path.read_bytes()
            if len(data) > MEMORY_BYTES or data.count(b"\n") > MEMORY_LINES:
                node.notes.append("only the first 200 lines / 25 KB are loaded")
        return node

    def auto_memory(self) -> None:
        off = None if self.memory_enabled() else "auto memory is off"
        directory = self.memory_dir()
        group = Group("Auto memory (written by Claude)")
        index = directory / "MEMORY.md"
        if index.is_file():
            group.nodes.append(self.memory_node(index, "MEMORY.md", off))
        self.result.groups.append(group)
        if off:
            return
        for topic in sorted(directory.rglob("*.md")):
            if topic != index and topic.is_file():
                node = self.memory_node(topic, self.env.short(topic), None)
                node.notes.append("memory topic, read when useful")
                self.result.on_demand.nodes.append(node)
        self.agent_memory()

    def agent_memory(self) -> None:
        roots = [(self.config_dir / "agent-memory", "user")]
        for base in dict.fromkeys(d for d in (self.env.cwd, self.repo) if d and d != self.env.home):
            roots.append((base / ".claude" / "agent-memory", "project"))
            roots.append((base / ".claude" / "agent-memory-local", "local"))
        for root, scope in roots:
            for path in sorted(root.glob("*/**/*.md")):
                if path.is_file():
                    node = self.memory_node(path, self.env.short(path), None)
                    agent = path.relative_to(root).parts[0]
                    node.notes.append(f"{scope} memory of the {agent} subagent")
                    self.result.on_demand.nodes.append(node)

    def _main_repo_root(self) -> Path | None:
        """Repository root; for a worktree, the main repository's."""
        root = self.env.repo_root()
        if root and (root / ".git").is_file():
            text = (root / ".git").read_text(errors="replace")
            if text.startswith("gitdir:") and "/.git/worktrees/" in text:
                return Path(text[7:].strip().split("/.git/worktrees/")[0])
        return root

    # --- files and imports ----------------------------------------------------

    def excluded(self, path: Path) -> bool:
        candidates = {str(path), str(path.resolve())}
        return any(
            matches(candidate, str(self.env.expand_user(pattern)))
            for pattern in self.excludes
            for candidate in candidates
        )

    def load(
        self,
        path: Path,
        *,
        label: str | None = None,
        trusted: bool = False,
        managed: bool = False,
        disabled: str | None = None,
        depth: int = 0,
        chain: tuple[Path, ...] = (),
    ) -> Node | None:
        """Node for a file and its imports, or None if missing or already loaded."""
        if not path.is_file():
            return None
        real = path.resolve()
        node = Node(label or path.name, path=path)
        if real in chain:
            node.active, node.notes = False, ["import cycle"]
            return node
        if real in self.seen:
            if not depth:
                return None
            node.active, node.notes = False, ["already loaded"]
            return node
        if disabled:
            node.active, node.notes = False, [disabled]
            return node
        if not managed and self.excluded(path):
            node.active, node.notes = False, ["excluded by claudeMdExcludes"]
            return node
        try:
            if path.stat().st_size > MAX_BYTES:
                node.active, node.notes = False, ["over 4 MiB, skipped"]
                return node
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            node.active, node.notes = False, ["unreadable"]
            return node
        self.seen.add(real)

        for target in find_imports(text):
            child_path = self.env.expand_user(target)
            if not child_path.is_absolute():
                child_path = real.parent / child_path
            child_path = Path(os.path.normpath(child_path))
            name = f"@{target}"
            if not child_path.is_file():
                # "@someone" is not a broken import: only report what looks like a path.
                if "/" in target or Path(target).suffix:
                    node.children.append(Node(name, active=False, notes=["not found"]))
                continue
            reason = None
            if depth >= MAX_HOPS:
                reason = f"beyond {MAX_HOPS} import hops"
            elif not (trusted or self.external_ok or is_within(child_path.resolve(), self.env.cwd)):
                reason = "external import not approved"
            child = self.load(
                child_path,
                label=name,
                trusted=trusted,
                managed=managed,
                disabled=reason,
                depth=depth + 1,
                chain=(*chain, real),
            )
            if child:
                node.children.append(child)
        return node

    # --- rules ----------------------------------------------------------------

    def rule_files(self, directory: Path, visited: set[Path] | None = None) -> list[Path]:
        visited = set() if visited is None else visited
        real = directory.resolve()
        if real in visited:
            return []
        visited.add(real)
        try:
            with os.scandir(directory) as entries:
                listed = list(entries)  # filesystem order, like Claude Code
        except OSError:
            return []
        files: list[Path] = []
        for entry in listed:
            if entry.is_dir():
                files += self.rule_files(Path(entry.path), visited)
            elif entry.name.endswith(".md") and entry.is_file():
                files.append(Path(entry.path))
        return files

    def add_rules(
        self,
        group: Group | None,
        base: Path,
        *,
        user: bool = False,
        disabled: str | None = None,
    ) -> None:
        """Rules without `paths` go in `group`, the rest on demand. `group` None: all on demand."""
        for path in self.rule_files(base):
            try:
                patterns, invalid = read_paths(path.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                patterns, invalid = [], False
            label = f"rules/{path.relative_to(base)}"
            external = not user and not is_within(path.resolve(), self.env.cwd) and (
                path.resolve() != Path(os.path.abspath(path))
            )
            reason = disabled
            if external and not self.external_ok:
                reason = reason or "external link not approved"
            elif external and patterns:
                reason = reason or "external link with `paths`, never loaded"
            lazy = group is None or bool(patterns)
            if lazy:
                # The managed-only setting keeps on-demand loading active.
                if disabled and patterns:
                    reason = None
                saved = set(self.seen)
                node = self.load(path, label=label, trusted=user, disabled=reason)
                self.seen = saved
            else:
                node = self.load(path, label=label, trusted=user, disabled=reason)
            if not node:
                continue
            if patterns:
                node.notes.append("paths: " + ", ".join(patterns))
            if invalid:
                node.notes.append("invalid YAML frontmatter, `paths` ignored")
            if lazy:
                node.label = self.env.short(path)
                self.result.on_demand.nodes.append(node)
            else:
                group.nodes.append(node)

    # --- scopes ---------------------------------------------------------------

    def add(self, group: Group, path: Path, **options) -> None:
        if node := self.load(path, **options):
            group.nodes.append(node)

    def managed_scope(self) -> None:
        group = Group("Managed")
        self.add(group, self.env.etc / "claude-code" / "CLAUDE.md", managed=True, trusted=True)
        for settings in self.managed:
            if isinstance(content := settings.get("claudeMd"), str) and content:
                group.nodes.append(Node("claudeMd (managed settings)", inline=content))
        self.result.groups.append(group)

    def user_scope(self, disabled: str | None) -> None:
        group = Group("User")
        self.add(group, self.config_dir / "CLAUDE.md", trusted=True, disabled=disabled)
        self.add_rules(group, self.config_dir / "rules", user=True, disabled=disabled)
        self.result.groups.append(group)

    def project_files(self, directory: Path) -> list[Path]:
        """The three files whose presence makes AGENTS.md ignored."""
        files = [directory / "CLAUDE.md"]
        if not self.skips_dot_claude(directory):
            files.append(directory / ".claude" / "CLAUDE.md")
        return [*files, directory / "CLAUDE.local.md"]

    def skips_dot_claude(self, directory: Path) -> bool:
        # ~/.claude is the user scope; with CLAUDE_CONFIG_DIR it is not read at all.
        return directory == self.env.home

    def counts(self, path: Path) -> bool:
        return path.is_file() and not self.excluded(path)

    def scan(self, subfolders: bool, stop: Stop) -> Scan:
        managed_only = self.mode == "managed-only"
        off = "disabled (Project instructions: managed-only)" if managed_only else None
        self.managed_scope()
        self.user_scope(off)

        chain = self.env.ancestors()[::-1]
        has_claude = any(self.counts(f) for d in chain for f in self.project_files(d))
        agents_off = off
        if self.mode == "claude-md":
            agents_off = "disabled (Project instructions: claude-md)"
        elif self.mode == MODES[0] and has_claude:
            agents_off = "ignored: a project CLAUDE.md exists"

        for directory in chain:
            group = Group(f"Project · {self.env.short(directory)}")
            dot = not self.skips_dot_claude(directory)
            self.add(group, directory / "CLAUDE.md", disabled=off)
            if dot:
                self.add(group, directory / ".claude" / "CLAUDE.md", label=".claude/CLAUDE.md", disabled=off)
                self.add_rules(group, directory / ".claude" / "rules", disabled=off)
            self.add(group, directory / "CLAUDE.local.md", disabled=off)
            agents = [("AGENTS.md", directory / "AGENTS.md")]
            if dot:
                agents.append((".claude/AGENTS.md", directory / ".claude" / "AGENTS.md"))
            for name, path in agents:
                if node := self.load(path, label=name, disabled=agents_off):
                    if node.active and self.mode == MODES[0]:
                        node.notes.append("no project CLAUDE.md")
                    group.nodes.append(node)
            self.result.groups.append(group)

        if subfolders:
            self.subdirectories(stop)
        self.auto_memory()
        self.result.agents.nodes = claude_agents(self.env, self.config_dir, self.env.repo_root())
        if self.custom_config:
            self.result.warnings.append(
                f"CLAUDE_CONFIG_DIR is set: ~/.claude is not read, user scope = {self.config_dir}"
            )
        self.result.commands.nodes = claude_commands(self.env, self.config_dir, self.env.repo_root())
        if self.env.environ.get("CLAUDE_CODE_DISABLE_CLAUDE_MDS") == "1":
            for node in [*self.result.walk(), *self.result.on_demand.walk()]:
                node.active, node.notes = False, ["disabled by CLAUDE_CODE_DISABLE_CLAUDE_MDS"]
        return self.result.finish()

    def subdirectories(self, stop: Stop) -> None:
        launch = set(self.seen)
        for root, dirs, files in walk(self.env, stop):
            dot = ".claude" in dirs
            if dot:
                dirs.remove(".claude")
            # The directory listing rules out almost every case without more disk access.
            if not (dot or {"CLAUDE.md", "CLAUDE.local.md", "AGENTS.md"}.intersection(files)):
                continue
            directory = Path(root)
            if directory == self.env.cwd:
                continue
            user = self.skips_dot_claude(directory)
            names = ["CLAUDE.md", ".claude/CLAUDE.md", "CLAUDE.local.md"]
            has_claude = any(self.counts(f) for f in self.project_files(directory))
            if self.mode == "claude-md-and-agents-md" or (self.mode == MODES[0] and not has_claude):
                names += ["AGENTS.md", ".claude/AGENTS.md"]
            if user:  # ~/.claude belongs to the user scope
                names = [n for n in names if not n.startswith(".claude/")]
            for name in names:
                if name == "CLAUDE.local.md" and not user:  # rules come before the local file
                    self.add_rules(None, directory / ".claude" / "rules")
                self.lazy(directory / name, launch)

    def lazy(self, path: Path, launch: set[Path]) -> None:
        self.seen = set(launch)
        if node := self.load(path, label=self.env.short(path)):
            self.result.on_demand.nodes.append(node)
        self.seen = set(launch)
