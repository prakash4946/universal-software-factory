"""Project specifications: the contract every factory run starts from."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

TEMPLATES = ("python-api", "rag-app", "ml-service", "agent-app")
_NAME_RE = re.compile(r"^[a-z][a-z0-9-]{1,48}[a-z0-9]$")

# Bounds so a hostile/accidental spec cannot make the factory render
# unbounded output (spec text is embedded in generated files).
MAX_DESCRIPTION_CHARS = 2000
MAX_LIST_ITEMS = 50
MAX_ITEM_CHARS = 500
MAX_SPEC_FILE_BYTES = 1024 * 1024
_SPEC_FIELDS = {"name", "template", "description", "features", "acceptance"}


def _validate_str_list(field_name: str, value) -> list[str]:
    if not isinstance(value, list):
        raise ValueError(f"{field_name} must be a list of strings")
    if len(value) > MAX_LIST_ITEMS:
        raise ValueError(
            f"{field_name} must have at most {MAX_LIST_ITEMS} items")
    for item in value:
        if not isinstance(item, str):
            raise ValueError(f"{field_name} items must be strings")
        if len(item) > MAX_ITEM_CHARS:
            raise ValueError(
                f"{field_name} items must be at most {MAX_ITEM_CHARS} chars")
    return value


@dataclass
class ProjectSpec:
    """A validated description of software the factory should build."""

    name: str
    template: str = "python-api"
    description: str = ""
    features: list[str] = field(default_factory=list)
    acceptance: list[str] = field(default_factory=list)

    def validate(self) -> "ProjectSpec":
        if not isinstance(self.name, str) or not _NAME_RE.match(self.name):
            raise ValueError(
                "name must be lowercase letters, digits and hyphens, "
                "3-50 chars, starting with a letter"
            )
        if self.template not in TEMPLATES:
            raise ValueError(f"template must be one of {TEMPLATES}")
        if not isinstance(self.description, str):
            raise ValueError("description must be a string")
        if len(self.description) > MAX_DESCRIPTION_CHARS:
            raise ValueError(
                f"description must be at most {MAX_DESCRIPTION_CHARS} chars")
        self.features = _validate_str_list("features", self.features)
        self.acceptance = _validate_str_list("acceptance", self.acceptance)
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
        raw = Path(path).read_bytes()
        if len(raw) > MAX_SPEC_FILE_BYTES:
            raise ValueError("spec file too large")
        try:
            data = json.loads(raw)
        except (json.JSONDecodeError, RecursionError, UnicodeDecodeError) as exc:
            raise ValueError("spec file is not valid JSON") from exc
        if not isinstance(data, dict):
            raise ValueError("spec JSON must be an object")
        unknown = sorted(set(data) - _SPEC_FIELDS)
        if unknown:
            raise ValueError(f"unknown spec fields: {', '.join(unknown[:5])}")
        if "name" not in data:
            raise ValueError("spec JSON must contain 'name'")
        return cls(**data).validate()

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "template": self.template,
            "description": self.description,
            "features": self.features,
            "acceptance": self.acceptance,
        }
