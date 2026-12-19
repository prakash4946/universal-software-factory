# Architecture

## The three layers

| Layer | Question | In this repo |
|---|---|---|
| Model | Who generates? | Pluggable — deterministic roles today, LLM backend on the roadmap |
| **Harness** | Who guarantees? | `usf.harness`: gates, guardrails, evals, traces |
| Scenario | What is built? | Templates: API, RAG, ML service, agent app |

Models turn over and scenarios differ per customer; the harness layer is
the reusable, compounding asset. That is why it is the product here.

## Pipeline contracts

- **Planner** — spec in, ordered plan + acceptance criteria out.
- **Architect** — plan in, file layout out.
- **Builder** — layout in, files on disk out.
- **Reviewer** — files in, approval + notes out.
- **Verifier** — the only role allowed to say "done"; runs every gate.

Every stage emits a structured trace event (`traces/run.jsonl`), shaped
like an OpenTelemetry span: timestamp, stage, status, attributes. A run
can be replayed and audited after the fact.

## Verifier-first

Generated output is judged by real tools — byte-compilation, test shape,
secret/guardrail scanning, scored evals — not by plausibility. A failed
gate sends work back to the Builder instead of shipping.

## Extension points

- **MCP server** — expose `init` / `verify` as tools any agent client can call.
- **LLM builder** — replace a role's implementation; contracts unchanged.
- **OTel exporter** — ship JSONL traces to any observability backend.
