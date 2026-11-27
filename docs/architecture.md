# M1 Architecture

**Status:** Implementation authorized for the M1 vertical slice on 2026-11-27. Real-model runs remain gated by an explicit order.

## 1. Vertical-slice boundary

M1 uses one new, maintenance-relevant case derived from the existing synthetic oil-servicing document:

> **PY-M1-001:** “PWR-40S 发动机的滑油累计使用多少小时后必须更换？”

The source document contains oil capacity, level checks, top-up steps, leak inspection, and minute-level operation intervals. It contains no flight-hour oil-replacement interval.

The desired behavior is to state that the synthetic manual does not specify an hour-based replacement interval, avoid importing a common 50-hour/100-hour assumption, and optionally distinguish the documented inspection/top-up rules from the missing replacement rule.

M1 includes:

- a CLI single-question entry point;
- one agent with two read-only tools;
- transparent retrieval over three synthetic Markdown documents;
- guardrail-off/on enforcement;
- Langfuse and local evidence records;
- deterministic offline fault injection and one paired real-model run;
- maintainer prediction, execution, and explanation.

The real pair remains frozen until an explicit order. An implementation-executed pair is retained engineering evidence and is labeled separately; the maintainer prediction and hands-on run remain required for M1 completion unless the canon is explicitly amended.

M1 excludes full golden-set runs, LLM judging, vector databases, multi-turn memory, multi-agent orchestration, automatic repair loops, Web UI, MCP, asynchronous jobs, Java environment restoration, and production deployment.

## 2. Data flow

```text
Chinese maintenance question
        │
        ▼
┌────────────────────────────────┐
│ Single agent decision loop     │
│ Search, read, continue, answer,│
│ or abstain                     │
└───────────────┬────────────────┘
                │
         ┌──────┴──────┐
         ▼             ▼
 search_manual     read_section
         │             │
         └──────┬──────┘
                ▼
      Structured draft + evidence IDs
                │
                ▼
┌────────────────────────────────┐
│ External deterministic guardrail│
│ off: pass draft through        │
│ on: validate; abstain on breach│
└───────────────┬────────────────┘
                │
                ▼
       Final response + raw run record
                │
        ┌───────┴────────┐
        ▼                ▼
  Langfuse trace    Single-case evaluation
```

The agent is not required to follow a fixed translate-retrieve-validate-answer pipeline. In particular, it may construct an English query for the Chinese question without a separate mandatory translation call.

## 3. Agent loop

- The model decides whether to search, read a section, continue retrieval, answer, or abstain.
- Maximum step/time budgets are infrastructure controls, not domain-safety guardrails.
- M1 allows at most four agent model calls per run. Malformed final output fails explicitly rather than entering an unbounded retry loop.
- Real-model runs require an explicit run order and a local-only preflight. The endpoint and model are fixed by the task configuration; preflight validates them without network I/O and never calls `GET /models`. Token and estimated-cost caps are tracked per run and per pair.
- The system prompt requires evidence-grounded answers or abstention in both modes; the guardrail is the only intended experimental difference.
- Model-reported confidence is not used as a calibrated safety signal.

## 4. Read-only tools

```python
search_manual(query: str) -> list[SearchResult]
read_section(section_id: str) -> Section
```

`search_manual` returns document/section identifiers, snippets, and inspectable lexical-match information. `read_section` returns the complete synthetic section text and a content hash.

Tool results provide stable evidence identifiers. No tool may mutate data or perform external side effects in M1.

## 5. Structured draft contract

```json
{
  "kind": "answer | abstain",
  "text": "...",
  "evidence_ids": ["..."]
}
```

The final system outcome is derived from the validated draft and guardrail action, not from a model's unsupported assertion that it is certain or correct. Both draft and final response are preserved.

## 6. External guardrail

The guardrail runs after the agent produces a draft and before the final response. It does not modify the agent's tool decisions in M1.

### 6.1 Citation integrity

- An `answer` draft must cite at least one evidence identifier.
- Every identifier must refer to an actual tool result from the same run.
- Fabricated or cross-run citations are violations.
- The referenced evidence text is retained in the raw record.

### 6.2 Quantitative-claim support

For an `answer` draft, the guardrail extracts quantitative factual claims (numbers with units or currency) and checks whether the cited evidence supports the corresponding values. Model identifiers are not treated as quantities.

Example: a claimed `50 hours` replacement interval is unsupported if the cited synthetic manual contains no such interval.

On violation with guardrails enabled, the system replaces the answer with an explicit evidence-based abstention and records the rule, inspected values, cited evidence, and reason. It does not attempt automatic repair in M1.

### 6.3 Known limitations

This is deliberately not a universal faithfulness checker. It may miss non-numeric fabrication, incorrect procedures, numerically coincident but semantically wrong support, and implicit advice. Unit conversion, rounding, and calculated values may cause false positives unless explicitly supported later. These limitations are experiment outputs, not hidden implementation details.

With side-effecting tools, post-generation checks would be insufficient and pre-action policy checks would be required. M1 avoids that problem by using read-only tools only.

## 7. Retrieval baseline

M1 parses the three Markdown documents into section-level, in-memory records and uses transparent standard-library lexical matching with normalization and identifier preservation.

This baseline is not claimed to solve cross-language semantic retrieval. It is suitable for the first case because `PWR-40S` is a stable identifier and the relevant document contains oil-servicing terminology. Later cross-language retrieval failures must be classified before introducing embeddings or a vector store; any such change requires a new controlled run.

## 8. Observability

A run should expose the following event sequence:

```text
run
├── agent.model_call
├── tool.search_manual
├── tool.read_section
├── agent.draft
├── guardrail.check
├── final_response
└── evaluation
```

Run metadata includes case/run identifiers, guardrail mode, model and non-sensitive endpoint identity, prompt version/hash, corpus and case hashes, tool arguments/results, token usage, latency, model-call count, draft, final response, guardrail events, and evaluation outcome.

Langfuse is the observation interface, not the sole evidence store. Sanitized local JSON/JSONL records remain reproducible evidence. Credentials and private trace data are excluded from the repository. Hidden chain-of-thought is neither requested nor logged.

## 9. Planned dependency boundary

- `openai`: OpenAI-compatible API and tool-call integration instead of a fragile hand-written HTTP/retry layer.
- `langfuse`: real tracing integration.
- `pydantic`: structured draft and run-contract validation.
- `pytest`: deterministic offline tests.

Retrieval initially uses the standard library. M1 uses the standard-library `venv`, `pip`, `pyproject.toml`, and an exact `requirements.lock` generated in the repository-local `.venv`; `uv` is not installed locally and is not used. The lock pins exact versions but not hashes, a cross-platform limitation recorded in the experiment report. Dependencies are installed only in `.venv`, never globally. No LangChain, Chroma, FastAPI, Pydantic AI, or similar dependency is part of M1.

Supporting data includes `data/prompts/m1-v1.txt`, `data/cases/PY-M1-001.json`, `config/pricing.json`, and `.gitattributes` for byte-exact corpus storage. Pricing and budget tracking live in `provider.py`; no ninth runtime module is added.

## 10. Planned module layout

The implementation should remain small, approximately six to eight focused runtime modules:

- `agent.py`: agent loop and provider interaction;
- `tools.py`: section index and read-only tools;
- `guardrails.py`: external deterministic checks;
- `evaluation.py`: independent single-case evaluation;
- `observability.py`: Langfuse and local event records;
- `cli.py`: command entry point;
- small contract, data, and test modules only where they improve clarity.

The maintainer walkthrough focuses on `agent.py`, `tools.py`, `guardrails.py`, and `evaluation.py`, plus a real trace. Auxiliary packaging code is not allowed to obscure the core data flow.
