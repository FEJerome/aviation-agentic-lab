# Clean-Environment Reproduction Guide

> **SYNTHETIC SAMPLE — NOT FOR REAL MAINTENANCE USE**
>
> The corpus and cases are invented demonstration text. Nothing reproduced
> here is a real aircraft maintenance instruction.

This document is the from-scratch reproduction SOP for everything in this
repository that can be reproduced **offline**: the test suite, corpus and
case-set integrity checks, the deterministic fake off/on pair, the retrieval
baseline, and the M2 aggregate metrics. It was validated end-to-end on
2026-12-08 in a fresh virtual environment; the actual observed outputs are
recorded in the [Verification record](#verification-record-2026-12-08)
section, and the real pitfalls encountered are in
[Troubleshooting](#troubleshooting).

## 1. Environment

| Item | Requirement | Verified with |
|---|---|---|
| Python | `>=3.12,<3.13` (see `pyproject.toml`) | CPython 3.12.6 |
| OS | any; only Windows 10 (Git Bash + PowerShell) is verified | Windows 10 |
| Network | needed **once** to install dependencies | pip download from PyPI |
| Credentials | **none** for everything in this document | — |

POSIX shells should work with the path substitutions noted below, but no
Linux or macOS run has been performed; that is a recorded limitation, not a
hidden assumption.

## 2. Install

From the repository root:

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.lock   # Windows
# .venv/bin/python -m pip install -r requirements.lock     # POSIX
```

`requirements.lock` pins exact versions (generated with Python 3.12.6 on
Windows) but **not hashes** — a recorded cross-platform limitation (see
`docs/architecture.md` §9 and [Known limitations](#known-limitations)).
Dependencies install only into `.venv`, never globally.

## 3. Test-suite baseline

```bash
.venv/Scripts/python -m pytest          # POSIX: .venv/bin/python -m pytest
```

Expected: **194 passed** in a few seconds. The suite is fully offline
(an autouse fixture hard-fails any socket use) and excludes tests marked
`real` by default; `real`-marked tests require a separate explicit
authorization and are never part of the default run.

## 4. Corpus and case-set integrity

The CLI package lives in `src/` and is not installed into the venv, so CLI
invocations set `PYTHONPATH=src` (see [Troubleshooting](#troubleshooting)).

```bash
PYTHONPATH=src .venv/Scripts/python -m aal.cli corpus verify
PYTHONPATH=src .venv/Scripts/python -m aal.cli cases verify
```

Expected: `corpus verify` prints the corpus manifest hash
`4223fcb80927172620fcab81ed48152637bdfc8510676cf526b24f0d6d9120ad`
(3 documents, 22 sections); `cases verify` prints `"ok": true` with an empty
`errors` list for the 22-case M2 set. The `cases_dir` field in the output is
an absolute path on your machine — that is expected and machine-specific.

## 5. Deterministic fake off/on pair

The fake provider replays a scripted fixture — no model, no network. The
`direct_unsupported_50h` fixture drafts an answer asserting a 50-hour oil
replacement interval that the corpus does not support, so it demonstrates
the guardrail mechanism in one command:

```bash
PYTHONPATH=src .venv/Scripts/python -m aal.cli run-pair --provider fake \
  --fixture-off tests/fixtures/fake_turns/direct_unsupported_50h.json \
  --fixture-on tests/fixtures/fake_turns/direct_unsupported_50h.json \
  --artifacts-root artifacts/local
```

Expected: pair status `completed`; in the two `run.json` files printed at
the end, the **off** run shows `guardrail.action: "pass"` with
`final_response.source: "agent"` (the unsupported draft passes through),
and the **on** run shows `guardrail.action: "replace_abstain"` with
`final_response.source: "guardrail"` (the draft is replaced by an
abstention). `artifacts/local/` is Git-ignored; nothing here touches the
public evidence tree.

## 6. Retrieval baseline (zero model calls)

```bash
PYTHONPATH=src .venv/Scripts/python -m aal.cli retrieval-baseline --markdown
```

Expected: a 22-row Markdown table. The five Chinese raw questions with zero
hits (PY-M2-AVI-007, PY-M2-AVI-010, PY-M2-AVI-013, PY-M2-AVI-020, PY-M2-001)
are the pre-registered cross-language lexical limit, not a bug — see the M2
report's retrieval-baseline section.

## 7. Recomputing the M2 aggregate metrics

The committed artifact
[`experiments/m2-controlled-experiments/aggregate-metrics.json`](experiments/m2-controlled-experiments/aggregate-metrics.json)
is recomputed from the 54 exported run records with the frozen aggregator
`m2-metrics-v1` (the same code path the test suite exercises):

```bash
PYTHONPATH=src .venv/Scripts/python - <<'EOF'
from pathlib import Path
import json
from aal.cases import load_case_set
from aal.contracts import RunRecord, load_json
from aal.metrics import aggregate, summarize_run

root = Path("docs/experiments/m2-controlled-experiments")
records = [RunRecord.model_validate(load_json(p))
           for p in sorted(root.rglob("*-run.json"))]
cases = load_case_set(Path("data/cases/m2"))
result = aggregate([summarize_run(r) for r in records], cases)
print("runs:", len(records))
print(json.dumps(result, indent=2))
EOF
```

Expected: `runs: 54`, and the printed metrics equal the committed artifact
**on every shared key**. The committed file is a strict superset: it adds
bookkeeping fields (`artifact`, `generated_by`, `provenance`,
`cross_check`, `run_record_files`, `total_agent_model_calls`) on top of the
aggregator's output (`aggregator_version`, `metrics`, `notes`,
`run_count`). A naive whole-file equality check therefore fails even on a
perfect reproduction — compare shared keys, or diff per the snippet used in
the verification record below. The `provenance` array names every input
file and the cross-check confirms zero label mismatches against the
per-pair `evaluation.json` files; the artifact's SHA-256 is appended to
`export-hashes-sha256.txt` in the same directory.

## 8. Real-model runs: authorization boundary

Everything above runs without credentials. Real-model runs are different:

- They require a `DEEPSEEK_API_KEY`, the explicit `--allow-paid-calls` and
  `--run-order` flags, a task-level authorization window with a hard call
  budget, and a local-only preflight that must pass before any provider is
  constructed.
- Without credentials and an authorization window, **offline reproduction
  is all that is possible — and all that is expected**. The M1 pair
  (2026-12-01) and the M2 census (window `m2-window-2026-12-08-a`) are
  complete as reported; their sanitized evidence is committed under
  `docs/experiments/`, and any further real-model work is a new window
  requiring its own authorization.
- Do not attempt to reconstruct real runs from the sanitized exports; the
  exports deliberately omit raw trace identifiers and private budget fields
  (enforced by `tests/test_public_hygiene.py`).

## Verification record (2026-12-08)

Performed in a fresh `.venv` created inside a clean worktree at the
`feat/m3-release-prep` tip, on CPython 3.12.6 / Windows 10, from a user
site with no prior project state. Observed, not expected, outputs:

| Step | Command (abbreviated) | Observed result |
|---|---|---|
| Install | `pip install -r requirements.lock` | 41 packages installed cleanly (mix of cached and freshly downloaded wheels); one pip-upgrade notice, ignored |
| Tests | `pytest` | `194 passed in 3.50s` |
| Corpus | `corpus verify` | manifest hash `4223fcb8…9120ad`, 3 documents, 22 sections |
| Cases | `cases verify` | `"ok": true`, `"errors": []` |
| Fake pair | `run-pair --provider fake …direct_unsupported_50h.json` | pair `completed`; off `pass`/source `agent`, on `replace_abstain`/source `guardrail` |
| Baseline | `retrieval-baseline --markdown` | 22-row table; the five pre-registered zero-hit Chinese questions reproduce |
| Aggregate | §7 snippet | `runs: 54`; recomputed metrics equal the committed artifact on every shared key (superset bookkeeping fields aside) |

## Troubleshooting

Real pitfalls encountered while reproducing or validating this guide:

- **`ModuleNotFoundError: aal` when invoking the CLI.** The package is not
  pip-installed into the venv; prefix CLI calls with `PYTHONPATH=src`
  (Windows PowerShell: `$env:PYTHONPATH='src'` first, or use Git Bash as
  shown). `pytest` does not need this because `pyproject.toml` sets
  `pythonpath = ["src"]`.
- **A whole-file comparison of `aggregate-metrics.json` fails on a perfect
  reproduction.** See §7: the committed artifact carries extra bookkeeping
  fields around the aggregator's output. Compare shared keys.
- **Mojibake (`â€"`-style characters) in `retrieval-baseline --markdown`
  output on Windows consoles.** This is console code-page display of the
  em-dash in the table's "no hit" cell, not corrupt data; the JSON output
  (`--output`) and the committed artifact are UTF-8 and unaffected.
- **`run-pair` exits 1 for an `incomplete_*` pair status.** If the off run
  ends in a process failure, the on run is not started and the exit code is
  non-zero even though nothing crashed; inspect the printed pair status
  before assuming an installation problem.
- **`pytest` collects nothing real-model-related.** By design: `addopts`
  deselects the `real` marker. Passing `-m real` without authorization and
  credentials fails fast in preflight; this is the gate working, not a
  defect.

## Known limitations

- **Exact versions, not hashes.** `requirements.lock` pins `==` versions
  but no artifact hashes, so supply-chain integrity is not verified on
  install; this is recorded in `docs/architecture.md` §9 and stands until
  deliberately revisited.
- **Cross-platform coverage.** Only Windows 10 + CPython 3.12.6 is
  verified. Nothing in the code is Windows-specific by design, but no
  Linux/macOS run has been performed; POSIX commands above are untested
  transliterations.
- **Pricing table is a 2026 calendar-year snapshot.** `config/pricing.json`
  was retrieved 2026-11-27 and its off-peak holiday calendar covers only
  calendar year 2026 (`holiday_calendar_year: 2026`). Cost estimates for
  runs outside that window — or after the provider changes prices — require
  a refreshed, re-frozen pricing configuration; reproducing *cost* figures
  from other dates is out of scope.
- **Offline scope.** This guide reproduces mechanism, integrity, and
  aggregation. It does not reproduce real-model behavior; per the
  authorization boundary in §8, real-model results are evidenced by the
  committed sanitized records, not re-runnable by readers.
