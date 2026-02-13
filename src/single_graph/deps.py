from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .config import Settings


@dataclass
class Deps:
    settings: Settings
    # Optional override used when running with MCP sampling.
    mcp_sampling_model: object | None = None

    @property
    def workspace_root(self) -> Path:
        return self.settings.workspace_root
