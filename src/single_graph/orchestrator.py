from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field


AgentRole = Literal["pm", "architect", "general", "files", "shell"]


class RouterDecision(BaseModel):
    agent: AgentRole = Field(description="Which specialist agent should handle the turn.")
    reason: str = Field(default="", description="Short rationale for debugging/observability.")


def normalize_agent(s: str) -> AgentRole | None:
    v = (s or "").strip().lower()
    if v in ("pm", "product", "product-manager", "product_manager", "product manager"):
        return "pm"
    if v in ("architect", "design", "design-architect", "design_architect", "da", "architecture"):
        return "architect"
    if v in ("general", "chat"):
        return "general"
    if v in ("files", "fs", "file"):
        return "files"
    if v in ("shell", "terminal", "cmd", "powershell", "pwsh", "bash"):
        return "shell"
    return None


_SHELL_HINTS = re.compile(
    r"\b("
    r"run|execute|command|terminal|shell|powershell|pwsh|bash|cmd|"
    r"rg\b|ripgrep|git\b|pytest\b|uv\b|pip\b|npm\b|node\b"
    r")\b",
    flags=re.IGNORECASE,
)
_FILES_HINTS = re.compile(
    r"\b("
    r"file|filepath|path|repo|codebase|project|read|open|search|find|grep|"
    r"tests?\b|src\b|pyproject\.toml|readme\.md|\.py\b|\.md\b|\.json\b"
    r")\b",
    flags=re.IGNORECASE,
)
_PM_HINTS = re.compile(
    r"\b("
    r"requirements?|constraints?|spec|specs|prd|product|roadmap|acceptance|"
    r"scope|out[- ]of[- ]scope|non[- ]goals?"
    r")\b",
    flags=re.IGNORECASE,
)
_ARCH_HINTS = re.compile(
    r"\b("
    r"architecture|system design|design|components?|frontend|backend|database|db\\b|"
    r"integrations?|middleware|runtime|deployment|build|ci\\b|infra"
    r")\b",
    flags=re.IGNORECASE,
)


def heuristic_route(*, message: str, allow_shell: bool, last_agent: str | None) -> AgentRole:
    """
    Cheap, deterministic router used as a fallback (and for tests).

    The goal is to pick a *tooling surface*:
    - general: no tools
    - files: filesystem tools
    - shell: allowlisted command execution (if enabled)
    """
    msg = (message or "").strip()
    if not msg:
        return "general"

    if _PM_HINTS.search(msg):
        return "pm"

    if _ARCH_HINTS.search(msg):
        return "architect"

    if _SHELL_HINTS.search(msg):
        return "shell" if allow_shell else "files"

    if _FILES_HINTS.search(msg):
        return "files"

    # If the user is continuing a tool-heavy flow, bias toward that.
    last = normalize_agent(last_agent or "")
    if last in ("files", "shell"):
        return last

    return "general"
