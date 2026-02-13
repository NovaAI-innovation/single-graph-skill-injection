from __future__ import annotations

from pathlib import Path

from pydantic import TypeAdapter

from .graph import ConversationState


_StateAdapter = TypeAdapter(ConversationState)


def load_state(path: Path) -> ConversationState:
    if not path.exists():
        return ConversationState()
    return _StateAdapter.validate_json(path.read_bytes())


def save_state(path: Path, state: ConversationState) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_StateAdapter.dump_json(state, indent=2))


def conversation_path(state_dir: Path, conversation_id: str) -> Path:
    safe = "".join(c for c in conversation_id if c.isalnum() or c in ("-", "_", "."))
    safe = safe or "default"
    return state_dir / "conversations" / f"{safe}.json"

