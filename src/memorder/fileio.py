"""Safe reads and writes. memorder only creates or deletes a file when asked to."""

from __future__ import annotations

import os
import re
import stat
import tempfile
from dataclasses import dataclass
from pathlib import Path

BOM = b"\xef\xbb\xbf"
# Characters the editor would treat as line breaks and rewrite.
_ODD_BREAKS = re.compile("[\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029]")


class SaveError(Exception):
    pass


class Conflict(SaveError):
    """The file changed on disk since it was opened."""


@dataclass
class Document:
    path: Path  # as displayed, may be a symlink
    target: Path  # file actually written
    text: str  # line endings normalized to "\n"
    newline: str
    bom: bool
    raw: bytes  # disk content when opened
    readonly: str | None  # reason, or None


def load(path: Path) -> Document:
    target = path.resolve()
    if not target.is_file():
        raise SaveError(f"{path} is not a file")
    raw = target.read_bytes()
    bom = raw.startswith(BOM)
    body = raw[len(BOM) :] if bom else raw
    readonly = None
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError:
        text, readonly = body.decode("utf-8", errors="replace"), "not UTF-8"
    crlf = text.count("\r\n")
    kinds = {
        "\r\n": crlf,
        "\n": text.count("\n") - crlf,
        "\r": text.count("\r") - crlf,
    }
    used = [eol for eol, count in kinds.items() if count]
    newline = used[0] if used else "\n"
    if len(used) > 1:
        readonly = readonly or "mixed line endings"
    if _ODD_BREAKS.search(text):
        readonly = readonly or "unusual line separators"
    mode = target.stat().st_mode
    # The write bit matters for root too, since os.access always says yes to root.
    if not mode & 0o222 or not os.access(target, os.W_OK) or not os.access(target.parent, os.W_OK):
        readonly = readonly or "file is not writable"
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return Document(path, target, text, newline, bom, raw, readonly)


def create(path: Path) -> None:
    """Create an empty Markdown file and its parent folders. Never touches an existing file."""
    if path.suffix != ".md":
        raise SaveError("The file name must end with .md")
    if os.path.lexists(path):
        raise SaveError(f"{path} already exists")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.open("x").close()
    except OSError as error:
        raise SaveError(f"Could not create {path}: {error.strerror or error}") from error


def delete(path: Path) -> None:
    """Delete a Markdown file. For a symlink, only the link goes: its target stays."""
    if path.suffix != ".md":
        raise SaveError("Only .md files can be deleted")
    if not path.is_symlink():
        if not path.is_file():
            raise SaveError(f"{path} is not a file")
        if not path.stat().st_mode & 0o222:
            raise SaveError("File is not writable")
    try:
        path.unlink()
    except OSError as error:
        raise SaveError(f"Could not delete {path}: {error.strerror or error}") from error


def save(document: Document, text: str, *, force: bool = False) -> Document:
    """Write atomically and return the up-to-date document.

    `force` overwrites a change made on disk, but never recreates a missing file.
    """
    if document.readonly:
        raise SaveError(f"Read-only: {document.readonly}")
    target = document.path.resolve()
    if not target.is_file():
        raise SaveError("The file was deleted; memorder will not recreate it")
    if not force and (target != document.target or target.read_bytes() != document.raw):
        raise Conflict("The file changed on disk")
    data = text.replace("\n", document.newline).encode("utf-8")
    if document.bom:
        data = BOM + data
    info = target.stat()
    if not info.st_mode & 0o222:
        raise SaveError("File is not writable")
    try:
        _replace(target, data, info)
    except OSError as error:
        raise SaveError(f"Could not write: {error.strerror or error}") from error
    return load(document.path)


def _replace(target: Path, data: bytes, info: os.stat_result) -> None:
    descriptor, temporary = tempfile.mkstemp(dir=target.parent, prefix=".memorder-", suffix=".tmp")
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
            stream.flush()
            try:
                os.fchown(stream.fileno(), info.st_uid, info.st_gid)
            except PermissionError:
                pass
            os.fchmod(stream.fileno(), stat.S_IMODE(info.st_mode))
            try:
                for name in os.listxattr(target):
                    os.setxattr(stream.fileno(), name, os.getxattr(target, name))
            except OSError:
                pass  # filesystem without extended attributes
            os.fsync(stream.fileno())
        os.replace(temporary, target)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
