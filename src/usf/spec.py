"""Project specifications: the contract every factory run starts from."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

TEMPLATES = ("python-api", "rag-app", "ml-service", "agent-app")
_NAME_RE = re.compile(r"^[a-z][a-z0-9-]{1,48}[a-z0-9]$")


@dataclass
class ProjectSpec:
    """A validated description of software the factory should build."""

    name: str
    template: str = "python-api"
    description: str = ""
    features: list[str] = field(default_factory=list)
    acceptance: list[str] = field(default_factory=list)

    def validate(self) -> "ProjectSpec":
        if not _NAME_RE.match(self.name):
            raise ValueError(
                "name must be lowercase letters, digits and hyphens, "
                "3-50 chars, starting with a letter"
            )
        if self.template not in TEMPLATES:
            raise ValueError(f"template must be one of {TEMPLATES}")
        if not self.acceptance:
            self.acceptance = [
                "project compiles",
                "tests pass",
                "no secrets in tree",
                "README explains how to run",
            ]
        return self

    @property
    def package(self) -> str:
        return self.name.replace("-", "_")

    @classmethod
    def from_json(cls, path: str | Path) -> "ProjectSpec":
        data = json.loads(Path(path).read_text())
        return cls(**data).validate()

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "template": self.template,
            "description": self.description,
            "features": self.features,
            "acceptance": self.acceptance,
        }
