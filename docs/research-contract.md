# Research Contract

**Status:** M0 confirmed on 2026-11-27. Later milestones require separate approval.

## 1. Primary research question

> In safety-critical, cross-language aviation-maintenance question answering, when may an agent autonomously plan and answer, and when must deterministic rules intervene? Can traces, golden cases, and controlled experiments demonstrate the effectiveness, failure modes, and costs of those interventions?

The project does not assume that guardrails are always beneficial. A guardrail may prevent unsupported answers, but it may also cause excessive abstention, conceal retrieval failures, add latency, or replace one failure mode with another.

### Secondary questions

1. How do guardrails affect unsupported answers, appropriate abstention, false refusal, evidence validity, and key-point coverage?
2. Does a guardrail correct model reasoning, or merely compensate for retrieval, prompt, or data problems?
3. Can traces explain why a run succeeded or failed rather than merely list API calls?
4. Which constraints arise from the safety-critical problem, and which arise from a particular Java/Spring implementation path?

## 2. Main narrative and secondary cross-stack narrative

The main narrative is the design and verification of an observable, evaluable, guardrailed agentic system. Java/Python comparison is supporting context, not the main deliverable.

The existing Java Aviation Maintenance Assistant (AMA) supplies:

- the same safety-critical, cross-language problem setting;
- explicitly synthetic documents;
- golden-case and schema candidates;
- evaluation-method ideas;
- historical failures and deterministic-rule hypotheses.

It does not supply mandatory answers for:

- agent step decomposition;
- tool and state modeling;
- internal versus external validation;
- synchronous/asynchronous boundaries;
- type and error contracts;
- retrieval/tool/generation composition;
- the role of observability and evaluation in development.

A Java/Python result difference must not be attributed to the language unless model, prompts, retrieval, corpus, configuration, and evaluation conditions are sufficiently controlled.

## 3. Audience

1. Engineers evaluating Python and agentic-system design ability.
2. Open-source engineers building observable and evaluable vertical agents.
3. Readers and viewers interested in RAG, guardrails, and evaluation.
4. The maintainer, who must be able to defend the work under questioning.

## 4. Deliverables

### 4.1 Reproducible Python project

- Pure Python with an explicit LLM API integration.
- A genuine single-agent decision loop and read-only tools.
- Switchable deterministic guardrails.
- Versioned synthetic corpus, case data, configuration, and reproduction commands.
- CLI or lightweight interface; no UI-heavy substitute for the research.

### 4.2 Observability and evaluation evidence

- Langfuse traces for key agent and guardrail events.
- Local raw records linked to trace and run identifiers.
- Paired guardrail-off/on experiments.
- Aggregate metrics, raw outputs, failure categories, and representative traces.
- Negative results, invalid experiments, evaluator limitations, and known limitations.

### 4.3 Five-minute technical walkthrough

- Facecam plus screensharing, unedited.
- Architecture context and key code.
- Agent observation and quality assessment.
- A real failure and its analysis.
- Lessons learned and unresolved questions.

### 4.4 Maintainer mastery

The maintainer must be able to draw the data flow, locate key code, run the guardrail switch, predict and interpret outputs, analyze failures, and explain evaluator blind spots without reading a generated script.

## 5. Non-goals

- Translating or rewriting Java AMA in Python.
- Completing Java AMA quality remediation or automatically resuming its frozen work.
- Building a production maintenance decision system.
- Using real, proprietary, or unsafe maintenance documents.
- Maximizing UI complexity, agent count, deployment features, or dependency count.
- Treating an LLM judge as unquestionable ground truth.
- Cherry-picking favorable stochastic outputs or fabricating traces and results.
- Making uncontrolled claims that one programming language is superior for agentic systems.

## 6. Milestones

### M0 — Research contract

Confirm the research question, audience, deliverables, non-goals, main narrative, participation model, and acceptance layers.

**M0 is complete.** Its durable decisions are recorded here and in `docs/decisions.md`.

### M1 — Python agentic vertical slice

Run one maintenance-relevant case through:

`input → agent decisions → read-only tools → draft → switchable guardrail → final response → Langfuse trace → single-case evaluation`

M1 proves the research and measurement skeleton. It does not attempt full-corpus quality claims.

### M2 — Controlled experiments

- Audit and adapt the golden cases to implementation-independent expected behavior.
- Run the approved case set with guardrails off and on.
- Analyze traces, failures, metrics, cost, and latency.
- Decide whether a minimal Java comparison would answer a new question.

### M3 — Open-source and video delivery

- README, architecture, reproduction, evaluation report, and known limitations.
- Public-safety and secret review.
- Five-minute walkthrough and genuine technical Q&A preparation.
- Separate approval for publication and external use.

No milestone automatically authorizes the next one.

## 7. Four acceptance layers

| Layer | Acceptance requirements |
|---|---|
| Engineering | Clean-environment reproduction; justified dependencies; offline tests separated from real-model runs; guardrail switch changes only guardrail enforcement; traces and raw outputs are correlated; failures are not silently green; no credentials in the repository or public traces |
| Research | Metrics and expectations precede full runs; paired conditions; stochastic effects acknowledged; raw failures and judge disagreements preserved; false refusals and costs reported alongside benefits; no broad claims from a tiny sample |
| Public | Clear architecture, reproduction steps, synthetic-data notice, evaluation report, safety limitations, and license decision before publication; no private orchestration, credentials, internal personas, or personal application strategy |
| Understanding | Maintainer predicts behavior, reviews retained real paired-run evidence in a guided trace walkthrough, answers failure-classification questions and explains counterexamples, and completes the walkthrough without relying on a generated script; hands-on pair execution and failure-case modification are optional (D016) |

## 8. Maintainer participation model

The maintainer owns the research question, product boundaries, key architectural trade-offs, core-code walkthroughs, key experiment runs, predictions, failure analysis, and final narrative.

The planning role challenges design intuition, presents alternatives and costs, organizes research/implementation/review/evidence, and tests understanding rather than reporting only green tests.

Each milestone includes a short understanding check:

1. Explain the data flow through a small set of key files.
2. Review a retained run through a guided trace walkthrough; running the system or changing a switch/failure case is optional (D016).
3. Predict behavior and answer failure-classification questions during the guided review of the retained output and trace.
4. Explain why the design exists and what happens without it.
5. Leave a short first-person recap for the eventual walkthrough.

Supporting material must remain concise; documentation volume is not evidence of understanding.
