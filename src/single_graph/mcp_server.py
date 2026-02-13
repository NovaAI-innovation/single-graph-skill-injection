from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import anyio
import typer
from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

app = typer.Typer(add_completion=False)


def _parse_kv_pairs(pairs: list[str] | None, *, hint: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for item in pairs or []:
        if "=" not in item:
            raise typer.BadParameter("Expected KEY=VALUE", param_hint=hint)
        k, v = item.split("=", 1)
        k = k.strip()
        if not k:
            raise typer.BadParameter("Empty KEY in KEY=VALUE", param_hint=hint)
        out[k] = v
    return out


def _build_stdio_server_params(
    *,
    command: str,
    args: list[str],
    env: list[str] | None,
    inherit_env: bool,
    cwd: Path | None,
) -> StdioServerParameters:
    env_dict: dict[str, str] | None = None
    if inherit_env:
        # Explicit opt-in: by default the MCP stdio transport inherits only a safe subset.
        env_dict = dict(os.environ)
    env_extra = _parse_kv_pairs(env, hint="--env")
    if env_extra:
        env_dict = {**(env_dict or {}), **env_extra}

    return StdioServerParameters(
        command=command,
        args=args,
        env=env_dict,
        cwd=str(cwd) if cwd is not None else None,
    )


async def _call_tool_stdio(
    *,
    command: str,
    args: list[str],
    tool: str,
    arguments: dict[str, Any] | None,
    env: list[str] | None,
    inherit_env: bool,
    cwd: Path | None,
) -> Any:
    server = _build_stdio_server_params(
        command=command, args=args, env=env, inherit_env=inherit_env, cwd=cwd
    )
    async with stdio_client(server) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            return await session.call_tool(tool, arguments=arguments)


def _print_call_tool_result(result: Any) -> None:
    """
    Best-effort human-friendly printing:
    - If the result includes text content, print it.
    - Else fall back to JSON.
    """
    try:
        content = getattr(result, "content", None)
        if isinstance(content, list) and content:
            texts: list[str] = []
            for part in content:
                part_type = getattr(part, "type", None)
                if part_type == "text":
                    texts.append(getattr(part, "text", "") or "")
            text_out = "\n".join([t for t in texts if t.strip()])
            if text_out.strip():
                print(text_out)
                return
    except Exception:
        pass

    try:
        print(result.model_dump_json(by_alias=True, exclude_none=True, indent=2))
    except Exception:
        print(json.dumps(result, indent=2, default=str))


@app.command("list-tools")
def list_tools(
    command: str = typer.Option(..., help="Command to start the MCP server (stdio transport)."),
    server_arg: list[str] = typer.Option(
        [], "--server-arg", help="Repeatable server arg. Example: --server-arg run --server-arg my-server"
    ),
    env: list[str] = typer.Option([], "--env", help="Repeatable env var: KEY=VALUE."),
    inherit_env: bool = typer.Option(False, help="If set, inherit the full current environment."),
    cwd: Path | None = typer.Option(None, exists=True, file_okay=False, dir_okay=True, help="Working directory."),
) -> None:
    async def _run() -> None:
        server = _build_stdio_server_params(
            command=command,
            args=list(server_arg),
            env=list(env),
            inherit_env=inherit_env,
            cwd=cwd,
        )
        async with stdio_client(server) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                res = await session.list_tools()
                for t in res.tools:
                    desc = (t.description or "").strip()
                    if desc:
                        print(f"{t.name}\n  {desc}")
                    else:
                        print(t.name)

    anyio.run(_run)


@app.command("call")
def call(
    tool: str = typer.Argument(..., help="Tool name to call on the MCP server."),
    arguments_json: str | None = typer.Option(
        None, "--arguments-json", help="JSON object string for tool arguments."
    ),
    arguments_file: Path | None = typer.Option(
        None, "--arguments-file", exists=True, dir_okay=False, help="Path to JSON file containing an object."
    ),
    arg: list[str] = typer.Option([], "--arg", help="Repeatable tool argument KEY=VALUE."),
    command: str = typer.Option(..., help="Command to start the MCP server (stdio transport)."),
    server_arg: list[str] = typer.Option([], "--server-arg", help="Repeatable server arg."),
    env: list[str] = typer.Option([], "--env", help="Repeatable env var: KEY=VALUE."),
    inherit_env: bool = typer.Option(False, help="If set, inherit the full current environment."),
    cwd: Path | None = typer.Option(None, exists=True, file_okay=False, dir_okay=True, help="Working directory."),
) -> None:
    arguments: dict[str, Any] | None = None

    if arguments_json is not None:
        try:
            data = json.loads(arguments_json)
        except json.JSONDecodeError as e:
            raise typer.BadParameter(f"Invalid JSON: {e}", param_hint="--arguments-json") from e
        if not isinstance(data, dict):
            raise typer.BadParameter("--arguments-json must be a JSON object", param_hint="--arguments-json")
        arguments = data

    if arguments_file is not None:
        data = json.loads(arguments_file.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise typer.BadParameter("--arguments-file must contain a JSON object", param_hint="--arguments-file")
        arguments = {**(arguments or {}), **data}

    kv = _parse_kv_pairs(list(arg), hint="--arg")
    if kv:
        arguments = {**(arguments or {}), **kv}

    result = anyio.run(
        _call_tool_stdio,
        command=command,
        args=list(server_arg),
        tool=tool,
        arguments=arguments,
        env=list(env),
        inherit_env=inherit_env,
        cwd=cwd,
    )
    _print_call_tool_result(result)


@app.command()
def chat(
    prompt: str = typer.Argument(..., help="Prompt to send to the server's `chat` tool."),
    conversation_id: str = typer.Option("default", help="Conversation id forwarded to the `chat` tool."),
    command: str = typer.Option(..., help="Command to start the MCP server (stdio transport)."),
    server_arg: list[str] = typer.Option([], "--server-arg", help="Repeatable server arg."),
    env: list[str] = typer.Option([], "--env", help="Repeatable env var: KEY=VALUE."),
    inherit_env: bool = typer.Option(False, help="If set, inherit the full current environment."),
    cwd: Path | None = typer.Option(None, exists=True, file_okay=False, dir_okay=True, help="Working directory."),
) -> None:
    result = anyio.run(
        _call_tool_stdio,
        command=command,
        args=list(server_arg),
        tool="chat",
        arguments={"prompt": prompt, "conversation_id": conversation_id},
        env=list(env),
        inherit_env=inherit_env,
        cwd=cwd,
    )
    _print_call_tool_result(result)


@app.command()
def reset(
    conversation_id: str = typer.Option("default", help="Conversation id forwarded to the `reset` tool."),
    command: str = typer.Option(..., help="Command to start the MCP server (stdio transport)."),
    server_arg: list[str] = typer.Option([], "--server-arg", help="Repeatable server arg."),
    env: list[str] = typer.Option([], "--env", help="Repeatable env var: KEY=VALUE."),
    inherit_env: bool = typer.Option(False, help="If set, inherit the full current environment."),
    cwd: Path | None = typer.Option(None, exists=True, file_okay=False, dir_okay=True, help="Working directory."),
) -> None:
    result = anyio.run(
        _call_tool_stdio,
        command=command,
        args=list(server_arg),
        tool="reset",
        arguments={"conversation_id": conversation_id},
        env=list(env),
        inherit_env=inherit_env,
        cwd=cwd,
    )
    _print_call_tool_result(result)


@app.command()
def mermaid(
    command: str = typer.Option(..., help="Command to start the MCP server (stdio transport)."),
    server_arg: list[str] = typer.Option([], "--server-arg", help="Repeatable server arg."),
    env: list[str] = typer.Option([], "--env", help="Repeatable env var: KEY=VALUE."),
    inherit_env: bool = typer.Option(False, help="If set, inherit the full current environment."),
    cwd: Path | None = typer.Option(None, exists=True, file_okay=False, dir_okay=True, help="Working directory."),
) -> None:
    result = anyio.run(
        _call_tool_stdio,
        command=command,
        args=list(server_arg),
        tool="mermaid",
        arguments={},
        env=list(env),
        inherit_env=inherit_env,
        cwd=cwd,
    )
    _print_call_tool_result(result)


def main() -> None:
    app()


if __name__ == "__main__":
    main()

