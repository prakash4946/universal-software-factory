"""Command line: `usf demo | init | verify | templates`."""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

from .agents import run_factory
from .harness import Tracer, verify
from .spec import TEMPLATES, ProjectSpec

DEMO_EVALS = [
    {"input": "What does the factory verify?",
     "expected": "gates", "output": "The factory verifies software with gates."},
    {"input": "Are secrets allowed?",
     "expected": "no", "output": "No — the secrets gate blocks them."},
    {"input": "What is traced?",
     "expected": "stage", "output": "Every stage emits a trace event."},
]


def _print_report(result: dict) -> None:
    v = result["verification"]
    print(f"\n🏭 {result['spec']['name']}  ({result['spec']['template']})")
    print(f"   files generated : {len(result['files'])}")
    for gate in v["gates"]:
        mark = "✅" if gate["passed"] else "❌"
        print(f"   {mark} {gate['name']:<10} {gate['detail']}")
    if v["eval_score"] is not None:
        print(f"   📏 eval score    : {v['eval_score']}")
    print(f"   🔭 trace events  : {result['trace_events']}")
    print(f"   verdict         : {'VERIFIED ✅' if v['passed'] else 'FAILED ❌'}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="usf",
                                     description="Universal Software Factory")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("demo", help="run the whole factory on a sample spec")
    sub.add_parser("templates", help="list available templates")

    p_init = sub.add_parser("init", help="generate and verify a project")
    p_init.add_argument("name")
    p_init.add_argument("--template", default="python-api", choices=TEMPLATES)
    p_init.add_argument("--description", default="")
    p_init.add_argument("--out", default=None)

    p_verify = sub.add_parser("verify", help="run harness gates on a path")
    p_verify.add_argument("path")

    args = parser.parse_args(argv)

    if args.cmd == "templates":
        print("\n".join(TEMPLATES))
        return 0
    if args.cmd == "demo":
        spec = ProjectSpec(
            name="demo-rag-app", template="rag-app",
            description="Demo RAG application built and verified by the factory.",
            features=["Chunking + retrieval", "Cited answers", "Unknown handling"],
        )
        with tempfile.TemporaryDirectory() as tmp:
            result = run_factory(spec, Path(tmp) / spec.name,
                                 eval_cases=DEMO_EVALS)
            _print_report(result)
            return 0 if result["verification"]["passed"] else 1
    if args.cmd == "init":
        spec = ProjectSpec(name=args.name, template=args.template,
                           description=args.description)
        out = Path(args.out or args.name)
        tracer = Tracer(out / "traces" / "run.jsonl")
        result = run_factory(spec, out, tracer=tracer)
        _print_report(result)
        print(f"   📁 written to    : {out}")
        return 0 if result["verification"]["passed"] else 1
    if args.cmd == "verify":
        report = verify(args.path)
        for gate in report.gates:
            print(f"{'✅' if gate.passed else '❌'} {gate.name:<10} {gate.detail}")
        print("VERIFIED ✅" if report.passed else "FAILED ❌")
        return 0 if report.passed else 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
