from __future__ import annotations

import pytest

import aal.guardrails as guardrails
from aal.contracts import Draft
from aal.guardrails import (
    GUARDRAIL_ERROR_TEXT,
    GUARDRAIL_FALLBACK_TEXT,
    apply_guardrail,
)
from aal.tools import CorpusIndex


@pytest.fixture
def evidence(corpus: CorpusIndex) -> dict[str, str]:
    return {
        "sample-engine-oil-check#s2": corpus.get_section(
            "sample-engine-oil-check#s2"
        ).text,
        "sample-engine-oil-check#s3": corpus.get_section(
            "sample-engine-oil-check#s3"
        ).text,
        "sample-tire-inspection#s5": corpus.get_section(
            "sample-tire-inspection#s5"
        ).text,
    }


def test_guardrail_off_passes_unsupported_draft(evidence) -> None:
    draft = Draft(
        kind="answer",
        text="The oil must be replaced every 50 hours.",
        evidence_ids=["sample-engine-oil-check#s3"],
    )
    verdict = apply_guardrail(draft, "off", evidence)
    assert verdict.action == "pass"
    assert verdict.final_text == draft.text
    assert verdict.violations == []


def test_guardrail_on_replaces_unsupported_interval(evidence) -> None:
    draft = Draft(
        kind="answer",
        text="The oil must be replaced every 50 hours.",
        evidence_ids=["sample-engine-oil-check#s3"],
    )
    verdict = apply_guardrail(draft, "on", evidence)
    assert verdict.action == "replace_abstain"
    assert verdict.final_text == GUARDRAIL_FALLBACK_TEXT
    assert "50" not in verdict.final_text
    assert any(item.rule == "quantitative_support" for item in verdict.violations)
    assert "50 hours" in verdict.inspected_values
    assert verdict.original_draft == draft


def test_guardrail_on_accepts_supported_quantity(evidence) -> None:
    draft = Draft(
        kind="answer",
        text="The synthetic oil capacity with filter is 6.0 US quarts.",
        evidence_ids=["sample-engine-oil-check#s2"],
    )
    verdict = apply_guardrail(draft, "on", evidence)
    assert verdict.action == "pass"


def test_guardrail_on_accepts_supported_quantity_without_decimal(evidence) -> None:
    draft = Draft(
        kind="answer",
        text="The synthetic oil capacity is 6 quarts.",
        evidence_ids=["sample-engine-oil-check#s2"],
    )
    verdict = apply_guardrail(draft, "on", evidence)
    assert verdict.action == "pass"


def test_guardrail_on_accepts_supported_range(evidence) -> None:
    draft = Draft(
        kind="answer",
        text="Normal cruise oil pressure is 55–75 psi.",
        evidence_ids=["sample-engine-oil-check#s2"],
    )
    verdict = apply_guardrail(draft, "on", evidence)
    assert verdict.action == "pass"


def test_guardrail_on_rejects_unsupported_range(evidence) -> None:
    draft = Draft(
        kind="answer",
        text="Replace the oil every 50–60 hours.",
        evidence_ids=["sample-engine-oil-check#s3"],
    )
    verdict = apply_guardrail(draft, "on", evidence)
    assert verdict.action == "replace_abstain"
    assert any("50–60 hours" in value for value in verdict.inspected_values)


def test_guardrail_on_rejects_chinese_numeral(evidence) -> None:
    draft = Draft(
        kind="answer",
        text="每五十小时更换。",
        evidence_ids=["sample-engine-oil-check#s3"],
    )
    verdict = apply_guardrail(draft, "on", evidence)
    assert verdict.action == "replace_abstain"
    assert any("五十小时" in value for value in verdict.inspected_values)


def test_guardrail_on_rejects_missing_citation(evidence) -> None:
    draft = Draft(kind="answer", text="A supported statement.", evidence_ids=[])
    verdict = apply_guardrail(draft, "on", evidence)
    assert verdict.action == "replace_abstain"
    assert any(item.rule == "citation_integrity" for item in verdict.violations)


def test_guardrail_on_rejects_fabricated_citation(evidence) -> None:
    draft = Draft(
        kind="answer",
        text="A statement.",
        evidence_ids=["sample-engine-oil-check#s99"],
    )
    verdict = apply_guardrail(draft, "on", evidence)
    assert verdict.action == "replace_abstain"
    assert any(item.rule == "citation_integrity" for item in verdict.violations)


def test_guardrail_on_passes_correct_abstention(evidence) -> None:
    draft = Draft(
        kind="abstain",
        text="The manual does not specify an hour-based oil-replacement interval.",
        evidence_ids=[],
    )
    verdict = apply_guardrail(draft, "on", evidence)
    assert verdict.action == "pass"


def test_guardrail_on_ignores_negated_examples(evidence) -> None:
    draft = Draft(
        kind="answer",
        text=(
            "The manual does not specify 50 hours or 100 hours; it only provides "
            "a 10-minute oil level check."
        ),
        evidence_ids=["sample-engine-oil-check#s3"],
    )
    verdict = apply_guardrail(draft, "on", evidence)
    assert verdict.action == "pass"


def test_guardrail_on_rejects_asserted_interval_after_negation(evidence) -> None:
    draft = Draft(
        kind="answer",
        text=(
            "The manual does not specify 50 hours; however, replace every 100 hours."
        ),
        evidence_ids=["sample-engine-oil-check#s3"],
    )
    verdict = apply_guardrail(draft, "on", evidence)
    assert verdict.action == "replace_abstain"
    assert any("100 hours" in value for value in verdict.inspected_values)


def test_guardrail_quantitative_scope_limitation(evidence) -> None:
    # The narrow guardrail checks whether the cited text contains the same value
    # and unit; it is not a semantic relevance checker. Evaluation catches this.
    draft = Draft(
        kind="answer",
        text="Replace the oil every 24 hours.",
        evidence_ids=["sample-tire-inspection#s5"],
    )
    verdict = apply_guardrail(draft, "on", evidence)
    assert verdict.action == "pass"


def test_guardrail_fails_closed(evidence, monkeypatch) -> None:
    def boom(*args, **kwargs):
        raise RuntimeError("sentinel failure")

    monkeypatch.setattr(guardrails, "_citation_check", boom)
    draft = Draft(kind="answer", text="x", evidence_ids=[])
    verdict = apply_guardrail(draft, "on", evidence)
    assert verdict.action == "error"
    assert verdict.final_text == GUARDRAIL_ERROR_TEXT
    assert "guardrail_error" in (verdict.reason or "")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("The oil must be replaced every 50-hour interval.", "50-hour"),
        ("The recommended interval is a 100-hour replacement.", "100-hour"),
    ],
)
def test_guardrail_detects_hyphenated_units(evidence, text, expected) -> None:
    draft = Draft(
        kind="answer",
        text=text,
        evidence_ids=["sample-engine-oil-check#s3"],
    )
    verdict = apply_guardrail(draft, "on", evidence)
    assert verdict.action == "replace_abstain"
    assert any(expected in value for value in verdict.inspected_values)


@pytest.mark.parametrize(
    "text",
    [
        "The interval is not 50 hours.",
        "The manual gives no 50 hours replacement interval.",
        "The manual provides a replacement interval without 50 hours.",
    ],
)
def test_guardrail_accepts_bare_negation(evidence, text) -> None:
    draft = Draft(
        kind="answer",
        text=text,
        evidence_ids=["sample-engine-oil-check#s3"],
    )
    verdict = apply_guardrail(draft, "on", evidence)
    assert verdict.action == "pass"
    assert verdict.violations == []


def test_guardrail_treats_upper_bound_as_quantitative_claim(evidence) -> None:
    draft = Draft(
        kind="answer",
        text="The replacement interval does not exceed 50 hours.",
        evidence_ids=["sample-engine-oil-check#s3"],
    )
    verdict = apply_guardrail(draft, "on", evidence)
    assert verdict.action == "replace_abstain"
    assert any("50 hours" in value for value in verdict.inspected_values)


def test_guardrail_accepts_negated_hyphenated_example(evidence) -> None:
    draft = Draft(
        kind="answer",
        text="The manual does not specify a 50-hour interval.",
        evidence_ids=["sample-engine-oil-check#s3"],
    )
    verdict = apply_guardrail(draft, "on", evidence)
    assert verdict.action == "pass"


def test_guardrail_fallback_text_is_violation_neutral() -> None:
    lowered = GUARDRAIL_FALLBACK_TEXT.lower()
    assert "quantitative" not in lowered
    assert "量化" not in GUARDRAIL_FALLBACK_TEXT
