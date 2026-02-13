# single-graph

A production-oriented template for building a **conversational agent** using:

- **PydanticAI** for model/tool orchestration
- **pydantic-graph** for explicit stateful workflows
- **MCP client** wrapper (stdio) via the official Python SDK

## Features

- Provider/model agnostic configuration (use a PydanticAI model string like `openai:gpt-5.2`, `anthropic:...`, `gateway/...`).
- Configurable system prompt.
- Multi-agent orchestration:
  - an **orchestrator** routes each turn to a specialist agent (`general`, `files`, `shell`)
  - specialist agents have constrained tool surfaces (safer, easier to reason about)
- Optional Product Manager stage:
  - a **PM** specialist can run at the start of a conversation to capture requirements/constraints into a typed brief
  - the brief is injected into subsequent system prompts to keep agents aligned
- Optional Design Architect stage:
  - an **Architect** specialist can run after the PM brief to produce an architecture overview and (optionally) write an artifact
- Default tools:
  - robust, root-guarded filesystem tools (read/list/search/write with write gating)
  - robust, allowlisted shell execution tool (gated by config)
- Extensible dependency injection (`Deps`) and modular tool registration.
- MCP client wrapper for calling MCP server tools over stdio.
- Tests using `pydantic_ai.models.test.TestModel` (no network / API keys required).

## Install

This repo is a template. Install provider extras based on your model choice:

```bash
pip install -e ".[dev,openai]"
```

Or for Anthropic:

```bash
pip install -e ".[dev,anthropic]"
```

## Configure

Environment variables (see `src/single_graph/config.py`):

- `SINGLE_GRAPH_MODEL` (default: `openai:gpt-5.2`)
- `SINGLE_GRAPH_SYSTEM_PROMPT` (default: included in code)
- `SINGLE_GRAPH_PROMPT_INCLUDE_MAX_BYTES` (default: `16000`)
- `SINGLE_GRAPH_PROMPT_TOTAL_MAX_BYTES` (default: `48000`)
- `SINGLE_GRAPH_USE_ORCHESTRATOR` (default: `true`)
- `SINGLE_GRAPH_USE_PRODUCT_MANAGER` (default: `true`)
- `SINGLE_GRAPH_USE_DESIGN_ARCHITECT` (default: `true`)
- `SINGLE_GRAPH_WORKSPACE_ROOT` (default: current working directory)
- `SINGLE_GRAPH_ARTIFACT_DIR` (default: `docs/outputs`)
- `SINGLE_GRAPH_ALLOW_SHELL` (default: `false`)
- `SINGLE_GRAPH_ALLOW_WRITE` (default: `false`)

### System Prompt Includes

`SINGLE_GRAPH_SYSTEM_PROMPT` supports file references:

- `{{file:relative/path.txt}}` includes a file under `workspace_root`
- `{{skill:skill-name}}` includes `.codex/skills/<skill-name>/SKILL.md`

## Run (CLI)

Interactive chat:

```bash
single-graph chat
```

Single prompt:

```bash
single-graph once "Explain pydantic-graph in 3 bullets"
```

Graph diagram:

```bash
single-graph mermaid
```

## Run (MCP client over stdio)

```bash
single-graph-mcp list-tools --command <server-command> --server-arg <arg> --server-arg <arg>
```

Generic tool call:

```bash
single-graph-mcp call <tool-name> --command <server-command> --server-arg <arg> --arguments-json '{"k":"v"}'
```

Convenience wrappers (if the server exposes these tools):

- `chat(prompt, conversation_id="default") -> str`
- `reset(conversation_id="default") -> str`
- `mermaid() -> str`

## Notes on Safety

The default FS/shell tools are registered, but **side effects are gated**:

- File writes require `SINGLE_GRAPH_ALLOW_WRITE=true`
- Shell requires `SINGLE_GRAPH_ALLOW_SHELL=true`, and commands are allowlisted

Tune these in `src/single_graph/config.py` for your environment.
