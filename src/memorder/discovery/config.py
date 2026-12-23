"""Read-only access to JSON / JSONC settings files."""

from __future__ import annotations

import json
import re
from pathlib import Path

# Strings are kept; comments and trailing commas are removed.
_JSONC = re.compile(r'("(?:\\.|[^"\\\n])*")|//[^\n]*|/\*.*?\*/', re.S)
_TRAILING_COMMA = re.compile(r'("(?:\\.|[^"\\\n])*")|,(?=\s*[}\]])')


def parse_jsonc(text: str) -> object:
    text = _JSONC.sub(lambda m: m.group(1) or " ", text)
    return json.loads(_TRAILING_COMMA.sub(lambda m: m.group(1) or "", text))


def read_settings(path: Path, warnings: list[str], substitute: dict | None = None) -> dict:
    """Return {} if the file is missing; report an unreadable one."""
    if not path.is_file():
        return {}
    try:
        text = path.read_text(encoding="utf-8-sig")
        if substitute is not None:
            text = re.sub(
                r"\{env:([^}]+)\}",
                lambda m: json.dumps(substitute.get(m.group(1), ""))[1:-1],
                text,
            )
        data = parse_jsonc(text)
    except (OSError, ValueError) as error:
        warnings.append(f"Unreadable settings: {path} ({error})")
        return {}
    return data if isinstance(data, dict) else {}


def dig(data: object, *keys: str) -> object:
    for key in keys:
        if not isinstance(data, dict):
            return None
        data = data.get(key)
    return data


def string_list(value: object) -> list[str]:
    return [item for item in value if isinstance(item, str)] if isinstance(value, list) else []
