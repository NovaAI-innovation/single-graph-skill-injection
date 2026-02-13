from __future__ import annotations

from dataclasses import dataclass, field

from pydantic import BaseModel, Field
from pydantic_ai import ModelMessage
from pydantic_graph import BaseNode, End, Graph, GraphRunContext

from .agent_factory import (
    build_design_architect_agent,
    build_product_manager_agent,
    build_router_agent,
    build_specialist_agent,
)
from .deps import Deps
from .orchestrator import AgentRole, heuristic_route, normalize_agent
from .product_manager import (
    PMResponse,
    ProductBrief,
    format_pm_brief_for_user,
    format_pm_questions,
    render_brief_for_prompt,
)
from .design_architect import (
    ArchitectResponse,
    ArchitectureOverview,
    format_architect_questions,
    format_architecture_for_user,
    render_architecture_for_prompt,
)
from .artifacts import generate_architecture_overview_artifact, generate_constraints_and_requirements_stub


class ChatResponse(BaseModel):
    reply: str
    used_model: str
    reset: bool = False
    info: dict[str, str] = Field(default_factory=dict)


@dataclass
class ConversationState:
    """
    Persistable conversation state.

    `message_history` holds a PydanticAI message list that can be passed back into agent.run(...).
    """

    message_history: list[ModelMessage] = field(default_factory=list)
    # Per-specialist histories, keyed by agent role string. "general" uses message_history above.
    agent_histories: dict[str, list[ModelMessage]] = field(default_factory=dict)
    model: str | None = None
    system_prompt: str | None = None
    product_brief: ProductBrief | None = None
    architecture_overview: ArchitectureOverview | None = None
    last_agent: str | None = None
    forced_agent: str | None = None

    # Per-turn input (cleared each run)
    user_message: str | None = None

    def get_history(self, role: AgentRole) -> list[ModelMessage]:
        if role == "general":
            return self.message_history
        return self.agent_histories.get(role, [])

    def set_history(self, role: AgentRole, history: list[ModelMessage]) -> None:
        if role == "general":
            self.message_history = history
        else:
            self.agent_histories[role] = history


def _is_command(s: str) -> bool:
    return s.strip().startswith("/")


def _parse_command(s: str) -> tuple[str, str]:
    s = s.strip()
    if not s.startswith("/"):
        return "", ""
    head, _, rest = s[1:].partition(" ")
    return head.strip().lower(), rest.strip()


@dataclass
class Route(BaseNode[ConversationState, Deps, ChatResponse]):
    async def run(self, ctx: GraphRunContext[ConversationState, Deps]) -> BaseNode[ConversationState, Deps, ChatResponse]:
        msg = (ctx.state.user_message or "").strip()
        if not msg:
            return EndNode(ChatResponse(reply="", used_model=ctx.state.model or ctx.deps.settings.model))

        if _is_command(msg):
            cmd, arg = _parse_command(msg)
            if cmd in ("reset", "clear"):
                return Reset()
            if cmd == "help":
                return Help()
            if cmd == "brief":
                return Brief(action=arg)
            if cmd in ("arch", "architecture"):
                return Arch(action=arg)
            if cmd == "model":
                return SetModel(model=arg)
            if cmd in ("system", "prompt"):
                return SetSystemPrompt(system_prompt=arg)
            if cmd in ("agent", "route"):
                return SetAgent(agent=arg)
        return Respond()


@dataclass
class Help(BaseNode[ConversationState, Deps, ChatResponse]):
    async def run(self, ctx: GraphRunContext[ConversationState, Deps]) -> End[ChatResponse]:
        text = (
            "Commands:\n"
            "  /help                 Show this help\n"
            "  /reset                Clear conversation history\n"
            "  /brief [reset]        Show captured product brief or reset it\n"
            "  /arch [reset]         Show captured architecture overview or reset it\n"
            "  /model <model>         Set the model string for subsequent turns\n"
            "  /system <prompt>       Set system prompt (also resets history)\n"
            "  /agent <name|auto>     Pin the agent route (pm|architect|general|files|shell) or set auto routing\n"
        )
        return End(ChatResponse(reply=text, used_model=ctx.state.model or ctx.deps.settings.model, info={"kind": "help"}))


@dataclass
class Reset(BaseNode[ConversationState, Deps, ChatResponse]):
    async def run(self, ctx: GraphRunContext[ConversationState, Deps]) -> End[ChatResponse]:
        ctx.state.message_history = []
        ctx.state.agent_histories = {}
        ctx.state.product_brief = None
        ctx.state.architecture_overview = None
        ctx.state.last_agent = None
        ctx.state.user_message = None
        return End(ChatResponse(reply="(conversation reset)", used_model=ctx.state.model or ctx.deps.settings.model, reset=True))


@dataclass
class SetModel(BaseNode[ConversationState, Deps, ChatResponse]):
    model: str

    async def run(self, ctx: GraphRunContext[ConversationState, Deps]) -> End[ChatResponse]:
        if not self.model:
            return End(ChatResponse(reply="Usage: /model <model>", used_model=ctx.state.model or ctx.deps.settings.model))
        ctx.state.model = self.model
        ctx.state.user_message = None
        return End(ChatResponse(reply=f"(model set to {self.model})", used_model=self.model, info={"kind": "set_model"}))


@dataclass
class SetSystemPrompt(BaseNode[ConversationState, Deps, ChatResponse]):
    system_prompt: str

    async def run(self, ctx: GraphRunContext[ConversationState, Deps]) -> End[ChatResponse]:
        if not self.system_prompt:
            return End(
                ChatResponse(
                    reply="Usage: /system <prompt>",
                    used_model=ctx.state.model or ctx.deps.settings.model,
                )
            )
        # Changing the system prompt mid-stream is ambiguous when message_history already exists.
        # Reset history to ensure the next run re-generates system instructions.
        ctx.state.system_prompt = self.system_prompt
        ctx.state.message_history = []
        ctx.state.agent_histories = {}
        ctx.state.product_brief = None
        ctx.state.architecture_overview = None
        ctx.state.last_agent = None
        ctx.state.user_message = None
        return End(
            ChatResponse(
                reply="(system prompt updated; conversation reset)",
                used_model=ctx.state.model or ctx.deps.settings.model,
                reset=True,
                info={"kind": "set_system_prompt"},
            )
        )


@dataclass
class Brief(BaseNode[ConversationState, Deps, ChatResponse]):
    action: str = ""

    async def run(self, ctx: GraphRunContext[ConversationState, Deps]) -> End[ChatResponse]:
        act = (self.action or "").strip().lower()
        if act in ("reset", "clear"):
            ctx.state.product_brief = None
            # Keep PM history so user can continue from prior answers if they want; user can /reset if not.
            ctx.state.user_message = None
            return End(
                ChatResponse(
                    reply="(product brief cleared)",
                    used_model=ctx.state.model or ctx.deps.settings.model,
                    info={"kind": "brief", "action": "reset"},
                )
            )

        ctx.state.user_message = None
        if ctx.state.product_brief is None:
            return End(
                ChatResponse(
                    reply="(no product brief captured yet)",
                    used_model=ctx.state.model or ctx.deps.settings.model,
                    info={"kind": "brief", "action": "show"},
                )
            )
        return End(
            ChatResponse(
                reply=render_brief_for_prompt(ctx.state.product_brief),
                used_model=ctx.state.model or ctx.deps.settings.model,
                info={"kind": "brief", "action": "show"},
            )
        )


@dataclass
class Arch(BaseNode[ConversationState, Deps, ChatResponse]):
    action: str = ""

    async def run(self, ctx: GraphRunContext[ConversationState, Deps]) -> End[ChatResponse]:
        act = (self.action or "").strip().lower()
        if act in ("reset", "clear"):
            ctx.state.architecture_overview = None
            ctx.state.user_message = None
            return End(
                ChatResponse(
                    reply="(architecture overview cleared)",
                    used_model=ctx.state.model or ctx.deps.settings.model,
                    info={"kind": "arch", "action": "reset"},
                )
            )

        ctx.state.user_message = None
        if ctx.state.architecture_overview is None:
            return End(
                ChatResponse(
                    reply="(no architecture overview captured yet)",
                    used_model=ctx.state.model or ctx.deps.settings.model,
                    info={"kind": "arch", "action": "show"},
                )
            )
        return End(
            ChatResponse(
                reply=render_architecture_for_prompt(ctx.state.architecture_overview),
                used_model=ctx.state.model or ctx.deps.settings.model,
                info={"kind": "arch", "action": "show"},
            )
        )


@dataclass
class SetAgent(BaseNode[ConversationState, Deps, ChatResponse]):
    agent: str

    async def run(self, ctx: GraphRunContext[ConversationState, Deps]) -> End[ChatResponse]:
        arg = (self.agent or "").strip().lower()
        if not arg:
            current = ctx.state.forced_agent or "auto"
            text = (
                "Usage: /agent <pm|architect|general|files|shell|auto>\n"
                f"(current: {current})\n"
            )
            ctx.state.user_message = None
            return End(ChatResponse(reply=text, used_model=ctx.state.model or ctx.deps.settings.model, info={"kind": "agent_help"}))

        if arg in ("auto", "off", "none"):
            ctx.state.forced_agent = None
            ctx.state.user_message = None
            return End(
                ChatResponse(
                    reply="(agent routing set to auto)",
                    used_model=ctx.state.model or ctx.deps.settings.model,
                    info={"kind": "set_agent", "agent": "auto"},
                )
            )

        role = normalize_agent(arg)
        if role is None:
            ctx.state.user_message = None
            return End(
                ChatResponse(
                    reply="Usage: /agent <pm|architect|general|files|shell|auto>",
                    used_model=ctx.state.model or ctx.deps.settings.model,
                )
            )

        ctx.state.forced_agent = role
        ctx.state.user_message = None
        return End(
            ChatResponse(
                reply=f"(agent pinned to {role})",
                used_model=ctx.state.model or ctx.deps.settings.model,
                info={"kind": "set_agent", "agent": role},
            )
        )


@dataclass
class Respond(BaseNode[ConversationState, Deps, ChatResponse]):
    async def run(self, ctx: GraphRunContext[ConversationState, Deps]) -> End[ChatResponse]:
        user_message = (ctx.state.user_message or "").strip()
        ctx.state.user_message = None

        settings = ctx.deps.settings
        system_prompt = ctx.state.system_prompt or settings.system_prompt
        if ctx.state.product_brief is not None:
            system_prompt = system_prompt.rstrip() + "\n\n" + render_brief_for_prompt(ctx.state.product_brief)
        if ctx.state.architecture_overview is not None:
            system_prompt = system_prompt.rstrip() + "\n\n" + render_architecture_for_prompt(ctx.state.architecture_overview)

        # Allow per-conversation model override.
        model_name = ctx.state.model or settings.model

        # If running under MCP sampling, the embedding host can inject a model instance here.
        if ctx.deps.mcp_sampling_model is not None:
            run_model = ctx.deps.mcp_sampling_model
            used_model = "mcp_sampling"
        else:
            run_model = model_name
            used_model = model_name

        # 0) Workflow stages (domain specialists), unless user explicitly pins a tool-surface specialist.
        forced = normalize_agent(ctx.state.forced_agent or "")
        if forced in ("general", "files", "shell"):
            pass
        elif forced == "pm" or (forced is None and settings.use_product_manager and ctx.state.product_brief is None):
            pm = build_product_manager_agent(deps=ctx.deps, system_prompt=system_prompt)
            pm_result = await pm.run(
                user_message,
                deps=ctx.deps,
                model=run_model,
                message_history=ctx.state.get_history("pm"),
            )
            ctx.state.set_history("pm", pm_result.all_messages())
            ctx.state.last_agent = "pm"

            pm_out: PMResponse = pm_result.output
            if pm_out.done and pm_out.brief is not None:
                ctx.state.product_brief = pm_out.brief
                return End(
                    ChatResponse(
                        reply=format_pm_brief_for_user(pm_out.brief),
                        used_model=used_model,
                        info={"agent": "pm", "pm": "done"},
                    )
                )
            return End(
                ChatResponse(
                    reply=format_pm_questions(pm_out.questions),
                    used_model=used_model,
                    info={"agent": "pm", "pm": "questions"},
                )
            )
        elif forced == "architect" or (
            forced is None
            and settings.use_design_architect
            and ctx.state.product_brief is not None
            and ctx.state.architecture_overview is None
        ):
            # Provide requirements artifact content as context to the architect (no tools required).
            req = generate_constraints_and_requirements_stub(
                workspace_root=settings.workspace_root,
                brief=ctx.state.product_brief,
            )
            architect_prompt = (
                system_prompt.rstrip()
                + "\n\n"
                + "[requirements_artifact]\n"
                + (req[:20_000].rstrip() + ("\n\n[requirements_artifact truncated]\n" if len(req) > 20_000 else "\n"))
                + "[/requirements_artifact]\n"
            )
            arch = build_design_architect_agent(deps=ctx.deps, system_prompt=architect_prompt)
            arch_result = await arch.run(
                user_message,
                deps=ctx.deps,
                model=run_model,
                message_history=ctx.state.get_history("architect"),
            )
            ctx.state.set_history("architect", arch_result.all_messages())
            ctx.state.last_agent = "architect"

            arch_out: ArchitectResponse = arch_result.output
            if arch_out.done and arch_out.overview is not None:
                ctx.state.architecture_overview = arch_out.overview
                artifact = generate_architecture_overview_artifact(
                    workspace_root=settings.workspace_root,
                    brief=ctx.state.product_brief,
                    requirements_artifact=req,
                    overview=arch_out.overview,
                )

                info: dict[str, str] = {"agent": "architect", "architect": "done"}
                if settings.allow_write:
                    # Architect stage is responsible for producing project-level artifacts.
                    req_path = settings.artifact_dir / "constraints_and_requirements.md"
                    req_path.parent.mkdir(parents=True, exist_ok=True)
                    req_path.write_text(req, encoding="utf-8")
                    info["requirements_path"] = str(req_path)

                    out_path = settings.artifact_dir / "architecture_overview.md"
                    out_path.parent.mkdir(parents=True, exist_ok=True)
                    out_path.write_text(artifact, encoding="utf-8")
                    info["artifact_path"] = str(out_path)
                    reply = (
                        format_architecture_for_user(arch_out.overview)
                        + f"\n\nWrote: {req_path}"
                        + f"\nWrote: {out_path}"
                    )
                else:
                    reply = (
                        format_architecture_for_user(arch_out.overview)
                        + "\n\n(artifacts not written: set SINGLE_GRAPH_ALLOW_WRITE=true to write under docs/outputs/)\n\n"
                        + artifact
                    )
                return End(ChatResponse(reply=reply, used_model=used_model, info=info))

            return End(
                ChatResponse(
                    reply=format_architect_questions(arch_out.questions),
                    used_model=used_model,
                    info={"agent": "architect", "architect": "questions"},
                )
            )

        # 1) Determine the tool-surface specialist role for this turn.
        role: AgentRole
        if forced is not None:
            role = forced
        else:
            # Keep tests deterministic: when using MCP sampling, avoid an extra router model call.
            if settings.use_orchestrator and ctx.deps.mcp_sampling_model is None:
                router = build_router_agent(deps=ctx.deps, system_prompt=system_prompt)
                try:
                    route_prompt = (
                        f"allow_shell={settings.allow_shell}\n"
                        f"allow_write={settings.allow_write}\n"
                        f"user_message={user_message!r}\n"
                    )
                    routed = await router.run(route_prompt, deps=ctx.deps, model=run_model)
                    role = routed.output.agent
                except Exception:
                    role = heuristic_route(message=user_message, allow_shell=settings.allow_shell, last_agent=ctx.state.last_agent)
            else:
                role = heuristic_route(message=user_message, allow_shell=settings.allow_shell, last_agent=ctx.state.last_agent)

        # Enforce safety gating: if shell isn't enabled, never route to shell.
        if role == "shell" and not settings.allow_shell:
            role = "files"

        # 2) Run the chosen specialist with its own message history.
        specialist = build_specialist_agent(deps=ctx.deps, system_prompt=system_prompt, role=role)
        result = await specialist.run(
            user_message,
            deps=ctx.deps,
            model=run_model,
            message_history=ctx.state.get_history(role),
        )
        ctx.state.set_history(role, result.all_messages())
        ctx.state.last_agent = role
        return End(ChatResponse(reply=result.output, used_model=used_model, info={"agent": role}))


@dataclass
class EndNode(BaseNode[ConversationState, Deps, ChatResponse]):
    data: ChatResponse

    async def run(self, ctx: GraphRunContext[ConversationState, Deps]) -> End[ChatResponse]:
        return End(self.data)


chat_graph: Graph[ConversationState, Deps, ChatResponse] = Graph(
    nodes=(Route, Help, Reset, Brief, Arch, SetModel, SetSystemPrompt, SetAgent, Respond, EndNode),
    state_type=ConversationState,
    run_end_type=ChatResponse,
)


def mermaid() -> str:
    return chat_graph.mermaid_code(start_node=Route)
