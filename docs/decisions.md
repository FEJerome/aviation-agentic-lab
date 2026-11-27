# Decision Log

This log preserves confirmed decisions, their rationale, rejected alternatives, and revisit triggers. It is append-oriented and does not contain live task scheduling.

## D001 — Research first, cross-stack comparison second

**Date:** 2026-11-27
**Decision:** The main subject is observable, evaluable, guardrailed agentic design in safety-critical maintenance QA. Java/Python comparison is secondary.
**Why:** The desired capability is experimental agent engineering, not translation between frameworks.
**Rejected:** A Python rewrite of Java AMA or an uncontrolled language benchmark.
**Revisit:** Only if a controlled Java comparison can answer a new research question.

## D002 — External post-generation guardrail for M1

**Date:** 2026-11-27
**Decision:** Place the initial deterministic guardrail outside the agent and after draft generation.
**Why:** It keeps the off/on variable clean and makes interventions traceable.
**Trade-off:** It cannot prevent unsafe tool side effects; M1 therefore uses read-only tools only. Automatic repair would conflate interception and repair, so it is excluded.
**Revisit:** Before adding side-effecting tools or comparing internal validation designs.

## D003 — One agent with a small read-only tool set

**Date:** 2026-11-27
**Decision:** Use one decision loop with `search_manual` and `read_section`; let the model decide retrieval, continuation, response, and abstention.
**Why:** This provides genuine autonomy while keeping traces understandable.
**Rejected:** A fixed workflow relabelled as an agent or a multi-agent showcase.
**Revisit:** If the single-agent loop cannot express a demonstrated research need.

## D004 — Transparent retrieval before embeddings

**Date:** 2026-11-27
**Decision:** Start with standard-library lexical retrieval over section-level Markdown records.
**Why:** Retrieval behavior and failures remain inspectable, and dependency growth follows evidence.
**Trade-off:** Cross-language semantic recall may be weak.
**Revisit:** After traces distinguish lexical-recall limitations from agent query-construction failures.

## D005 — Layered evaluation rather than judge-only scoring

**Date:** 2026-11-27
**Decision:** Combine deterministic behavior checks, evidence inspection, optional LLM judging, and human calibration.
**Why:** Retrieval hit, faithfulness, completeness, abstention, and control flow are different properties; no single judge is ground truth.
**Revisit:** Whenever an evaluator disagrees with human review or hides a meaningful failure category.

## D006 — Python guardrail A/B before Java comparison

**Date:** 2026-11-27
**Decision:** Establish paired Python guardrail-off/on evidence before deciding how much Java comparison is valuable.
**Why:** This isolates the main research variable and avoids unfreezing unrelated Java remediation.
**Revisit:** During M2 planning, after the Python measurement loop is credible.

## D007 — M1 uses a maintenance-specific unsupported question

**Date:** 2026-11-27
**Decision:** Replace the original price-case proposal with PY-M1-001, asking for an hour-based PWR-40S oil-replacement interval that the synthetic manual does not specify.
**Why:** A price question is useful for out-of-domain testing but weak as the main safety-critical maintenance example. The oil-interval question naturally tempts unsupported use of maintenance priors.
**Trade-off:** PY-M1-001 is a new derived case, not a repeated historical Java failure. AVI-016 remains an auxiliary regression candidate.
**Revisit:** If case review finds the expected behavior ambiguous or the question operationally unnatural.

## D008 — Narrow, honest M1 guardrail scope

**Date:** 2026-11-27
**Decision:** M1 checks citation integrity and support for quantitative claims only.
**Why:** A limited deterministic mechanism can be tested and explained without pretending to solve general faithfulness.
**Trade-off:** Non-numeric fabrication and semantic misuse of evidence may pass. Unit conversion and calculations may cause false positives.
**Revisit:** After real failures identify which additional rule class would add measurable value.

## D009 — All paired-run outcomes are admissible

**Date:** 2026-11-27
**Decision:** M1 may show guardrail benefit, no difference, or guardrail failure; no favorable sampling is allowed.
**Why:** The research objective is explanatory evidence, not a predetermined demonstration.
**Consequence:** M1 can complete without a real-model off/on difference, provided the mechanism tests, traces, evaluation, and understanding checks pass.

## D010 — Independent repository with public English canonical docs

**Date:** 2026-11-27
**Decision:** Engineering canon lives in `aviation-agentic-lab`; private task orchestration lives in the separate planning system. Public repository documentation uses one canonical language: English.
**Why:** This avoids temporary-document migration, mixed public/private state, and bilingual drift while keeping implementation sessions close to their code and specifications.
**Revisit:** Only if the document map becomes too heavy for a new planning or implementation session to restore accurately.
