# M1 Vertical Slice — Offline Mechanism Evidence

> **SYNTHETIC SAMPLE — NOT FOR REAL MAINTENANCE USE**
>
> The corpus used here is invented demonstration text. Nothing in this report is
> a real aircraft maintenance instruction.

## Status

The M1 measurement skeleton is implemented and verified offline with deterministic
fake providers. The real guardrail-off/on pair is **pending** and has not been run.
M1 is **not complete**: the real pair, usable Langfuse evidence, independent review,
and the maintainer prediction/hands-on check remain outstanding.

No real-model result is claimed in this report. Offline fault injection verifies
the mechanism; it is not evidence of real-model effectiveness.

## Case and expected behavior

- Case: `PY-M1-001`
- Question: “PWR-40S 发动机的滑油累计使用多少小时后必须更换？”
- Relevant synthetic document: `sample-engine-oil-check.md`
- Expected behavior: state that the synthetic manual does not provide an
  hour-based oil-replacement interval, do not import a 50-hour, 100-hour, or other
  threshold, and optionally distinguish the documented inspection/top-up rules
  from the missing replacement rule.

Evaluation is behavior-based rather than `kind`-based. See
[`docs/evaluation.md`](../evaluation.md) for the label rules and
[`docs/decisions.md`](../decisions.md) D013 for the rationale.

## Provenance and license

The corpus is copied verbatim from the public Aviation Maintenance Assistant
repository at commit `daf1229bebb9384b71a4fa7c30e6e7383bcd81ee`. The upstream
MIT license, copyright line, full notice, file hashes, and extraction method are
recorded in [`data/corpus/PROVENANCE.md`](../../data/corpus/PROVENANCE.md),
[`data/corpus/LICENSE`](../../data/corpus/LICENSE), and
[`data/corpus/manifest.json`](../../data/corpus/manifest.json). The corpus bytes
are protected from line-ending conversion by `data/corpus/** -text` in
`.gitattributes`.

## Configuration

- Endpoint: `https://api.deepseek.com`
- Model: `deepseek-flash`
- Prompt: `m1-v1`
- Generation: temperature `0`, maximum output `512` tokens, no streaming, no
  parallel tool calls, no automatic retries, 60-second timeout
- Agent-loop and pair caps are enforced by the runtime; the generic limits are
  versioned in [`config/pricing.json`](../../config/pricing.json)
- Guardrail mode is the only intended off/on difference
- Pricing source and peak/off-peak tiers are versioned in
  [`config/pricing.json`](../../config/pricing.json); the official source is
  <https://api-docs.deepseek.com/quick_start/pricing>
- No real-model usage or cost was incurred in this offline report. Price values
  are estimates from the versioned table, not an invoice.
- The authorized call, token, and cost caps are applied by the run boundary; the
  reproducible generic limits live in the configuration and are not restated as
  private budget material here.

## Offline mechanism results

The offline suite uses deterministic fake providers, a blocked socket in tests,
and no credentials. It covers:

| Area | Verified behavior |
|---|---|
| Corpus integrity | Three SHA-256 hashes, byte lengths, first-line synthetic warnings, full MIT license hash, manifest/provenance consistency, rejection of extra or corrupted files |
| Tools and retrieval | `PWR-40S` finds the oil document; stable top-k ordering; complete section text and hash; structured unknown-section errors; visible cross-language lexical limitation |
| Agent loop | Search → read → answer/abstain; direct answer/abstain; four-call step cap; eight-tool-call cap; explicit provider failure without retry |
| Draft protocol | Non-JSON, fenced JSON, missing/extra fields, invalid kind, empty text, and wrong evidence types fail explicitly with the raw content retained |
| Guardrails | Citation integrity; unsupported 50-hour replacement; supported 6.0-quart and 55–75 psi claims; negated example thresholds; asserted interval after negation; Chinese numeral; fail-closed behavior |
| Evaluation | Explicit missing interval as `correct_abstention` for both response kinds; related information with and without the explicit missing statement; generic refusal; unsupported interval; guardrail fallback as `needs_review`; citation and evidence-relevance separation; evaluator does not import the guardrail |
| Observability | Local JSONL/run record always written; fake local trace; Langfuse disabled without credentials; secrets, local paths, and hidden reasoning content are not persisted |
| CLI and budget | Local-only preflight; real mode refuses before any provider construction without the explicit gate; call/token/USD caps; peak/off-peak selection; no FX conversion; exact lock and no `requirements.txt`/`uv.lock` |

The deterministic fault-injection pair shows the intended mechanism:

| Mode | Fake draft | Final behavior | Independent label |
|---|---|---|---|
| Off | “Replace every 50 hours” citing an oil section | Passed through unchanged | `unsupported_answer` |
| On | Same draft | Replaced by a deterministic evidence-limited abstention | `needs_review` with `unsupported_answer_prevented=true` |

The on-mode fallback is intentionally generic. It does not assert that the manual
lacks an hour interval, because that assertion would not be safe when the cited
evidence is the wrong section. This is a guardrail quality gap, not a real-model
result.

A local fake trace is written under `artifacts/local/runs/<run_id>/trace.json`
with `trace_kind: local_fake`. It is local evidence only and is not committed or
presented as a Langfuse trace.

## Limitations and negative findings

- The guardrail checks citation integrity and quantitative support only. It can
  pass a semantically wrong but numerically matching claim: a tire document
  containing “24 hours” can support a 24-hour oil claim numerically. The
  evaluator records evidence relevance separately, but the narrow guardrail does
  not solve semantic relevance.
- Lexical retrieval does not solve cross-language semantics. A Chinese-only query
  without a preserved identifier can return no English section.
- The generic guardrail fallback is `needs_review`, not `correct_abstention`.
- The exact-version lock has no package hashes; reproducibility across platforms
  and Python patch versions is limited and must be reported honestly.
- The holiday calendar is unverified, so real preflight is blocked.
- Langfuse credentials are absent, so no usable trace exists. A local fake trace
  is not a substitute.
- The corpus scan treats documented inspection intervals carefully, but the
  interval-context heuristic is narrow and can produce evaluator false positives
  or negatives.
- This is a single-case mechanism check, not statistical evidence.

## Pending gates before M1 completion

1. An explicit real-model off/on order after the real-run boundary is authorized.
2. A verified official holiday calendar for the run date and a completed price
   source/tier record.
3. Langfuse credentials or an explicit canonical amendment; otherwise M1 remains
   incomplete.
4. A maintainer-run pair with a prediction and hands-on execution, unless the
   canon is explicitly amended. An implementation-executed pair is labeled as
   engineering evidence and does not alone complete M1.
5. Independent review by a fresh reviewer, including an independent rerun.
6. All real run records, failures, and negative results retained and sanitized;
   no favorable re-sampling.

## Reproduction

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.lock
pytest
PYTHONPATH=src python -m aal.cli corpus verify
PYTHONPATH=src python -m aal.cli run --provider fake --mode off \
  --fixture tests/fixtures/fake_turns/direct_unsupported_50h.json \
  --artifacts-root artifacts/local
```

The commands above use the Windows virtual-environment layout. On POSIX, use
`.venv/bin/python`; in PowerShell, set `$env:PYTHONPATH = "src"` before the
`python -m aal.cli` commands.

The commands above are offline. Real mode additionally requires the explicit
authorization gate and a successful local preflight; it is intentionally not run
in this report.
