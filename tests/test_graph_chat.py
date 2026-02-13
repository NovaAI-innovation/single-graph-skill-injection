from __future__ import annotations

from pathlib import Path

import pytest
from pydantic_ai.models.test import TestModel

from single_graph.config import Settings
from single_graph.deps import Deps
from single_graph.graph import ConversationState, Route, chat_graph
from single_graph.product_manager import ProductBrief, ToolPolicy


@pytest.mark.asyncio
async def test_graph_respond_with_test_model(tmp_path: Path) -> None:
    settings = Settings(
        model="openai:gpt-5.2",
        workspace_root=tmp_path,
        use_product_manager=False,
        use_design_architect=False,
        allow_shell=False,
        allow_write=False,
        state_dir=tmp_path / ".single_graph",
    )
    deps = Deps(settings=settings, mcp_sampling_model=TestModel(call_tools=[], custom_output_text="ok"))
    state = ConversationState(user_message="hello")
    result = await chat_graph.run(Route(), state=state, deps=deps)
    assert result.output.reply == "ok"
    assert state.last_agent == "general"


@pytest.mark.asyncio
async def test_graph_reset_command(tmp_path: Path) -> None:
    settings = Settings(
        model="openai:gpt-5.2",
        workspace_root=tmp_path,
        use_product_manager=False,
        use_design_architect=False,
        allow_shell=False,
        allow_write=False,
        state_dir=tmp_path / ".single_graph",
    )
    deps = Deps(settings=settings, mcp_sampling_model=TestModel(call_tools=[], custom_output_text="ignored"))
    state = ConversationState(user_message="/reset")
    state.message_history = []  # should become []
    result = await chat_graph.run(Route(), state=state, deps=deps)
    assert result.output.reset is True


@pytest.mark.asyncio
async def test_orchestrator_heuristic_routes_shell_when_enabled(tmp_path: Path) -> None:
    settings = Settings(
        model="openai:gpt-5.2",
        workspace_root=tmp_path,
        use_product_manager=False,
        use_design_architect=False,
        allow_shell=True,
        allow_write=False,
        state_dir=tmp_path / ".single_graph",
    )
    deps = Deps(settings=settings, mcp_sampling_model=TestModel(call_tools=[], custom_output_text="ok"))
    state = ConversationState(user_message="run rg -n TODO .")
    await chat_graph.run(Route(), state=state, deps=deps)
    assert state.last_agent == "shell"


@pytest.mark.asyncio
async def test_orchestrator_never_routes_shell_when_disabled(tmp_path: Path) -> None:
    settings = Settings(
        model="openai:gpt-5.2",
        workspace_root=tmp_path,
        use_product_manager=False,
        use_design_architect=False,
        allow_shell=False,
        allow_write=False,
        state_dir=tmp_path / ".single_graph",
    )
    deps = Deps(settings=settings, mcp_sampling_model=TestModel(call_tools=[], custom_output_text="ok"))
    state = ConversationState(user_message="run rg -n TODO .")
    await chat_graph.run(Route(), state=state, deps=deps)
    assert state.last_agent == "files"


@pytest.mark.asyncio
async def test_product_manager_stage_captures_brief(tmp_path: Path) -> None:
    settings = Settings(
        model="openai:gpt-5.2",
        workspace_root=tmp_path,
        use_product_manager=True,
        use_design_architect=False,
        allow_shell=False,
        allow_write=False,
        state_dir=tmp_path / ".single_graph",
    )
    deps = Deps(
        settings=settings,
        mcp_sampling_model=TestModel(
            call_tools=[],
            custom_output_args={
                "done": False,
                "questions": ["What is the goal?", "Do we want shell or write tools?"],
                "brief": None,
            },
        ),
    )
    state = ConversationState(user_message="hello")
    r1 = await chat_graph.run(Route(), state=state, deps=deps)
    assert state.last_agent == "pm"
    assert state.product_brief is None
    assert "What is the goal" in r1.output.reply

    deps.mcp_sampling_model = TestModel(
        call_tools=[],
        custom_output_args={
            "done": True,
            "questions": [],
            "brief": {
                "goal": "Integrate domain specialists into the agent framework",
                "primary_user": "developer",
                "in_scope": ["pm stage", "persist brief", "inject brief into prompts"],
                "out_of_scope": ["tool execution changes"],
                "constraints": ["keep tests deterministic"],
                "quality_bar": ["unit tests for the graph flow"],
                "pydantic_ai_contracts": ["typed PM output model"],
                "pydantic_graph_workflow": ["pm first, then route to tool-surface specialists"],
                "tool_policy": {"want_shell": False, "want_write": False},
                "assumptions": ["single conversation-scoped brief is sufficient"],
            },
        },
    )
    state.user_message = "Goal is X, keep it safe."
    r2 = await chat_graph.run(Route(), state=state, deps=deps)
    assert state.last_agent == "pm"
    assert state.product_brief is not None
    assert "Captured product brief" in r2.output.reply


@pytest.mark.asyncio
async def test_design_architect_stage_captures_architecture(tmp_path: Path) -> None:
    settings = Settings(
        model="openai:gpt-5.2",
        workspace_root=tmp_path,
        use_product_manager=False,
        use_design_architect=True,
        allow_shell=False,
        allow_write=False,
        state_dir=tmp_path / ".single_graph",
    )
    deps = Deps(
        settings=settings,
        mcp_sampling_model=TestModel(
            call_tools=[],
            custom_output_args={
                "done": True,
                "questions": [],
                "overview": {
                    "summary": "A CLI-first, stateful agent framework with domain stages (PM, Architect) feeding tool-surface specialists.",
                    "frontend": None,
                    "backend": {"choice": "Python CLI + optional MCP server", "candidates": [], "rationale": "Matches repo scope."},
                    "database": {"choice": "JSON state files under .single_graph", "candidates": [], "rationale": "Already implemented."},
                    "middleware": ["Safety gating for shell/write", "Prompt include size limits"],
                    "runtime": ["Local (developer machine)"],
                    "build_env": ["pytest", "ruff (optional)"],
                    "integrations": [{"name": "MCP (stdio)", "purpose": "Tool calling via MCP client wrapper"}],
                    "data_flows": ["User -> graph -> domain stage -> specialist -> reply"],
                    "key_modules": ["single_graph.graph (workflow)", "single_graph.agent_factory (agents)", "single_graph.tools (tool surface)"],
                    "constraints_mapping": ["Keep tests deterministic using TestModel", "Gate side effects via Settings"],
                    "risks": ["Template drift if fields change without updating templates"],
                    "open_questions": ["Do we need a web UI frontend?"],
                },
            },
        ),
    )
    state = ConversationState(
        user_message="Design the architecture.",
        product_brief=ProductBrief(
            goal="Add domain specialists and artifacts",
            primary_user="developer",
            tool_policy=ToolPolicy(want_shell=False, want_write=False),
        ),
    )
    r1 = await chat_graph.run(Route(), state=state, deps=deps)
    assert state.last_agent == "architect"
    assert state.architecture_overview is not None
    assert "Captured architecture overview" in r1.output.reply
