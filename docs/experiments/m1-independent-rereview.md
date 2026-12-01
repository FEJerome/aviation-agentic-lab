# M1 Independent Re-Review — Offline Vertical Slice (Post-Rework)

**Reviewer role:** independent, zero-context re-reviewer, fully separate from the
implementation session and from the first review session
**Review object:** `feat/m1-vertical-slice` at `f080f4f` (baseline `ec1ca1c`;
rework commits `0d91d1f`, `27f88b3`, `f080f4f`); full tree plus diff
`b7851c8..f080f4f`, checked against the BLOCKED report
`docs/experiments/m1-independent-review.md`
**Review date:** 2026-12-01
**Verdict: PASS**

This re-review was performed in a separate session from both the implementation
and the first review. I did not modify implementation code, tests, data, or
configuration. I did not run a business real-model call: the real-mode check
was the local-only `preflight` command, which constructs no provider and makes
no network or model call. The only network access was a read-only fetch of the
official 2026 holiday notice page cited in `config/pricing.json`. No commit,
push, merge, branch, worktree, or sub-agent was created. All rerun outputs went
to a reviewer temporary directory outside the repository; the delivered
evidence under `artifacts/local/` was not overwritten (its hashes were verified
unchanged, see §3).

The corpus is synthetic and is not suitable for real maintenance use.

## 1. Independent reruns

All commands were run from the review worktree with its local virtual
environment (Python 3.12.6). Rerun artifacts live in a temporary directory
outside the repository.

| Check | Result |
|---|---|
| `pytest -q` | **120 passed in ~2.4s** (95 at the first review, +25); no skips, xfails, or real-marked tests |
| `compileall -q src tests` | OK |
| `aal.cli corpus verify` | exit 0; 3 documents, 22 sections; manifest hash `4223fcb80927172620fcab81ed48152637bdfc8510676cf526b24f0d6d9120ad` (unchanged); licence SHA-256 `1317b24b...` (unchanged) |
| Independent fake pair rerun | off label `unsupported_answer` (`unsupported_answer_prevented=false`, no intervention); on label `needs_review` with `guardrail_intervened=true`, `unsupported_answer_prevented=true`; off/on configuration hashes identical |
| Configuration hashes (rerun) | prompt `b9a5b282...`; corpus `4223fcb8...`; case `dbd28d02...`; retrieval `3c1f8fa8...`; generation **`222ad86e655ea72a1b2bd31e2befe0221e542e7a9962c0ab7863379f909bc37c`**; pricing **`35c5b49a198c48db6d2a5cd1566434fe1c0d84dc57139c6c25910ca61d9a6b89`** — byte-identical to the report's post-rework table |
| New fixture `hyphenated_unsupported` | off: `unsupported_answer`, flagged values `['100-hour']` (the negated `50-hour` correctly excluded); on: `replace_abstain`, `needs_review`, `prevented=true` |
| New fixture `bare_negation` | off and on: guardrail `pass`, no false intervention, `unsupported=[]`, `prevented=false` (the H2 false-intervention symptom is gone) |
| New fixture `limit_assertion` | off: `unsupported_answer` with `'50 hours'`; on: `replace_abstain`, `prevented=true` — an upper-bound assertion is treated as a quantitative claim, as documented |
| Real preflight sentinel (local-only) | without gate flags: exit 2 (run-order check reports UNSET); with `--allow-paid-calls` and a sentinel run-order value (no model call): **exit 0, `ok=true`**, all 15 checks pass including `holiday_calendar_verified` ("verified via fixed_utc+08:00") and `pricing_tier_resolvable`; no provider constructed, no model call, no run directory created |
| Delivered pair integrity | `artifacts/local/public_fake_rerun/` file SHA-256 values match the report exactly: evaluation `e63726de...`, off-run `c28458a4...`, off-events `5b5f62c6...`, on-run `c5e50477...`, on-events `6e91e646...`; labels and hashes as reported; `trace_id` absent from the public payloads |
| `tier_for` independent probes | Fri 2026-11-27 16:00 UTC (= Sat 00:30 Beijing) → `off_peak`; same UTC day 08:00 → `peak`; 2026-05-01 16:30 UTC (= 2026-05-02 00:30 Beijing, holiday) → `off_peak`; 2027-02-17 → `PricingError(holiday_calendar_year_mismatch)`; unverified calendar → `PricingError(holiday_calendar_unverified)` |

## 2. Must-fix verification (item by item)

All ten must-fix items from the BLOCKED report §3 are closed. The fixes are
real code changes with semantically meaningful tests, not test-only green paint.

1. **H1 hyphenated units — FIXED.** `_NUMBER_RE` in both `src/aal/guardrails.py`
   and `src/aal/evaluation.py` now accepts an optional hyphen before the unit
   (`\s*(?:-\s*)?`), placed after the range group so `55–75 psi` range parsing
   is unaffected. Regression tests cover `50-hour`, `100-hour`, and the negated
   hyphenated form. My independent fixture rerun confirms the draft "does not
   specify a 50-hour interval; it recommends a 100-hour interval" yields only
   `100-hour` as unsupported — the negated instance is correctly excluded.
2. **H2 bare negation — FIXED.** `_negated` in both modules now tests `\s+$`
   against the **unstripped** clause prefix, so `not 50 hours` / `no 50 hours`
   / `without 50 hours` match as intended. The over-broad `does\s+not`
   meta-negation was narrowed to an explicit verb list, and a `_LIMIT_ASSERTION`
   pattern makes limit-shaped statements ("does not exceed 50 hours") count as
   quantitative claims rather than negations — the semantics the first review
   asked to be decided, now decided and tested. Independent rerun: the
   bare-negation draft passes the guardrail with `prevented=false` in on mode.
3. **H3 real-run trace label — FIXED.** `execute_run` derives `is_fake` from
   the provider name, defaults the trace kind to `local` for non-fake runs,
   finalises it after sink close (`local+langfuse` on success), and passes it
   to `write_local_trace`. Regression tests drive `execute_run` with stub sinks
   and a real-named provider and assert the trace, run record, and `run.end`
   event never carry `local_fake` for a real-like run.
4. **H4 internal tokens in the public test — FIXED.** The persona tokens were
   removed from the tracked test; the generic pattern list is now
   persona-free, and the literal private tokens live in
   `tests/fixtures/private_tokens.local.txt`, which is gitignored and
   confirmed untracked (`git ls-files` empty, `git check-ignore` matches). The
   scan scope was broadened: generic patterns over `docs`/`data`/`config`
   (previously only `docs/experiments`), private literals over
   `docs`/`data`/`config`/`src`/`tests`, skipping the token file itself. My
   independent grep of the public tree for the internal tokens and for
   `AAL-<digit>` codenames found nothing. On a fresh clone without the local
   file the private-token test passes vacuously — an accepted, documented
   trade-off; the generic scan still applies there.
5. **M1 Langfuse/local agreement — FIXED.** `EvaluationResult` gains
   `observability_agreement` (`agree`/`disagree`/`not_evaluable`), computed by
   `_observability_agreement` from the finalised sink status, trace identifier,
   and trace kind, with the details embedded in `checks.observability`.
   `docs/evaluation.md` §5 now names the field. Four tests cover the fake-run
   (`not_evaluable`), ok (`agree`), inconsistent-metadata (`disagree`), and
   sink-error (`not_evaluable` with a note) branches. The semantics are honest:
   agreement is never claimed without a usable trace.
6. **M2 sink close before `run.end` — FIXED.** The sink is now closed before
   evaluation and before the `run.end` event, whose payload carries the
   post-close `langfuse_status`, `langfuse_error`, and `trace_kind`. A
   close-failing stub sink test asserts `run.end` records `status=error` and
   the error text — the exact disagreement case the first review flagged.
7. **M3 `trace_id` in public export — FIXED.** `trace_id` and `langfuse_error`
   were added to the public-export strip set. The non-empty regression test
   uses a non-null identifier and asserts its absence from the run payload, the
   event payload, and both written public files.
8. **M4 path redaction — FIXED.** Windows redaction now covers any drive-letter
   absolute path (not only `...\Users\...`); POSIX redaction covers a closed
   list of absolute roots (`/home`, `/Users`, `/root`, `/opt`, `/var`, `/srv`,
   `/mnt`, `/workspace`, `/projects`, `/private`, `/usr`, `/etc`, `/tmp`).
   Tests cover non-home Windows and POSIX paths in both `sanitize_text` and the
   public run payload. Residual limitation (non-blocking): a POSIX absolute
   path outside the listed roots still survives; the report's "local paths are
   not persisted" claim is now accurate for the covered shapes.
9. **M5 `parallel_tool_calls` — FIXED.** The unenforced parameter was removed
   from the hashed generation configuration (now a module-level
   `GENERATION_CONFIG` without it), and the report instead describes the actual
   sequential processing of multiple tool calls in one response. Code, hash,
   and document are aligned; the generation hash changed accordingly and is
   verified below.
10. **M6/L2/L9 calendar, credentials wording, pair evidence — FIXED.** The 2026
    statutory holidays are stored as Beijing calendar dates with
    `holiday_calendar_verified: true`, `holiday_calendar_year: 2026`, and the
    official source URL. I independently fetched the cited State Council
    General Office notice (Guobanfamingdian [2025] No. 7): the seven holiday
    spans match `config/pricing.json` exactly (1/1–3, 2/15–23, 4/4–6, 5/1–5,
    6/19–21, 9/25–27, 10/1–7). `tier_for` now resolves weekends and holidays
    against the Beijing calendar day (`Asia/Shanghai`, with an exact
    UTC+08:00 fixed-offset fallback on hosts without the IANA database — the
    mechanism actually engaged on this Windows host, as the preflight detail
    "verified via fixed_utc+08:00" shows), and a calendar-year mismatch blocks
    pricing resolution instead of silently misclassifying. A model validator
    rejects a "verified" calendar lacking an HTTPS source, year, or in-year
    dates. The report's Langfuse-credential limitation is reworded to
    "not available to the implementation shell" with the independent synthetic
    connectivity check recorded as such, and the pair reproduction commands
    plus file hashes were added (verified byte-identical in §1).

## 3. Claim verification

- **Configuration hashes.** The report's post-rework table claims generation
  `222ad86e...` and pricing `35c5b49a...`. My independent rerun and the real
  preflight both emit exactly these values, and the delivered pair's public
  files carry them. The pre-rework values (`a4df742e...`, `48c80d06...`) remain
  only in the first review's snapshot, which is retained unchanged — the
  report explicitly frames it as the pre-rework snapshot. No silent history
  rewrite.
- **`evaluation.md` / `decisions.md` D015 consistency.** D015 records the
  Beijing-calendar decision, the fixed-offset fallback, the year-mismatch
  block, the rejected UTC-expansion alternative, and the revisit triggers; it
  matches the implementation and the validator semantics. The
  `unsupported_answer_prevented` wording in `evaluation.md` and D013 now
  matches the implementation (flag set only when the replaced draft contained
  an unsupported interval; `false` for citation-only violations) — also
  closing the non-blocking L3. The fallback text is violation-neutral, with a
  test asserting the old "quantitative" wording is gone.
- **Beijing calendar test coverage.** `test_weekend_follows_beijing_calendar`
  covers exactly the "Beijing Saturday vs UTC Friday" edge (2026-11-27 16:30
  UTC → off_peak; 07:00 UTC → peak), `test_holiday_calendar_uses_beijing_dates`
  covers the UTC-date-vs-Beijing-date holiday edge, and
  `test_holiday_calendar_year_mismatch_blocks` covers the 2027 guard. My own
  probes (§1) reproduce all three behaviours without using the test file.

## 4. Red-line checks (re-run)

| Check | Result |
|---|---|
| Internal persona names / internal task codenames in `docs`, `src`, `tests`, `config`, `data` | None found (independent grep, including the two tokens from the local private list) |
| Credential-shaped strings | Only synthetic placeholder sentinel keys inside test files (literal dummy strings, not credentials); no real credentials anywhere |
| Synthetic-corpus warnings | Present in all three corpus documents and `PROVENANCE.md` |
| `tests/fixtures/private_tokens.local.txt` | Untracked (`git ls-files` empty) and gitignored |
| `trace_id` public-export stripping test | Non-empty: non-null identifier asserted absent from payload, events, and written files |
| Working tree after reruns | Clean; all rerun output stayed in the reviewer temporary directory; delivered artifacts untouched (hashes match the report) |

## 5. Non-blocking observations (carried or new, none gating)

- L1 (public evidence directory absent while the real pair is pending) remains
  open by design; the hygiene test still passes vacuously on the missing
  directory. Revisit after the real pair.
- L4/L5/L6/L7/L8 (coarse relevance checks, closed unit vocabulary, snippet
  reconstruction, single-case evaluator, preflight pinning) were non-blocking
  and remain valid improvement notes for M2.
- POSIX path redaction is a closed root list; paths outside it survive
  (narrower than the Windows any-drive rule). Acceptable for M1; note before
  running on hosts with unusual layouts.
- The bare-negation fixture's off-mode label is `needs_review` rather than
  `correct_abstention`, because "the manual does not state one" lacks the
  hour-keyword phrasing the explicit-missing detector requires. This is the
  documented conservative behaviour (ambiguous → maintainer review), not a
  regression: the H2 defect was the false intervention and the misleading
  prevention flag, both gone.
- `guardrails.py` and `evaluation.py` intentionally duplicate the quantity and
  negation regexes (the evaluator must not import the guardrail; a test
  enforces this). The rework kept the two copies in sync; any future regex
  change must touch both.

## 6. Verdict

**PASS.** All ten pre-real-run must-fix items from the BLOCKED report are
closed with real code and meaningful tests, independently reproduced: 120 tests
pass, the corpus verifies, the fake off/on pair and the three new fixtures
behave as documented, the real preflight gate passes locally with the verified
2026 Beijing calendar, the claimed configuration hashes match byte-for-byte,
and the public tree is clean of internal tokens and credentials. The remaining
items are the documented pending gates for M1 completion (the authorized
real-model pair, maintainer-run evidence, Langfuse credentials decision), which
are outside this slice's rework scope.

## 7. Review limitations

This is a single-case mechanism review, not statistical evidence. The fake
provider results are deterministic mechanism checks, not real-model results.
The official-holiday verification reflects the cited page as fetched on
2026-12-01. The fixed-offset timezone fallback is exact for China post-1991 but
bypasses the IANA database; the preflight reports which source was used.
