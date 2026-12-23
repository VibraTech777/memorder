"""Extract the `@path` imports of an instruction file."""

from __future__ import annotations

import re

from markdown_it import MarkdownIt  # already required by Textual

_IMPORT = re.compile(r"(?<!\S)@((?:\\ |[^\s\\])+)")
_FRONTMATTER = re.compile(r"\A\ufeff?---[ \t]*\r?\n.*?^---[ \t]*\r?$", re.S | re.M)
_COMMENT = re.compile(r"<!--.*?-->", re.S)
_CODE_SPAN = re.compile(r"(?<!`)(`+)(?!`).*?(?<!`)\1(?!`)", re.S)
_markdown = MarkdownIt("commonmark")


def find_imports(text: str) -> list[str]:
    """Imported paths, in order, ignoring code and HTML comments."""
    found: list[str] = []
    for token in _markdown.parse(_FRONTMATTER.sub("", text)):
        if token.type not in ("inline", "html_block"):
            continue
        content = _CODE_SPAN.sub(" ", _COMMENT.sub(" ", token.content))
        for match in _IMPORT.finditer(content):
            target = match.group(1).split("#")[0].replace("\\ ", " ")
            if re.match(r"(\./|~/|/.|[A-Za-z0-9._-])", target) and target not in found:
                found.append(target)
    return found
