"""Result of a scan, independent of the interface."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Node:
    label: str
    path: Path | None = None
    # Content without a file (managed settings "claudeMd" key, URL).
    inline: str | None = None
    # False: the agent does not read this file (excluded, not approved, superseded...).
    active: bool = True
    notes: list[str] = field(default_factory=list)
    children: list[Node] = field(default_factory=list)
    number: int | None = None

    def walk(self) -> Iterator[Node]:
        yield self
        for child in self.children:
            yield from child.walk()


@dataclass
class Group:
    title: str
    nodes: list[Node] = field(default_factory=list)

    def walk(self) -> Iterator[Node]:
        for node in self.nodes:
            yield from node.walk()


@dataclass
class Scan:
    agent: str
    groups: list[Group] = field(default_factory=list)
    on_demand: Group = field(default_factory=lambda: Group("On demand"))
    # Custom agents: not part of what is loaded at launch.
    agents: Group = field(default_factory=lambda: Group("Custom agents (used when called)"))
    commands: Group = field(default_factory=lambda: Group("Custom commands (used when run)"))
    warnings: list[str] = field(default_factory=list)

    def walk(self) -> Iterator[Node]:
        for group in self.groups:
            yield from group.walk()

    def loaded(self) -> list[Node]:
        """Files loaded at launch, in order."""
        return [n for n in self.walk() if n.number is not None]

    def finish(self) -> Scan:
        """Drop empty groups and number nodes in load order."""
        self.groups = [g for g in self.groups if g.nodes]
        number = 0
        for node in self.walk():
            if node.active:
                number += 1
                node.number = number
        return self
