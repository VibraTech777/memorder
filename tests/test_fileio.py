import os
import stat

import pytest

from memorder import fileio
from memorder.discovery.targets import suggestions


@pytest.mark.parametrize("newline", ["\n", "\r\n", "\r"])
def test_newlines_and_bom_are_preserved(box, newline):
    path = box.write("CLAUDE.md")
    path.write_bytes(fileio.BOM + f"a{newline}b{newline}".encode())
    document = fileio.load(path)
    assert document.text == "a\nb\n"
    fileio.save(document, "a\nc\n")
    assert path.read_bytes() == fileio.BOM + f"a{newline}c{newline}".encode()


def test_permissions_are_preserved(box):
    path = box.write("CLAUDE.md")
    path.chmod(0o640)
    fileio.save(fileio.load(path), "y\n")
    assert stat.S_IMODE(path.stat().st_mode) == 0o640
    assert os.listdir(box.project) == ["CLAUDE.md"]  # no temporary file left


def test_symlink_writes_into_target(box):
    target = box.write("~/shared.md")
    link = box.project / "CLAUDE.md"
    link.symlink_to(target)
    fileio.save(fileio.load(link), "y\n")
    assert link.is_symlink() and target.read_text() == "y\n"


def test_disk_change_is_a_conflict(box):
    path = box.write("CLAUDE.md")
    document = fileio.load(path)
    path.write_text("elsewhere\n")
    with pytest.raises(fileio.Conflict):
        fileio.save(document, "mine\n")
    assert path.read_text() == "elsewhere\n"
    fileio.save(document, "mine\n", force=True)
    assert path.read_text() == "mine\n"


def test_deleted_file_is_not_recreated(box):
    path = box.write("CLAUDE.md")
    document = fileio.load(path)
    path.unlink()
    with pytest.raises(fileio.SaveError):
        fileio.save(document, "y\n", force=True)
    assert not path.exists()


@pytest.mark.parametrize("content", [b"\xff\xfe", b"a\r\nb\n", b"a\x0cb\n"])
def test_unsafe_content_is_readonly(box, content):
    path = box.write("CLAUDE.md")
    path.write_bytes(content)
    document = fileio.load(path)
    assert document.readonly
    with pytest.raises(fileio.SaveError):
        fileio.save(document, "y\n")
    assert path.read_bytes() == content


def test_unwritable_file_is_readonly(box):
    path = box.write("CLAUDE.md")
    path.chmod(0o444)
    assert fileio.load(path).readonly == "file is not writable"


def test_create(box):
    path = box.path(".claude/rules/x.md")
    fileio.create(path)
    assert path.read_bytes() == b""
    with pytest.raises(fileio.SaveError):
        fileio.create(path)
    with pytest.raises(fileio.SaveError):
        fileio.create(box.path("settings.json"))


def test_suggestions_only_list_missing_files(box):
    box.write("CLAUDE.md")
    paths = suggestions(box.env(), "claude")
    assert box.path("CLAUDE.md") not in paths
    assert box.path("~/.claude/CLAUDE.md") in paths
    assert box.path("~/.config/opencode/AGENTS.md") in suggestions(box.env(), "opencode")


def test_delete(box):
    path = box.write("CLAUDE.md")
    fileio.delete(path)
    assert not path.exists()
    with pytest.raises(fileio.SaveError):
        fileio.delete(path)


def test_delete_only_removes_the_link(box):
    target = box.write("~/shared.md")
    link = box.project / "CLAUDE.md"
    link.symlink_to(target)
    fileio.delete(link)
    assert not link.is_symlink() and target.is_file()


@pytest.mark.parametrize("name, mode", [("package.json", 0o644), ("locked.md", 0o444)])
def test_delete_refuses(box, name, mode):
    path = box.write(name)
    path.chmod(mode)
    with pytest.raises(fileio.SaveError):
        fileio.delete(path)
    assert path.is_file()
