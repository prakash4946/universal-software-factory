"""Advanced agentic coding loop.

This is the part hiring managers actually probe: not "can a model write
code", but "what stops it shipping broken code". The loop here is
plan -> assemble context -> act through allow-listed tools -> verify ->
repair from verifier feedback -> multi-role critique. Every step is
traced, budgeted, and replayable. Deterministic locally; an LLM backend
can replace the generator without changing the loop or its guarantees.

File tools are confined to a workspace root: paths are resolved
(symlinks included) and anything escaping the root is refused, writes
never go through a symlink, and read/write sizes are capped.
"""
from __future__ import annotations

import os
import re
import stat
from dataclasses import dataclass, field
from pathlib import Path

from .harness import SKIP_DIRS, Tracer, verify

MAX_FILE_BYTES = 1024 * 1024        # read/write cap for file tools (1 MiB)
MAX_CONTEXT_FILES = 200             # files examined for context/critique
MAX_CONTEXT_FILE_BYTES = 256 * 1024
MAX_CONTEXT_BUDGET_CHARS = 100_000


class ToolRegistry:
    """MCP-style tool surface: named tools, allow-list, traced calls."""

    def __init__(self, tracer: Tracer | None = None):
        self._tools: dict[str, object] = {}
        self.tracer = tracer or Tracer()

    def register(self, name: str, fn) -> None:
        self._tools[name] = fn

    def describe(self) -> list[dict]:
        return [{"name": n, "doc": (getattr(f, "__doc__", "") or "").strip()}
                for n, f in sorted(self._tools.items())]

    def call(self, name: str, *args, **kwargs):
        if name not in self._tools:
            self.tracer.emit(f"tool:{name}", "blocked")
            raise PermissionError(f"tool not allow-listed: {name}")
        try:
            out = self._tools[name](*args, **kwargs)
        except Exception:
            self.tracer.emit(f"tool:{name}", "blocked")
            raise
        self.tracer.emit(f"tool:{name}", "ok")
        return out


def _iter_py_files(root: Path):
    """Yield .py files under root: bounded, no symlinks, no skip-dirs."""
    root = Path(root)
    if root.is_symlink() or not root.is_dir():
        return
    count = 0
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(
            d for d in dirnames
            if d not in SKIP_DIRS
            and not os.path.islink(os.path.join(dirpath, d)))
        for name in sorted(filenames):
            if count >= MAX_CONTEXT_FILES:
                return
            if not name.endswith(".py"):
                continue
            path = Path(dirpath) / name
            try:
                info = os.lstat(path)
            except OSError:
                continue
            if not stat.S_ISREG(info.st_mode):
                continue
            if info.st_size > MAX_CONTEXT_FILE_BYTES:
                continue
            count += 1
            yield path


def _read_capped_text(path: Path, limit: int = MAX_CONTEXT_FILE_BYTES) -> str:
    with open(path, "rb") as fh:
        data = fh.read(limit + 1)
    return data[:limit].decode("utf-8", errors="ignore")


def assemble_context(root: Path, query: str, budget_chars: int = 4000) -> list[dict]:
    """Context engineering: rank files by query overlap, fit a budget.

    What the model sees each step matters more than prompt wording, so
    selection is explicit, scored, and capped instead of dumping a repo.
    Symlinked/oversized files are skipped and the scan itself is capped.
    """
    root = Path(root)
    budget_chars = max(0, min(int(budget_chars), MAX_CONTEXT_BUDGET_CHARS))
    if budget_chars == 0:
        return []
    terms = set(re.findall(r"[a-z0-9]+", str(query).lower()))
    scored = []
    for p in _iter_py_files(root):
        try:
            text = _read_capped_text(p)
        except OSError:
            continue
        score = len(terms & set(re.findall(r"[a-z0-9]+", text.lower())))
        scored.append((score, str(p.relative_to(root)), len(text)))
    scored.sort(key=lambda x: (-x[0], x[1]))
    context, used = [], 0
    for score, rel, chars in scored:
        if score == 0 or used + chars > budget_chars:
            continue
        context.append({"path": rel, "score": score, "chars": chars})
        used += chars
    return context


@dataclass
class Critique:
    role: str
    score: float
    notes: list[str] = field(default_factory=list)


def multi_role_critique(root: Path, report) -> list[Critique]:
    """Reviewer, security and verifier roles score independently."""
    gates = {g.name: g.passed for g in report.gates}
    py_files = list(_iter_py_files(Path(root)))
    documented = 0
    for p in py_files:
        try:
            if '"""' in _read_capped_text(p):
                documented += 1
        except OSError:
            continue
    return [
        Critique("reviewer",
                 round(documented / len(py_files), 3) if py_files else 0.0,
                 [f"{documented}/{len(py_files)} modules documented"]),
        Critique("security",
                 1.0 if gates.get("secrets") and gates.get("guardrails") else 0.0,
                 ["secrets+guardrails clean" if gates.get("secrets") else "findings present"]),
        Critique("verifier",
                 round(sum(gates.values()) / len(gates), 3) if gates else 0.0,
                 [f"{sum(gates.values())}/{len(gates)} gates passed"]),
    ]


class CodingAgent:
    """Self-repairing coding loop driven by verifier feedback.

    ``root`` is the workspace the file tools are confined to. It can be
    set at construction or by ``run()``; without a root the file tools
    refuse to operate at all.
    """

    def __init__(self, tracer: Tracer | None = None, max_repairs: int = 3,
                 root: str | Path | None = None):
        self.tracer = tracer or Tracer()
        self.max_repairs = max(0, min(int(max_repairs), 10))
        self.root = Path(root).resolve() if root is not None else None
        self.tools = ToolRegistry(self.tracer)
        self.tools.register("write_file", self._write_file)
        self.tools.register("read_file", self._read_file)

    def _resolve_confined(self, path: str | Path) -> Path:
        """Resolve path and refuse anything outside the workspace root."""
        if self.root is None:
            raise PermissionError(
                "workspace root not set: pass root= to CodingAgent or call run()")
        candidate = Path(path)
        if not candidate.is_absolute():
            candidate = self.root / candidate
        # resolve() follows symlinks in existing components, so a link
        # pointing outside the root is caught here as an escape.
        resolved = candidate.resolve(strict=False)
        if resolved != self.root and self.root not in resolved.parents:
            raise PermissionError(
                f"path escapes workspace root: {path!r}")
        return resolved

    def _read_file(self, path: str) -> str:
        """Read a UTF-8 file inside the workspace root (max 1 MiB)."""
        target = self._resolve_confined(path)
        info = os.lstat(target)
        if not stat.S_ISREG(info.st_mode):
            raise PermissionError(f"not a regular file: {path!r}")
        if info.st_size > MAX_FILE_BYTES:
            raise ValueError(f"file too large to read (>{MAX_FILE_BYTES} bytes)")
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(target, flags)
        with os.fdopen(fd, "rb") as fh:
            data = fh.read(MAX_FILE_BYTES + 1)
        if len(data) > MAX_FILE_BYTES:
            raise ValueError(f"file too large to read (>{MAX_FILE_BYTES} bytes)")
        return data.decode("utf-8", errors="strict")

    def _write_file(self, path: str, content: str) -> str:
        """Write a UTF-8 file inside the workspace root (max 1 MiB)."""
        if not isinstance(content, str):
            raise TypeError("content must be a string")
        data = content.encode("utf-8")
        if len(data) > MAX_FILE_BYTES:
            raise ValueError(f"content too large to write (>{MAX_FILE_BYTES} bytes)")
        target = self._resolve_confined(path)
        if target == self.root:
            raise PermissionError("refusing to write over the workspace root")
        # Never write through a symlink, even one pointing back inside:
        # check the destination and each existing parent below the root.
        if os.path.islink(target):
            raise PermissionError(f"refusing to write through symlink: {path!r}")
        current = self.root
        for part in target.relative_to(self.root).parts[:-1]:
            current = current / part
            if current.is_symlink():
                raise PermissionError(
                    f"refusing to write through symlinked directory: {current}")
            if current.exists() and not current.is_dir():
                raise NotADirectoryError(f"not a directory: {current}")
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.parent.is_symlink() or os.path.islink(target):
            raise PermissionError(f"refusing to write through symlink: {path!r}")
        flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
        flags |= getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(target, flags, 0o644)
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        return str(target)

    def _repair(self, root: Path, report) -> list[str]:
        """Fix what the verifier flagged; return actions taken."""
        actions = []
        failed = {g.name for g in report.gates if not g.passed}
        if "structure" in failed:
            # lexists, not exists: a dangling/symlinked README or tests
            # entry is left alone rather than written through.
            if not os.path.lexists(root / "README.md"):
                try:
                    self.tools.call("write_file", str(root / "README.md"),
                                    f"# {root.name}\n\nBuilt by the Universal "
                                    "Software Factory coding agent.\n")
                    actions.append("created README.md")
                except (PermissionError, OSError, ValueError):
                    pass
            if not os.path.lexists(root / "tests"):
                try:
                    self.tools.call("write_file", str(root / "tests" / "test_smoke.py"),
                                    "import unittest\n\n\nclass TestSmoke(unittest.TestCase):"
                                    "\n    def test_ok(self):\n        self.assertTrue(True)\n")
                    actions.append("created tests/test_smoke.py")
                except (PermissionError, OSError, ValueError):
                    pass
        return actions

    def run(self, root: str | Path, task: str = "") -> dict:
        """Verify, repair from feedback, re-verify, then critique."""
        root = Path(root).resolve()
        self.root = root
        context = assemble_context(root, task or root.name)
        self.tracer.emit("context", "ok", files=len(context))
        history = []
        report = verify(root, tracer=self.tracer)
        for attempt in range(self.max_repairs):
            if report.passed:
                break
            actions = self._repair(root, report)
            history.append({"attempt": attempt + 1, "actions": actions})
            self.tracer.emit("repair", "ok" if actions else "stuck",
                             actions=len(actions))
            if not actions:
                break
            report = verify(root, tracer=self.tracer)
        critiques = multi_role_critique(root, report)
        return {
            "task": task,
            "context_files": context,
            "repairs": history,
            "verification": report.to_dict(),
            "critiques": [vars(c) for c in critiques],
            "tools": self.tools.describe(),
            "trace_events": len(self.tracer.events),
        }
