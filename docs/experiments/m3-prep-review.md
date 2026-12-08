# M3 Release-Prep Independent Review (Zero-Context)

> **Review type:** final technical gate before public release.
> **Reviewer:** a fresh session with no participation in any prior build or
> review; every claim below was verified by hand against the worktree.
> **Baseline:** `feat/m3-release-prep` tip `3383932`, 2026-12-08.
> **Scope under review:** `README.md`, `docs/reproduction.md`,
> `docs/architecture.md` §11 (M2 evolution), `.gitignore`, and the internal
> prep package (public-safety review, video outline, Q&A rehearsal).
> **Boundaries observed:** no code or document changes; zero real-model calls;
> no push; the only file written is this report.

## Verdict

**PASS** for everything inside this gate's scope. Zero must-fix findings.

The three history/identity items (M-1, M-2, M-3) and the license decision
remain registered owner-terminal decisions, exactly as the prep package
records them; per this gate's charter they are **not** adjudicated here, and
public release remains blocked until the owner rules on them. Nothing found
in this review adds to that list.

## 1. Independent re-run of the reproduction guide

Every command in `docs/reproduction.md` was executed by hand in the existing
`.venv` (CPython 3.12.6, Windows 10) at the review baseline:

| Step | Documented expectation | Observed | Result |
|---|---|---|---|
| `pytest` | 194 passed, offline | **194 passed in 3.22 s** | match |
| `corpus verify` | manifest hash `4223fcb8…9120ad`, 3 docs, 22 sections | identical hash, 3 docs, 22 sections | match |
| `cases verify` | `"ok": true`, empty `errors` for the 22-case set | `"ok": true`, `"errors": []` | match |
| fake off/on pair | off `pass`/`agent`, on `replace_abstain`/`guardrail`, pair `completed` | pair `completed`; off `guardrail.action: "pass"`, `final_response.source: "agent"`; on `"replace_abstain"` / `"guardrail"` | match |
| `retrieval-baseline --markdown` | 22-row table; five pre-registered zero-hit Chinese questions | 22 rows; zero hits exactly on PY-M2-001, PY-M2-AVI-007, -010, -013, -020 | match |
| §7 aggregate recompute | `runs: 54`; recomputed equals committed artifact on every shared key | `runs: 54`; **zero shared-key mismatches**; `aggregator_version: m2-metrics-v1` | match |

Notes, not defects:

- The `??` glyphs in console output are the documented Windows code-page
  rendering of the em-dash (Troubleshooting section); JSON artifacts are
  UTF-8 and unaffected.
- A whole-file equality check on `aggregate-metrics.json` fails by design
  (bookkeeping superset); the guide says so and the shared-key comparison
  is the correct procedure.

## 2. Number consistency (README vs. M2 report vs. committed artifact)

Cross-checked every figure in the README "Results so far" section against
`docs/experiments/m2-controlled-experiments.md` and the committed
`aggregate-metrics.json`:

- 54 retained runs, 173 agent calls, USD 0.036128 — identical in all three.
- Unsupported-answer rate 1/21 both modes; appropriate abstention 7/8 and
  9/10; false refusal 2/8 and 2/6; citation validity 12/12 pass both;
  keypoint coverage mean 0.9583 / 0.8333 (README rounds to 0.958 / 0.833);
  quantitative support 1.0 / 1.0; process failures 6/27 each; guardrail
  interventions 0 with one false negative — all identical.
- README quotes required-document hit **restricted to the eight cases
  declaring `required_docs`** (8/8 off, 6/6 on), the same restricted column
  the report identifies as the meaningful figure; the naive 21/21 aggregate
  is correctly not headline-quoted.
- 12/54 (22.2%) process-failure share, zero retries, zero deletions — match
  the report's failure analysis and conduct record.
- README M1 claims (2026-12-01 pair, case PY-M1-001, step cap 4, evaluator
  false positive on the off abstention, on-run `step_cap_exceeded`, never
  retried) match the M1 report.
- Evidence-tree bookkeeping: 136 hashed evidence files plus the aggregate
  artifact in a 137-line SHA-256 manifest — matches the README wording.
- `requires-python = ">=3.12,<3.13"` matches the README's Python claim.

## 3. Architecture §11 vs. the actual code

Spot-checked §11's claims against `src/aal/`, all verified, nothing
invented:

- §11.7 module list: all twelve runtime modules exist (`agent`, `tools`,
  `guardrails`, `evaluation`, `evaluator_m2`, `metrics`, `cases`,
  `retrieval_baseline`, `observability`, `provider`, `contracts`, `cli`).
- §11.1: 21 case files plus the committed manifest under `data/cases/m2/`;
  the M1 anchor loads from `data/cases/PY-M1-001.json` (parent directory)
  with slice/language/origin defaults in `cases.py`, exactly as documented.
- §11.2: `retrieval_baseline.py` pins `TOP_K = 5` and version
  `m2-retrieval-baseline-v1`, zero model calls.
- §11.3: `evaluator_m2.py` header states it "deliberately does not import
  the guardrail implementation"; `M2_EVALUATOR_VERSION = "m2-eval-v1"`;
  `evaluate_run_m2` present.
- §11.4: `metrics.py` exposes `summarize_run` and `aggregate` with version
  `m2-metrics-v1`; the recompute in §1 confirms behavior.
- §11.5: `cli.py` implements `--config` → `_freeze_wiring` returning
  `(allowed_case_ids, evaluator, max_steps)`; `cli_freeze_flags` wires
  evaluator `m2` and step cap 6; `--max-steps` overrides; without `--config`
  the M1 defaults apply — all as documented.
- `config/m2-experiment.json` pins step cap 6, tool-call cap 8, the three
  component versions, and the frozen hashes — matches §11.
- Prep-package must-fix M-4 (architecture drift) is **closed**: the title
  no longer reads "M1 Architecture", a status header routes §1–10 as M1 and
  §11 as the M2 evolution, and §10 cross-references §11.7.

## 4. Prep-package usability

**Video outline — compliant with research contract §4.3.** Facecam plus
screenshare, unedited (one-take), five segments summing to 5:00, and all
four required elements present: architecture context and key code (segment
2), agent observation and quality assessment (segment 3), a real failure
with analysis (segment 4, AVI-009), lessons and unresolved questions
(segment 5). Talking-points format respects §4.4 (no generated script).
All embedded code pointers were spot-checked and resolve correctly:
`agent.py:146` (decision loop), `agent.py:264` (tool-call branch),
`agent.py:461–462` (`_parse_draft`; the pointer lands on the decorator line,
function body follows immediately — acceptable), `tools.py:265`
(`search`), `guardrails.py:266/288` (citation/quantitative checks),
`guardrails.py:317/324` (`apply_guardrail` / off-mode pass-through),
`observability.py:29/148/266` (`LangfuseSink` / `EventRecorder` /
`_strip_private_public`), `evaluator_m2.py:528` (`evaluate_run_m2`).

**Q&A rehearsal — claims hold against evidence, no forbidden phrasing.**
Spot-verified: the five zero-hit Chinese questions (Q2); 54 runs with zero
retries/deletions and triggered n=2 (Q3); the AVI-011 n1 guardrail false
negative (Q6); five truncation runs at exactly 512 completion tokens inside
the 12/54 process-failure share (Q8); AVI-003/AVI-007 false refusals in
both modes (Q11); `rewrite_rationale` present in all 21 M2 case files
(Q7); three direct production dependencies (openai, langfuse, pydantic)
with only transitive additions in the lock file (Q1). Every rate quoted
carries its denominator and n-range qualifier; no superiority or
effectiveness claim appears anywhere in the outline or Q&A.

**Must-fix registry — complete.** M-1 (two historical internal tokens
reachable via git history), M-2 (historical preflight field name in docs
history), and M-3 (committer identity/e-mail and upstream linkage) are
registered as owner-terminal decisions and stand untouched, as chartered.
M-4 and M-5 were executed after the package's baseline and are verified
closed at HEAD (`3383932`): architecture §11 plus title/status fix, and
`.gitignore` now ignores all of `artifacts/` (was `artifacts/local/`).
O-1 (private-token regression test is a vacuous pass in a worktree lacking
`tests/fixtures/private_tokens.local.txt`) was reproduced here — the file
is absent in this worktree and the suite passes 6/6 by design — so the
package's recommendation stands: **run the full suite once in the main
checkout that holds the token file before publishing.**

Timeline note (informational): the package header names `cc66752` as its
review baseline because stick B landed during its review; the current tip
`3383932` adds exactly the M-4/M-5 fixes, which this review re-verified.

## 5. Red-line scan of the public tree

All performed on tracked files at the review baseline:

- **Internal numbering:** zero `AAL-\d` hits in tracked files.
- **Local absolute paths:** none; the only hit is a regex pattern
  definition inside `tests/test_public_hygiene.py`.
- **Credentials / providers:** no secrets. `sk-*` pattern hits are
  `task-*` word fragments (false positives of the scan pattern);
  `pk-lf-`/`sk-lf-` hits are the sanitizer regex definitions in
  `contracts.py`; no `langfuse.com` host anywhere. `owner_budget_cny`
  appears only as a code identifier in `src/`, which the prep package
  already registered as a low-sensitivity known item (no budget value was
  ever committed).
- **Internal codenames / session personas / planning material:** zero
  hits for servant names, internal task jargon, or private planning
  wording.
- **English canonical documentation:** prose in `docs/` and `README.md`
  is English; CJK occurs only as quoted case questions, evidence excerpts,
  and case/fixture content (the cross-language research object itself).
- **Synthetic warnings and MIT chain:** all three corpus documents carry
  the first-line `SYNTHETIC SAMPLE — NOT FOR REAL MAINTENANCE USE`
  warning; `data/corpus/LICENSE` is the upstream MIT text;
  `PROVENANCE.md` is present; `.gitattributes` pins `data/corpus/**
  -text`; all four SHA-256 values in `manifest.json` (three documents +
  LICENSE) were recomputed by hand and match.
- **License placeholder:** no root `LICENSE` file exists; the README
  License section still states that reuse rights are withheld until the
  owner's decision. The placeholder is intact — correctly not pre-empted
  by any commit. Per the contract this remains a hard gate for public
  release.
- **Public-hygiene tests:** `tests/test_public_hygiene.py` passes 6/6 in
  this worktree (subject to the O-1 vacuous-pass caveat above).

## Summary

The M3 release-prep deliverables reproduce by hand end-to-end, the
published numbers are consistent across README, report, and committed
artifact, the architecture canon §11 truthfully describes the code, the
prep package is usable and internally consistent with the evidence, and
the public tree carries no private information. The gate's verdict is
**PASS**. Public release additionally requires the owner's rulings already
registered in the prep package (M-1, M-2, M-3, license), plus the O-1
full-suite run in the main checkout — none of which this gate was
chartered to adjudicate.
