# Workflow (As Implemented)

This document describes the end-to-end workflow implemented in this repository so far, including:

- domain workflow stages (PM, Architect)
- tool-surface specialists (general/files/shell)
- persisted conversation state
- generated artifacts and their templates
- safety gating for side effects
- CLI entrypoints and commands

## 1. High-Level Flow

The chat flow is implemented as a `pydantic-graph` graph in `src/single_graph/graph.py`.

Default stage ordering when not pinned via `/agent ...`:

1. Product Manager (PM) stage (if enabled and no brief captured yet)
2. Design Architect stage (if enabled, brief exists, and no architecture overview captured yet)
3. Tool-surface specialist routing per-turn (`general` / `files` / `shell`)

### 1.1 Domain Stages (Workflow Specialists)

These are domain specialists. They do not run tools. They produce typed outputs that are persisted into
conversation state and then injected into subsequent prompts.

- PM stage:
  - Builder: `build_product_manager_agent` in `src/single_graph/agent_factory.py`
  - Output contract: `PMResponse` / `ProductBrief` in `src/single_graph/product_manager.py`
  - State: `ConversationState.product_brief`
  - Commands:
    - `/brief` shows the captured brief (prompt-formatted)
    - `/brief reset` clears the brief

- Architect stage:
  - Builder: `build_design_architect_agent` in `src/single_graph/agent_factory.py`
  - Output contract: `ArchitectResponse` / `ArchitectureOverview` in `src/single_graph/design_architect.py`
  - State: `ConversationState.architecture_overview`
  - Commands:
    - `/arch` shows the captured overview (prompt-formatted)
    - `/arch reset` clears the overview

### 1.2 Tool-Surface Specialists (Operational Specialists)

After domain stages, each turn is routed to a specialist based on required tool surface:

- `general`: no tools
- `files`: filesystem tools only (`fs_read_text`, `fs_list_dir`, `fs_search_text`, `fs_write_text`)
- `shell`: shell tool only (`shell_run`)

Implementation:
- Routing types and heuristics: `src/single_graph/orchestrator.py`
- Router model (optional): `build_router_agent` in `src/single_graph/agent_factory.py`
- Specialist agent builder: `build_specialist_agent` in `src/single_graph/agent_factory.py`

## 2. Conversation State and Persistence

Conversation state is stored as JSON on disk under:

- `SINGLE_GRAPH_STATE_DIR` (defaults to `.single_graph` under `workspace_root`)
- `.../conversations/<conversation_id>.json`

Implementation:
- State IO: `src/single_graph/state.py`
- State model: `ConversationState` in `src/single_graph/graph.py`

Key persisted fields:
- `message_history`: general chat history
- `agent_histories`: per-specialist history (keyed by role)
- `product_brief`: captured `ProductBrief` from PM stage
- `architecture_overview`: captured `ArchitectureOverview` from Architect stage
- `forced_agent`: optional pin from `/agent ...`
- `last_agent`: last role used (supports heuristic bias)

## 3. Commands (In-Chat)

Implemented in `src/single_graph/graph.py`:

- `/help`: show commands
- `/reset`: clear histories, brief, and architecture overview
- `/model <model>`: override model string for subsequent turns
- `/system <prompt>`: set system prompt and reset conversation state
- `/agent <pm|architect|general|files|shell|auto>`: pin routing or return to auto
- `/brief [reset]`: show/reset product brief
- `/arch [reset]`: show/reset architecture overview

## 4. Generated Artifacts

Artifacts are generated from:

- repository-derived facts (pyproject/config/graph/tools/tests)
- captured domain stage outputs (`ProductBrief`, `ArchitectureOverview`)

### 4.1 Requirements Artifact

- Template: `docs/templates/constraints_and_requirements.md`
- Generator: `generate_constraints_and_requirements_stub` in `src/single_graph/artifacts/constraints_and_requirements.py`
- CLI:
  - `single-graph requirements`
  - `single-graph requirements --out <path>`

### 4.2 Architecture Overview Artifact

- Template: `docs/templates/architecture_overview.md`
- Generator: `generate_architecture_overview_artifact` in `src/single_graph/artifacts/architecture_overview.py`
- CLI:
  - `single-graph architecture`
  - `single-graph architecture --out <path>`

### 4.3 Default Output Directory

When artifacts are written automatically by the graph stages, they go to:

- `SINGLE_GRAPH_ARTIFACT_DIR` (default: `docs/outputs`, resolved under `workspace_root`)

Current automatic write behavior:

- When the Architect stage completes and `SINGLE_GRAPH_ALLOW_WRITE=true`, the workflow writes:
  - `docs/outputs/constraints_and_requirements.md`
  - `docs/outputs/architecture_overview.md`

## 5. Safety Model (Side Effects)

Tools exist, but side effects are gated by settings:

- File writes require `SINGLE_GRAPH_ALLOW_WRITE=true`
  - Tool: `fs_write_text` in `src/single_graph/tools/fs.py`
- Shell requires `SINGLE_GRAPH_ALLOW_SHELL=true`
  - Tool: `shell_run` in `src/single_graph/tools/shell.py`
  - Commands are allowlisted by `Settings.shell_allowlist` in `src/single_graph/config.py`

Additionally, tool-surface specialists are constrained:

- PM and Architect: no tools
- `files`: only FS tools
- `shell`: only shell tool

## 6. Entry Points

Primary entrypoints:

- CLI: `single-graph` -> `src/single_graph/cli.py`
  - `single-graph chat`
  - `single-graph once "<prompt>"`
  - `single-graph requirements`
  - `single-graph architecture`
  - `single-graph mermaid`

- Module entry: `python -m single_graph`
  - Implemented by `src/single_graph/__main__.py` calling the CLI `app()`

- MCP client wrapper (stdio): `single-graph-mcp` -> `src/single_graph/mcp_server.py`
  - This is a client for invoking tools exposed by an external MCP server over stdio.

## 7. Configuration (Env Vars)

See `src/single_graph/config.py` for full details. Key toggles:

- `SINGLE_GRAPH_USE_PRODUCT_MANAGER` (default: true)
- `SINGLE_GRAPH_USE_DESIGN_ARCHITECT` (default: true)
- `SINGLE_GRAPH_USE_ORCHESTRATOR` (default: true)
- `SINGLE_GRAPH_ALLOW_WRITE` (default: false)
- `SINGLE_GRAPH_ALLOW_SHELL` (default: false)
- `SINGLE_GRAPH_ARTIFACT_DIR` (default: docs/outputs)

## 8. How To Visualize the Graph

Print mermaid:

- `single-graph mermaid`

Save mermaid:

- `single-graph mermaid-save docs/outputs/chat_graph.mmd`
