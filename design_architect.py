from __future__ import annotations

from pydantic import BaseModel, Field


class RootArtifact(BaseModel):
    path: str = Field(description="Repo-relative path for the artifact (often root-level).")
    purpose: str = Field(description="What this artifact is for.")
    owner: str = Field(default="", description="Who owns/maintains it (optional).")
    notes: str = Field(default="", description="Generation/update notes (optional).")


class Entrypoint(BaseModel):
    name: str = Field(description="Entrypoint name (e.g. CLI command, module entry).")
    command: str = Field(description="How to run it.")
    purpose: str = Field(default="", description="What it is used for (optional).")


class Integration(BaseModel):
    name: str = Field(description="Integration/system name (e.g. GitHub, Stripe, S3, Slack).")
    purpose: str = Field(description="Why we need it.")
    direction: str = Field(default="", description="Data flow direction (optional).")


class ComponentChoice(BaseModel):
    """
    A single architectural choice with rationale and concrete candidates.
    """

    choice: str = Field(description="The chosen approach (short).")
    candidates: list[str] = Field(default_factory=list, description="Considered options (optional).")
    rationale: str = Field(default="", description="Short reason for the choice.")


class ArchitectureOverview(BaseModel):
    """
    Basic system architecture aligned with this framework's philosophy:
    explicit workflow (graph), typed contracts, controlled side effects, testability.
    """

    summary: str = Field(description="One-paragraph overview of the proposed system.")

    # Project-level deliverables.
    root_artifacts: list[RootArtifact] = Field(
        default_factory=list,
        description="Root-level artifacts and key project files we should have (docs, configs, runbooks).",
    )
    entrypoints: list[Entrypoint] = Field(
        default_factory=list,
        description="Primary ways to run/use the system (CLI, module entry, server).",
    )

    frontend: ComponentChoice | None = Field(default=None, description="Frontend approach (if any).")
    backend: ComponentChoice | None = Field(default=None, description="Backend approach (if any).")
    database: ComponentChoice | None = Field(default=None, description="Database/storage approach (if any).")
    middleware: list[str] = Field(default_factory=list, description="Key middleware concerns (auth, caching, queue, etc.).")
    runtime: list[str] = Field(default_factory=list, description="Runtime/deployment targets (e.g. Docker, serverless).")
    build_env: list[str] = Field(default_factory=list, description="Build environment/tooling (CI, lint, tests).")

    integrations: list[Integration] = Field(default_factory=list, description="External systems and integrations.")

    data_flows: list[str] = Field(
        default_factory=list,
        description="High-level request/data flow bullets (user -> system -> stores -> integrations).",
    )
    key_modules: list[str] = Field(
        default_factory=list,
        description="Suggested modules/boundaries in code aligned with PydanticAI/pydantic-graph.",
    )

    constraints_mapping: list[str] = Field(
        default_factory=list,
        description="How architecture satisfies key constraints (tie back to requirements doc).",
    )
    risks: list[str] = Field(default_factory=list, description="Primary risks/unknowns.")
    open_questions: list[str] = Field(default_factory=list, description="Remaining questions to confirm.")


class ArchitectResponse(BaseModel):
    """
    Output contract for the Design Architect agent.

    If done=False: ask concise clarifying questions (aim <= 8).
    If done=True: return a populated ArchitectureOverview.
    """

    done: bool = Field(description="Whether we have enough info to write the architecture overview artifact.")
    questions: list[str] = Field(default_factory=list)
    overview: ArchitectureOverview | None = Field(default=None)


def render_architecture_for_prompt(arch: ArchitectureOverview) -> str:
    parts: list[str] = [
        "[architecture_overview]",
        f"summary: {arch.summary}",
    ]
    if arch.entrypoints:
        parts.append("entrypoints:")
        parts.extend(f"- {e.name}: {e.command}" for e in arch.entrypoints)
    if arch.root_artifacts:
        parts.append("root_artifacts:")
        parts.extend(f"- {a.path}: {a.purpose}" for a in arch.root_artifacts)
    if arch.frontend is not None:
        parts.append(f"frontend: {arch.frontend.choice}")
    if arch.backend is not None:
        parts.append(f"backend: {arch.backend.choice}")
    if arch.database is not None:
        parts.append(f"database: {arch.database.choice}")
    if arch.integrations:
        parts.append("integrations:")
        parts.extend(f"- {i.name}: {i.purpose}" for i in arch.integrations)
    if arch.key_modules:
        parts.append("key_modules:")
        parts.extend(f"- {m}" for m in arch.key_modules)
    parts.append("[/architecture_overview]")
    return "\n".join(parts).strip() + "\n"


def format_architect_questions(questions: list[str]) -> str:
    if not questions:
        return "What are the key architectural requirements (frontend/backend/db/integrations/runtime) and constraints?"
    return "To design the architecture, answer:\n" + "\n".join(f"- {q}" for q in questions)


def format_architecture_for_user(arch: ArchitectureOverview) -> str:
    lines: list[str] = [
        "Captured architecture overview (high level):",
        f"- Summary: {arch.summary}",
    ]
    if arch.frontend is not None:
        lines.append(f"- Frontend: {arch.frontend.choice}")
    if arch.backend is not None:
        lines.append(f"- Backend: {arch.backend.choice}")
    if arch.database is not None:
        lines.append(f"- Database: {arch.database.choice}")
    if arch.integrations:
        lines.append("- Integrations: " + "; ".join(i.name for i in arch.integrations))
    lines.append("Next: tell me what to implement first (or use `/arch` to review).")
    return "\n".join(lines)
