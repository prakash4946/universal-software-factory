"""Verifier-first quality gates, guardrails, evals and traces.

The harness is the product: generated software is not "done" because it
looks plausible, it is done because these gates pass and leave a trace.
"""
from __future__ import annotations

import json
import py_compile
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

SECRET_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9]{20,}"),
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"-----BEGIN (RSA |EC )?PRIVATE KEY-----"),
    re.compile(r"(?i)(api[_-]?key|password)\s*=\s*['\"][^'\"]{8,}['\"]"),
]
PII_PATTERNS = [
    re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),                 # SSN-like
    re.compile(r"\b(?:\d[ -]?){13,16}\b"),                # card-like
]
INJECTION_PATTERNS = [
    re.compile(r"(?i)ignore (all )?(previous|prior) instructions"),
    re.compile(r"(?i)reveal (your )?(system prompt|instructions)"),
    re.compile(r"(?i)you are now (a|an) (unrestricted|jailbroken)"),
]
SKIP_DIRS = {".git", "__pycache__", ".venv", "node_modules"}


@dataclass
class GateResult:
    name: str
    passed: bool
    detail: str = ""


@dataclass
class Report:
    path: str
    gates: list[GateResult] = field(default_factory=list)
    eval_score: float | None = None

    @property
    def passed(self) -> bool:
        return all(g.passed for g in self.gates)

    def to_dict(self) -> dict:
        return {
            "path": self.path,
            "passed": self.passed,
            "eval_score": self.eval_score,
            "gates": [vars(g) for g in self.gates],
        }


class Tracer:
    """Append-only JSONL trace, one event per stage/gate (OTel-shaped)."""

    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path else None
        self.events: list[dict] = []

    def emit(self, stage: str, status: str, **attrs) -> dict:
        event = {"ts": round(time.time(), 3), "stage": stage,
                 "status": status, **attrs}
        self.events.append(event)
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a") as fh:
                fh.write(json.dumps(event) + "\n")
        return event


def _files(root: Path, suffixes=None):
    for p in sorted(root.rglob("*")):
        if any(part in SKIP_DIRS for part in p.parts) or not p.is_file():
            continue
        if suffixes is None or p.suffix in suffixes:
            yield p


def gate_structure(root: Path) -> GateResult:
    missing = [n for n in ("README.md", "tests") if not (root / n).exists()]
    return GateResult("structure", not missing,
                      "ok" if not missing else f"missing: {', '.join(missing)}")


def gate_compile(root: Path) -> GateResult:
    bad = []
    for p in _files(root, {".py"}):
        try:
            py_compile.compile(str(p), doraise=True)
        except py_compile.PyCompileError as exc:
            bad.append(f"{p.relative_to(root)}: {exc.msg}")
    return GateResult("compile", not bad, "ok" if not bad else "; ".join(bad[:3]))


def _scan(root: Path, patterns, label: str) -> GateResult:
    hits = []
    for p in _files(root, {".py", ".md", ".json", ".toml", ".txt", ".yml", ".yaml"}):
        text = p.read_text(errors="ignore")
        for pat in patterns:
            if pat.search(text):
                hits.append(str(p.relative_to(root)))
                break
    return GateResult(label, not hits,
                      "clean" if not hits else f"flagged: {', '.join(sorted(set(hits)))}")


def gate_secrets(root: Path) -> GateResult:
    return _scan(root, SECRET_PATTERNS, "secrets")


def gate_guardrails(root: Path) -> GateResult:
    return _scan(root, PII_PATTERNS + INJECTION_PATTERNS, "guardrails")


def run_evals(cases: list[dict]) -> float:
    """Score eval cases: each has input, expected substring, and a
    deterministic responder is applied by the caller via 'output'."""
    if not cases:
        return 1.0
    passed = sum(1 for c in cases
                 if c.get("expected", "").lower() in c.get("output", "").lower())
    return round(passed / len(cases), 4)


def verify(path: str | Path, tracer: Tracer | None = None,
           eval_cases: list[dict] | None = None,
           eval_threshold: float = 0.8) -> Report:
    root = Path(path)
    tracer = tracer or Tracer()
    report = Report(path=str(root))
    for gate in (gate_structure, gate_compile, gate_secrets, gate_guardrails):
        result = gate(root)
        report.gates.append(result)
        tracer.emit(f"gate:{result.name}",
                    "pass" if result.passed else "fail", detail=result.detail)
    if eval_cases is not None:
        report.eval_score = run_evals(eval_cases)
        ok = report.eval_score >= eval_threshold
        report.gates.append(GateResult(
            "evals", ok, f"score {report.eval_score} vs threshold {eval_threshold}"))
        tracer.emit("gate:evals", "pass" if ok else "fail",
                    score=report.eval_score)
    tracer.emit("verify", "pass" if report.passed else "fail", path=str(root))
    return report
