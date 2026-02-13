from __future__ import annotations

from pathlib import Path

import pytest

from single_graph.tools.fs import (
    fs_list_dir_impl,
    fs_read_text_impl,
    fs_search_text_impl,
    fs_write_text_impl,
)


def test_fs_read_and_truncate(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("x" * 50, encoding="utf-8")
    r = fs_read_text_impl(root=tmp_path, path="a.txt", max_read_bytes=10)
    assert r.truncated is True
    assert r.content == "x" * 10


def test_fs_guardrails_block_escape(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        fs_read_text_impl(root=tmp_path, path="../nope.txt", max_read_bytes=100)


def test_fs_list_dir_glob(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("print('a')", encoding="utf-8")
    (tmp_path / "b.txt").write_text("b", encoding="utf-8")
    entries = fs_list_dir_impl(root=tmp_path, path=".", glob="*.py", max_entries=50)
    assert len(entries) == 1
    assert entries[0].path.endswith("a.py")


def test_fs_search_text(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.txt").write_text("hello\nworld\n", encoding="utf-8")
    (tmp_path / "src" / "b.txt").write_text("nope\n", encoding="utf-8")
    res = fs_search_text_impl(
        root=tmp_path,
        pattern=r"world",
        path="src",
        glob="**/*.txt",
        max_matches=10,
        ignore_case=False,
        max_file_bytes=1000,
    )
    assert res.truncated is False
    assert len(res.matches) == 1
    assert res.matches[0].line == 2


def test_fs_write_gated(tmp_path: Path) -> None:
    with pytest.raises(PermissionError):
        fs_write_text_impl(
            root=tmp_path,
            path="out.txt",
            content="x",
            overwrite=False,
            mkdirs=True,
            allow_write=False,
            max_write_bytes=100,
        )
