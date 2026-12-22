"""Verifier-first quality gates, guardrails, evals and traces.

The harness is the product: generated software is not "done" because it
looks plausible, it is done because these gates pass and leave a trace.

Scanning is deliberately bounded and symlink-safe: symlinks are never
followed, oversized/binary files are skipped, and the number of files
(and total bytes) examined per gate is capped so verifying an untrusted
tree cannot exhaust memory or hang on a huge/hostile directory.
"""
from __future__ import annotations

import json
import os
import re
import stat
import time
from dataclasses import dataclass, field
from pathlib import Path

# Resource caps for scanning untrusted trees.
MAX_FILE_BYTES = 1024 * 1024          # skip any single file over 1 MiB
MAX_SCAN_FILES = 2000                 # per gate
MAX_SCAN_BYTES = 32 * 1024 * 1024     # total bytes read per gate
MAX_REPORTED_HITS = 20

SECRET_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9]{20,}"),
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"gho_[A-Za-z0-9]{20,}"),
    re.compile(r"hf_[A-Za-z0-9]{20,}"),
    re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}"),
    re.compile(r"AIza[0-9A-Za-z_-]{30,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |PGP )?PRIVATE KEY-----"),
    # Authorization headers / bearer tokens.
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{16,}"),
    # key = "value" / key: value assignments (code, YAML, INI, .env style).
    re.compile(
        r"(?i)[A-Za-z0-9_-]*(?:api[_-]?key|password|passwd|secret|access[_-]?token)"
        r"\s*[:=]\s*['\"]?[^\s'\"]{8,}"),
    # .env style: SOME_SECRET=value, DB_PASSWORD=value, ...
    re.compile(
        r"(?im)^[A-Z0-9_]*(?:SECRET|TOKEN|PASSWORD|PASSWD|API[_-]?KEY)"
        r"[A-Z0-9_]*\s*=\s*\S{8,}"),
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
# Extensions that are binary by definition; everything else is sniffed
# for NUL bytes, so extensionless files, .env, .pem, Dockerfile, shell
# scripts, JS/TS, INI files etc. are all scanned when they are text.
BINARY_SUFFIXES = {
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".ico", ".pdf", ".zip",
    ".gz", ".tar", ".xz", ".bz2", ".7z", ".exe", ".dll", ".so", ".dylib",
    ".o", ".a", ".class", ".jar", ".pyc", ".woff", ".woff2", ".ttf",
    ".mp3", ".mp4", ".wav", ".mov", ".bin", ".dat", ".parquet", ".npy",
    ".npz", ".pt", ".pth", ".onnx", ".safetensors",
}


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
    """Yield regular files under root, bounded and symlink-safe.

    Symlinked directories are not descended into and symlinked files are
    skipped, so a link cannot pull content from outside the tree into a
    scan (or make the scan read e.g. /etc). Files over MAX_FILE_BYTES and
    anything past the file-count cap are skipped.
    """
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
            if count >= MAX_SCAN_FILES:
                return
            path = Path(dirpath) / name
            if suffixes is not None and path.suffix not in suffixes:
                continue
            try:
                info = os.lstat(path)
            except OSError:
                continue
            if not stat.S_ISREG(info.st_mode):  # symlink/fifo/device/...
                continue
            if info.st_size > MAX_FILE_BYTES:
                continue
            count += 1
            yield path


def _read_text_capped(path: Path) -> str | None:
    """Read a file as text, or return None if binary/oversized/unreadable.

    Reads at most MAX_FILE_BYTES + 1 bytes regardless of what stat said,
    so a file growing during the scan cannot blow the cap.
    """
    if path.suffix.lower() in BINARY_SUFFIXES:
        return None
    try:
        with open(path, "rb") as fh:
            data = fh.read(MAX_FILE_BYTES + 1)
    except OSError:
        return None
    if len(data) > MAX_FILE_BYTES or b"\x00" in data:
        return None
    return data.decode("utf-8", errors="ignore")


def gate_structure(root: Path) -> GateResult:
    missing = []
    for name in ("README.md", "tests"):
        target = root / name
        # A symlinked README/tests pointing outside the tree does not count.
        if target.is_symlink() or not target.exists():
            missing.append(name)
    return GateResult("structure", not missing,
                      "ok" if not missing else f"missing: {', '.join(missing)}")


def gate_compile(root: Path) -> GateResult:
    bad = []
    for p in _files(root, {".py"}):
        text = _read_text_capped(p)
        if text is None:
            continue
        try:
            # compile() only: never writes __pycache__ into the target tree.
            compile(text, str(p), "exec", dont_inherit=True)
        except (SyntaxError, ValueError, RecursionError) as exc:
            msg = getattr(exc, "msg", None) or type(exc).__name__
            bad.append(f"{p.relative_to(root)}: {msg}")
            if len(bad) >= 3:
                break
    return GateResult("compile", not bad, "ok" if not bad else "; ".join(bad[:3]))


def _scan(root: Path, patterns, label: str) -> GateResult:
    hits: list[str] = []
    scanned_bytes = 0
    for p in _files(root):
        if scanned_bytes >= MAX_SCAN_BYTES:
            break
        text = _read_text_capped(p)
        if text is None:
            continue
        scanned_bytes += len(text)
        for pat in patterns:
            if pat.search(text):
                hits.append(str(p.relative_to(root)))
                break
        if len(hits) >= MAX_REPORTED_HITS:
            break
    hits = sorted(set(hits))
    return GateResult(label, not hits,
                      "clean" if not hits else f"flagged: {', '.join(hits)}")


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
