from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class PromptIncludeLimits:
    per_include_max_bytes: int = 16_000
    total_max_bytes: int = 48_000


_DIRECTIVE_RX = re.compile(r"\{\{(?P<kind>file|skill):(?P<arg>[^}]+)\}\}")


def _resolve_under_root(root: Path, user_path: str) -> Path:
    raw = user_path.strip()
    if not raw:
        raise ValueError("empty include path")
    p = (root / raw).resolve()
    if p == root or root in p.parents:
        return p
    raise ValueError(f"include path escapes workspace_root: {user_path!r}")


def _read_text(path: Path, *, max_bytes: int) -> tuple[str, bool]:
    data = path.read_bytes()
    truncated = False
    if len(data) > max_bytes:
        data = data[:max_bytes]
        truncated = True
    return data.decode("utf-8", errors="replace"), truncated


def render_system_prompt(
    template: str,
    *,
    workspace_root: Path,
    limits: PromptIncludeLimits,
) -> str:
    """
    Expand directives inside a configured system prompt.

    Supported directives:
    - {{file:relative/path.txt}}
    - {{skill:skill-name}}  -> expands `.codex/skills/<skill-name>/SKILL.md`

    All includes are restricted to workspace_root.
    """
    root = workspace_root.resolve()
    out_parts: list[str] = []
    out_len = 0
    last_idx = 0

    for m in _DIRECTIVE_RX.finditer(template):
        # Literal text leading up to directive.
        literal = template[last_idx : m.start()]
        if literal:
            out_parts.append(literal)
            out_len += len(literal.encode("utf-8"))
            if out_len > limits.total_max_bytes:
                out_parts.append("\n\n[system_prompt truncated: total_max_bytes exceeded]\n")
                return "".join(out_parts)

        kind = m.group("kind")
        arg = m.group("arg").strip()

        if kind == "skill":
            include_rel = f".codex/skills/{arg}/SKILL.md"
            include_path = _resolve_under_root(root, include_rel)
        else:
            include_path = _resolve_under_root(root, arg)

        if not include_path.exists():
            raise FileNotFoundError(str(include_path))

        content, truncated = _read_text(include_path, max_bytes=limits.per_include_max_bytes)
        wrapper = (
            f"\n\n[BEGIN INCLUDED {kind.upper()}: {include_path.relative_to(root)}]\n"
            f"{content}"
            + ("\n\n[INCLUDED CONTENT TRUNCATED]\n" if truncated else "\n")
            + f"[END INCLUDED {kind.upper()}]\n\n"
        )
        out_parts.append(wrapper)
        out_len += len(wrapper.encode("utf-8"))
        if out_len > limits.total_max_bytes:
            out_parts.append("[system_prompt truncated: total_max_bytes exceeded]\n")
            return "".join(out_parts)

        last_idx = m.end()

    tail = template[last_idx:]
    if tail:
        out_parts.append(tail)

    return "".join(out_parts)

