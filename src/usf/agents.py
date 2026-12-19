"""Agent roles with explicit contracts, orchestrated by the harness.

Each role is deterministic locally (no API key needed) and returns a
structured artifact. Swap a role's implementation for an LLM backend
without changing the pipeline: the contracts stay the same.
"""
from __future__ import annotations

from pathlib import Path

from .harness import Tracer, verify
from .spec import ProjectSpec
from .templates import render


class Planner:
    """Spec -> ordered build plan with acceptance criteria."""

    def run(self, spec: ProjectSpec) -> dict:
        return {
            "goal": spec.description or f"Build {spec.name}",
            "template": spec.template,
            "steps": ["scaffold", "implement core", "add tests",
                      "run harness gates", "document"],
            "acceptance": spec.acceptance,
        }


class Architect:
    """Plan -> file layout decision."""

    def run(self, spec: ProjectSpec, plan: dict) -> dict:
        files = sorted(render(spec).keys())
        return {"layout": files, "package": spec.package,
                "entry_points": [f for f in files if f.endswith("demo.py")
                                 or f.endswith("__main__.py")]}


class Builder:
    """Layout -> files on disk."""

    def run(self, spec: ProjectSpec, out: Path) -> list[str]:
        written = []
        for rel, content in render(spec).items():
            target = out / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content)
            written.append(rel)
        return sorted(written)


class Reviewer:
    """Static review: size, docs and test presence heuristics."""

    def run(self, out: Path, files: list[str]) -> dict:
        notes = []
        if not any(f.startswith("tests/") for f in files):
            notes.append("no tests generated")
        if "README.md" not in files:
            notes.append("README missing")
        return {"files": len(files), "notes": notes,
                "approved": not notes}


class Verifier:
    """Runs the harness gates; the only role that can say 'done'."""

    def run(self, out: Path, tracer: Tracer, eval_cases=None):
        return verify(out, tracer=tracer, eval_cases=eval_cases)


def run_factory(spec: ProjectSpec, out: str | Path,
                tracer: Tracer | None = None, eval_cases=None) -> dict:
    """Full pipeline: plan -> architect -> build -> review -> verify."""
    spec.validate()
    out = Path(out)
    tracer = tracer or Tracer()
    plan = Planner().run(spec);        tracer.emit("planner", "ok")
    design = Architect().run(spec, plan); tracer.emit("architect", "ok")
    files = Builder().run(spec, out);  tracer.emit("builder", "ok", files=len(files))
    review = Reviewer().run(out, files); tracer.emit("reviewer", "ok")
    report = Verifier().run(out, tracer, eval_cases)
    return {
        "spec": spec.to_dict(),
        "plan": plan,
        "design": design,
        "files": files,
        "review": review,
        "verification": report.to_dict(),
        "trace_events": len(tracer.events),
    }
