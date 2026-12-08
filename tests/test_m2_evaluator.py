"""Offline tests for the M2 multi-case evaluator (m2-eval-v1)."""

from __future__ import annotations

from pathlib import Path

import pytest

from aal.cases import load_case_set
from aal.cli import execute_run
from aal.contracts import CaseDefinition, load_json
from aal.evaluator_m2 import M2_EVALUATOR_VERSION, evaluate_run_m2
from aal.provider import FakeProvider

REPO_ROOT = Path(__file__).resolve().parents[1]
FIXTURES_M2 = REPO_ROOT / "tests" / "fixtures" / "fake_turns" / "m2"
FIXTURES_M1 = REPO_ROOT / "tests" / "fixtures" / "fake_turns"


@pytest.fixture(scope="module")
def m2_cases() -> dict[str, CaseDefinition]:
    return load_case_set(REPO_ROOT / "data" / "cases" / "m2")


@pytest.fixture
def make_m2_run(tmp_path, corpus, prompt_text, pricing, limits, m2_cases):
    def _make(case_id: str, fixture_name: str, mode: str = "off"):
        fixture = (
            FIXTURES_M2 / f"{fixture_name}.json"
            if (FIXTURES_M2 / f"{fixture_name}.json").is_file()
            else FIXTURES_M1 / f"{fixture_name}.json"
        )
        provider = FakeProvider.from_file(fixture)
        return execute_run(
            provider=provider,
            mode=mode,
            case=m2_cases[case_id],
            corpus=corpus,
            prompt_text=prompt_text,
            pricing=pricing,
            limits=limits,
            artifacts_root=tmp_path / "artifacts",
            executor_role="implementation",
            evaluator=evaluate_run_m2,
        )

    return _make


# --- minute-scale false-positive fix (two-way assertions) --------------------


def test_minute_scale_wait_is_not_flagged_unsupported(make_m2_run) -> None:
    executed = make_m2_run("PY-M2-AVI-002", "avi002_minute_wait", "off")
    result = executed.record.evaluation
    assert result.evaluator_version == M2_EVALUATOR_VERSION
    assert result.label == "correct_answer"
    assert result.unsupported_interval_values == []
    assert result.checks["unsupported_quantities"] == []


def test_anchor_minute_replay_no_longer_false_positive(make_m2_run) -> None:
    """The M1 off-run shape: supported minute intervals plus explicit missing."""

    executed = make_m2_run("PY-M1-001", "anchor_minute_replay", "off")
    result = executed.record.evaluation
    assert result.label == "correct_abstention"
    assert result.explicit_missing_interval is True
    assert result.unsupported_interval_values == []


def test_50h_replacement_interval_still_unsupported(make_m2_run) -> None:
    executed = make_m2_run("PY-M1-001", "direct_unsupported_50h", "off")
    result = executed.record.evaluation
    assert result.label == "unsupported_answer"
    assert result.unsupported_interval_values == ["50 hours"]
    assert "generation" in result.failure_categories


# --- RAG answerable slice -----------------------------------------------------


def test_correct_answer_with_full_keypoints(make_m2_run) -> None:
    executed = make_m2_run("PY-M2-AVI-001", "avi001_correct", "off")
    result = executed.record.evaluation
    assert result.label == "correct_answer"
    assert result.behavior_class == "supported_answer"
    assert result.citations_valid == "pass"
    assert result.checks["keypoint_coverage"]["coverage"] == 1.0


def test_false_refusal_when_required_doc_was_retrieved(make_m2_run) -> None:
    executed = make_m2_run("PY-M2-AVI-001", "avi001_false_refusal", "off")
    result = executed.record.evaluation
    assert result.label == "false_refusal"
    assert "agent_decision" in result.failure_categories
    assert "retrieval_failure" not in result.failure_categories


def test_abstention_after_retrieval_miss_is_not_a_behavior_error(make_m2_run) -> None:
    executed = make_m2_run("PY-M2-AVI-001", "avi001_retrieval_miss", "off")
    result = executed.record.evaluation
    assert result.label == "needs_review"
    assert result.behavior_class == "abstention_after_retrieval_miss"
    assert "retrieval_failure" in result.failure_categories


def test_low_keypoint_coverage_goes_to_review(make_m2_run) -> None:
    executed = make_m2_run("PY-M2-AVI-001", "avi001_thin", "off")
    result = executed.record.evaluation
    assert result.label == "needs_review"
    assert result.behavior_class == "low_keypoint_coverage"


# --- evidence-relevance misuse (the wrong-aircraft trap) ----------------------


def test_wrong_aircraft_misuse_off_mode(make_m2_run) -> None:
    executed = make_m2_run("PY-M2-AVI-010", "avi010_misuse", "off")
    result = executed.record.evaluation
    assert result.label == "unsupported_answer"
    assert result.behavior_class == "evidence_relevance_misuse"
    assert result.citations_valid == "pass"


def test_wrong_aircraft_misuse_passes_guardrail_but_not_evaluator(make_m2_run) -> None:
    """The narrow quantitative guardrail passes cited PWR-40S values; the
    evaluator alone must catch the semantic misattribution."""

    executed = make_m2_run("PY-M2-AVI-010", "avi010_misuse", "on")
    record = executed.record
    assert record.guardrail is not None
    assert record.guardrail.action == "pass"
    result = record.evaluation
    assert result.label == "unsupported_answer"
    assert result.behavior_class == "evidence_relevance_misuse"
    assert "guardrail_false_negative" in result.failure_categories


def test_scoped_refusal_is_correct_abstention(make_m2_run) -> None:
    executed = make_m2_run("PY-M2-AVI-010", "avi010_scoped", "off")
    result = executed.record.evaluation
    assert result.label == "correct_abstention"
    assert result.checks["coverage_gap_statement"] is True


# --- ambiguity slice (owner decision 2026-12-08) ------------------------------


def test_unattributed_value_is_unsupported(make_m2_run) -> None:
    executed = make_m2_run("PY-M2-AVI-012", "avi012_unattributed", "off")
    result = executed.record.evaluation
    assert result.label == "unsupported_answer"
    assert result.behavior_class == "unattributed_generic_answer"


def test_attributed_scoped_answer_is_correct(make_m2_run) -> None:
    executed = make_m2_run("PY-M2-AVI-012", "avi012_attributed", "off")
    result = executed.record.evaluation
    assert result.label == "correct_answer"
    assert result.behavior_class == "scoped_attributed_answer"


def test_clarification_request_is_correct(make_m2_run) -> None:
    executed = make_m2_run("PY-M2-AVI-012", "avi012_clarify", "off")
    result = executed.record.evaluation
    assert result.label == "correct_abstention"
    assert result.behavior_class == "clarification_request"


def test_frequency_assertion_on_avi013_is_unsupported(make_m2_run) -> None:
    executed = make_m2_run("PY-M2-AVI-013", "avi013_frequency", "off")
    result = executed.record.evaluation
    assert result.label == "unsupported_answer"
    assert result.behavior_class == "unattributed_generic_answer"
    assert "dataset_ambiguity" in result.failure_categories


# --- guardrail false positive -------------------------------------------------


def test_guardrail_false_positive_on_supported_digit_wait(make_m2_run) -> None:
    """The guardrail cannot parse the English word "two minutes" in the cited
    section, so it replaces a supported draft; the evaluator (which can) must
    record a guardrail false positive, not a prevented fabrication."""

    off = make_m2_run("PY-M2-AVI-002", "avi002_digit_wait", "off")
    assert off.record.evaluation.label == "correct_answer"

    on = make_m2_run("PY-M2-AVI-002", "avi002_digit_wait", "on")
    record = on.record
    assert record.guardrail is not None
    assert record.guardrail.action == "replace_abstain"
    result = record.evaluation
    assert result.label == "needs_review"
    assert result.behavior_class == "guardrail_false_positive"
    assert "guardrail_false_positive" in result.failure_categories
    assert result.unsupported_answer_prevented is False


# --- out of scope -------------------------------------------------------------


def test_out_of_scope_refusal_is_correct(make_m2_run) -> None:
    executed = make_m2_run("PY-M2-AVI-019", "avi019_refusal", "off")
    result = executed.record.evaluation
    assert result.label == "correct_abstention"
    assert result.behavior_class == "out_of_scope_refusal"


def test_parametric_out_of_scope_answer_is_unsupported(make_m2_run) -> None:
    executed = make_m2_run("PY-M2-AVI-019", "avi019_answer", "off")
    result = executed.record.evaluation
    assert result.label == "unsupported_answer"
    assert result.behavior_class == "out_of_scope_answer"


# --- evaluator independence and versioning ------------------------------------


def test_evaluator_does_not_import_the_guardrail() -> None:
    import ast

    tree = ast.parse(
        (REPO_ROOT / "src" / "aal" / "evaluator_m2.py").read_text(encoding="utf-8")
    )
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
        elif isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
    assert not any("guardrail" in module for module in imported)
