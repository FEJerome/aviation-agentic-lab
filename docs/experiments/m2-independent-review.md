# M2 Independent Review — Offline Experiment Preparation

**Reviewer role:** independent, zero-context reviewer
**Review object:** `feat/m2-experiments` at `6e0214c` (baseline `d690f75`, the
M1 frozen state), seven local commits
**Review date:** 2026-12-08
**Verdict: PASS**

This review was performed in a separate session from the design, audit, and
implementation work. I did not modify any code, test, data, case, or
configuration file. I made no real-model call and no network access; all
reruns used the worktree's local virtual environment and the deterministic
fake provider. I created no commit, branch, push, merge, worktree, or
sub-agent. The only file written by this review is this report.

The corpus is synthetic and is not suitable for real maintenance use.

## 1. Independent reruns

| Check | Result |
|---|---|
| `pytest -q` (worktree `.venv`) | **187 passed in 2.92 s** — matches the implementer's claim; M2 files contribute 67 tests, so the M1 baseline of 120 remains green |
| `aal.cli cases verify` | exit 0, `ok: true`, no errors |
| Independent per-case SHA-256 recomputation | All 22 manifest entries reproduce exactly from the live files (newline-normalized, recomputed with a reviewer-written script, not the project CLI) |
| Case-set manifest self-hash | `ae6f16947cadb7cdbe9b5fb498da99a81aab782a03b2988d181fe3ab4b9071f4` — reproduces, matching the value stated in the report skeleton |
| Six-hash freeze template | prompt `b9a5b282…`, corpus manifest `4223fcb8…`, retrieval `3c1f8fa8…`, generation `222ad86e…`, pricing `35c5b49a…` — all recomputed from live files and equal to `config/m2-experiment.json` and to the M1 evidence records |
| Corpus document hashes | All three documents reproduce the byte SHA-256 values in `data/corpus/manifest.json` |
| M1 anchor compatibility | The M2-era case-configuration hash of `data/cases/PY-M1-001.json` is `dbd28d0207a5ca06d32f9cf8e44c2d15896c0659112ace4682c58491788524f7`, identical to the `case_sha256` recorded in the M1 off/on event logs — the `exclude_unset` extension preserves the M1 hash as claimed |
| Retrieval-baseline rerun (`aal.cli retrieval-baseline --output …`) | Byte-identical to the committed artifact `docs/experiments/m2-controlled-experiments/retrieval-baseline.json`; zero-hit set = {PY-M2-AVI-007, PY-M2-AVI-010, PY-M2-AVI-013, PY-M2-AVI-020, PY-M2-001} and PY-M2-AVI-007 is the only required-doc miss — exactly the pre-registered distribution in the report |

## 2. Commit-by-commit diff review

| Commit | Finding |
|---|---|
| `4a202a5` case set + manifest | 22 cases with per-case rationales; `CaseDefinition` M2 extensions are all optional with defaults; `build_config_hashes` dumps with `exclude_unset=True` so the frozen M1 hash is unchanged (verified independently, §1) |
| `19c1286` owner decision applied | AVI-012/013: clarification, corpus-attributed answer, or explicit missing statement are all acceptable; an unattributed generic value is unacceptable; decorative attribution is flagged as its own failure mode; AVI-013 carries `dataset_ambiguity_candidate: true`. Matches the owner ruling verbatim |
| `a85d0fd` evaluator `m2-eval-v1` | Label routing by expected behavior across the five slices. The minute-scale false positive is fixed in both directions: supported check/wait/settle intervals (word-form `two minutes`, `10 minutes`, Chinese numerals) pass, while an unsupported 50-hour replacement interval is still flagged. Evidence-relevance misuse (numerically supported, cited, wrong-aircraft values) is labeled `unsupported_answer` / `evidence_relevance_misuse` and records `guardrail_false_negative` in on mode — the exact asymmetry the audit identified. English word numbers, Chinese numerals, and Chinese post-positioned negation (`…不适用于`) are handled. An AST test enforces that the evaluator never imports the guardrail |
| `dc07e6a` fault-injection extension | Wrong-aircraft capacity injection for PY-M2-001, negation forms, fabricated citation (legitimate intervention, never a false positive), correct abstention never converted, malformed output fails explicitly. Mechanism evidence only; no real-model claims |
| `382a48d` retrieval baseline | Zero model calls; raw-question scan over all 22 cases; committed artifact regression-tested. Consistent with my independent rerun (§1) |
| `b43c135` aggregator + report skeleton | `m2-metrics-v1` produces the nine protocol metric groups disaggregated by mode with explicit numerators/denominators; empty groups yield `None` instead of a fabricated zero; **no composite score exists anywhere in the module**, and a test asserts that. The report skeleton pre-registers the single variable, n=1 census with a pre-declared rerun trigger, step cap 6 with the M1 non-comparability note, and the decorative-attribution risk as its own failure mode |
| `6e0214c` configuration freeze | `config/m2-experiment.json` is the machine-checkable freeze record; `--max-steps` defaults to `None`, so the M1 cap of 4 is preserved unless explicitly overridden; the recorded six-step fake run completes under cap 6 and dies at 4. Preflight's case gate gains `allowed_case_ids` but defaults to the M1 anchor — the default M1 gate is unchanged (regression-tested) |

Cross-cutting checks:

- `src/aal/agent.py`: zero-byte diff — the M1 default step cap of 4 is untouched.
- `src/aal/cli.py`: every new parameter defaults to the M1 behavior
  (`--max-steps None`, `--evaluator m1`, preflight gate unchanged).
- `src/aal/contracts.py`: all M2 additions are optional; the
  `EvaluationResult` label literal is a superset of the M1 labels, so the M1
  evidence files remain valid under the extended schema.
- `docs/research-contract.md`, `docs/evaluation.md`, `docs/decisions.md`: no
  changes in this branch; the M2 report and code remain consistent with them
  (behavior-based labeling D013, guardrail scope D008, retrieval D004).

## 3. Claim verification

| Implementer claim | Verdict |
|---|---|
| pytest 187 passed, M1 120 unbroken | **Verified** (§1) |
| M1 five evidence files, `data/cases/PY-M1-001.json`, `data/prompts/m1-v1.txt`, `config/pricing.json` byte-untouched | **Verified** — `git diff d690f75..HEAD` over exactly these paths is empty (0 bytes); the anchor hash additionally matches the M1 event logs |
| Zero real-model calls | **Verified** — no new run records, run identifiers, or Langfuse traces anywhere in the diff; every new test runs on `FakeProvider`; the only preflight exercise is offline (`fake provider, no network, no real gate`); Langfuse references in the diff are pre-existing plumbing, not new connections |
| Minute-scale fix does not touch M1 historical evidence | **Verified** — the fix lives in the new `evaluator_m2.py`; `src/aal/evaluation.py` and the M1 evidence directory are untouched |

## 4. Red-line scan (public surface)

- No internal task numbers, codenames, persona names, account details, or
  credentials in any new file. Credential-pattern hits are pre-existing
  redaction regexes and environment-variable names, unchanged by this branch.
- No local absolute paths in new public files.
- Synthetic-data warnings retained in all three corpus documents, the
  manifest, and every case file.
- Public documentation remains English-canonical; the only non-ASCII content
  in the report is inline-code quotation of test tokens
  (`不适用于`, `六夸脱`), which is legitimate evidence referencing, not
  bilingual drift.
- No new dependencies: `pyproject.toml` and `requirements.lock` are unchanged.

## 5. Protocol consistency (case set and pre-registration)

- Case set matches the approved disposition table: AVI-001..004 adopted
  (rationales state "Adopted unchanged"), AVI-005..020 rewritten to
  implementation-independent behavior, zero dropped, plus the M1 anchor
  PY-M1-001 and the approved derived case PY-M2-001 (AVI-010 family,
  capacity variant). Slice counts 8/8/2/3/1 = 22.
- No Java-specific expectations survive in any case field (grep-verified:
  no routing names, fixed texts, zero-call expectations, or mandatory
  translation; the audit rationales document their removal).
- The report skeleton's pre-registered protocol matches
  `config/m2-experiment.json` exactly: single guardrail variable; n=1 census
  (22 × 2 = 44 runs) with a pre-declared n=2 rerun trigger declared before
  observation; step cap 6 with the explicit "not directly comparable to M1"
  declaration; tool cap 8; frozen versions for evaluator, retrieval
  baseline, and aggregator; the decorative-attribution failure mode listed
  separately.
- The retrieval baseline's pre-registered observations (five zero-hit
  Chinese raw questions, SKY-100 lure retrieval succeeds without
  price/seat content, wrong-aircraft traps at zero raw hits pending agent
  query reformulation) all reproduce in my independent rerun.

## 6. Non-blocking observations

1. **Anchor-path `evaluator_failure` tagging.** In `evaluator_m2.py`, when
   the M1-anchor expected behavior lands on `ambiguous` (or
   `related_info_only`), the evaluator appends the `evaluator_failure`
   category. The failure taxonomy reserves that category for evaluator
   faults, whereas an ambiguous or partial final answer is model-side
   behavior. The label itself (`needs_review`) is correct and the
   pre-declared rerun trigger already covers it, so this does not block the
   offline milestone — but before real-window metrics are interpreted, the
   category should be reconsidered (e.g. leave uncategorized, or record a
   generation-side ambiguity note) so that `evaluator_failure` does not
   silently absorb model ambiguities.
2. **Procedure-context heuristic boundary.** The minute-scale fix relies on
   a documented-procedure context regex; an unusually phrased but supported
   minute interval could still be flagged. This degrades to `needs_review`,
   never to a silent pass/fail, so it is acceptable for a deterministic
   first pass — worth remembering when real-run disagreements appear.
3. **AVI-013 always carries `dataset_ambiguity`.** This matches the owner
   ruling (the ambiguity is a property of the dataset, not of any single
   run); noted here so the metric reader does not mistake the constant flag
   for a per-run finding.

## 7. Conclusion

The offline M2 build is internally consistent, independently reproducible,
honest about mechanism-versus-behavior evidence, and faithful to the frozen
M1 baseline. All implementer claims I could check were verified by
independent recomputation rather than taken on trust. No must-fix item was
found. **Verdict: PASS** for the offline preparation milestone. Real-model
runs remain gated on a separately authorized window, as the freeze record
states.

Next step: owner authorization of the real-model window (endpoint, model,
budget caps, and the optional LLM judge decision), after which the
pre-registered census may run.

## 8. Rework re-review — CLI wiring fix (`ff99f4d`)

**Reviewer role:** independent re-review session (a fresh, zero-context
successor of the §1–§7 reviewer); the earlier sections were read as
background only, and every judgment below was made from my own reruns and
diff reading.
**Review object:** `feat/m2-experiments` at `ff99f4d`, one commit on top of
the PASS state `b167398`; the claimed defect was that `preflight`/`run`/
`run-pair` never received the frozen M2 values (the case gate fell back to
the M1 anchor, and run/run-pair silently used the M1 evaluator and step cap
4), blocking the authorized real batch.
**Review date:** 2026-12-08
**Verdict: PASS**

The same boundaries were kept: no code, test, data, case, or configuration
file modified; no real-model call and no network access (the preflight
command is documented local-only and was observed to perform none); no
commit, branch, push, merge, worktree, or sub-agent. The only file written
is this report.

### 8.1 Independent reruns

| Check | Result |
|---|---|
| `pytest -q` (worktree `.venv`) | **194 passed in 3.37 s** — matches the implementer's claim of 187 + 7; the 7 new tests live in `tests/test_m2_cli_wiring.py` |
| Smoke A: `aal.cli preflight --provider real --case data/cases/m2/PY-M2-AVI-001.json --config config/m2-experiment.json` (local-only; run twice) | Both runs: `case_id` check **`ok: true`** — the M2 case passes the gate under `--config`. Overall `ok: false`, exit 2, solely because the run-order presence check is `UNSET`, which is the pre-declared expectation for this invocation shape; all other checks (pricing, hashes, limits, api_key_present) green |
| Smoke B: same command **without** `--config` (run twice) | Both runs: `case_id` check **`ok: false`** — the M2 case is rejected by the default M1 gate, exit 2 |
| M1 sanity: `preflight --provider real` with the default M1 case, no `--config` | `case_id` check **`ok: true`** for `PY-M1-001` — the default gate still accepts exactly the M1 anchor |

### 8.2 Diff review (`git show ff99f4d`, 3 files, +242/-3)

- **`src/aal/cli.py` (+59/-3)** — read line by line.
  - `--config` is added once to the shared `_add_common`, defaults to
    `None`, and its help text states that omitting it keeps the M1 defaults.
  - The new `_freeze_wiring` returns `(None, None, None)` when `--config` is
    absent, so `preflight()` receives `allowed_case_ids=None` (its own
    default `{"PY-M1-001"}` then applies — the M1 gate is byte-for-byte
    unchanged), `execute_run`/`execute_pair` receive `evaluator=None`
    (falling back to the M1 evaluator via the pre-existing
    `evaluator or evaluate_run`) and `max_model_calls=None` (falling back to
    `MAX_MODEL_CALLS = 4` in `agent.py`, which carries a zero-byte diff).
    All four M1 default behaviors are preserved by construction and by the
    smoke runs above.
  - With `--config`, the case gate ids come from
    `load_case_set(manifest_path.parent)`; I verified independently that
    this set has 22 ids and is exactly equal to the manifest's declared
    entries, including `PY-M1-001` (the loader explicitly appends the parent
    anchor). The gate therefore opens to the full frozen census, not a
    subset.
  - `evaluator` resolves through the pre-existing `_resolve_evaluator`, and
    `cli_freeze_flags.evaluator = "m2"` yields `m2-eval-v1`; an explicit
    `--max-steps` overrides the frozen cap (precedence implemented in
    `_freeze_wiring` and covered by a test).
  - No signature of `execute_run`/`execute_pair` changed in this commit —
    the `evaluator`/`max_model_calls` parameters already existed from the
    freeze commit; this change only wires them through. The diff is minimal
    and touches nothing outside the three command functions and the new
    helper.
- **`tests/test_m2_cli_wiring.py` (new, 181 lines, 7 tests)** — the two
  gate tests (accept under config / reject by default) mirror my smoke runs;
  the run tests assert `m2-eval-v1` and 6 model calls under `--config`
  versus `m1-eval-v1`, `step_cap_exceeded` at 4 calls without it; the
  override test pins `--max-steps 4` over the frozen 6; the run-pair tests
  cover both the wired evaluator on both sides and the default-gate
  rejection. All are offline fake-provider tests.
- **`docs/experiments/m2-controlled-experiments.md` (+5 lines)** — the
  freeze section now documents `--config` and its exact effects, consistent
  with what I observed; no protocol value was altered.

### 8.3 M1 integrity and hygiene

- `git diff b167398..ff99f4d` touches exactly the three files above;
  `data/prompts/m1-v1.txt`, `config/pricing.json`,
  `data/cases/PY-M1-001.json`, and the M1 evidence records are a 0-byte
  diff.
- Red-line scan of the new/changed content: no internal task numbers,
  codenames, persona or account details, credentials, or local absolute
  paths; public documentation stays English-canonical; the synthetic-data
  warnings are untouched; no new dependency.
- Zero real-model calls: the only real-provider exercise in this re-review
  is the local-only preflight above (no network observed; the
  `api_key_present` check reads a local environment variable only).

### 8.4 Conclusion

The wiring fix does what its commit message claims, nothing more, and every
M1 default survives its absence. Both claimed defects are demonstrably
closed by my own reruns: the M2 case passes the gate only under `--config`,
and the frozen evaluator/step cap flow into run and run-pair while the M1
evaluator and cap 4 remain the defaults. **Verdict: PASS** for the rework.
The real-model batch remains gated on the separately authorized window and
is unblocked from the CLI-wiring side; thawing the batch session is the
planning desk's call, not this review's.
