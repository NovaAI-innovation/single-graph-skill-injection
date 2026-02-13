from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

from single_graph.tools.shell import ShellCommand, shell_run_impl


@dataclass
class _Settings:
    allow_shell: bool = True
    shell_allowlist: tuple[str, ...] = (sys.executable,)
    shell_timeout_s: float = 5.0
    max_shell_output_bytes: int = 10_000


@pytest.mark.asyncio
async def test_shell_run_ok(tmp_path: Path) -> None:
    cmd = ShellCommand(argv=[sys.executable, "-c", "print('hi')"], cwd=".")
    r = await shell_run_impl(root=tmp_path, settings=_Settings(), cmd=cmd)
    assert r.exit_code == 0
    assert r.stdout.strip() == "hi"


@pytest.mark.asyncio
async def test_shell_blocks_escape_cwd(tmp_path: Path) -> None:
    cmd = ShellCommand(argv=[sys.executable, "-c", "print('hi')"], cwd="..")
    with pytest.raises(ValueError):
        await shell_run_impl(root=tmp_path, settings=_Settings(), cmd=cmd)


@pytest.mark.asyncio
async def test_shell_gated(tmp_path: Path) -> None:
    s = _Settings(allow_shell=False)
    cmd = ShellCommand(argv=[sys.executable, "-c", "print('hi')"])
    with pytest.raises(PermissionError):
        await shell_run_impl(root=tmp_path, settings=s, cmd=cmd)

