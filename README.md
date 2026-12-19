![Universal Software Factory](assets/banner.jpg)

# 🏭 Universal Software Factory

### An advanced agent harness that turns a spec into verified software

[![CI](https://github.com/prakash4946/universal-software-factory/actions/workflows/ci.yml/badge.svg)](https://github.com/prakash4946/universal-software-factory/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](#quick-start)
[![Harness](https://img.shields.io/badge/Harness-verifier--first-7C3AED?style=for-the-badge)](#the-harness)
[![License: MIT](https://img.shields.io/badge/License-MIT-22C55E?style=for-the-badge)](LICENSE)

Most AI demos die between the demo and production. The model is rarely the
problem — the **harness** is: context, tools, guardrails, evals, and
observability around the model. This repo is that harness, built as a
small, dependency-free, fully testable software factory.

Give it a spec. It plans, scaffolds, and then **verifies** the result with
real gates — compile checks, tests, secret scanning, guardrails, and an
eval score — before anything is called "done".

```bash
python3 -m usf demo                      # run the whole factory end to end
python3 -m usf init my-rag-app --template rag-app
python3 -m usf verify ./my-rag-app       # run every quality gate
```

## ✨ What makes it advanced

| Layer | What's inside |
|---|---|
| 🧭 **Planner** | Spec → architecture plan with explicit acceptance criteria |
| 🤖 **Agent roles** | Planner · Architect · Builder · Reviewer · Verifier, each with a contract |
| 🧠 **Coding agent** | Context assembly · allow-listed tools · self-repair from verifier feedback · multi-role critique |
| 🧰 **Templates** | `python-api` · `rag-app` · `ml-service` · `agent-app` production scaffolds |
| 🛡️ **Guardrails** | Secret scanning, PII / prompt-injection pattern checks |
| 📏 **Evals** | Scored eval cases with pass thresholds, regression-friendly JSON |
| 🔭 **Observability** | Structured JSONL traces for every stage and gate |
| ✅ **Verifier-first** | Nothing ships on plausibility — gates compile, test, and score it |

## 🏗️ Architecture

```mermaid
flowchart LR
    S[Project spec] --> P[Planner]
    P --> A[Architect]
    A --> B[Builder]
    B --> R[Reviewer]
    R --> V{Verifier gates}
    V -->|pass| D[Verified software]
    V -->|fail| B
    V -.-> T[(JSONL traces)]
    V -.-> E[(Eval scores)]
```

## 🚀 Quick start

```bash
git clone https://github.com/prakash4946/universal-software-factory.git
cd universal-software-factory
PYTHONPATH=src python3 -m usf demo
PYTHONPATH=src python3 -m unittest discover -s tests
```

The demo generates a sample RAG application into a temp folder, runs every
gate against it, and prints a scored report — no API keys, no network.

## 🧪 The harness

`usf verify <path>` runs, in order:

1. **Structure** — README, tests, and entry point present
2. **Compile** — every Python file byte-compiles
3. **Secrets** — no API keys / tokens / private keys in the tree
4. **Guardrails** — PII and prompt-injection patterns flagged
5. **Evals** — bundled eval cases scored against a threshold

Each gate emits a trace event, so a run is replayable and auditable.

## 📈 Built on 2026 trends

Harness engineering, MCP-style tool protocols, verifier-first generation,
evals as regression suites, and OpenTelemetry-style observability — see
[docs/trends-2026.md](docs/trends-2026.md) for the reasoning and sources,
and [docs/architecture.md](docs/architecture.md) for the design.

## 🗺️ Roadmap

- [ ] MCP server exposing factory tools to any agent client
- [ ] Optional LLM builder backend (bring your own key)
- [ ] OpenTelemetry exporter for traces
- [ ] More templates: data pipeline, edge ML, realtime app

## 👤 Author

**prakash4946** — [GitHub](https://github.com/prakash4946) ·
[Hugging Face](https://huggingface.co/prakash4946)

Part of a 36-project ML-to-advanced-AI portfolio. Demos here run locally
with the standard library only; scale-up paths are documented per module.
