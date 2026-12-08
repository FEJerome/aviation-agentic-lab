"""M2 configuration freeze tests: step-cap declaration, hash template,
step-cap plumbing, and offline preflight reuse."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from aal.cases import load_case_set
from aal.cli import execute_run
from aal.contracts import (
    CaseDefinition,
    PricingConfig,
    build_config_hashes,
    load_json,
)
from aal.evaluator_m2 import M2_EVALUATOR_VERSION, evaluate_run_m2
from aal.metrics import AGGREGATOR_VERSION
from aal.provider import FakeProvider, preflight
from aal.retrieval_baseline import BASELINE_VERSION
from aal.tools import CorpusIndex

REPO_ROOT = Path(__file__).resolve().parents[1]
FREEZE = REPO_ROOT / "config" / "m2-experiment.json"
FIXTURES_M2 = REPO_ROOT / "tests" / "fixtures" / "fake_turns" / "m2"


@pytest.fixture(scope="module")
def freeze() -> dict:
    return load_json(FREEZE)


@pytest.fixture(scope="module")
def m2_cases() -> dict[str, CaseDefinition]:
    return load_case_set(REPO_ROOT / "data" / "cases" / "m2")


def test_freeze_file_declares_step_cap_six(freeze: dict) -> None:
    assert freeze["experiment"] == "m2-controlled-experiments"
    assert freeze["step_cap"] == 6
    assert freeze["tool_call_cap"] == 8
    assert freeze["cli_freeze_flags"] == {"max_steps": 6, "evaluator": "m2"}
    assert "not directly comparable" in freeze["step_cap_declaration"]
    assert "before any real-model observation" in freeze["rerun_trigger"]


def test_freeze_file_versions_match_code(freeze: dict) -> None:
    assert freeze["evaluator_version"] == M2_EVALUATOR_VERSION
    assert freeze["retrieval_baseline_version"] == BASELINE_VERSION
    assert freeze["aggregator_version"] == AGGREGATOR_VERSION


def test_freeze_hashes_reproduce(freeze: dict) -> None:
    corpus = CorpusIndex.load(REPO_ROOT / "data" / "corpus")
    case = CaseDefinition.model_validate(
        load_json(REPO_ROOT / "data" / "cases" / "PY-M1-001.json")
    )
    pricing = PricingConfig.model_validate(
        load_json(REPO_ROOT / "config" / "pricing.json")
    )
    prompt_text = (REPO_ROOT / "data" / "prompts" / "m1-v1.txt").read_text(
        encoding="utf-8"
    )
    live = build_config_hashes(
        prompt_text=prompt_text,
        corpus_manifest_hash=corpus.manifest_hash,
        case=case,
        pricing=pricing,
    )
    frozen = dict(freeze["config_hashes"])
    # The case hash is per case and lives in the case-set manifest.
    del live["case_sha256"]
    assert frozen == live


def test_report_records_the_step_cap_declaration() -> None:
    report = (REPO_ROOT / "docs" / "experiments" / "m2-controlled-experiments.md").read_text(
        encoding="utf-8"
    )
    assert "Step cap = 6" in report
    assert "not directly comparable" in report
    assert "m2-experiment.json" in report or "config/m2-experiment.json" in report


def _run_with_cap(tmp_path, corpus, prompt_text, pricing, limits, m2_cases, cap):
    provider = FakeProvider.from_file(FIXTURES_M2 / "six_step_draft.json")
    return execute_run(
        provider=provider,
        mode="off",
        case=m2_cases["PY-M2-AVI-001"],
        corpus=corpus,
        prompt_text=prompt_text,
        pricing=pricing,
        limits=limits,
        artifacts_root=tmp_path / "artifacts",
        executor_role="implementation",
        evaluator=evaluate_run_m2,
        max_model_calls=cap,
    )


def test_step_cap_six_allows_six_step_completion(
    tmp_path, corpus, prompt_text, pricing, limits, m2_cases
) -> None:
    executed = _run_with_cap(
        tmp_path, corpus, prompt_text, pricing, limits, m2_cases, 6
    )
    assert executed.record.status == "completed"
    assert len(executed.record.model_calls) == 6
    # The declared cap is visible in the run events.
    events = executed.events_path.read_text(encoding="utf-8")
    start = json.loads(events.splitlines()[0])
    assert start["payload"]["max_model_calls"] == 6


def test_default_cap_four_still_kills_the_same_run(
    tmp_path, corpus, prompt_text, pricing, limits, m2_cases
) -> None:
    executed = _run_with_cap(
        tmp_path, corpus, prompt_text, pricing, limits, m2_cases, None
    )
    assert executed.record.status == "step_cap_exceeded"
    assert len(executed.record.model_calls) == 4


def test_offline_preflight_passes_for_an_m2_case(
    tmp_path, corpus, prompt_text, pricing, limits, m2_cases
) -> None:
    """Preflight reuse check: the M1 local-only preflight machinery accepts an
    M2 case offline (fake provider, no network, no real gate)."""

    report = preflight(
        provider="fake",
        corpus=corpus,
        case=m2_cases["PY-M2-AVI-010"],
        prompt_text=prompt_text,
        pricing=pricing,
        limits=limits,
        artifacts_root=tmp_path / "artifacts",
        run_order=None,
        env={},
        allowed_case_ids=set(m2_cases),
    )
    assert report.ok, [check.model_dump() for check in report.checks if not check.ok]


def test_preflight_default_gate_still_rejects_m2_cases(
    tmp_path, corpus, prompt_text, pricing, limits, m2_cases
) -> None:
    """Without an explicit M2 authorization, the M1-era case gate is intact."""

    report = preflight(
        provider="fake",
        corpus=corpus,
        case=m2_cases["PY-M2-AVI-010"],
        prompt_text=prompt_text,
        pricing=pricing,
        limits=limits,
        artifacts_root=tmp_path / "artifacts",
        run_order=None,
        env={},
    )
    case_check = next(check for check in report.checks if check.name == "case_id")
    assert case_check.ok is False
