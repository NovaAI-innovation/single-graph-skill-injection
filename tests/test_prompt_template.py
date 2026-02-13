from __future__ import annotations

from pathlib import Path

import pytest

from single_graph.prompt_template import PromptIncludeLimits, render_system_prompt


def test_render_system_prompt_includes_file(tmp_path: Path) -> None:
    (tmp_path / "prompts").mkdir()
    (tmp_path / "prompts" / "base.txt").write_text("hello from file", encoding="utf-8")
    out = render_system_prompt(
        "X {{file:prompts/base.txt}} Y",
        workspace_root=tmp_path,
        limits=PromptIncludeLimits(per_include_max_bytes=1000, total_max_bytes=5000),
    )
    assert "hello from file" in out
    assert "BEGIN INCLUDED FILE" in out


def test_render_system_prompt_includes_skill(tmp_path: Path) -> None:
    skill = tmp_path / ".codex" / "skills" / "demo-skill"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("---\nname: demo-skill\ndescription: demo\n---\n\nBody\n", encoding="utf-8")
    out = render_system_prompt(
        "A {{skill:demo-skill}} B",
        workspace_root=tmp_path,
        limits=PromptIncludeLimits(per_include_max_bytes=1000, total_max_bytes=5000),
    )
    assert "Body" in out
    assert "BEGIN INCLUDED SKILL" in out


def test_render_system_prompt_blocks_escape(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        render_system_prompt(
            "X {{file:../secret.txt}} Y",
            workspace_root=tmp_path,
            limits=PromptIncludeLimits(per_include_max_bytes=1000, total_max_bytes=5000),
        )

