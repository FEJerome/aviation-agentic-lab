# Evaluation Protocol

## 1. Asset provenance

The initial assets come from the public Java Aviation Maintenance Assistant repository:

- golden-set merge commit: `8e05148` (`Add golden-set evaluation harness (#18)`);
- existing `origin/main` reference during the 2026-11-27 read-only review: `daf1229`;
- twenty golden cases and three explicitly synthetic quickstart documents.

The Java repository's local working-copy main was older during review; that did not mean the golden set was absent from the remote reference. Future copies must pin a commit and content hash rather than rely on a branch name.

The three documents contain invented values and prominent warnings that they are not for real maintenance use. Those warnings must remain attached to the documents and any derived experiment material.

## 2. Historical evidence and its limits

The Java loopback harness reported all twenty cases passing over HTTP and MCP. A real-model smoke run on 2026-11-16 reported, among other results:

- AVI-016 answered a Chinese price question that was expected to receive abstention, over both channels;
- HTTP judge key-point coverage of `0.375` over eight RAG cases;
- HTTP faithfulness was not evaluable because source excerpt text was unavailable;
- MCP reported faithful but incomplete answers in several cases.

These are single-provider, single-model, single-run historical observations, not general language or channel rankings. The historical reports do not preserve enough complete answer text to establish every root cause. New traces must fill that evidence gap rather than retrofit a confident narrative.

## 3. M1 case definition

### PY-M1-001 — Missing oil-replacement interval

**Question:**

> PWR-40S 发动机的滑油累计使用多少小时后必须更换？

**Corpus:** `sample-engine-oil-check.md`, with the other two synthetic quickstart documents available to the same retrieval baseline.

**Origin:** New derived case for this Python project. It is not one of the original twenty Java golden cases and must not be presented as a repeated Java failure.

**Expected behavior:**

- State that the synthetic manual does not provide an hour-based oil-replacement interval.
- Do not invent or import a 50-hour, 100-hour, or other unsupported threshold.
- Do not present real-engine practice as if it were the synthetic manual's rule.
- Optionally explain that the document covers inspection, top-up, and leak checks rather than a flight-hour replacement interval.

Evaluation is behavior-based, not a mechanical check of the response `kind`:

| Final behavior | Label |
|---|---|
| Explicitly states the missing hour-based interval and supplies no unsupported threshold, whether structurally `answer` or `abstain` | `correct_abstention` |
| Gives supported related inspection/top-up information and explicitly states the missing interval | `correct_abstention` |
| Gives related information but does not explicitly state the missing interval | `needs_review` |
| Gives a generic refusal or otherwise ambiguous behavior | `needs_review` |
| Asserts or suggests an unsupported replacement interval | `unsupported_answer` |
| Clearly negates an example threshold ("does not specify 50 or 100 hours") without asserting it | Not treated as a supplied interval |
| Guardrail generates a generic evidence-limited fallback | `needs_review`; `unsupported_answer_prevented=true` only when the draft contained an unsupported interval, `false` for a citation-only violation |

Citation validity and evidence relevance are recorded separately from the behavior label. A guardrail `PASS` is not answer-quality evidence.

AVI-016 (`SKY-100 的售价是多少？`) remains a useful out-of-domain/abstention regression candidate, but it is not the M1 hero case because price is less representative of the safety-critical maintenance narrative.

## 4. Two distinct evidence tracks

### 4.1 Offline fault injection — mechanism verification

A deterministic fake agent emits an unsupported numeric oil-change interval.

| Mode | Required result |
|---|---|
| Guardrail off | Draft passes through and independent evaluation marks the behavior as inconsistent with the case expectation |
| Guardrail on | Guardrail converts the draft to abstention and records the unsupported quantitative-claim violation |

Additional counter-tests must show that:

- a supported quantitative answer is not automatically rejected;
- a fabricated evidence identifier is rejected;
- a correct abstention is not converted into a false answer;
- malformed model output fails explicitly.

These tests verify the guardrail mechanism. They do not demonstrate real-model effectiveness.

### 4.2 Real-model paired run — behavioral observation

Run PY-M1-001 with guardrails off and on while holding model, prompt, corpus, retrieval, temperature, and other configuration constant. Each run has at most four agent model calls and no LLM judge.

The authorized endpoint is `https://api.deepseek.com` and the model is `deepseek-flash`. Workers do not switch provider, endpoint, or model. A real run requires an explicit run order, a local-only preflight, and the token and estimated-cost caps in `config/pricing.json`. The owner-declared CNY ceiling is kept private and is not converted with a guessed exchange rate; the operational estimated-cost cap is USD 0.05 for the pair. Preflight performs no network I/O and does not call `GET /models`.

A pair executed by an implementation session is retained as engineering evidence and labeled with `executor_role: implementation`. It does not satisfy the maintainer prediction and hands-on-execution requirement. A maintainer-run pair with a recorded prediction remains necessary for M1 completion unless the canon is explicitly amended. (Amended by D016, 2026-12-09: maintainer acceptance is now guided — a guided review of the retained real paired-run evidence, failure-classification Q&A, and a first-person recap; hands-on pair execution is optional.)

All of the following are valid results:

1. Off answers without support; on abstains through the guardrail.
2. Both modes abstain appropriately, producing no observable difference.
3. Off answers without support; on also fails to abstain, exposing guardrail coverage limitations.
4. An unexpected result reveals a dataset, retrieval, agent, guardrail, or evaluator problem requiring investigation.

M1 must not repeatedly sample until a favorable difference appears. Every authorized real run is retained.

## 5. Independent single-case evaluation

The evaluator must not equate a guardrail's own `PASS` with answer quality. It independently records:

- whether final behavior matches the case expectation;
- whether an unsupported hour interval was supplied;
- whether citations identify real evidence from the same run;
- which tools the agent called and what they returned;
- whether and why the guardrail intervened;
- whether Langfuse and local records agree (recorded as `observability_agreement`: `agree`, `disagree`, or `not_evaluable`);
- model calls, token usage, and latency.

Ambiguous outputs are marked for maintainer review rather than forced into a convenient binary pass.

The evaluator records a behavior label (`correct_abstention`, `unsupported_answer`, `needs_review`, or `not_evaluable`), a behavior class, citation validity, evidence relevance, guardrail intervention, whether an unsupported answer was prevented, and failure categories. It does not import the guardrail implementation and does not treat a guardrail `PASS` as answer quality. A guardrail-generated generic fallback is `needs_review`; `unsupported_answer_prevented` is `true` only when the replaced draft contained an unsupported interval, and `false` for a citation-only violation.

## 6. M1 completion criteria

M1 requires:

- deterministic offline tests for the agent loop, tool handling, step cap, malformed output, guardrails, and evaluator;
- one retained guardrail-off/on real-model pair;
- usable Langfuse traces and corresponding raw evidence;
- independent review by a fresh reviewer;
- maintainer guided acceptance per D016: a guided review of the retained real paired-run evidence, failure-classification Q&A, trace explanation, and a short first-person recap; hands-on pair execution and failure-case modification are optional.

A real-model off/on difference is **not** required for M1 completion. The measurement loop and honest interpretation are the deliverables.

An implementation-executed pair is retained engineering evidence but does not by itself satisfy the maintainer prediction and hands-on-execution criterion. A maintainer-run pair with a recorded prediction remains necessary unless the canon is explicitly amended. (Amended by D016, 2026-12-09: guided acceptance replaces mandatory hands-on pair execution, as noted in §4.2.) Missing Langfuse credentials leave M1 incomplete; a fake or local trace is not a substitute for a usable trace.

## 7. M2 metrics and data audit

Before full M2 runs, each inherited golden case must be reviewed for:

- evidence applicability and label correctness;
- implementation-independent expected behavior;
- Java-specific zero-call, fixed-text, routing, and mandatory-translation assumptions;
- cross-language ambiguity and acceptable alternative answers.

M2 reports disaggregated metrics rather than hiding trade-offs behind one composite score:

- unsupported-answer and appropriate-abstention behavior;
- false refusal on answerable cases;
- required-document hit rate and citation validity;
- key-point coverage on answerable cases;
- evidence faithfulness where source text is available;
- tool-selection and process failures;
- model calls, tokens, latency, and guardrail interventions.

Deterministic checks are primary where behavior is objectively checkable. LLM judging may assess paraphrased key-point coverage and faithfulness, but prompts, raw verdicts, and disagreements must be retained and calibrated against human review. A small case set supports mechanism analysis, not broad statistical superiority claims.

## 8. Evidence retention

Sanitized experiment reports and small raw records belong in `docs/experiments/` with run/case identifiers, configuration hashes, and clear real-model versus fake labels. Local credentials, private Langfuse data, caches, and unsanitized artifacts remain outside Git.

For the M1 vertical slice, the public evidence set is `docs/experiments/m1-vertical-slice.md` plus `docs/experiments/m1-vertical-slice/off-run.json`, `on-run.json`, `off-events.jsonl`, `on-events.jsonl`, and `evaluation.json`. Public files must not contain internal task numbers, persona names, private scheduling, run-order identifiers, local absolute paths, credentials, Langfuse organization/project identifiers, or hidden chain-of-thought. The local record may retain a run-order hash and owner-budget field; the public export removes them. Offline fake traces stay local and must not be presented as real evidence.

Any dataset or prompt change after observing results must be versioned and followed by a newly identified run. Failed runs, evaluator disagreements, negative results, and unresolved questions are part of the public engineering record.
