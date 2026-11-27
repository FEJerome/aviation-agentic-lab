# Aviation Agentic Lab

Aviation Agentic Lab is an independent Python research project about building **observable, evaluable, and guardrailed agentic systems** for safety-critical, cross-language maintenance question answering.

The project uses a small, explicitly synthetic aviation-maintenance corpus. It is not a maintenance product and must never be used as a source of real aircraft servicing instructions.

## Research question

> When can an agent autonomously plan, retrieve, and answer in a safety-critical domain, and when should deterministic rules intervene? Can traces, golden cases, and controlled experiments demonstrate both the benefits and the costs of those interventions?

The primary comparison is **the same Python agent with guardrails disabled versus enabled**. An existing Java implementation, Aviation Maintenance Assistant (AMA), is a source of experimental assets and historical evidence—not an architectural template. Cross-stack comparison is secondary and must not attribute outcomes to a programming language without adequate controls.

## Design principles

- Prefer a real agent decision loop over a fixed workflow relabelled as an agent.
- Keep tools read-only in the initial vertical slice.
- Make guardrails explicit, independently testable, and switchable.
- Treat retrieval, answer completeness, faithfulness, and abstention as different quality dimensions.
- Preserve raw outputs, negative results, evaluator disagreements, and unresolved failures.
- Add a library only when it solves a stated problem; avoid framework-driven feature accumulation.
- Require the maintainer to run, explain, and challenge the system—not merely receive green tests.

## Documentation map

| Document | Authority |
|---|---|
| [Research contract](docs/research-contract.md) | Research question, audience, deliverables, non-goals, milestones, and acceptance layers |
| [Architecture](docs/architecture.md) | M1 agent loop, tools, data contracts, guardrails, retrieval, observability, and dependency boundaries |
| [Evaluation protocol](docs/evaluation.md) | Data provenance, case definitions, controlled-run protocol, metrics, evidence rules, and negative-result policy |
| [Decision log](docs/decisions.md) | Confirmed technical decisions, rejected alternatives, consequences, and revisit triggers |
| [Project collaboration rules](CLAUDE.md) | Stable rules for implementation, testing, documentation, Git, and public safety |

## Planned deliverables

1. A reproducible Python project with a CLI-first agentic workflow.
2. Langfuse traces and local raw evidence for guardrail-on/off experiments.
3. Evaluation reports with explicit limitations and failure analysis.
4. A five-minute facecam-and-screensharing, unedited technical walkthrough.
5. Sufficient maintainer understanding to explain design trade-offs and failures without reading a generated script.

## Scope and safety

- No production deployment.
- No real or proprietary maintenance manuals.
- No claim that deterministic guardrails are universally superior.
- No complex UI, multi-agent showcase, or Java rewrite as a substitute for the research question.
- No public release, remote push, paid-service registration, or external submission without explicit project-owner approval.

Implementation commands and experiment results will be added only after the corresponding milestones are implemented and verified.
