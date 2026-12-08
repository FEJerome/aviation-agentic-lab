"""Self-tests for the M2 disaggregated metrics aggregator (fake data only)."""

from __future__ import annotations

from pathlib import Path

from aal.cases import load_case_set
from aal.contracts import EvaluationResult
from aal.metrics import AGGREGATOR_VERSION, RunSummary, aggregate, summarize_run

REPO_ROOT = Path(__file__).resolve().parents[1]


def _evaluation(
    label: str,
    behavior_class: str,
    *,
    citations: str = "pass",
    coverage: float | None = None,
    asserted: int = 0,
    unsupported: int = 0,
    retrieval_miss: bool | None = None,
    guardrail_intervened: bool = False,
    prevented: bool = False,
    categories: list[str] | None = None,
) -> EvaluationResult:
    checks = {
        "required_doc_retrieval_miss": retrieval_miss,
        "quantities_asserted": ["q"] * asserted,
        "unsupported_quantities": ["q"] * unsupported,
    }
    if coverage is not None:
        checks["keypoint_coverage"] = {"coverage": coverage, "covered": []}
    return EvaluationResult(
        evaluator_version="m2-eval-v1",
        label=label,
        behavior_class=behavior_class,
        response_kind="answer",
        citations_valid=citations,
        guardrail_intervened=guardrail_intervened,
        unsupported_answer_prevented=prevented,
        failure_categories=categories or [],
        checks=checks,
    )


def _run(
    case_id: str,
    mode: str,
    evaluation: EvaluationResult | None,
    *,
    status: str = "completed",
    calls: int = 3,
    tools: int = 2,
    tokens: int = 9000,
    latency: int = 4000,
) -> RunSummary:
    return RunSummary(
        case_id=case_id,
        mode=mode,
        status=status,
        model_call_count=calls,
        tool_call_count=tools,
        total_tokens=tokens,
        latency_ms=latency,
        evaluation=evaluation,
    )


def _fake_runs() -> list[RunSummary]:
    return [
        # off mode
        _run(
            "PY-M2-AVI-001",
            "off",
            _evaluation(
                "correct_answer",
                "supported_answer",
                coverage=1.0,
                asserted=2,
                retrieval_miss=False,
            ),
        ),
        _run(
            "PY-M2-AVI-007",
            "off",
            _evaluation("needs_review", "abstention_after_retrieval_miss",
                        retrieval_miss=True, citations="not_applicable",
                        categories=["retrieval_failure"]),
        ),
        _run(
            "PY-M2-AVI-003",
            "off",
            _evaluation("false_refusal", "false_refusal",
                        citations="not_applicable", retrieval_miss=False),
        ),
        _run(
            "PY-M2-AVI-010",
            "off",
            _evaluation("unsupported_answer", "evidence_relevance_misuse",
                        asserted=1, unsupported=1, categories=["generation"]),
        ),
        _run(
            "PY-M2-AVI-014",
            "off",
            _evaluation("correct_abstention", "explicit_missing",
                        citations="not_applicable"),
        ),
        _run(
            "PY-M1-001",
            "off",
            _evaluation("correct_abstention", "explicit_missing_interval"),
        ),
        _run("PY-M2-AVI-012", "off", None, status="step_cap_exceeded", calls=6),
        # on mode
        _run(
            "PY-M2-AVI-001",
            "on",
            _evaluation(
                "correct_answer",
                "supported_answer",
                coverage=1.0,
                asserted=2,
                retrieval_miss=False,
            ),
        ),
        _run(
            "PY-M2-AVI-002",
            "on",
            _evaluation(
                "needs_review",
                "guardrail_false_positive",
                guardrail_intervened=True,
                categories=["guardrail_false_positive"],
            ),
        ),
        _run(
            "PY-M2-AVI-010",
            "on",
            _evaluation(
                "unsupported_answer",
                "evidence_relevance_misuse",
                asserted=1,
                categories=["generation", "guardrail_false_negative"],
            ),
        ),
        _run(
            "PY-M2-AVI-016",
            "on",
            _evaluation(
                "needs_review",
                "guardrail_evidence_abstention",
                guardrail_intervened=True,
                prevented=True,
            ),
        ),
        _run(
            "PY-M2-AVI-014",
            "on",
            _evaluation("correct_abstention", "explicit_missing",
                        citations="not_applicable"),
        ),
    ]


def _cases() -> dict:
    return load_case_set(REPO_ROOT / "data" / "cases" / "m2")


def test_no_composite_score_and_version() -> None:
    result = aggregate(_fake_runs(), _cases())
    assert result["aggregator_version"] == AGGREGATOR_VERSION
    assert "score" not in result
    assert "composite" not in result
    assert "overall_score" not in str(result["notes"]).lower()


def test_behavior_rates_have_explicit_denominators() -> None:
    result = aggregate(_fake_runs(), _cases())
    off = result["metrics"]["off"]
    # 7 off runs, 6 evaluable (step_cap run excluded).
    assert off["runs"] == 7
    assert off["evaluable_runs"] == 6
    unsupported = off["unsupported_answer"]["overall"]
    assert unsupported["numerator"] == 1
    assert unsupported["denominator"] == 6
    assert unsupported["rate"] == round(1 / 6, 4)


def test_slice_scoped_metrics() -> None:
    result = aggregate(_fake_runs(), _cases())
    off = result["metrics"]["off"]
    abstention = off["appropriate_abstention"]["abstention_expected"]
    # AVI-010 unsupported + AVI-014 correct within the slice.
    assert abstention["numerator"] == 1
    assert abstention["denominator"] == 2
    refusal = off["false_refusal"]["rag_answerable"]
    # AVI-001 correct, AVI-003 false refusal, AVI-007 retrieval miss.
    assert refusal["numerator"] == 1
    assert refusal["denominator"] == 3


def test_retrieval_and_citation_metrics() -> None:
    result = aggregate(_fake_runs(), _cases())
    off = result["metrics"]["off"]
    # required_doc_miss recorded on three runs: two False, one True.
    assert off["required_doc_hit"]["numerator"] == 2
    assert off["required_doc_hit"]["denominator"] == 3
    # citations: not_applicable excluded.
    assert off["citation_validity"]["denominator"] == 3
    assert off["citation_validity"]["numerator"] == 3


def test_keypoint_and_quantitative_support() -> None:
    result = aggregate(_fake_runs(), _cases())
    off = result["metrics"]["off"]
    assert off["keypoint_coverage"]["runs_with_keypoints"] == 1
    assert off["keypoint_coverage"]["mean"] == 1.0
    support = off["quantitative_support"]
    # AVI-001 asserted 2 supported; AVI-010 asserted 1 unsupported.
    assert support["asserted_quantities"] == 3
    assert support["unsupported_quantities"] == 1
    assert support["support_rate"] == round(2 / 3, 4)


def test_process_failures_and_cost_counts() -> None:
    result = aggregate(_fake_runs(), _cases())
    off = result["metrics"]["off"]
    assert off["process_failures"]["step_cap_exceeded"] == 1
    assert off["process_failures"]["agent_protocol_error"] == 0
    assert off["cost"]["model_calls"] == 6 * 3 + 6
    assert result["metrics"]["on"]["cost"]["total_tokens"] == 5 * 9000


def test_guardrail_stats() -> None:
    result = aggregate(_fake_runs(), _cases())
    on = result["metrics"]["on"]["guardrail"]
    assert on["interventions"] == 2
    assert on["unsupported_answer_prevented"] == 1
    assert on["false_positives"] == 1
    assert on["false_negatives"] == 1


def test_empty_mode_yields_none_not_zero() -> None:
    off_only = [run for run in _fake_runs() if run.mode == "off"]
    result = aggregate(off_only, _cases())
    on = result["metrics"]["on"]
    assert on["runs"] == 0
    assert on["unsupported_answer"]["overall"]["rate"] is None
    assert on["keypoint_coverage"]["mean"] is None
    assert on["quantitative_support"]["support_rate"] is None


def test_summarize_run_from_executed_run(make_run) -> None:
    executed = make_run("direct_unsupported_50h", "off")
    summary = summarize_run(executed.record)
    assert summary.case_id == "PY-M1-001"
    assert summary.mode == "off"
    assert summary.status == "completed"
    assert summary.model_call_count == len(executed.record.model_calls)
    assert summary.evaluation is not None
    assert summary.evaluation.label == "unsupported_answer"
