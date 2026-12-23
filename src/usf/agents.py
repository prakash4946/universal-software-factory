"""Agent roles with explicit contracts, orchestrated by the harness.

Each role is deterministic locally (no API key needed) and returns a
structured artifact. Swap a role's implementation for an LLM backend
without changing the pipeline: the contracts stay the same.
"""
from __future__ import annotations

import os
from pathlib import Path, PurePosixPath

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
    """Layout -> files on disk.

    Generation is create-only: it refuses to overwrite any existing file
    and refuses symlinked output roots, parent directories or destination
    files, so pointing the factory at an existing tree (or a tree planted
    with links) cannot clobber files outside the fresh project. Generate
    into a new/empty directory instead.
    """

    @staticmethod
    def _check_target(out: Path, rel: str) -> Path:
        rel_path = PurePosixPath(rel)
        if rel_path.is_absolute() or ".." in rel_path.parts or not rel_path.parts:
            raise ValueError(f"unsafe generated path: {rel!r}")
        target = out.joinpath(*rel_path.parts)
        # Every existing component from the output root down must be a
        # real directory, never a symlink redirecting the write elsewhere.
        current = out
        for part in rel_path.parts[:-1]:
            current = current / part
            if current.is_symlink():
                raise PermissionError(
                    f"refusing to generate through symlinked directory: {current}")
            if current.exists() and not current.is_dir():
                raise NotADirectoryError(f"not a directory: {current}")
        if os.path.lexists(target):
            raise FileExistsError(
                f"refusing to overwrite existing file: {target}")
        return target

    def check_targets(self, spec: ProjectSpec, out: Path) -> dict[str, str]:
        """Preflight every destination before writing anything."""
        out = Path(out)
        if out.is_symlink():
            raise PermissionError(
                f"refusing to generate into symlinked directory: {out}")
        if out.exists() and not out.is_dir():
            raise NotADirectoryError(f"output path is not a directory: {out}")
        files = render(spec)
        for rel in files:
            self._check_target(out, rel)
        return files

    def run(self, spec: ProjectSpec, out: Path) -> list[str]:
        out = Path(out)
        files = self.check_targets(spec, out)
        written = []
        for rel, content in files.items():
            target = self._check_target(out, rel)  # re-check just before write
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.parent.is_symlink():
                raise PermissionError(
                    f"refusing to generate through symlinked directory: {target.parent}")
            # O_EXCL: fail rather than overwrite if the file appeared
            # after preflight; O_NOFOLLOW: never write through a link.
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
            flags |= getattr(os, "O_NOFOLLOW", 0)
            fd = os.open(target, flags, 0o644)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(content)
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
    # Fail before any trace/file is written if generation would overwrite
    # existing files or write through symlinks.
    Builder().check_targets(spec, out)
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
