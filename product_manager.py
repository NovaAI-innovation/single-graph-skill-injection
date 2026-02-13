from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ToolPolicy(BaseModel):
    """
    Product-level intent for tool side effects.

    Runtime still enforces actual tool gating via Settings (allow_shell/allow_write).
    """

    want_shell: bool = Field(default=False, description="Whether shell execution would be useful for this workflow.")
    want_write: bool = Field(default=False, description="Whether the agent should ever write files in the workspace.")


class ProductBrief(BaseModel):
    """
    High-level requirements and constraints, framed to match the PydanticAI/pydantic-graph philosophy:
    typed contracts, explicit state transitions, and controlled side effects.
    """

    goal: str = Field(description="One-sentence goal for what we are building.")
    primary_user: str = Field(default="", description="Who is the primary user persona (optional).")

    in_scope: list[str] = Field(default_factory=list, description="Key capabilities we should build first.")
    out_of_scope: list[str] = Field(default_factory=list, description="Explicit non-goals for this iteration.")

    constraints: list[str] = Field(
        default_factory=list,
        description="Hard constraints (time, infra, security, APIs, latency, privacy, etc.).",
    )
    quality_bar: list[str] = Field(
        default_factory=list,
        description="Quality expectations: tests, determinism, observability, evals, etc.",
    )

    pydantic_ai_contracts: list[str] = Field(
        default_factory=list,
        description="Expectations about tool surfaces, structured outputs, deps, retries/timeouts.",
    )
    pydantic_graph_workflow: list[str] = Field(
        default_factory=list,
        description="Expectations about nodes/state, commands, persistence, and workflow stages.",
    )

    tool_policy: ToolPolicy = Field(default_factory=ToolPolicy)
    assumptions: list[str] = Field(default_factory=list, description="Assumptions we are making for now.")


class PMResponse(BaseModel):
    """
    Output contract for the Product Manager agent.

    If done=False, return a short list of questions (aim <= 6) to clarify requirements.
    If done=True, return a ProductBrief we can persist into ConversationState.
    """

    done: bool = Field(description="Whether we have enough to proceed.")
    questions: list[str] = Field(default_factory=list, description="Clarifying questions for the user (when done=False).")
    brief: ProductBrief | None = Field(default=None, description="Captured brief (when done=True).")


def render_brief_for_prompt(brief: ProductBrief) -> str:
    # Keep this concise; it's injected into every subsequent system prompt.
    parts: list[str] = [
        "[product_brief]",
        f"goal: {brief.goal}",
    ]
    if brief.primary_user:
        parts.append(f"primary_user: {brief.primary_user}")
    if brief.in_scope:
        parts.append("in_scope:")
        parts.extend(f"- {x}" for x in brief.in_scope)
    if brief.out_of_scope:
        parts.append("out_of_scope:")
        parts.extend(f"- {x}" for x in brief.out_of_scope)
    if brief.constraints:
        parts.append("constraints:")
        parts.extend(f"- {x}" for x in brief.constraints)
    if brief.quality_bar:
        parts.append("quality_bar:")
        parts.extend(f"- {x}" for x in brief.quality_bar)
    if brief.pydantic_ai_contracts:
        parts.append("pydantic_ai_contracts:")
        parts.extend(f"- {x}" for x in brief.pydantic_ai_contracts)
    if brief.pydantic_graph_workflow:
        parts.append("pydantic_graph_workflow:")
        parts.extend(f"- {x}" for x in brief.pydantic_graph_workflow)
    parts.append("tool_policy:")
    parts.append(f"- want_shell: {brief.tool_policy.want_shell}")
    parts.append(f"- want_write: {brief.tool_policy.want_write}")
    if brief.assumptions:
        parts.append("assumptions:")
        parts.extend(f"- {x}" for x in brief.assumptions)
    parts.append("[/product_brief]")
    return "\n".join(parts).strip() + "\n"


def format_pm_questions(questions: list[str]) -> str:
    if not questions:
        return "What are the top requirements and constraints for this workflow?"
    return "To write a tight, PydanticAI/pydantic-graph-aligned brief, answer:\n" + "\n".join(
        f"- {q}" for q in questions
    )


def format_pm_brief_for_user(brief: ProductBrief) -> str:
    lines: list[str] = [
        "Captured product brief:",
        f"- Goal: {brief.goal}",
    ]
    if brief.in_scope:
        lines.append("- In scope: " + "; ".join(brief.in_scope))
    if brief.out_of_scope:
        lines.append("- Out of scope: " + "; ".join(brief.out_of_scope))
    if brief.constraints:
        lines.append("- Constraints: " + "; ".join(brief.constraints))
    if brief.pydantic_ai_contracts:
        lines.append("- PydanticAI contracts: " + "; ".join(brief.pydantic_ai_contracts))
    if brief.pydantic_graph_workflow:
        lines.append("- pydantic-graph workflow: " + "; ".join(brief.pydantic_graph_workflow))
    lines.append("Next: tell me what you want to implement first (or use `/brief` to review).")
    return "\n".join(lines)

