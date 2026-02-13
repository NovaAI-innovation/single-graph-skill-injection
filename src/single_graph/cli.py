from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Optional

import typer

from .config import load_settings
from .deps import Deps
from .graph import Route, chat_graph, mermaid as mermaid_code
from .state import conversation_path, load_state, save_state
from .artifacts import generate_architecture_overview_artifact, generate_constraints_and_requirements_stub

app = typer.Typer(add_completion=False)


async def _run_turn(*, deps: Deps, state_path: Path, user_message: str) -> str:
    state = load_state(state_path)
    state.user_message = user_message
    result = await chat_graph.run(Route(), state=state, deps=deps)
    save_state(state_path, state)
    return result.output.reply


@app.command()
def once(prompt: str, conversation_id: str = "default") -> None:
    """Run a single turn and print the reply (stateful by conversation_id)."""
    settings = load_settings()
    deps = Deps(settings=settings)
    state_path = conversation_path(settings.state_dir, conversation_id)
    print(asyncio.run(_run_turn(deps=deps, state_path=state_path, user_message=prompt)))


@app.command()
def chat(conversation_id: str = "default") -> None:
    """Interactive chat loop (Ctrl+C to exit)."""
    settings = load_settings()
    deps = Deps(settings=settings)
    state_path = conversation_path(settings.state_dir, conversation_id)

    print(f"workspace_root={settings.workspace_root}")
    print(f"conversation_id={conversation_id} state={state_path}")
    print("Type /help for commands.")

    while True:
        try:
            user_message = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not user_message:
            continue
        reply = asyncio.run(_run_turn(deps=deps, state_path=state_path, user_message=user_message))
        if reply:
            print(reply)


@app.command()
def reset(conversation_id: str = "default") -> None:
    """Clear stored state for a conversation."""
    settings = load_settings()
    state_path = conversation_path(settings.state_dir, conversation_id)
    if state_path.exists():
        state_path.unlink()
    print("(state cleared)")


@app.command()
def mermaid() -> None:
    """Print mermaid diagram for the chat graph."""
    print(mermaid_code())


@app.command()
def mermaid_save(path: Path = Path("chat_graph.mmd")) -> None:
    """Save mermaid diagram to a file."""
    path.write_text(mermaid_code(), encoding="utf-8")
    print(str(path))


@app.command("requirements")
def requirements(
    conversation_id: str = "default",
    out: Optional[Path] = None,
    template: Optional[Path] = None,
) -> None:
    """
    Generate a constraints+requirements artifact stub from repo facts and (optionally) the PM brief.

    If `out` is not provided, prints to stdout.
    """
    settings = load_settings()
    state_path = conversation_path(settings.state_dir, conversation_id)
    state = load_state(state_path)
    content = generate_constraints_and_requirements_stub(
        workspace_root=settings.workspace_root,
        brief=state.product_brief,
        template_path=template,
    )
    if out is None:
        print(content, end="")
        return
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(content, encoding="utf-8")
    print(str(out))


@app.command("architecture")
def architecture(
    conversation_id: str = "default",
    out: Optional[Path] = None,
    template: Optional[Path] = None,
) -> None:
    """
    Generate an architecture overview artifact from repo facts, requirements artifact, and captured state.

    If `out` is not provided, prints to stdout.
    """
    settings = load_settings()
    state_path = conversation_path(settings.state_dir, conversation_id)
    state = load_state(state_path)
    req = generate_constraints_and_requirements_stub(
        workspace_root=settings.workspace_root,
        brief=state.product_brief,
    )
    content = generate_architecture_overview_artifact(
        workspace_root=settings.workspace_root,
        brief=state.product_brief,
        requirements_artifact=req,
        overview=state.architecture_overview,
        template_path=template,
    )
    # Keep outputs consistent: if writing architecture, also write requirements alongside it.
    if out is not None:
        req_out = out.parent / "constraints_and_requirements.md"
        req_out.write_text(req, encoding="utf-8")
    if out is None:
        print(content, end="")
        return
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(content, encoding="utf-8")
    print(str(out))


@app.callback()
def _main() -> None:
    pass
