from __future__ import annotations

import ast
import datetime as dt
import os
from pathlib import Path
from typing import Any

try:
    import tomllib  # py311+
except Exception:  # pragma: no cover
    tomllib = None  # type: ignore[assignment]

from ..product_manager import ProductBrief, render_brief_for_prompt


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _safe_one_line(s: str) -> str:
    s = " ".join((s or "").split())
    return s.strip()


def _load_pyproject(project_root: Path) -> dict[str, Any]:
    pyproject = project_root / "pyproject.toml"
    if not pyproject.exists() or tomllib is None:
        return {}
    return tomllib.loads(_read_text(pyproject))


def _extract_shell_allowlist_from_config(config_py: Path) -> list[str]:
    """
    Parse src/single_graph/config.py to extract the literal tuple assigned to shell_allowlist.
    Keeps this robust without importing Settings (which may read env).
    """
    if not config_py.exists():
        return []
    mod = ast.parse(_read_text(config_py))
    # Find `shell_allowlist: tuple[str, ...] = (...)` inside the Settings class.
    for node in mod.body:
        if isinstance(node, ast.ClassDef) and node.name == "Settings":
            for stmt in node.body:
                if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
                    if stmt.target.id != "shell_allowlist":
                        continue
                    value = stmt.value
                    if isinstance(value, (ast.Tuple, ast.List)):
                        out: list[str] = []
                        for el in value.elts:
                            if isinstance(el, ast.Constant) and isinstance(el.value, str):
                                out.append(el.value)
                        return out
    return []


def _extract_field_default_literals(config_py: Path) -> dict[str, str]:
    """
    Best-effort extraction of boolean defaults for allow_shell/allow_write.
    """
    if not config_py.exists():
        return {}
    mod = ast.parse(_read_text(config_py))
    defaults: dict[str, str] = {}
    for node in mod.body:
        if isinstance(node, ast.ClassDef) and node.name == "Settings":
            for stmt in node.body:
                if not isinstance(stmt, ast.AnnAssign) or not isinstance(stmt.target, ast.Name):
                    continue
                name = stmt.target.id
                if name not in ("allow_shell", "allow_write"):
                    continue
                # Expect Field(default=...)
                call = stmt.value
                if isinstance(call, ast.Call):
                    for kw in call.keywords:
                        if kw.arg == "default" and isinstance(kw.value, ast.Constant):
                            defaults[name] = str(kw.value.value)
    return defaults


def _repo_notes(workspace_root: Path) -> str:
    lines: list[str] = []

    # Snapshot key paths (keep short and stable).
    key_paths = [
        "README.md",
        "pyproject.toml",
        "src/single_graph/agent_factory.py",
        "src/single_graph/graph.py",
        "src/single_graph/config.py",
        "src/single_graph/orchestrator.py",
        "src/single_graph/tools/fs.py",
        "src/single_graph/tools/shell.py",
        "tests/test_graph_chat.py",
    ]
    existing = [p for p in key_paths if (workspace_root / p).exists()]
    lines.append("Key paths:")
    lines.extend(f"- {p}" for p in existing)

    # Mention current specialist roles.
    orch = workspace_root / "src/single_graph/orchestrator.py"
    if orch.exists():
        txt = _read_text(orch)
        # Small heuristic: extract Literal[...] assignment line if present.
        for line in txt.splitlines():
            if line.strip().startswith("AgentRole") and "Literal[" in line:
                lines.append("Agent roles (from orchestrator):")
                lines.append(f"- {_safe_one_line(line)}")
                break

    # Mention available chat commands (heuristic, derived from help text).
    graph = workspace_root / "src/single_graph/graph.py"
    if graph.exists():
        txt = _read_text(graph)
        if "Commands:" in txt:
            lines.append("Chat commands (see Help node):")
            # Pull the few lines that include " /" in the help text.
            for line in txt.splitlines():
                if '"  /' in line:
                    clean = line.strip().strip('"')
                    lines.append(f"- {_safe_one_line(clean)}")

    # Mention test model determinism.
    lines.append("Testing:")
    lines.append("- Uses pydantic_ai.models.test.TestModel for deterministic tests (no network).")

    return "\n".join(lines).strip()


def _render_template(template: str, values: dict[str, str]) -> str:
    out = template
    for k, v in values.items():
        out = out.replace("{{" + k + "}}", v)
    return out


def generate_constraints_and_requirements_stub(
    *,
    workspace_root: Path,
    brief: ProductBrief | None,
    template_path: Path | None = None,
) -> str:
    """
    Generate a constraints/requirements stub derived from repo content plus an optional ProductBrief.

    Template defaults to docs/templates/constraints_and_requirements.md under workspace_root.
    """
    workspace_root = workspace_root.resolve()

    if template_path is None:
        template_path = workspace_root / "docs/templates/constraints_and_requirements.md"
        if not template_path.exists():
            # Fallback to repo-local template for cases where workspace_root points at a temp dir (tests)
            # or another working directory.
            repo_root = Path(__file__).resolve().parents[3]
            candidate = repo_root / "docs/templates/constraints_and_requirements.md"
            if candidate.exists():
                template_path = candidate

    template = _read_text(template_path) if template_path.exists() else ""
    if not template.strip():
        raise FileNotFoundError(f"Missing template: {template_path}")

    pyproject = _load_pyproject(workspace_root)
    project = pyproject.get("project", {}) if isinstance(pyproject.get("project", {}), dict) else {}
    project_name = str(project.get("name", "unknown"))
    version = str(project.get("version", "unknown"))
    requires_python = str(project.get("requires-python", "unknown"))

    config_py = workspace_root / "src/single_graph/config.py"
    allowlist = _extract_shell_allowlist_from_config(config_py)
    gate_defaults = _extract_field_default_literals(config_py)

    # Avoid local timezone surprises in CI; this is informational.
    generated_at = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    goal = brief.goal if brief is not None else "TBD"
    product_brief = render_brief_for_prompt(brief) if brief is not None else "(none)"

    values = {
        "generated_at": generated_at,
        "project_name": project_name,
        "version": version,
        "workspace_root": str(workspace_root),
        "goal": goal,
        "requires_python": requires_python,
        "allow_shell_default": gate_defaults.get("allow_shell", "unknown"),
        "allow_write_default": gate_defaults.get("allow_write", "unknown"),
        "shell_allowlist": ", ".join(allowlist) if allowlist else "unknown",
        "repo_notes": _repo_notes(workspace_root),
        "product_brief": product_brief.strip(),
    }
    return _render_template(template, values).rstrip() + os.linesep
