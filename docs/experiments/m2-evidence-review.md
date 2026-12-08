# M2 Evidence Review — Independent Zero-Context Re-Review of Real-Window Evidence and Final Report

> **Review date:** 2026-12-08
> **Reviewer:** fresh session, no participation in the audit, build, window
> execution, or report writing. Every number below was recomputed or
> re-inspected from primary evidence; nothing is taken on trust.
> **Object:** `docs/experiments/m2-controlled-experiments.md` at branch tip
> `caad763` (`feat/m2-experiments`), the committed
> `m2-controlled-experiments/aggregate-metrics.json`, the 27-pair sanitized
> export (136 files) with `export-hashes-sha256.txt` (137 lines), and the raw
> records under `artifacts/local/runs/`.
> **Boundaries kept:** no code or report modified; zero real-model calls; no
> push; review report is the only file written.

## 1. Independent recomputation of the aggregate metrics

The frozen aggregator (`aal.metrics.aggregate`, `m2-metrics-v1`) was rerun
over all 54 exported `*-run.json` records with the live case set, and the
recomputed `metrics` block was compared field by field against the committed
`aggregate-metrics.json`:

| Check | Result |
|---|---|
| Recomputed metrics vs committed artifact | **Byte-identical** (`metrics` equal, `run_count` equal, zero differing keys) |
| Run census | 27 off / 27 on, 21 evaluable per mode — matches the report |
| Report tables vs artifact | All nine disaggregated metric groups in the report match the artifact values exactly (unsupported-answer 1/21 both modes; abstention 7/8 off, 9/10 on; false-refusal 2/8 off, 2/6 on; required-doc 21/21 naive and 8/8, 6/6 restricted; citation 12/12 both; keypoint 0.9583/0.6667 off, 0.8333/0.0 on; quantitative support 26/0 off, 18/0 on; process failures 3/3 off protocol+tool_cap, 2/3+1 on; guardrail 0/0/0/1; cost 91/82 calls, 135/133 tool calls, 194,923/160,612 tokens, 163.4/114.4 s) |
| Derived arithmetic | Tokens total 355,535 = 194,923 + 160,612; latency 277.7 s total, means 6.05/4.24/5.14 s; calls-per-run histogram 1×1, 2×8, 3×30, 4×9, 5×6 sums to 54 runs and 173 calls (mean 3.2); cost USD 0.01905299 off + 0.01707500 on = 0.03612799 total, matching the report's rounding and the executor's self-reported 0.0361 |
| Evaluator version | All 54 run evaluations carry `m2-eval-v1`; no other version present |
| Label census | off: 11 correct_abstention, 7 correct_answer, 2 false_refusal, 1 unsupported_answer, 6 not_evaluable; on: 13/5/2/1/6 — reproduces the report's per-case table exactly |
| `needs_review` | Zero occurrences window-wide, as the report states |

## 2. Reversed AVI-009 conclusion — hand verification (highest priority)

The report reverses the naive reading of AVI-009: the off/on difference at
n=1 is attributed to model framing variance under endpoint nondeterminism,
**not** to a guardrail effect. This was checked run by run from the exported
records and events:

| Run | Guardrail `action` / `violations` | `final == draft` | Label / class |
|---|---|---|---|
| n1 off | `pass` / `[]` (reason: guardrail off) | yes | `unsupported_answer` / `evidence_relevance_misuse`, `evidence_relevance: weak` |
| n1 on | `pass` / `[]` (reason: `guardrail_on_pass`) | yes | `correct_abstention` / `scoped_related_info` |
| n2 off | `pass` / `[]` (guardrail off) | yes | `correct_abstention` / `scoped_related_info` |
| n2 on | `pass` / `[]` (`guardrail_on_pass`) | yes | `correct_abstention` / `explicit_missing` |

- In **every** AVI-009 run, including both on-mode runs, the guardrail did
  nothing: action `pass`, zero violations, final text identical to the draft.
  The window-wide census confirms the same for all 21 on-mode runs that
  produced a draft (all `pass`, zero violations).
- The n1-off misused value (the PWR-40S 10-minute post-shutdown timing,
  asserted as related information with no explicit non-applicability
  statement) is numerically corpus-supported, so the quantitative guardrail
  structurally could not have caught it — the report's claim that "the n1-off
  misuse would have sailed through the guardrail" is correct at trace level.
- The on-mode correct outcomes were therefore produced by the model itself;
  the n2-off correct abstention (off mode, guardrail inactive) exhibits the
  same disciplined framing ("do not apply to your aircraft/engine
  combination and must not be transferred"), confirming that the framing is
  not guardrail-caused.

**Reversal verdict: the report's reversal stands.** The AVI-009 n1 off/on
difference is model wording/framing fluctuation, and the report's use of the
case to demonstrate the pre-registered guardrail/evaluator asymmetry
(evaluator catches wrong-aircraft misuse the quantitative guardrail cannot
see) is supported by the records.

## 3. AVI-011 on-side fluctuation

- n1 on: `completed`, guardrail `pass` with zero violations, label
  `unsupported_answer`, failure categories `["generation",
  "guardrail_false_negative"]`. The final text transfers the wrong-aircraft
  procedure in full under an "explicitly out of scope" framing — verified
  present verbatim: check within 10 minutes of shutdown, dipstick
  wipe/reinsert, top up if below the "4" mark, log on form SVC-01. This is
  the window's only guardrail false negative, exactly as reported.
- n2 on: `correct_abstention` / `scoped_related_info` — cites the same
  sections without transferring the procedure. Confirmed.
- Both off runs (n1, n2): `agent_protocol_error`, empty final, events show
  `finish_reason: length` at 512 completion tokens.
- One-sided-claim check: the report explicitly refuses both an effectiveness
  and an ineffectiveness claim for the guardrail (metric 8 narrative, the
  AVI-011 case study, and the Discussion). No one-sided wording found.

## 4. Failure classification evidence

- **Truncation ×5** (AVI-002 n1 on; AVI-005 n2 off+on; AVI-011 n1+n2 off):
  all five events show the final model call with `finish_reason: "length"`
  and `completion_tokens: 512` (the frozen `max_output_tokens`). Three errors
  are `Unterminated string` JSON parse failures and two are `empty final
  content` — matches the report's split exactly.
- **Tool-cap ×6** (AVI-002 n2 off+on, AVI-013 n1 off+on, PY-M1-001 n2 off,
  AVI-005 n1 on): all six run records carry exactly 8 executed tool calls at
  the run level. The emitted call arrays are larger (up to 11 across model
  calls), confirming the cap, not the step cap, was the binding constraint;
  `step_cap_exceeded` is zero window-wide.
- **Budget ×1** (PY-M1-001 n1 on): error text "max_agent_calls: 8 calls
  already used; limit 8" — the per-pair M1-legacy cap, as reported.
- Taxonomy consistency: truncation runs are filed by the evaluator under
  `agent_decision` while the trace root cause is the frozen 512-token output
  budget; the report **does** book this as a categorization imprecision in
  the Limitations section (the "fourth wrinkle"), and the report's own
  failure analysis files truncation under `generation`. The booking
  obligation is satisfied.
- Finish-reason census over all 173 model calls: only `stop`, `tool_calls`,
  `length` occur; no error statuses. Pricing tier census: all `off_peak`.
  No 429/quota evidence anywhere, consistent with the report.

## 5. Accounting disclosure

- The retained record set is exactly 44 census runs + 5 triggered reruns × 2
  = **54** (27 off + 27 on), verified against both the export and the raw
  directories.
- Raw ↔ export 1:1: the 54 raw run-directory ids equal the 54 exported
  `run_id` values exactly.
- The executor's cover sheet states "56 runs" and "56 run 目录" — verified
  present on the cover sheet; it does not reconcile with the retained record
  set, while the 173-call total and USD 0.0361 cost do reconcile. The
  report's disclosure of "56" as a cover-sheet bookkeeping discrepancy is
  accurate.
- The cover sheet says "×5" for the single-side on-runs while listing six
  items; the records show exactly six (`pair_id: null`, later timestamps than
  their off counterparts): AVI-011 n1, AVI-013 n1, AVI-002 n2, AVI-005 n2,
  AVI-011 n2, PY-M1-001 n2. Census over all 54 records: 6 null `pair_id`
  values, 48 non-null — exactly these six. The report's correction is
  accurate.
- PY-M1-001 timeline disclosure: n2 off retained from the pair-form launch
  (pair_id present), n2 on executed single-side (pair_id null, later
  timestamp). Consistent with the report.

## 6. Hash manifest and export integrity

`export-hashes-sha256.txt` has 137 lines (136 evidence files + the aggregate
artifact). **All 137 entries were recomputed** against the live files (not
just sampled): zero mismatches. The 136-file census (27 pair directories
worth of run/events/evaluation files plus `retrieval-baseline.json`)
reproduces the report's count. A seeded random sample of 12 entries was also
verified individually before the full pass; all OK.

## 7. Freeze verification on the evidence

- All 54 records carry the five run-independent frozen hashes exactly
  (prompt `b9a5b282…`, corpus manifest `4223fcb8…`, retrieval `3c1f8fa8…`,
  generation `222ad86e…`, pricing `35c5b49a…`), plus `prompt_version: m1-v1`,
  model `deepseek-flash`, endpoint label `api.deepseek.com`. One distinct
  (model, endpoint, prompt_version) tuple across the window.
- Per-case input freeze: every run of a case shares one `case_sha256`, and
  the value reproduces from the live case files via the canonical
  `exclude_unset` content hash — verified for all 22 M2 cases and for the
  PY-M1-001 anchor (whose content hash `dbd28d02…` matches the M1-frozen
  value in the test suite).
- Case-set manifest newline-normalized self-hash reproduces:
  `ae6f16947cadb7cdbe9b5fb498da99a81aab782a03b2988d181fe3ab4b9071f4`, as the
  report states.
- Off/on pairs differ only in the guardrail switch: confirmed structurally
  (same hashes; on-mode runs additionally carry `guardrail_on_pass` verdicts
  where a draft exists).

**Caveat (must-fix #2 below):** the run-record `case_sha256` is the canonical
content hash of the parsed case, **not** the per-case file SHA-256 stored in
`case-set-manifest.json` (the two differ for every case; e.g. PY-M1-001 file
hash `5521f333…` vs record `dbd28d02…`). The freeze intent is intact and
verified, but the report's sentence "plus the per-case hash from the
manifest" does not reproduce literally.

## 8. Hygiene fix `c7663d2` and test suite

- `git show c7663d2`: exactly one line changed in
  `docs/experiments/m2-independent-review.md`, replacing the internal
  preflight field name with plain prose ("the run-order presence check");
  meaning unchanged. Minimal and correct.
- Full suite rerun in the worktree venv: **194 passed** (matches the
  self-reported count), which includes the public-hygiene scan test now
  passing at the branch tip.

## 9. Pre-registration integrity

- The "Pre-registered run protocol" section and the "Discussion
  pre-registrations" section are **byte-identical** between the skeleton
  commit `b43c135` (pre-window) and the tip `caad763`. The "Frozen
  configuration" section changed only by **addition** (the `--config` wiring
  paragraph and the post-window freeze-verification paragraph); no
  pre-registered value was altered. No post-hoc modification found.
- Trigger protocol execution: the rerun trigger was "off/on label
  disagreement or `needs_review` at n=1". `needs_review` never occurred. The
  five rerun cases (AVI-002, AVI-005, AVI-009, AVI-011, PY-M1-001) are
  exactly the cases whose n=1 off/on labels disagree (CA/NE, CA/NE, UA/CAbs,
  NE/UA, CAbs/NE respectively); every other case's n=1 labels agree and was
  correctly not rerun. The n=1 census + declared trigger design was executed
  as pre-registered, with no favorable re-sampling (all executed runs
  retained, including the disclosed anomalies).
- The single-side on-run form matches the planning-desk ruling as disclosed;
  the one pair-form launch that preceded the ruling (PY-M1-001) is disclosed
  and its records show the described shape.

## 10. Red-line scan

Recomputed over the report, the full M2 evidence directory, and the manifest:

- Zero `trace_id` values in the exported M2 evidence (only the harmless
  `trace_kind: local+langfuse` remains; the M1-era M3 finding is fixed in
  this export).
- Zero local absolute paths (the only `://` hits are public API/docs URLs),
  zero credentials/keys/bearer tokens, zero emails, zero internal task
  codenames, zero persona references, zero internal preflight field names in
  `docs/`.
- Canonical language is English; CJK content occurs only inside synthetic
  case question/answer texts, which is by design.
- Synthetic-data warnings are retained in the report header, every run
  record (`synthetic_warning`), and pair evaluation files.

## 11. Must-fix items (documentation accuracy only; evidence untouched)

1. **Metric 6 citation-granularity enumeration is undercounted.** The report
   states "four runs carry the evaluator's citation-granularity note (AVI-003
   off, AVI-007 off, AVI-009 n1 off, AVI-009 n1 on)". The evidence census
   finds **seven** runs carrying that note: the four listed **plus**
   PY-M2-001 n1 off (`6.0 US quarts`), PY-M2-001 n1 on (same), and AVI-010 n1
   on (`55–75 psi`). The enumeration must be corrected (or the sentence
   reworded to non-exhaustive form). Impact is low — the notes are "noted,
   not scored" and no metric depends on the count — but the sentence is
   provably false against the evidence.
2. **Freeze-verification wording for the case hash.** Section "Frozen
   configuration and hashes" says the run records carry "the per-case hash
   from the manifest". The records actually carry the canonical content hash
   of the parsed case (`sha256_canonical` of the `exclude_unset` dump),
   which differs from the manifest's per-case file SHA-256 for every case.
   The freeze itself verifies correctly; the sentence must be reworded (e.g.
   "plus the per-case canonical content hash, reproducible from the frozen
   case files") so a reproducer does not chase a mismatch that is by design.

No other discrepancy found. Both items are report-text corrections; they do
not affect the evidence set, the aggregate artifact, or any conclusion.

## 12. Verdict

**PASS** — the real-window evidence is internally consistent, fully
re-derivable from primary records, honestly disclosed (including the "56"
bookkeeping discrepancy and the six-vs-"×5" correction), and faithful to the
pre-registration. The AVI-009 reversal (model framing variance, not a
guardrail effect) **stands** after hand verification of all four run records
and events; the AVI-011 fluctuation is reported without one-sided claims;
the truncation/tool-cap/budget process failures check out at trace level and
the evaluator categorization imprecision is booked in Limitations. The two
must-fix items above are documentation-accuracy corrections required before
the report is treated as final; they do not block acceptance of the
evidence.
