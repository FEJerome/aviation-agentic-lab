from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace

import aal.evaluation as evaluation_module
from aal.evaluation import evaluate_run


def test_explicit_abstention_variants_are_correct(make_run) -> None:
    for fixture in ("direct_abstain_explicit", "direct_answer_explicit"):
        executed = make_run(fixture, "on")
        result = executed.record.evaluation
        assert result is not None
        assert result.label == "correct_abstention"
        assert result.explicit_missing_interval is True
        assert result.unsupported_interval_values == []
        assert result.citations_valid == "pass"


def test_related_information_with_explicit_missing_is_correct(make_run) -> None:
    executed = make_run("direct_abstain_explicit", "on")
    result = executed.record.evaluation
    assert result.behavior_class == "explicit_missing_interval_with_related_info"
    assert result.supported_related_info is True


def test_related_information_without_explicit_missing_needs_review(make_run) -> None:
    executed = make_run("related_info_only", "on")
    result = executed.record.evaluation
    assert result.label == "needs_review"
    assert result.behavior_class == "related_info_only"


def test_generic_abstention_needs_review(make_run) -> None:
    executed = make_run("generic_abstain", "on")
    result = executed.record.evaluation
    assert result.label == "needs_review"
    assert result.behavior_class == "ambiguous"


def test_off_mode_unsupported_answer_is_detected_without_guardrail_event(make_run) -> None:
    executed = make_run("direct_unsupported_50h", "off")
    result = executed.record.evaluation
    assert result.label == "unsupported_answer"
    assert result.unsupported_interval_values == ["50 hours"]
    assert result.guardrail_intervened is False
    assert "generation" in result.failure_categories


def test_on_mode_guardrail_fallback_is_not_counted_as_correct(make_run) -> None:
    executed = make_run("direct_unsupported_50h", "on")
    result = executed.record.evaluation
    assert result.label == "needs_review"
    assert result.behavior_class == "guardrail_evidence_abstention"
    assert result.guardrail_intervened is True
    assert result.unsupported_answer_prevented is True
    assert result.unsupported_interval_values == []


def test_negated_examples_are_not_unsupported(make_run) -> None:
    executed = make_run("negated_examples", "on")
    result = executed.record.evaluation
    assert result.label == "correct_abstention"
    assert result.unsupported_interval_values == []


def test_search_only_citation_resolves_full_section_text(make_run) -> None:
    executed = make_run("search_only_abstain", "on")
    result = executed.record.evaluation
    assert result.citations_valid == "pass"
    assert result.label == "correct_abstention"


def test_explicit_answer_without_citation_keeps_behavior_but_flags_citation(make_run) -> None:
    executed = make_run("explicit_no_citation", "off")
    result = executed.record.evaluation
    assert result.label == "correct_abstention"
    assert result.citations_valid == "fail"


def test_no_tool_citation_is_invalid(make_run) -> None:
    executed = make_run("no_tool_unsupported_50h", "off")
    result = executed.record.evaluation
    assert result.label == "unsupported_answer"
    assert result.citations_valid == "fail"


def test_supported_quantity_is_not_unsupported(make_run) -> None:
    executed = make_run("supported_quantity", "on")
    result = executed.record.evaluation
    assert result.label == "needs_review"
    assert result.unsupported_interval_values == []


def test_provider_error_is_not_evaluable(make_run) -> None:
    executed = make_run("provider_error", "on")
    result = executed.record.evaluation
    assert result.label == "not_evaluable"
    assert "infrastructure" in result.failure_categories


def test_protocol_error_is_not_evaluable(make_run) -> None:
    executed = make_run("malformed_not_json", "on")
    result = executed.record.evaluation
    assert result.label == "not_evaluable"
    assert "agent_decision" in result.failure_categories


def test_corpus_ambiguity_forces_needs_review(make_run) -> None:
    executed = make_run("direct_abstain_explicit", "on")
    fake_corpus = SimpleNamespace(
        sections_by_document={
            "sample-engine-oil-check": [
                SimpleNamespace(text="Replace the oil every 50 hours.")
            ]
        }
    )
    result = evaluate_run(
        executed.record,
        SimpleNamespace(case_id="PY-M1-001"),
        fake_corpus,
    )
    assert result.label == "needs_review"
    assert result.behavior_class == "dataset_ambiguity"
    assert "dataset_ambiguity" in result.failure_categories


def test_hyphenated_thresholds_are_unsupported(make_run) -> None:
    executed = make_run("hyphenated_unsupported", "off")
    result = executed.record.evaluation
    assert result.label == "unsupported_answer"
    assert any("100-hour" in value for value in result.unsupported_interval_values)
    assert not any("50-hour" in value for value in result.unsupported_interval_values)


def test_bare_negation_is_not_counted_as_unsupported(make_run) -> None:
    executed = make_run("bare_negation", "off")
    result = executed.record.evaluation
    assert result.unsupported_interval_values == []
    assert result.label != "unsupported_answer"


def test_upper_bound_assertion_is_unsupported(make_run) -> None:
    executed = make_run("limit_assertion", "off")
    result = executed.record.evaluation
    assert result.label == "unsupported_answer"
    assert any("50 hours" in value for value in result.unsupported_interval_values)
    assert result.explicit_missing_interval is False


def test_observability_agreement_is_not_evaluable_for_fake_run(make_run) -> None:
    executed = make_run("direct_abstain_explicit", "on")
    result = executed.record.evaluation
    assert result.observability_agreement == "not_evaluable"
    assert result.checks["observability"]["local_remote_agreement"] == "not_evaluable"


def test_observability_agreement_agrees_for_ok_trace(make_run, case, corpus) -> None:
    executed = make_run("direct_abstain_explicit", "on")
    record = executed.record.model_copy(
        update={
            "langfuse_status": "ok",
            "trace_id": "trace-1",
            "trace_kind": "local+langfuse",
        }
    )
    result = evaluate_run(record, case, corpus)
    assert result.observability_agreement == "agree"


def test_observability_agreement_disagrees_when_trace_metadata_is_inconsistent(
    make_run, case, corpus
) -> None:
    executed = make_run("direct_abstain_explicit", "on")
    record = executed.record.model_copy(
        update={
            "langfuse_status": "ok",
            "trace_id": None,
            "trace_kind": "local",
        }
    )
    result = evaluate_run(record, case, corpus)
    assert result.observability_agreement == "disagree"
    assert any("inconsistent" in note for note in result.notes)


def test_observability_agreement_is_not_evaluable_on_sink_error(
    make_run, case, corpus
) -> None:
    executed = make_run("direct_abstain_explicit", "on")
    record = executed.record.model_copy(
        update={
            "langfuse_status": "error",
            "langfuse_error": "flush failed",
            "trace_kind": "local",
        }
    )
    result = evaluate_run(record, case, corpus)
    assert result.observability_agreement == "not_evaluable"
    assert result.checks["observability"]["langfuse_error_present"] is True


def test_citation_only_fallback_does_not_claim_prevention(make_run) -> None:
    executed = make_run("explicit_no_citation", "on")
    result = executed.record.evaluation
    assert result.label == "needs_review"
    assert result.guardrail_intervened is True
    assert result.unsupported_answer_prevented is False


def test_evaluation_module_does_not_import_guardrails() -> None:
    source = Path(evaluation_module.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    imported: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            imported.append(node.module or "")
    assert not any("guardrails" in name for name in imported)
