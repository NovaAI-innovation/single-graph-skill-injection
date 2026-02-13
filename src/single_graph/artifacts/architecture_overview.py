from __future__ import annotations

import datetime as dt
import os
from pathlib import Path

from ..artifacts.constraints_and_requirements import (
    _load_pyproject,  # reuse private helper for stable repo facts
    _repo_notes,  # reuse private helper for stable repo facts
)
from ..design_architect import ArchitectureOverview
from ..product_manager import ProductBrief, render_brief_for_prompt


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _render_template(template: str, values: dict[str, str]) -> str:
    out = template
    for k, v in values.items():
        out = out.replace("{{" + k + "}}", v)
    return out


def _bullet(lines: list[str]) -> str:
    if not lines:
        return "- TBD"
    return "\n".join(f"- {x}" for x in lines)


def _component(v: object | None) -> str:
    if v is None:
        return "TBD"
    # ComponentChoice is a pydantic model; render basic fields.
    d = v.model_dump()  # type: ignore[attr-defined]
    choice = str(d.get("choice") or "TBD")
    rationale = str(d.get("rationale") or "").strip()
    candidates = d.get("candidates") or []
    out = [choice]
    if rationale:
        out.append(f"Rationale: {rationale}")
    if candidates:
        out.append("Candidates: " + ", ".join(str(x) for x in candidates))
    return "\n".join(out).strip()


def generate_architecture_overview_artifact(
    *,
    workspace_root: Path,
    brief: ProductBrief | None,
    requirements_artifact: str,
    overview: ArchitectureOverview | None,
    template_path: Path | None = None,
) -> str:
    """
    Generate an architecture overview artifact from repo facts + requirements artifact + (optional) PM brief + overview.
    """
    workspace_root = workspace_root.resolve()
    if template_path is None:
        template_path = workspace_root / "docs/templates/architecture_overview.md"
        if not template_path.exists():
            repo_root = Path(__file__).resolve().parents[3]
            candidate = repo_root / "docs/templates/architecture_overview.md"
            if candidate.exists():
                template_path = candidate
    template = _read_text(template_path) if template_path.exists() else ""
    if not template.strip():
        raise FileNotFoundError(f"Missing template: {template_path}")

    pyproject = _load_pyproject(workspace_root)
    project = pyproject.get("project", {}) if isinstance(pyproject.get("project", {}), dict) else {}
    project_name = str(project.get("name", "unknown"))
    version = str(project.get("version", "unknown"))

    generated_at = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    if overview is None:
        summary = "TBD"
        root_artifacts = "- TBD"
        entrypoints = "- TBD"
        frontend = "TBD"
        backend = "TBD"
        database = "TBD"
        middleware = "- TBD"
        runtime = "- TBD"
        build_env = "- TBD"
        integrations = "- TBD"
        data_flows = "- TBD"
        key_modules = "- TBD"
        constraints_mapping = "- TBD"
        risks = "- TBD"
        open_questions = "- TBD"
    else:
        summary = overview.summary
        root_artifacts = (
            "- TBD"
            if not overview.root_artifacts
            else "\n".join(f"- {a.path}: {a.purpose}" for a in overview.root_artifacts)
        )
        entrypoints = (
            "- TBD"
            if not overview.entrypoints
            else "\n".join(f"- {e.name}: {e.command}" for e in overview.entrypoints)
        )
        frontend = _component(overview.frontend)
        backend = _component(overview.backend)
        database = _component(overview.database)
        middleware = _bullet(overview.middleware)
        runtime = _bullet(overview.runtime)
        build_env = _bullet(overview.build_env)
        integrations = (
            "- TBD"
            if not overview.integrations
            else "\n".join(f"- {i.name}: {i.purpose}" for i in overview.integrations)
        )
        data_flows = _bullet(overview.data_flows)
        key_modules = _bullet(overview.key_modules)
        constraints_mapping = _bullet(overview.constraints_mapping)
        risks = _bullet(overview.risks)
        open_questions = _bullet(overview.open_questions)

    product_brief = render_brief_for_prompt(brief) if brief is not None else "(none)"

    # Keep requirements artifact bounded; it can be long.
    req = (requirements_artifact or "").strip()
    if len(req) > 20_000:
        req = req[:20_000].rstrip() + "\n\n[requirements_artifact truncated]\n"

    values = {
        "generated_at": generated_at,
        "project_name": project_name,
        "version": version,
        "workspace_root": str(workspace_root),
        "summary": summary,
        "requirements_artifact": req or "(none)",
        "root_artifacts": root_artifacts,
        "entrypoints": entrypoints,
        "frontend": frontend,
        "backend": backend,
        "database": database,
        "middleware": middleware,
        "integrations": integrations,
        "runtime": runtime,
        "build_env": build_env,
        "data_flows": data_flows,
        "key_modules": key_modules,
        "constraints_mapping": constraints_mapping,
        "risks": risks,
        "open_questions": open_questions,
        "product_brief": product_brief.strip(),
        "repo_notes": _repo_notes(workspace_root),
    }
    return _render_template(template, values).rstrip() + os.linesep
