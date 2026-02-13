from __future__ import annotations

import inspect

from pydantic_ai import Agent

from .deps import Deps
from .orchestrator import AgentRole, RouterDecision
from .prompt_template import PromptIncludeLimits, render_system_prompt
from .design_architect import ArchitectResponse
from .product_manager import PMResponse
from .tools import register_fs_tools, register_shell_tools


def _agent_kwargs(*, deps: Deps, system_prompt: str, output_type: object) -> dict[str, object]:
    # Keep construction compatible across pydantic-ai versions by only passing supported kwargs.
    kwargs: dict[str, object] = {
        "deps_type": Deps,
        "output_type": output_type,
        "system_prompt": system_prompt,
        "defer_model_check": True,
        "retries": 1,
    }
    sig = inspect.signature(Agent.__init__)
    if "tool_timeout" in sig.parameters:
        kwargs["tool_timeout"] = deps.settings.shell_timeout_s if deps.settings.allow_shell else None
    return kwargs


def build_router_agent(*, deps: Deps, system_prompt: str) -> Agent[Deps, RouterDecision]:
    """
    Agent that routes a turn to a specialist agent.

    Note: no tools are registered on the router.
    """
    router_prompt_tmpl = (
        system_prompt.rstrip()
        + "\n\n"
        + "You are an orchestrator. Choose the best specialist agent for the user's message.\n"
        + "Specialists:\n"
        + "- pm: product manager; ask briefly to capture requirements/constraints (no tools)\n"
        + "- architect: design architect; produce a basic system architecture overview (no tools)\n"
        + "- general: normal conversation and reasoning (no tools)\n"
        + "- files: reading/searching files in the workspace (fs_* tools)\n"
        + "- shell: running safe allowlisted commands in the workspace (shell_run tool)\n"
        + "Return a RouterDecision JSON object.\n"
    )
    router_prompt = render_system_prompt(
        router_prompt_tmpl,
        workspace_root=deps.settings.workspace_root,
        limits=PromptIncludeLimits(
            per_include_max_bytes=deps.settings.prompt_include_max_bytes,
            total_max_bytes=deps.settings.prompt_total_max_bytes,
        ),
    )
    kwargs = _agent_kwargs(deps=deps, system_prompt=router_prompt, output_type=RouterDecision)
    return Agent(deps.settings.model, **kwargs)  # type: ignore[arg-type]


def build_product_manager_agent(*, deps: Deps, system_prompt: str) -> Agent[Deps, PMResponse]:
    """
    Domain specialist: Product Manager.

    Purpose: extract high-level requirements and constraints up-front, in a way that matches the
    PydanticAI + pydantic-graph philosophy (typed contracts, explicit workflow/state, controlled tools).

    Note: no tools are registered on the PM agent.
    """
    pm_prompt_tmpl = (
        system_prompt.rstrip()
        + "\n\n"
        + "You are the PRODUCT MANAGER specialist for this project.\n"
        + "Your job is to briefly elicit high-level requirements and constraints before implementation.\n"
        + "Focus on fundamentals aligned with PydanticAI/pydantic-graph:\n"
        + "- typed input/output contracts (Pydantic models)\n"
        + "- explicit workflow stages (graph nodes) and state to persist\n"
        + "- tool surfaces and safety gating (shell/write)\n"
        + "- determinism/testing expectations\n"
        + "Rules:\n"
        + "- Be concise. Ask at most 6 clarifying questions if needed.\n"
        + "- If enough info is present, set done=true and return a filled ProductBrief.\n"
        + "- If not, set done=false and return questions.\n"
        + "- Do not propose implementation yet.\n"
    )
    pm_prompt = render_system_prompt(
        pm_prompt_tmpl,
        workspace_root=deps.settings.workspace_root,
        limits=PromptIncludeLimits(
            per_include_max_bytes=deps.settings.prompt_include_max_bytes,
            total_max_bytes=deps.settings.prompt_total_max_bytes,
        ),
    )
    kwargs = _agent_kwargs(deps=deps, system_prompt=pm_prompt, output_type=PMResponse)
    return Agent(deps.settings.model, **kwargs)  # type: ignore[arg-type]


def build_design_architect_agent(*, deps: Deps, system_prompt: str) -> Agent[Deps, ArchitectResponse]:
    """
    Domain specialist: Design Architect.

    Purpose: turn requirements/constraints into a basic system architecture, including key components and integrations.
    Note: no tools are registered on the architect agent.
    """
    arch_prompt_tmpl = (
        system_prompt.rstrip()
        + "\n\n"
        + "You are the DESIGN ARCHITECT specialist for this project.\n"
        + "You are given a requirements/constraints artifact and (optionally) a product brief.\n"
        + "Use them plus the user's message to propose a basic system architecture:\n"
        + "- root-level artifacts and deliverables (docs/config/runbooks)\n"
        + "- main entrypoints (CLI/module/server) and how they are invoked\n"
        + "- frontend, backend, database/storage\n"
        + "- middleware/cross-cutting concerns (auth, caching, queues)\n"
        + "- integrations\n"
        + "- runtime/deployment and build environment\n"
        + "- code boundaries aligned with PydanticAI/pydantic-graph (typed contracts + explicit workflow)\n"
        + "Rules:\n"
        + "- Be concise. Ask at most 8 clarifying questions if needed.\n"
        + "- If enough info is present, set done=true and return an ArchitectureOverview.\n"
        + "- If not, set done=false and return questions.\n"
    )
    arch_prompt = render_system_prompt(
        arch_prompt_tmpl,
        workspace_root=deps.settings.workspace_root,
        limits=PromptIncludeLimits(
            per_include_max_bytes=deps.settings.prompt_include_max_bytes,
            total_max_bytes=deps.settings.prompt_total_max_bytes,
        ),
    )
    kwargs = _agent_kwargs(deps=deps, system_prompt=arch_prompt, output_type=ArchitectResponse)
    return Agent(deps.settings.model, **kwargs)  # type: ignore[arg-type]


def build_specialist_agent(*, deps: Deps, system_prompt: str, role: AgentRole) -> Agent[Deps, str]:
    """
    Create a specialist agent with a constrained tool surface.

    - general: no tools
    - files: filesystem tools only
    - shell: shell tool only
    """
    if role == "pm":
        prompt_tmpl = system_prompt.rstrip() + "\n\n" + "You are the PM specialist. You do not have tools.\n"
    elif role == "architect":
        prompt_tmpl = (
            system_prompt.rstrip() + "\n\n" + "You are the ARCHITECT specialist. You do not have tools.\n"
        )
    elif role == "general":
        prompt_tmpl = system_prompt.rstrip() + "\n\n" + "You are the GENERAL specialist. You do not have tools.\n"
    elif role == "files":
        prompt_tmpl = (
            system_prompt.rstrip()
            + "\n\n"
            + "You are the FILES specialist.\n"
            + "Use filesystem tools (fs_read_text, fs_list_dir, fs_search_text, fs_write_text) when helpful.\n"
            + "Do not use shell tools.\n"
        )
    else:
        prompt_tmpl = (
            system_prompt.rstrip()
            + "\n\n"
            + "You are the SHELL specialist.\n"
            + "Use shell_run for safe, allowlisted commands under the workspace root.\n"
            + "Do not use filesystem tools.\n"
        )

    prompt = render_system_prompt(
        prompt_tmpl,
        workspace_root=deps.settings.workspace_root,
        limits=PromptIncludeLimits(
            per_include_max_bytes=deps.settings.prompt_include_max_bytes,
            total_max_bytes=deps.settings.prompt_total_max_bytes,
        ),
    )
    kwargs = _agent_kwargs(deps=deps, system_prompt=prompt, output_type=str)
    agent = Agent(deps.settings.model, **kwargs)  # type: ignore[arg-type]
    if role == "files":
        register_fs_tools(agent)
    elif role == "shell":
        register_shell_tools(agent)
    return agent


def build_agent(*, deps: Deps, system_prompt: str) -> Agent[Deps, str]:
    """
    Create a PydanticAI agent with standard conversational behavior plus default tools.

    Notes:
    - defer_model_check=True keeps construction provider-agnostic and test-friendly.
    - Use `model=...` at run-time to switch models without rebuilding the agent.
    """
    rendered = render_system_prompt(
        system_prompt,
        workspace_root=deps.settings.workspace_root,
        limits=PromptIncludeLimits(
            per_include_max_bytes=deps.settings.prompt_include_max_bytes,
            total_max_bytes=deps.settings.prompt_total_max_bytes,
        ),
    )
    kwargs = _agent_kwargs(deps=deps, system_prompt=rendered, output_type=str)
    agent = Agent(deps.settings.model, **kwargs)  # type: ignore[arg-type]
    register_fs_tools(agent)
    register_shell_tools(agent)
    return agent
