from __future__ import annotations

from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


DEFAULT_SYSTEM_PROMPT = """\
You are a helpful conversational assistant.

You have access to tools. Use tools when they are the best way to:
- read or search files
- run safe, local shell commands (only if enabled)

Be explicit about assumptions. Prefer small, verifiable steps when changing code or the filesystem.
"""


class Settings(BaseSettings):
    """
    Runtime configuration.

    Keep this small and model/provider agnostic; use a PydanticAI model string like:
    - openai:gpt-5.2
    - anthropic:claude-sonnet-...
    - gateway/openai:gpt-5.2
    """

    model_config = SettingsConfigDict(env_prefix="SINGLE_GRAPH_", extra="ignore")

    model: str = Field(default="openai:gpt-5.2", description="PydanticAI model name string.")
    system_prompt: str = Field(default=DEFAULT_SYSTEM_PROMPT, description="Static system prompt.")

    prompt_include_max_bytes: int = Field(
        default=16_000,
        ge=1,
        description="Max UTF-8 bytes included per {{file:...}}/{{skill:...}} directive in system prompts.",
    )
    prompt_total_max_bytes: int = Field(
        default=48_000,
        ge=1,
        description="Max total UTF-8 bytes for the rendered system prompt after includes.",
    )

    use_orchestrator: bool = Field(
        default=True,
        description="Route each turn to a specialist agent via an orchestrator (falls back to heuristics).",
    )

    use_product_manager: bool = Field(
        default=True,
        description="Start new conversations with a Product Manager stage to capture requirements/constraints.",
    )

    use_design_architect: bool = Field(
        default=True,
        description="After requirements are captured, run a Design Architect stage to produce an architecture overview.",
    )

    workspace_root: Path = Field(
        default_factory=lambda: Path.cwd(),
        description="Root directory for filesystem/shell tools (path traversal is blocked).",
    )

    artifact_dir: Path = Field(
        default=Path("docs/outputs"),
        description="Default output directory for generated artifacts (relative to workspace_root).",
    )

    allow_shell: bool = Field(
        default=False,
        description="Enable the shell tool. Disabled by default for safety.",
    )
    allow_write: bool = Field(
        default=False,
        description="Enable filesystem write tools. Disabled by default for safety.",
    )

    max_read_bytes: int = Field(default=250_000, ge=1)
    max_write_bytes: int = Field(default=250_000, ge=1)
    max_shell_output_bytes: int = Field(default=250_000, ge=1)
    shell_timeout_s: float = Field(default=30.0, gt=0)

    # Keep this conservative; expand for your environment.
    shell_allowlist: tuple[str, ...] = (
        "python",
        "python3",
        "pip",
        "pip3",
        "uv",
        "rg",
        "git",
        "node",
        "npm",
        "pwsh",
        "powershell",
        "cmd",
    )

    state_dir: Path = Field(
        default_factory=lambda: Path(".single_graph"),
        description="Directory for local conversation state.",
    )

    mcp_use_sampling: bool = Field(
        default=False,
        description="Deprecated (no longer used). Kept for backwards compatibility.",
    )


def load_settings() -> Settings:
    s = Settings()
    # Normalize to absolute for consistent guardrails.
    s.workspace_root = s.workspace_root.resolve()
    s.state_dir = (s.workspace_root / s.state_dir).resolve()
    s.artifact_dir = (s.workspace_root / s.artifact_dir).resolve()
    return s
