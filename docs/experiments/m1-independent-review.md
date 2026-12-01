# M1 Independent Review — Offline Vertical Slice

**Reviewer role:** independent, zero-context reviewer
**Review object:** `feat/m1-vertical-slice` at `b7851c8` (baseline `ec1ca1c`)
**Review date:** 2026-11-27
**Verdict: BLOCKED**

This review was performed in a separate session from the implementation. I did not
modify implementation code, tests, data, or configuration. I did not run a
business real-model call. The only additional execution of the system was a synthetic Langfuse
app-connectivity check, explicitly marked as a test and not presented as a model
trace. I also fetched public reference pages for the pricing table and the pinned
upstream corpus; these are read-only verification. No local commit, push, merge, branch, worktree, or
sub-agent was created.

The corpus is synthetic and is not suitable for real maintenance use.

## 1. Independent reruns

All commands were run from the review worktree with its local virtual environment
(Python 3.12.6).

| Check | Result |
|---|---|
| `pytest -q` | **95 passed in 1.78s**; no skips, xfails, or real-marked tests |
| Test distribution | agent loop 8, CLI/budget 17, corpus 7, evaluation 15, guardrails 14, observability 11, protocol 10, public hygiene 5, tools 8 |
| `compileall -q src tests` | OK |
| `aal.cli corpus verify` | exit 0; 3 documents, 22 sections; manifest hash `4223fcb80927172620fcab81ed48152637bdfc8510676cf526b24f0d6d9120ad`; licence SHA-256 `1317b24b6faaaaf94a8c2c306eb190ea2ff88d529320ad160e213c592452bf06` |
| Corpus raw bytes | oil 2573 B `b6e0e78f4813fc41a01ca5a10c8ba9c901ec619d08c35f5826c35cdd70e276e0`; daily 2350 B `05326d4b62600f932f52937737812229063a35d13e47108fdb71207820575f2b`; tire 2770 B `fec3870363934774323be33b41169bed0275390b454548fe74559c36c4615ec3`; licence 1065 B `1317b24b6faaaaf94a8c2c306eb190ea2ff88d529320ad160e213c592452bf06` |
| Upstream comparison | The three documents and `LICENSE` fetched from the pinned public commit `daf1229bebb9384b71a4fa7c30e6e7383bcd81ee` returned HTTP 200 with identical byte lengths and SHA-256 values |
| Line-ending protection | `.gitattributes` sets `data/corpus/** -text`; `git check-attr` reports `text: unset`; `core.autocrlf=true` is present, so this rule is necessary |
| Independent fake pair | off label `unsupported_answer`; on label `needs_review` / `guardrail_evidence_abstention` with `unsupported_answer_prevented=true`; off/on configuration hashes identical |
| Configuration hashes | prompt `b9a5b282...`; corpus `4223fcb8...`; case `dbd28d02...`; retrieval `3c1f8fa8...`; generation `a4df742e...`; pricing `48c80d06...` |
| Real preflight | exit 2; `holiday_calendar_verified=False`; `pricing_tier_resolvable=False` (`holiday_calendar_unverified`) |
| Real run attempt | exit 2; no run directory or model call was created |
| Langfuse app connectivity | the four environment variables are set in the Windows user environment; a synthetic sink check returned `status=ok`, created a trace, and made no model call. Trace identifier withheld. |

The delivered local fake pair under `artifacts/local/public_fake_final/` has the
same labels and configuration hashes. Its file SHA-256 values are local and
UUID/timestamp-dependent: evaluation `c0e19479...`, off-events `0919d4fe...`,
off-run `c75ff2e1...`, on-events `b1f57ed8...`, on-run `91f0d019...`. These files
are ignored by Git and no committed hash manifest exists.

## 2. Findings by severity

### High

**H1. Hyphenated unit forms bypass the quantitative guardrail and the evaluator.**
`src/aal/guardrails.py:42-47` and `src/aal/evaluation.py:24-29` require optional
whitespace between a number and its unit, so `50-hour` and `100-hour` are not
recognised. Reproduction in guardrail-on mode with a cited oil section:

> “The manual does not specify a 50-hour interval; it recommends a 100-hour interval.”

The guardrail returns `pass`, the final response is released unchanged, and the
evaluator returns `correct_abstention` with `unsupported_interval_values=[]`.
This contradicts the declared case expectation (“Do not invent or import a
50-hour, 100-hour, or other unsupported threshold”, `docs/evaluation.md:41`) and
the behaviour table (`docs/evaluation.md:55`). The exact hyphenated forms named in
the case definition are the ones that are invisible. This is a core mechanism
defect, not only a documented limitation.

**H2. Bare negation is unreachable and causes false interventions.**
`src/aal/guardrails.py:167-172` and `src/aal/evaluation.py:164-168` strip the
prefix before testing `\s+$`, so the intended “not 50 hours” / “no 50 hours” /
“without 50 hours” fallback can never match. Reproduction:

> “The interval is not 50 hours; the manual does not state one.”

The guardrail returns `replace_abstain` with reason “quantitative claim is not
supported … 50 hours”; the evaluator returns `needs_review` with
`unsupported_answer_prevented=true`. A correct negative statement is therefore
converted into a fallback and the prevention flag is misleading. The docstring at
`src/aal/guardrails.py:171` states the intended behaviour. The same defect exists
in the evaluator.

Related residual gap: the broad `does\s+not` meta-negation also treats “does not
exceed 50 hours” as negated, although that phrase asserts an upper bound. A
regression test should decide the intended semantics for limit-shaped negatives.

**H3. Real-run local traces are always labelled `local_fake`.**
`src/aal/observability.py:233` hard-codes `"trace_kind": "local_fake"` in
`build_local_trace`, and `src/aal/cli.py:313` writes that trace for every run.
For a real run, `run.json` can say `local+langfuse` or `local` while `trace.json`
still says `local_fake`. This breaks the required real-versus-fake evidence
distinction and would mislabel the maintainer’s real trace. The function needs the
actual run kind (or the run record) as input, with a regression test.

**H4. A tracked public test file publishes internal persona tokens.**
`tests/test_public_hygiene.py:9` hard-codes internal persona names in the
forbidden-pattern list. The test’s own scan scope (`tests/test_public_hygiene.py:34-43`)
covers only `docs/experiments`, `data`, and `config`, so it does not flag its own
file. This violates the project’s public-hygiene rule and the current review
instruction. The names must be removed from the public test (for example, use a
private local token list or generic patterns), and the scan should cover the
intended public tree.

### Medium

**M1. The evaluator does not record Langfuse/local agreement.**
`docs/evaluation.md:107` requires the evaluator to record “whether Langfuse and
local records agree”. `EvaluationResult` (`src/aal/contracts.py:442-463`) has no
such field, and `evaluate_run` (`src/aal/evaluation.py:252-431`) never compares
the Langfuse status, trace identifier, or event evidence with the local record.
The run record carries `langfuse_status`, but the evaluation report does not. Add
the check or amend the canonical document before the real pair.

**M2. `run.end` is emitted before the Langfuse sink is closed.**
`src/aal/cli.py:289-300` emits `run.end` with the pre-close Langfuse status, then
`src/aal/cli.py:302-310` closes the sink and updates the run record. A flush or
shutdown failure is therefore absent from the `run.end` event and the local trace,
while `run.json` records the later error. This can make the event/local records
disagree in exactly the case the evaluator is supposed to detect. Close or
finalise the sink before emitting the terminal event, or emit a final status
event after close.

**M3. Public export does not remove `trace_id`.**
`src/aal/observability.py:266-286` strips several private keys but not
`trace_id`; `RunRecord.trace_id` (`src/aal/contracts.py:494`) and the `run.end`
payload (`src/aal/cli.py:298`) carry it. The current fake evidence has `trace_id:
null`, so no value leaks today, but the real pair would export a Langfuse trace
identifier. `docs/architecture.md:146` says private trace data is excluded from
the repository. Strip or replace the identifier in the public export and add a
non-null test.

**M4. Absolute-path redaction is narrower than the report claim.**
`src/aal/contracts.py:88-105` redacts user-home paths only. An error containing a
project path outside the user home would survive into `run.error` or an event.
`docs/experiments/m1-vertical-slice.md:75` claims local paths are not persisted;
the tests cover only a user-home path (`tests/test_observability.py:83,102`).
Broaden the redaction or keep paths out of persisted errors, and test a non-home
absolute path.

**M5. `parallel_tool_calls: false` is claimed but not enforced.**
`src/aal/contracts.py:549-557` includes `parallel_tool_calls: false` in the
generation-configuration hash, and the experiment report says “no parallel tool
calls”, but `src/aal/provider.py:238-247` does not send that parameter. The agent
does process multiple tool calls from one response sequentially
(`src/aal/agent.py:264-307`). Either enforce the parameter, or remove the claim
from the hash and report and describe the actual sequential handling.

**M6. Holiday calendar is unverified, as intended, but the UTC mapping needs care.**
`config/pricing.json:28-30` has an empty `holiday_dates_utc` and
`holiday_calendar_verified: false`; `src/aal/provider.py:505-513` and
`src/aal/contracts.py:351-372` correctly block real preflight. This is a
pre-real-run task, not a code defect in the current gate. The official 2026 dates
are 1/1-3, 2/15-23, 4/4-6, 5/1-5, 6/19-21, 9/25-27, and 10/1-7 (State Council
General Office notice 2025 No. 7,
https://www.gov.cn/zhengce/content/202511/content_7047090.htm). 2026-11-27 is a
Friday and not a holiday or make-up day. Caution: `tier_for` compares
`utc.date()` with `holiday_dates_utc`; a Chinese holiday is a Beijing calendar
day spanning two UTC dates. Do not paste Beijing dates directly. Use a
timezone-aware Beijing calendar or expand each holiday to the UTC dates that
cover the Beijing day, and record the mapping and source.

### Low

**L1. The public evidence directory is absent and its test passes vacuously.**
`docs/evaluation.md:153` defines the public evidence set under
`docs/experiments/m1-vertical-slice/`; only the report is tracked, and
`tests/test_public_hygiene.py:46-50` globs a missing directory and passes. The
absence is expected while the real pair is pending, but the test gives false
assurance. After the real pair, commit the five sanitized files and require them
(or mark the check explicitly pending).

**L2. The report’s Langfuse-credential statement is environment-specific.**
`docs/experiments/m1-vertical-slice.md:107` says credentials are absent. The
Windows user environment has all four Langfuse variables set, and the synthetic
connectivity check succeeded. The implementation shell did not inherit them.
Reword the limitation to “not available to the implementation shell” and record
the independent connectivity check; do not present the synthetic check as a
model trace.

**L3. The fallback/prevention statement is broader than the implementation.**
`docs/evaluation.md:55,112` and `docs/decisions.md:105` say a generic fallback is
`needs_review` with `unsupported_answer_prevented=true`. The implementation sets
the flag only when the draft contained an unsupported interval
(`src/aal/evaluation.py:302-310`); a citation-only violation yields `false`
(reproduced with the explicit-no-citation fixture in on mode). Amend the documents
or the flag semantics. The fallback text also mentions “quantitative claims” for
citation-integrity violations; consider neutral wording.

**L4. Evidence relevance and related-info support are coarse.**
`src/aal/evaluation.py:237-249` treats any oil section other than the preamble as
“relevant” and every other document as “weak”; it does not check whether the
section supports the claim. `related_info_supported`
(`src/aal/evaluation.py:293-300`) is term-level, so a wrong related number can
still count as supported. The report should state this limitation, or the checks
should be tightened before M2.

**L5. Currency and unit coverage is narrower than the architecture wording.**
`src/aal/guardrails.py:28-40` matches trailing units only; a leading currency
symbol (for example, a price written with the symbol before the number) and units
outside the closed list are not checked, although `docs/architecture.md:111`
speaks of “numbers with units or currency”. The current oil case is covered; note
the limitation for later cases.

**L6. Search-only citation text is not literally retained in the raw record.**
`docs/architecture.md:107` says the referenced evidence text is retained in the
raw record. For a section cited from a search result, the tool record contains a
snippet; the guardrail and evaluator reconstruct the full text from the pinned
corpus (`src/aal/cli.py:88-106`, `src/aal/evaluation.py:206-226`). The corpus is
hash-pinned, so this is reconstructable, but the claim is not literal. Amend the
document or store the full section text.

**L7. The evaluator is hard-coded to the single oil case.**
`src/aal/evaluation.py:19` fixes the relevant document and `evaluate_run` does not
use its `case` argument for the behaviour checks. This is acceptable for the M1
single-case slice, but it will not generalise to M2. Either drive the checks from
the case definition or state the M1-only limitation in the report.

**L8. Preflight records but does not pin the canonical corpus, case, and prompt.**
`src/aal/provider.py:448-462` checks internal consistency and the case identifier;
it does not compare the chosen corpus, case, or prompt against canonical pinned
hashes. The configuration hashes make the chosen inputs traceable, but the real
run should pin expected hashes in the run order or preflight. Low.

**L9. The delivered fake pair is local-only and has no committed hash manifest.**
The pair exists under the ignored `artifacts/local/public_fake_final/`, and the
report’s reproduction section shows a single run, not the pair. Add the pair
command and a small hash manifest to the report if durable evidence is required.
The configuration hashes are reproducible; the file hashes are not, because run
and pair identifiers and timestamps differ.

**L10. Documentation repeats the real-run boundary in several places.**
The same endpoint/model/cap rules appear in `docs/architecture.md:71`,
`docs/evaluation.md:85`, `docs/decisions.md:108-114`, and the experiment
report. The project rule asks for one home and links elsewhere. Consolidating in
the decision entry and linking would reduce drift risk.

## 3. Pre-real-run must-fix list

1. Fix H1 (hyphenated units) and H2 (bare negation) in both the guardrail and the
   evaluator; add regression tests for `50-hour`, `100-hour`, `not 50 hours`,
   `no 50 hours`, `without 50 hours`, and the limit-shaped negative. Re-run the
   full suite.
2. Fix H3 so a real-run local trace is never labelled `local_fake`; add a test
   using a fake Langfuse sink or a real-like run record.
3. Remove the internal persona tokens from the tracked public test and broaden
   the public-hygiene scan (H4).
4. Add the Langfuse/local agreement check or amend the evaluation document (M1).
5. Close/finalise the Langfuse sink before emitting `run.end` (M2).
6. Strip `trace_id` from public export and test with a non-null identifier (M3).
7. Broaden absolute-path redaction or keep paths out of persisted errors (M4).
8. Align `parallel_tool_calls` code, configuration hash, and report (M5).
9. Populate and verify the 2026 holiday calendar with a timezone-correct UTC
   mapping; set `holiday_calendar_verified` to true only with a recorded source;
   re-run real preflight and confirm it passes. 2026-11-27 is a normal Friday.
10. Correct the report’s Langfuse-credential statement and add the pair/hash
    reproduction details (L2, L9).

## 4. Non-blocking recommendations

- Commit the five sanitized public evidence files after the real pair, and make
  the public-hygiene test require them rather than passing on a missing directory
  (L1).
- Make the fallback text violation-neutral, and align the prevention-flag
  documentation with the citation-only case (L3).
- State the coarse evidence-relevance and related-info checks as limitations, or
  tighten them before M2 (L4).
- Document the closed unit vocabulary and leading-currency gap (L5).
- Amend the raw-record evidence-text claim or store the full search section (L6).
- Drive case-specific evaluation from the case definition before M2 (L7).
- Pin canonical corpus/case/prompt hashes in the real-run preflight (L8).
- Consolidate the real-run boundary in the decision log and link from the other
  documents (L10).

## 5. Evidence paths

- Public report: `docs/experiments/m1-vertical-slice.md`
- Canonical documents: `docs/architecture.md`, `docs/evaluation.md`,
  `docs/decisions.md`, `docs/research-contract.md`
- Corpus and provenance: `data/corpus/`, `data/corpus/manifest.json`,
  `data/corpus/PROVENANCE.md`, `data/corpus/LICENSE`
- Case and prompt: `data/cases/PY-M1-001.json`, `data/prompts/m1-v1.txt`
- Pricing and limits: `config/pricing.json`
- Local delivered fake pair (ignored by Git): `artifacts/local/public_fake_final/`
- Independent rerun evidence: temporary directories outside the repository; the
  labels and configuration hashes matched the delivered pair.

## 6. Review limitations

This is a single-case mechanism review, not statistical evidence. The fake
provider results are deterministic mechanism checks and are not real-model
results. The Langfuse connectivity check is a synthetic test, not a business
trace. The upstream corpus comparison verifies the pinned public files at the
review date; it does not establish future upstream stability. The holiday
calendar was not modified; the official dates are recorded as a pre-run task.
