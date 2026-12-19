# Advanced agentic coding

The coding-agent loop in `src/usf/coding_agent.py` is built around the
question that separates production agents from demos: **what stops it
shipping broken code?**

```mermaid
flowchart LR
    T[Task] --> C[Context assembly<br/>ranked, budgeted]
    C --> A[Act via allow-listed tools]
    A --> V{Verifier gates}
    V -->|fail + feedback| R[Self-repair]
    R --> V
    V -->|pass| M[Multi-role critique<br/>reviewer · security · verifier]
```

## Mechanisms

- **Context engineering** — files are ranked by relevance to the task
  and fitted into an explicit character budget, instead of dumping a
  whole repo into a prompt.
- **Tool allow-list (MCP-style)** — the agent can only call registered,
  described tools; anything else is blocked and traced.
- **Verifier-first loop** — compile, structure, secrets, guardrails and
  eval gates decide "done", never the generator's confidence.
- **Self-repair** — gate failures become repair actions (missing
  README/tests are created), then the project is re-verified, with a
  bounded number of attempts.
- **Multi-role critique** — reviewer (documentation), security
  (secrets/guardrails) and verifier (gate pass rate) score
  independently, so one weak dimension cannot hide behind another.
- **Observability** — every tool call, gate and repair emits a
  structured trace event; a run is replayable.

## Honest scope

The loop runs deterministically with the standard library — no API key
needed to see it work or to run its tests. An LLM backend can replace
the generator/repair strategies behind the same contracts; the
guarantees (allow-list, budgets, gates, traces) do not change.
