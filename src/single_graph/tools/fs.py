from __future__ import annotations

import fnmatch
import os
import re
from dataclasses import dataclass
from pathlib import Path
from pathlib import PurePosixPath

from pydantic import BaseModel, Field
from pydantic_ai import Agent, RunContext

from ..deps import Deps


def _resolve_under_root(root: Path, user_path: str) -> Path:
    # Treat empty as root.
    raw = user_path.strip() or "."
    p = (root / raw).resolve()
    if p == root or root in p.parents:
        return p
    raise ValueError(f"path escapes workspace_root: {user_path!r}")


class FileReadResult(BaseModel):
    path: str
    content: str
    truncated: bool = False


class FileWriteResult(BaseModel):
    path: str
    bytes_written: int
    overwritten: bool


class DirEntry(BaseModel):
    path: str
    is_dir: bool
    size: int | None = None


class SearchMatch(BaseModel):
    path: str
    line: int
    text: str


class SearchResult(BaseModel):
    pattern: str
    root: str
    matches: list[SearchMatch] = Field(default_factory=list)
    truncated: bool = False


@dataclass(frozen=True)
class FsTooling:
    max_read_bytes: int
    max_write_bytes: int
    allow_write: bool


def fs_read_text_impl(*, root: Path, path: str, max_read_bytes: int) -> FileReadResult:
    target = _resolve_under_root(root, path)
    data = target.read_bytes()
    truncated = False
    if len(data) > max_read_bytes:
        data = data[:max_read_bytes]
        truncated = True
    return FileReadResult(
        path=str(target),
        content=data.decode("utf-8", errors="replace"),
        truncated=truncated,
    )


def fs_list_dir_impl(*, root: Path, path: str, glob: str, max_entries: int) -> list[DirEntry]:
    target = _resolve_under_root(root, path)
    if not target.exists():
        raise FileNotFoundError(str(target))
    if not target.is_dir():
        raise NotADirectoryError(str(target))

    entries: list[DirEntry] = []
    for child in target.iterdir():
        if not fnmatch.fnmatch(child.name, glob):
            continue
        try:
            st = child.stat()
            size = st.st_size if child.is_file() else None
        except OSError:
            size = None
        entries.append(DirEntry(path=str(child), is_dir=child.is_dir(), size=size))
        if len(entries) >= max_entries:
            break
    return entries


def fs_search_text_impl(
    *,
    root: Path,
    pattern: str,
    path: str,
    glob: str,
    max_matches: int,
    ignore_case: bool,
    max_file_bytes: int,
) -> SearchResult:
    base = _resolve_under_root(root, path)
    flags = re.MULTILINE | (re.IGNORECASE if ignore_case else 0)
    rx = re.compile(pattern, flags=flags)

    matches: list[SearchMatch] = []
    truncated = False

    def _glob_match(rel_posix: str, pat: str) -> bool:
        # pathlib-style matching handles ** more intuitively than fnmatch.
        p = PurePosixPath(rel_posix)
        if p.match(pat):
            return True
        # Common expectation: "**/*.txt" should also match "a.txt" in the root.
        if pat.startswith("**/") and p.match(pat[3:]):
            return True
        return False

    for file_path in base.rglob("*"):
        try:
            rel = file_path.relative_to(base)
        except Exception:
            continue
        rel_str = str(rel).replace(os.sep, "/")
        if not _glob_match(rel_str, glob):
            continue
        if file_path.is_dir():
            continue
        try:
            data = file_path.read_bytes()
        except OSError:
            continue
        if len(data) > max_file_bytes:
            data = data[:max_file_bytes]
        if b"\x00" in data[:4096]:
            continue
        text = data.decode("utf-8", errors="replace")
        for i, line in enumerate(text.splitlines(), start=1):
            if rx.search(line):
                matches.append(SearchMatch(path=str(file_path), line=i, text=line[:400]))
                if len(matches) >= max_matches:
                    truncated = True
                    break
        if truncated:
            break

    return SearchResult(pattern=pattern, root=str(base), matches=matches, truncated=truncated)


def fs_write_text_impl(
    *,
    root: Path,
    path: str,
    content: str,
    overwrite: bool,
    mkdirs: bool,
    allow_write: bool,
    max_write_bytes: int,
) -> FileWriteResult:
    if not allow_write:
        raise PermissionError("filesystem writes are disabled")
    target = _resolve_under_root(root, path)
    data = content.encode("utf-8")
    if len(data) > max_write_bytes:
        raise ValueError(f"content too large: {len(data)} bytes > max_write_bytes={max_write_bytes}")
    if mkdirs:
        target.parent.mkdir(parents=True, exist_ok=True)
    existed = target.exists()
    if existed and not overwrite:
        raise FileExistsError(f"refusing to overwrite existing file: {target}")
    target.write_bytes(data)
    return FileWriteResult(path=str(target), bytes_written=len(data), overwritten=existed)


def register_fs_tools(agent: Agent[Deps, str]) -> None:
    @agent.tool
    def fs_read_text(ctx: RunContext[Deps], path: str) -> FileReadResult:
        """Read a UTF-8 text file under workspace_root."""
        settings = ctx.deps.settings
        return fs_read_text_impl(root=ctx.deps.workspace_root, path=path, max_read_bytes=settings.max_read_bytes)

    @agent.tool
    def fs_list_dir(ctx: RunContext[Deps], path: str = ".", glob: str = "*", max_entries: int = 200) -> list[DirEntry]:
        """List directory entries under workspace_root."""
        return fs_list_dir_impl(root=ctx.deps.workspace_root, path=path, glob=glob, max_entries=max_entries)

    @agent.tool
    def fs_search_text(
        ctx: RunContext[Deps],
        pattern: str,
        path: str = ".",
        glob: str = "**/*",
        max_matches: int = 50,
        ignore_case: bool = False,
    ) -> SearchResult:
        """Search for a regex pattern in text files under workspace_root."""
        return fs_search_text_impl(
            root=ctx.deps.workspace_root,
            pattern=pattern,
            path=path,
            glob=glob,
            max_matches=max_matches,
            ignore_case=ignore_case,
            max_file_bytes=ctx.deps.settings.max_read_bytes,
        )

    @agent.tool
    def fs_write_text(
        ctx: RunContext[Deps],
        path: str,
        content: str,
        overwrite: bool = False,
        mkdirs: bool = True,
    ) -> FileWriteResult:
        """Write a UTF-8 text file under workspace_root (requires allow_write)."""
        settings = ctx.deps.settings
        if not settings.allow_write:
            raise PermissionError("filesystem writes are disabled (set SINGLE_GRAPH_ALLOW_WRITE=true)")
        return fs_write_text_impl(
            root=ctx.deps.workspace_root,
            path=path,
            content=content,
            overwrite=overwrite,
            mkdirs=mkdirs,
            allow_write=settings.allow_write,
            max_write_bytes=settings.max_write_bytes,
        )
