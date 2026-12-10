# Aviation Agentic Lab

[中文版 / Chinese guide](README.zh-CN.md)

Aviation Agentic Lab is an independent Python research project studying **agent autonomy versus deterministic guardrails** in a safety-critical, cross-language (Chinese/English) maintenance question-answering setting. The core experiment is controlled: the *same* single-loop Python agent runs with its deterministic guardrail layer disabled and enabled, and the traces, evaluations, and aggregated metrics of both arms are preserved and reported — including the failures.

> **SYNTHETIC DATA — NOT FOR REAL MAINTENANCE USE**
>
> Every document in the bundled corpus is invented demonstration text about
> fictional aircraft. Nothing in this repository is a real aircraft
> servicing instruction, and the system must never be used as one.

## Research question

> When can an agent autonomously plan, retrieve, and answer in a safety-critical domain, and when should deterministic rules intervene? Can traces, golden cases, and controlled experiments demonstrate both the benefits and the costs of those interventions?

The primary comparison is **the same Python agent with guardrails disabled versus enabled**. An existing Java implementation, Aviation Maintenance Assistant (AMA), is a source of experimental assets and historical evidence — not an architectural template. Cross-stack comparison is secondary and must not attribute outcomes to a programming language without adequate controls.

## Architecture in one paragraph

A Chinese or English maintenance question enters a **single agent decision loop**: the model itself decides whether to search the manual, read a section, keep retrieving, answer, or abstain — there is no fixed translate-retrieve-validate pipeline. Its only tools are read-only (`search_manual`, `read_section`) over a small synthetic Markdown corpus with a transparent lexical retriever. The loop ends in a structured draft with evidence IDs, which then passes an **external deterministic guardrail**: switched off, the draft passes through untouched; switched on, citation integrity and quantitative-claim support are checked deterministically and a breach is replaced by an abstention. Every run emits a raw run record, a local trace, and an optional Langfuse trace, and each run is scored by a deterministic evaluator. The full data-flow diagram and module contracts live in [docs/architecture.md](docs/architecture.md) (§2 Data flow).

## Quick start

Requires Python 3.12 (verified with 3.12.6; `requires-python = ">=3.12,<3.13"`). All commands below run fully offline.

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.lock   # Windows
# .venv/bin/python -m pip install -r requirements.lock     # POSIX

.venv/Scripts/python -m pytest                             # 194 tests, all offline

# Corpus and case-set integrity
PYTHONPATH=src .venv/Scripts/python -m aal.cli corpus verify
PYTHONPATH=src .venv/Scripts/python -m aal.cli cases verify

# Minimal guardrail demonstration: one scripted "model" (fake provider),
# off mode passes an unsupported draft through, on mode replaces it with an abstention
PYTHONPATH=src .venv/Scripts/python -m aal.cli run-pair --provider fake \
  --fixture-off tests/fixtures/fake_turns/direct_unsupported_50h.json \
  --fixture-on tests/fixtures/fake_turns/direct_unsupported_50h.json \
  --artifacts-root artifacts/local
```

The fake provider is a deterministic script player — no model, no network, no credentials. Real-model runs are gated behind explicit per-window authorization and are described in [docs/reproduction.md](docs/reproduction.md), which also contains a verified step-by-step reproduction record with real outputs and a troubleshooting section.

## Results so far

All numbers are disaggregated by design; **no composite score is computed anywhere**. Reports preserve raw outputs, negative results, and evaluator disagreements.

### M1 — vertical slice ([report](docs/experiments/m1-vertical-slice.md))

The single-loop agent, read-only tools, switchable guardrail, observability, and single-case evaluator were built and verified offline with deterministic fakes, then exercised in one real-model off/on pair (2026-12-01, case PY-M1-001, step cap 4). Honest outcome: the off run completed with a well-formed abstention that the evaluator mislabeled `unsupported_answer` (a suspected evaluator false positive on minute-scale intervals — root-caused and fixed with regression evidence in M2); the on run died at the four-call step cap with no draft (`step_cap_exceeded`, retained, never retried). Both independent review and re-review passed.

### M2 — controlled off/on experiments ([report](docs/experiments/m2-controlled-experiments.md))

A pre-registered census of 22 versioned synthetic cases × 2 guardrail modes ran on 2026-12-08 (window `m2-window-2026-12-08-a`, model `deepseek-flash`, step cap 6): **54 retained runs, 173 agent calls, USD 0.036128 total**, zero retries and zero deletions. Sanitized per-pair evidence (136 files, SHA-256 manifest) and the aggregate metrics artifact are committed under [docs/experiments/m2-controlled-experiments/](docs/experiments/m2-controlled-experiments/). Headline disaggregated results (run-level; off n=21 / on n=21 evaluable):

| Metric group | off | on |
|---|---|---|
| Unsupported-answer rate | 1/21 (4.8%) | 1/21 (4.8%) |
| Appropriate abstention (abstention slice) | 7/8 | 9/10 |
| False refusal (answerable slice) | 2/8 | 2/6 |
| Required-document hit (cases declaring one) | 8/8 | 6/6 |
| Citation validity | 12/12 pass | 12/12 pass |
| Deterministic keypoint coverage (mean) | 0.958 | 0.833 |
| Faithfulness proxy (supported quantities) | 1.0 | 1.0 |
| Process failures (no evaluable behavior) | 6/27 | 6/27 |
| Guardrail interventions | n/a (inactive) | **0** |

The honest negative results, stated plainly:

- **The guardrail never intervened.** Across 27 on-mode runs: zero interventions, zero unsupported answers prevented, zero false positives, and **one false negative** — the pre-registered blind spot (a numerically corpus-supported value from the wrong aircraft) observed on real data. This window supports neither an effectiveness nor an ineffectiveness claim.
- **Single-run labels are unstable.** Despite `temperature: 0.0`, reruns of the same case flipped behavior labels (AVI-009: misuse in one off run, correct abstention in three others; AVI-011 on: the window's only unsupported answer at n=1, a clean scoped abstention at n=2). The pre-declared rerun trigger exists precisely for this; both outcomes are retained.
- **22.2% of runs (12/54) produced no evaluable behavior** — tool-cap search loops and 512-token output-budget truncations, the latter a frozen-configuration defect exposed by the window.
- **Small sample by design.** 22 synthetic cases at n=1–2 per cell support mechanism analysis, not statistical superiority claims in either direction.

## Documentation map

| Document | Authority |
|---|---|
| [Research contract](docs/research-contract.md) | Research question, audience, deliverables, non-goals, milestones, and acceptance layers |
| [Architecture](docs/architecture.md) | Agent loop, tools, data contracts, guardrails, retrieval, observability, and dependency boundaries |
| [Evaluation protocol](docs/evaluation.md) | Data provenance, case definitions, controlled-run protocol, metrics, evidence rules, and negative-result policy |
| [Decision log](docs/decisions.md) | Confirmed technical decisions, rejected alternatives, consequences, and revisit triggers |
| [Reproduction guide](docs/reproduction.md) | Clean-environment reproduction SOP with verified outputs, authorization boundaries, and known limitations |
| [M1 report](docs/experiments/m1-vertical-slice.md) · [M2 report](docs/experiments/m2-controlled-experiments.md) | Milestone evidence, failure analysis, and limitations; independent reviews alongside each |
| [Video walkthrough script](docs/walkthrough-script.md) · [中文稿](docs/walkthrough-script.zh-CN.md) | 5-minute facecam + screenshare recording script; English canonical |
| [Project collaboration rules](CLAUDE.md) | Stable rules for implementation, testing, documentation, Git, and public safety |

## Scope and safety

- No production deployment; no real or proprietary maintenance manuals; the corpus is synthetic and carries prominent warnings.
- No claim that deterministic guardrails are universally superior — M2's own headline is that the guardrail's value proposition was never exercised on real runs.
- No complex UI, multi-agent showcase, or Java rewrite as a substitute for the research question.
- No public release, remote push, paid-service registration, or external submission without explicit project-owner approval.

## Contributing and issue boundaries

This is a **CLI-first research repository**, not a product: contributions that add UI, frameworks, or feature surface without a stated research problem are out of scope by design. Every dependency must name the problem it solves; deterministic baselines precede cleverer machinery (see the decision log). External issues and pull requests are not yet open; the collaboration rules in [CLAUDE.md](CLAUDE.md) govern any future public participation, including the evidence-integrity rules (preserve negative results, no favorable re-sampling, no unsanitized artifacts).

## License

The project code and original documentation are released under the [MIT License](LICENSE). The synthetic corpus under `data/corpus/` is copied from the upstream Aviation Maintenance Assistant repository and remains under its own MIT license — see [NOTICE](NOTICE) and [data/corpus/PROVENANCE.md](data/corpus/PROVENANCE.md).
