"""Globs (with "**" and braces) and rule frontmatter."""

from __future__ import annotations

import os
import re
from functools import lru_cache
from pathlib import Path

import yaml

IGNORED_DIRS = frozenset({".git", "node_modules", ".venv"})
_MAGIC = re.compile(r"[*?\[{]")


def expand_braces(pattern: str) -> list[str]:
    match = re.search(r"\{([^{}]*,[^{}]*)\}", pattern)
    if not match:
        return [pattern]
    head, tail = pattern[: match.start()], pattern[match.end() :]
    return [p for option in match.group(1).split(",") for p in expand_braces(head + option + tail)]


def _translate(pattern: str) -> str:
    out, i = [], 0
    while i < len(pattern):
        c = pattern[i]
        if pattern.startswith("**", i):
            i += 2
            if pattern.startswith("/", i):
                i += 1
                out.append("(?:[^/]*/)*")
            else:
                out.append(".*")
            continue
        if c == "*":
            out.append("[^/]*")
        elif c == "?":
            out.append("[^/]")
        elif c == "[" and (end := pattern.find("]", i + 2)) != -1:
            body = pattern[i + 1 : end].replace("\\", "\\\\")
            if body[0] in "!^":
                body = "^" + body[1:]
            out.append(f"[{body}]")
            i = end
        elif c == "\\" and i + 1 < len(pattern):
            i += 1
            out.append(re.escape(pattern[i]))
        else:
            out.append(re.escape(c))
        i += 1
    return "".join(out)


@lru_cache(maxsize=512)
def _compile(pattern: str) -> re.Pattern[str] | None:
    try:
        return re.compile("|".join(f"(?:{_translate(p)})" for p in expand_braces(pattern)))
    except re.error:
        return None


def matches(path: str, pattern: str) -> bool:
    regex = _compile(pattern)
    return bool(regex and regex.fullmatch(path))


def glob_files(pattern: str, base: Path) -> list[Path]:
    """Files matched by a pattern, absolute or relative to `base`."""
    full = pattern if os.path.isabs(pattern) else f"{base}/{pattern}"
    parts = full.split("/")
    fixed = 0
    while fixed < len(parts) and not _MAGIC.search(parts[fixed]):
        fixed += 1
    if fixed == len(parts):
        return [Path(full)] if os.path.isfile(full) else []
    root = "/".join(parts[:fixed]) or "/"
    rest = "/".join(parts[fixed:])
    deep = "**" in rest
    max_depth = len(parts) - fixed
    found: list[Path] = []
    for directory, dirs, files in os.walk(root):
        relative = os.path.relpath(directory, root)
        prefix = "" if relative == "." else f"{relative}/"
        depth = prefix.count("/") + 1
        dirs[:] = [d for d in dirs if d not in IGNORED_DIRS and (deep or depth < max_depth)]
        found += [Path(directory, f) for f in files if matches(prefix + f, rest)]
    return sorted(found)


def read_paths(text: str) -> tuple[list[str], bool]:
    """A rule's `paths` field, and an "invalid YAML" flag (the rule then loads without `paths`)."""
    match = re.match(r"\ufeff?---[ \t]*\r?\n(.*?)^---[ \t]*\r?$", text, re.S | re.M)
    if not match:
        return [], False
    try:
        data = yaml.safe_load(match.group(1))
    except yaml.YAMLError:
        return [], True
    value = data.get("paths") if isinstance(data, dict) else None
    if isinstance(value, str):
        value = re.split(r",(?![^{}]*\})", value)
    if not isinstance(value, list):
        return [], False
    return [p.strip() for p in value if isinstance(p, str) and p.strip()], False
