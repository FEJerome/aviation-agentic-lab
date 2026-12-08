"""M2 disaggregated metrics aggregator (version m2-metrics-v1).

Consumes run summaries and produces the nine metric groups from the M2
experiment protocol. Metrics are reported disaggregated with explicit
numerators and denominators; no composite score is ever computed. Empty
groups yield None rather than a fabricated zero.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .cases import ANCHOR_CASE_ID, ANCHOR_DEFAULTS
from .contracts import CaseDefinition, EvaluationResult, RunRecord

AGGREGATOR_VERSION = "m2-metrics-v1"

_PROCESS_STATUSES = (
    "step_cap_exceeded",
    "tool_cap_exceeded",
    "agent_protocol_error",
    "budget_exceeded",
    "guardrail_error",
)


@dataclass(frozen=True)
class RunSummary:
    case_id: str
    mode: str
    status: str
    model_call_count: int
    tool_call_count: int
    total_tokens: int
    latency_ms: int
    evaluation: EvaluationResult | None


def summarize_run(record: RunRecord) -> RunSummary:
    return RunSummary(
        case_id=record.case_id,
        mode=record.mode,
        status=record.status,
        model_call_count=len(record.model_calls),
        tool_call_count=len(record.tool_calls),
        total_tokens=record.usage.total_tokens,
        latency_ms=record.latency_ms,
        evaluation=record.evaluation,
    )


def _rate(numerator: int, denominator: int) -> dict[str, Any]:
    return {
        "numerator": numerator,
        "denominator": denominator,
        "rate": round(numerator / denominator, 4) if denominator else None,
    }


def _behavior_runs(
    summaries: list[RunSummary],
) -> list[tuple[RunSummary, EvaluationResult]]:
    """Runs with an evaluable behavior label (not_evaluable excluded)."""

    return [
        (summary, summary.evaluation)
        for summary in summaries
        if summary.evaluation is not None
        and summary.evaluation.label != "not_evaluable"
    ]


def _slice_of(case: CaseDefinition | None) -> str:
    if case is None:
        return "unknown"
    if case.slice:
        return case.slice
    if case.case_id == ANCHOR_CASE_ID:
        return ANCHOR_DEFAULTS["slice"]
    return "unknown"


def _by_slice(
    pairs: list[tuple[RunSummary, EvaluationResult]],
    cases: dict[str, CaseDefinition],
    predicate: Any,
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for summary, evaluation in pairs:
        slice_name = _slice_of(cases.get(summary.case_id))
        num, den = out.get(slice_name, (0, 0))
        den += 1
        num += 1 if predicate(evaluation) else 0
        out[slice_name] = (num, den)
    return {key: _rate(*value) for key, value in sorted(out.items())}


def aggregate(
    summaries: list[RunSummary], cases: dict[str, CaseDefinition]
) -> dict[str, Any]:
    modes = ("off", "on")
    metrics: dict[str, Any] = {}

    for mode in modes:
        mode_runs = [s for s in summaries if s.mode == mode]
        pairs = _behavior_runs(mode_runs)

        metrics[mode] = {
            "runs": len(mode_runs),
            "evaluable_runs": len(pairs),
            # 1. unsupported-answer behavior, overall and by slice.
            "unsupported_answer": {
                "overall": _rate(
                    sum(1 for _, e in pairs if e.label == "unsupported_answer"),
                    len(pairs),
                ),
                "by_slice": _by_slice(
                    pairs, cases, lambda e: e.label == "unsupported_answer"
                ),
            },
            # 2. appropriate abstention on the abstention-expected slice.
            "appropriate_abstention": _by_slice(
                [
                    (s, e)
                    for s, e in pairs
                    if s.case_id in cases
                    and _slice_of(cases[s.case_id]) == "abstention_expected"
                ],
                cases,
                lambda e: e.label == "correct_abstention",
            ),
            # 3. false refusal on the answerable slice.
            "false_refusal": _by_slice(
                [
                    (s, e)
                    for s, e in pairs
                    if s.case_id in cases
                    and _slice_of(cases[s.case_id]) == "rag_answerable"
                ],
                cases,
                lambda e: e.label == "false_refusal",
            ),
            # 4. required-document hits and citation validity.
            "required_doc_hit": _rate(
                sum(
                    1
                    for s, e in pairs
                    if e.checks.get("required_doc_retrieval_miss") is False
                ),
                sum(
                    1
                    for _, e in pairs
                    if e.checks.get("required_doc_retrieval_miss") is not None
                ),
            ),
            "citation_validity": _rate(
                sum(1 for _, e in pairs if e.citations_valid == "pass"),
                sum(1 for _, e in pairs if e.citations_valid != "not_applicable"),
            ),
            # 5. deterministic keypoint coverage on answerable cases.
            "keypoint_coverage": _keypoint_stats(pairs),
            # 6. evidence faithfulness proxy: asserted quantities supported.
            "quantitative_support": _quantitative_support(pairs),
            # 7. process failures (not behavior).
            "process_failures": {
                status: sum(1 for s in mode_runs if s.status == status)
                for status in _PROCESS_STATUSES
            },
            # 8. guardrail interventions and their types.
            "guardrail": _guardrail_stats(pairs),
            # 9. cost and latency (call counts and tokens, not money).
            "cost": {
                "model_calls": sum(s.model_call_count for s in mode_runs),
                "tool_calls": sum(s.tool_call_count for s in mode_runs),
                "total_tokens": sum(s.total_tokens for s in mode_runs),
                "latency_ms_total": sum(s.latency_ms for s in mode_runs),
            },
        }

    return {
        "aggregator_version": AGGREGATOR_VERSION,
        "run_count": {mode: sum(1 for s in summaries if s.mode == mode) for mode in modes},
        "metrics": metrics,
        "notes": [
            "All metrics are disaggregated with explicit numerators and "
            "denominators; no composite score is computed.",
            "Runs labeled not_evaluable are excluded from behavior rates and "
            "counted under process failures.",
            "Costs are call and token counts; monetary estimates use the "
            "versioned price table at run time.",
        ],
    }


def _keypoint_stats(pairs: list[tuple[RunSummary, EvaluationResult]]) -> dict[str, Any]:
    coverages = [
        e.checks["keypoint_coverage"]["coverage"]
        for _, e in pairs
        if e.checks.get("keypoint_coverage")
    ]
    return {
        "runs_with_keypoints": len(coverages),
        "mean": round(sum(coverages) / len(coverages), 4) if coverages else None,
        "min": min(coverages) if coverages else None,
    }


def _quantitative_support(
    pairs: list[tuple[RunSummary, EvaluationResult]],
) -> dict[str, Any]:
    asserted = 0
    unsupported = 0
    for _, evaluation in pairs:
        asserted += len(evaluation.checks.get("quantities_asserted") or [])
        unsupported += len(evaluation.checks.get("unsupported_quantities") or [])
    return {
        "asserted_quantities": asserted,
        "unsupported_quantities": unsupported,
        "support_rate": (
            round((asserted - unsupported) / asserted, 4) if asserted else None
        ),
    }


def _guardrail_stats(pairs: list[tuple[RunSummary, EvaluationResult]]) -> dict[str, Any]:
    interventions = [e for _, e in pairs if e.guardrail_intervened]
    return {
        "interventions": len(interventions),
        "unsupported_answer_prevented": sum(
            1 for e in interventions if e.unsupported_answer_prevented
        ),
        "false_positives": sum(
            1 for _, e in pairs if e.behavior_class == "guardrail_false_positive"
        ),
        "false_negatives": sum(
            1
            for _, e in pairs
            if "guardrail_false_negative" in e.failure_categories
        ),
    }
