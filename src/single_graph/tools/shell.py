from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, Field
from pydantic_ai import Agent, RunContext

from ..deps import Deps


class ShellCommand(BaseModel):
    """
    Structured shell command to reduce injection risk.

    Example:
      {"argv": ["rg", "-n", "TODO", "."]}
    """

    argv: list[str] = Field(min_length=1)
    cwd: str | None = None
    timeout_s: float | None = Field(default=None, gt=0)


class ShellResult(BaseModel):
    argv: list[str]
    cwd: str
    exit_code: int | None
    stdout: str
    stderr: str
    timed_out: bool = False
    truncated: bool = False


def _resolve_under_root(root: Path, user_path: str | None) -> Path:
    if not user_path:
        return root
    p = (root / user_path).resolve()
    if p == root or root in p.parents:
        return p
    raise ValueError(f"cwd escapes workspace_root: {user_path!r}")


async def shell_run_impl(*, root: Path, settings: object, cmd: ShellCommand) -> ShellResult:
    # Keep `settings` loosely typed: this template aims to remain provider-agnostic and easily embeddable.
    allow_shell = getattr(settings, "allow_shell")
    if not allow_shell:
        raise PermissionError("shell tool is disabled")

    shell_allowlist = set(getattr(settings, "shell_allowlist"))
    program = cmd.argv[0]
    if program not in shell_allowlist:
        raise PermissionError(f"program not allowlisted: {program!r}")

    cwd = _resolve_under_root(root, cmd.cwd)
    timeout_default = float(getattr(settings, "shell_timeout_s"))
    timeout_s = cmd.timeout_s if cmd.timeout_s is not None else timeout_default

    proc = await asyncio.create_subprocess_exec(
        *cmd.argv,
        cwd=str(cwd),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )

    timed_out = False
    try:
        stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout_s)
    except asyncio.TimeoutError:
        timed_out = True
        proc.kill()
        stdout_b, stderr_b = await proc.communicate()

    out = stdout_b or b""
    err = stderr_b or b""
    truncated = False
    limit = int(getattr(settings, "max_shell_output_bytes"))
    if len(out) + len(err) > limit:
        truncated = True
        if len(out) >= limit:
            out = out[:limit]
            err = b""
        else:
            remaining = limit - len(out)
            err = err[:remaining]

    return ShellResult(
        argv=cmd.argv,
        cwd=str(cwd),
        exit_code=proc.returncode,
        stdout=out.decode("utf-8", errors="replace"),
        stderr=err.decode("utf-8", errors="replace"),
        timed_out=timed_out,
        truncated=truncated,
    )


def register_shell_tools(agent: Agent[Deps, str]) -> None:
    @agent.tool
    async def shell_run(ctx: RunContext[Deps], cmd: ShellCommand) -> ShellResult:
        """Run an allowlisted local command under workspace_root (requires allow_shell)."""
        return await shell_run_impl(root=ctx.deps.workspace_root, settings=ctx.deps.settings, cmd=cmd)
