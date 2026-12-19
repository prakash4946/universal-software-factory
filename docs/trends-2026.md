# 2026 trends this factory is built on

Researched December 2026. Each trend maps to a concrete mechanism in
this repo — not a keyword in the README.

1. **Harness engineering** — demos are easy, production is hard; the
   layer between model and scenario (context, tools, evals,
   observability) decides what ships.
   → The whole `usf.harness` package.
   Source: [The Next Stop for Agentic AI: Harness Engineering](https://turbo998.github.io/articles/harness-engineering.en.html)

2. **Verifier-first generation** — judge generated artifacts with real
   tools (compile, validate, execute), not plausibility.
   → Compile/structure/secrets/guardrail/eval gates before "done".
   Source: [Daily Systems Trends Report — August 29, 2026](https://blog.punkslack.com/daily-systems-trends-report-august-29-2026/)

3. **Protocol convergence (MCP / A2A)** — agent tool access is
   standardizing on shared protocols under common oversight.
   → Roadmap: expose factory tools over MCP; roles already have
   protocol-shaped contracts.
   Source: [Daily Systems Trends Report — December 12, 2026](https://blog.punkslack.com/daily-systems-trends-report-december-12-2026/)

4. **Observability as connective tissue** — tracing, evaluation and
   guardrails consolidating around OpenTelemetry GenAI conventions.
   → JSONL traces per stage/gate, OTel-shaped, exporter on the roadmap.
   Source: [Daily Systems Trends Report — August 29, 2026](https://blog.punkslack.com/daily-systems-trends-report-august-29-2026/)

5. **Evals as regression suites** — automated eval sets run on every
   change, with thresholds that block release.
   → `evals/cases.json` + scored eval gate in CI.
