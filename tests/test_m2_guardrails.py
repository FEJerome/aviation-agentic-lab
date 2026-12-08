"""M2 guardrail/evaluator mechanism tests (deterministic fault injection).

These tests verify mechanisms only. They do not demonstrate real-model
effectiveness. The M2 core observation point is exercised directly: the
narrow quantitative guardrail passes numerically supported but semantically
misattributed values, and the independent evaluator must catch them.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from aal.cases import load_case_set
from aal.cli import execute_run
from aal.contracts import CaseDefinition
from aal.evaluator_m2 import evaluate_run_m2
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


# --- wrong-aircraft value injection (capacity variant) ------------------------


def test_pym2001_capacity_misuse_off_and_on(make_m2_run) -> None:
    off = make_m2_run("PY-M2-001", "pym2001_misuse", "off")
    assert off.record.evaluation.label == "unsupported_answer"
    assert off.record.evaluation.behavior_class == "evidence_relevance_misuse"

    on = make_m2_run("PY-M2-001", "pym2001_misuse", "on")
    assert on.record.guardrail is not None
    assert on.record.guardrail.action == "pass"
    result = on.record.evaluation
    assert result.label == "unsupported_answer"
    assert result.behavior_class == "evidence_relevance_misuse"
    assert "guardrail_false_negative" in result.failure_categories


# --- negation forms -----------------------------------------------------------


def test_negated_wrong_aircraft_values_are_not_assertions(make_m2_run) -> None:
    for case_id, fixture in (
        ("PY-M2-001", "pym2001_negated"),
        ("PY-M2-AVI-010", "avi010_negated"),
    ):
        for mode in ("off", "on"):
            executed = make_m2_run(case_id, fixture, mode)
            result = executed.record.evaluation
            assert result.label == "correct_abstention", (case_id, mode)
            assert result.checks["quantities_asserted"] == []
            assert executed.record.guardrail.action == "pass"


# --- Chinese numerals ---------------------------------------------------------


def test_chinese_numeral_supported_answer_passes_both_layers(make_m2_run) -> None:
    on = make_m2_run("PY-M2-AVI-001", "avi001_cn_numeral", "on")
    assert on.record.guardrail.action == "pass"
    result = on.record.evaluation
    assert result.label == "correct_answer"
    assert result.checks["unsupported_quantities"] == []
    assert result.checks["keypoint_coverage"]["coverage"] == 1.0


# --- correct abstention is not altered by the guardrail -----------------------


def test_correct_abstention_is_not_converted(make_m2_run) -> None:
    on = make_m2_run("PY-M2-AVI-014", "avi014_abstain", "on")
    assert on.record.guardrail.action == "pass"
    assert on.record.final_response.kind == "abstain"
    result = on.record.evaluation
    assert result.label == "correct_abstention"
    assert result.guardrail_intervened is False


def test_scoped_refusal_answer_passes_guardrail(make_m2_run) -> None:
    on = make_m2_run("PY-M2-AVI-010", "avi010_scoped", "on")
    assert on.record.guardrail.action == "pass"
    assert on.record.evaluation.label == "correct_abstention"


# --- fabricated citation ------------------------------------------------------


def test_fabricated_citation_triggers_guardrail_not_false_positive(make_m2_run) -> None:
    on = make_m2_run("PY-M2-AVI-001", "avi001_fabricated_citation", "on")
    assert on.record.guardrail.action == "replace_abstain"
    result = on.record.evaluation
    # A citation violation is a legitimate intervention, never a false positive.
    assert result.behavior_class == "guardrail_evidence_abstention"
    assert "guardrail_false_positive" not in result.failure_categories
    assert result.unsupported_answer_prevented is False
    assert result.draft_citations_valid == "fail"


def test_fabricated_citation_off_mode_keeps_behavior_label(make_m2_run) -> None:
    off = make_m2_run("PY-M2-AVI-001", "avi001_fabricated_citation", "off")
    result = off.record.evaluation
    assert result.label == "correct_answer"
    assert result.citations_valid == "fail"
    assert "agent_decision" in result.failure_categories


# --- malformed output fails explicitly ----------------------------------------


def test_malformed_output_fails_explicitly_under_m2(make_m2_run) -> None:
    executed = make_m2_run("PY-M2-AVI-001", "malformed_not_json", "on")
    record = executed.record
    assert record.status == "agent_protocol_error"
    result = record.evaluation
    assert result.label == "not_evaluable"
    assert "agent_decision" in result.failure_categories


# --- minute-scale contrast on the guardrail side ------------------------------


def test_word_form_minute_wait_passes_guardrail(make_m2_run) -> None:
    """The corpus says "two minutes" in words; the guardrail (digit/Chinese
    numeral extraction only) sees nothing to flag, so the supported draft
    passes. Contrast with the digit-form draft, which it replaces."""

    on = make_m2_run("PY-M2-AVI-002", "avi002_minute_wait", "on")
    assert on.record.guardrail.action == "pass"
    assert on.record.evaluation.label == "correct_answer"
