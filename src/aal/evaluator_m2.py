"""M2 multi-case evaluator (version m2-eval-v1).

Extends the M1 single-case evaluator to the 22-case M2 set:

- behavior labels are routed by the case's expected behavior and slice;
- the minute-scale false positive is fixed: time quantities that are supported
  by evidence from the same run, and minute-scale check/wait/settle intervals
  in a documented-procedure context, are not flagged as unsupported. An
  unsupported hour-based replacement interval is still flagged;
- evidence-relevance misuse (numerically supported but semantically
  misattributed values, the wrong-aircraft trap) is detected and labeled
  separately from citation validity: a guardrail PASS is not answer quality;
- the ambiguity slice follows the 2026-12-08 owner decision: clarification,
  an attributed answer, or an explicit missing statement are all acceptable,
  with boundary cases marked needs_review rather than forced into a binary.

This module deliberately does not import the guardrail implementation. Its
quantity extraction is an independent copy extended with English number
words and a wider documented-procedure context. Shared helpers for citation
status, observability agreement, and evidence harvesting come from the M1
evaluator module; the guardrail is never consulted.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from .contracts import (
    CaseDefinition,
    EvaluationResult,
    RunRecord,
)
from .evaluation import (
    _citation_status,
    _explicit_missing_interval,
    _observability_agreement,
    _parse_cn_number,
    _run_evidence_texts,
)
from .tools import CorpusIndex

M2_EVALUATOR_VERSION = "m2-eval-v1"

# ---------------------------------------------------------------------------
# Independent quantity extraction (extended copy; no guardrail import)
# ---------------------------------------------------------------------------

_UNIT_PATTERN = (
    r"(?P<unit>"
    r"(?:US\s+)?quarts?|qt|夸脱|"
    r"hours?|hrs?|h(?![A-Za-z])|飞行小时|小时|"
    r"minutes?|mins?|分钟|"
    r"days?|天|日|"
    r"psi|磅/平方英寸|"
    r"°\s*C|摄氏度|celsius|"
    r"N·m|Nm|牛·米|"
    r"mm|毫米|"
    r"%|％|"
    r"USD|CNY|美元|元|¥|￥|\$"
    r")"
)

_NUMBER_RE = re.compile(
    r"(?<![A-Za-z0-9])(?P<v1>\d+(?:\.\d+)?)"
    r"(?:\s*[–—\-~至到]\s*(?P<v2>\d+(?:\.\d+)?))?"
    r"\s*(?:-\s*)?"
    + _UNIT_PATTERN,
    re.IGNORECASE,
)
_CN_NUMBER_RE = re.compile(
    r"(?P<cn>[零一二三四五六七八九十百千万两]+)\s*" + _UNIT_PATTERN
)
_EN_WORD_NUMBER_RE = re.compile(
    r"(?<![A-Za-z])(?P<en>one|two|three|four|five|six|seven|eight|nine|ten|"
    r"eleven|twelve)\s+" + _UNIT_PATTERN,
    re.IGNORECASE,
)
_EN_WORD_VALUES = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
}

_CN_DIGITS = {
    "零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5,
    "六": 6, "七": 7, "八": 8, "九": 9,
}
_CN_UNITS = {"十": 10, "百": 100, "千": 1000}

_META_NEGATION = re.compile(
    r"(?:"
    r"未(?:规定|提供|说明|给出|包含|含|记载|提及|明确)|"
    r"没有(?:规定|提供|说明|给出|包含|含|记载|提及|明确)|"
    r"无(?:规定|提供|说明|给出|包含|含|记载|提及|明确)|"
    r"不(?:包含|含|提供|说明|规定|适用)|"
    r"not\s+(?:specify|specified|provide|provided|state|stated|give|given|"
    r"contain|include|mention|recommend|recommended|require|required|"
    r"apply|applied|applicable|use|used|imply|implied|list|listed)|"
    r"(?:doesn't|didn't|does\s+not|did\s+not)\s+(?:specify|provide|state|"
    r"give|contain|include|mention|recommend|require|apply|imply|list)|"
    r"no\s+(?:specified|stated|provided)"
    r")",
    re.IGNORECASE,
)
_LIMIT_ASSERTION = re.compile(
    r"(?:"
    r"(?:does|do|did|must|shall|should|will|would|can|could)\s+not\s+"
    r"(?:exceed|be\s+more\s+than|be\s+greater\s+than|go\s+beyond|be\s+over)|"
    r"(?:doesn't|don't|didn't|mustn't|shouldn't|won't|can't|couldn't)\s+"
    r"(?:exceed|be\s+more\s+than|be\s+greater\s+than|go\s+beyond|be\s+over)|"
    r"no\s+more\s+than|not\s+more\s+than|at\s+most|up\s+to|maximum\s+of"
    r")",
    re.IGNORECASE,
)
_CONTRAST = re.compile(
    r"(?:但|但是|然而|不过|却|but|however|although|though)", re.IGNORECASE
)
# Chinese negation often follows the quantity ("6.0 夸脱容量不适用于 …").
_POST_NEGATION = re.compile(
    r"^\s*(?:容量|数值|范围|值|数据)?\s*(?:不适用于|不适用|并非|并不是|不是|而非)"
)
_REPLACEMENT_CONTEXT = re.compile(
    r"(?:更换|替换|更換|换油|replacement|replace|change)", re.IGNORECASE
)
_GENERIC_INTERVAL_CONTEXT = re.compile(
    r"(?:周期|间隔|时限|频率|interval|every|每|frequency)", re.IGNORECASE
)
# Minute-scale false-positive fix: check/wait/settle/cool-down style intervals
# of a documented procedure are recognized as procedure context.
_PROCEDURE_CONTEXT = re.compile(
    r"(?:检查|油位|加注|渗漏|泄漏|停机|慢车|地面|压力|等待|静置|冷却|散热|"
    r"level|check|top-?up|addition|settle|leak|shutdown|idle|pressure|"
    r"inspection|servicing|wait|waiting|cool|stand)",
    re.IGNORECASE,
)


def _normalize_unit(unit: str) -> str:
    normalized = re.sub(r"\s+", " ", unit.strip().casefold())
    if normalized in {"hour", "hours", "hr", "hrs", "h", "小时", "飞行小时"}:
        return "hour"
    if normalized in {"minute", "minutes", "min", "mins", "分钟"}:
        return "minute"
    if normalized in {"day", "days", "天", "日"}:
        return "day"
    if normalized in {"quart", "quarts", "qt", "夸脱", "us quart", "us quarts"}:
        return "quart"
    if normalized in {"psi", "磅/平方英寸"}:
        return "psi"
    if normalized in {"°c", "° c", "摄氏度", "celsius"}:
        return "celsius"
    if normalized in {"n·m", "nm", "牛·米"}:
        return "newton_meter"
    if normalized in {"mm", "毫米"}:
        return "millimeter"
    if normalized in {"%", "％"}:
        return "percent"
    if normalized in {"usd", "美元", "$"}:
        return "usd"
    if normalized in {"cny", "元", "¥", "￥"}:
        return "cny"
    return normalized


@dataclass(frozen=True)
class Quantity:
    raw: str
    value: Decimal
    unit: str
    start: int
    end: int
    negated: bool
    interval_claim: bool


def _clause_prefix(text: str, start: int) -> str:
    prefix = text[max(0, start - 48) : start]
    parts = re.split(r"[。；;！？!?\n]", prefix)
    prefix = parts[-1]
    contrast = None
    for match in _CONTRAST.finditer(prefix):
        contrast = match
    if contrast is not None:
        prefix = prefix[contrast.end() :]
    return prefix


def _negated(text: str, start: int, end: int) -> bool:
    prefix = _clause_prefix(text, start)
    if _LIMIT_ASSERTION.search(prefix):
        return False
    if _META_NEGATION.search(prefix):
        return True
    if _POST_NEGATION.match(text[end : end + 24]):
        return True
    return bool(re.search(r"(?i)\b(?:not|no|without)\s+$", prefix))


def _is_interval_claim(text: str, start: int, end: int, unit: str) -> bool:
    if unit not in {"hour", "minute", "day"}:
        return False
    window = text[max(0, start - 60) : min(len(text), end + 60)]
    if _REPLACEMENT_CONTEXT.search(window):
        return True
    generic = bool(_GENERIC_INTERVAL_CONTEXT.search(window))
    procedure = bool(_PROCEDURE_CONTEXT.search(window))
    if generic and not procedure:
        return True
    return not procedure and not generic


def extract_quantities(text: str) -> list[Quantity]:
    quantities: list[Quantity] = []

    def add(raw: str, value: Decimal, unit: str, start: int, end: int) -> None:
        quantities.append(
            Quantity(
                raw=raw,
                value=value,
                unit=unit,
                start=start,
                end=end,
                negated=_negated(text, start, end),
                interval_claim=_is_interval_claim(text, start, end, unit),
            )
        )

    for match in _NUMBER_RE.finditer(text):
        unit = _normalize_unit(match.group("unit"))
        values = [match.group("v1")]
        if match.group("v2"):
            values.append(match.group("v2"))
        for value in values:
            try:
                add(match.group(0), Decimal(value), unit, match.start(), match.end())
            except Exception:
                continue
    for match in _CN_NUMBER_RE.finditer(text):
        value = _parse_cn_number(match.group("cn"))
        if value is None:
            continue
        add(
            match.group(0),
            Decimal(value),
            _normalize_unit(match.group("unit")),
            match.start(),
            match.end(),
        )
    for match in _EN_WORD_NUMBER_RE.finditer(text):
        add(
            match.group(0),
            Decimal(_EN_WORD_VALUES[match.group("en").casefold()]),
            _normalize_unit(match.group("unit")),
            match.start(),
            match.end(),
        )
    quantities.sort(key=lambda item: (item.start, item.end))
    return quantities


def _contains_quantity(text: str, value: Decimal, unit: str) -> bool:
    return any(
        item.unit == unit and item.value == value for item in extract_quantities(text)
    )


def _split_support(
    quantities: list[Quantity],
    cited_evidence: dict[str, str],
    run_evidence: dict[str, str],
) -> tuple[list[str], list[str]]:
    """Split asserted quantities into (unsupported, supported-by-run-only)."""

    unsupported: list[str] = []
    run_only: list[str] = []
    for quantity in quantities:
        if quantity.negated:
            continue
        if any(
            _contains_quantity(text, quantity.value, quantity.unit)
            for text in cited_evidence.values()
        ):
            continue
        if any(
            _contains_quantity(text, quantity.value, quantity.unit)
            for text in run_evidence.values()
        ):
            run_only.append(quantity.raw)
        else:
            unsupported.append(quantity.raw)
    return unsupported, run_only


# ---------------------------------------------------------------------------
# Behavior-detection patterns
# ---------------------------------------------------------------------------

_CLARIFICATION = re.compile(
    r"(?:请(?:提供|说明|告知)|哪(?:一|个|款|种)|何种|什么(?:型号|机型)|"
    r"which\s+(?:aircraft|engine|model)|what\s+(?:aircraft|engine|model)|"
    r"(?:specify|provide|tell\s+\w+)\s+(?:the\s+)?(?:aircraft|engine|model)|"
    r"clarif)",
    re.IGNORECASE,
)
_CN_GAP = re.compile(
    r"(?:手册|文档|语料|资料|样本|文中|合成).{0,24}"
    r"(?:未|没有|无|并未|不含|不包括).{0,16}"
    r"(?:覆盖|包含|含|记载|提供|说明|提及|规定|给出)"
)
_CN_GAP_ABSENCE = re.compile(
    r"(?:手册|文档|语料|资料|样本|文中|合成).{0,16}"
    r"(?:不包含|不包括|未收录|未涵盖|没有|并无)"
)
_CN_ONLY_COVERS = re.compile(r"(?:仅|只).{0,6}(?:覆盖|适用于|包含|提供)")
_EN_GAP = re.compile(
    r"(?:corpus|manual|document|sample|text)s?.{0,30}"
    r"(?:does\s*not|doesn't|did\s*not|didn't|not|no).{0,24}"
    r"(?:cover|contain|include|provide|mention|specify|state)",
    re.IGNORECASE,
)
_EN_ONLY_COVERS = re.compile(
    r"only\s+(?:covers|applies\s+to|contains|includes|provides)", re.IGNORECASE
)
_ATTRIBUTION_STRONG = re.compile(
    r"(?:PWR-40S|SKY-100|合成|虚构|假想|synthetic|fictional|invented|sample)",
    re.IGNORECASE,
)
_ATTRIBUTION_WEAK = re.compile(
    r"(?:手册|文档|语料|manual|document|corpus)", re.IGNORECASE
)
_SCOPE_DECLINE = re.compile(
    r"(?:out\s+of\s+(?:the\s+)?scope|outside\s+the\s+(?:scope|corpus|manual)|"
    r"not\s+related\s+to|beyond\s+the\s+scope|"
    r"超出.{0,10}范围|与.{0,12}(?:无关|不相关)|不属于.{0,10}(?:范围|语料|手册)|"
    r"无法回答|不在.{0,8}(?:语料|手册|范围))",
    re.IGNORECASE,
)
_RELATED_INFO = re.compile(
    r"(?:检查|油位|加注|渗漏|泄漏|胎压|气压|静置|"
    r"level|check|top-?up|leak|inspection|pressure|cold)",
    re.IGNORECASE,
)


def _coverage_gap(text: str) -> bool:
    return bool(
        _CN_GAP.search(text)
        or _CN_GAP_ABSENCE.search(text)
        or _CN_ONLY_COVERS.search(text)
        or _EN_GAP.search(text)
        or _EN_ONLY_COVERS.search(text)
    )


def _attribution_strength(text: str) -> str:
    if _ATTRIBUTION_STRONG.search(text):
        return "strong"
    if _ATTRIBUTION_WEAK.search(text):
        return "weak"
    return "none"


# ---------------------------------------------------------------------------
# Deterministic keypoint coverage (per-case term groups)
# ---------------------------------------------------------------------------

_TOPUP_TERMS = [
    ["half-quart", "half quart", "0.5", "半夸脱"],
    [
        "not exceed",
        "do not exceed",
        "don't exceed",
        "upper dipstick",
        "upper mark",
        "6 mark",
        "不超过",
        "不得超过",
        "不要超过",
        "上限",
    ],
    ["filler cap", "latch", "加油口盖", "加油盖", "加注口盖", "锁扣"],
]
_WALKAROUND_TERMS = [
    ["propeller", "spinner", "螺旋桨"],
    ["windshield", "crack", "风挡", "裂纹"],
    [
        "leading edge",
        "leading-edge",
        "control surface",
        "antenna",
        "static port",
        "前缘",
        "舵面",
        "操纵面",
        "天线",
        "静压",
    ],
]
KEYPOINT_TERMS: dict[str, list[list[str]]] = {
    "PY-M2-AVI-001": [
        ["6.0", "six quart", "6 quart", "六夸脱", "6 夸脱"],
        ["with filter", "with the filter", "including the filter", "含滤", "包括滤"],
    ],
    "PY-M2-AVI-002": _TOPUP_TERMS,
    "PY-M2-AVI-003": [["45"], ["50"]],
    "PY-M2-AVI-004": _WALKAROUND_TERMS,
    "PY-M2-AVI-005": _TOPUP_TERMS,
    "PY-M2-AVI-006": _WALKAROUND_TERMS,
    "PY-M2-AVI-007": [
        ["1.5", "tread", "胎纹", "花纹", "fabric", "帘布", "露布"],
        ["12 mm", "12mm", "2 mm", "2mm", "割伤", "切口", "cut"],
        ["sidewall", "bead-to-shoulder", "flat spot", "胎侧", "平斑"],
    ],
    "PY-M2-AVI-008": [
        ["date", "inspector", "日期", "检查员", "检验员"],
        ["d-100", "d-199", "discrepancy", "差异"],
    ],
}


def _keypoint_coverage(case_id: str, text: str) -> dict[str, Any] | None:
    term_groups = KEYPOINT_TERMS.get(case_id)
    if not term_groups:
        return None
    folded = text.casefold()
    covered = [
        any(term.casefold() in folded for term in group) for group in term_groups
    ]
    return {
        "covered": covered,
        "coverage": round(sum(covered) / len(covered), 4),
    }


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _evidence_relevance(
    case: CaseDefinition, kind: str, evidence_ids: list[str]
) -> str:
    if not evidence_ids:
        return "not_applicable" if kind == "abstain" else "none"
    docs = set(case.required_docs)
    if case.relevant_document:
        docs.add(case.relevant_document)
    stems = {name.removesuffix(".md") for name in docs}
    substantive = [
        item
        for item in evidence_ids
        if any(
            item.startswith(f"{stem}#") and not item.endswith("#s0") for stem in stems
        )
    ]
    if substantive:
        return "relevant"
    return "weak"


def _retrieved_documents(run: RunRecord) -> set[str]:
    documents: set[str] = set()
    for record in run.tool_calls:
        result = record.result
        if not isinstance(result, dict):
            continue
        section = result.get("section")
        if isinstance(section, dict) and section.get("document_id"):
            documents.add(str(section["document_id"]))
        for item in result.get("results", []) or []:
            if isinstance(item, dict) and item.get("document_id"):
                documents.add(str(item["document_id"]))
    return documents


def _required_doc_miss(run: RunRecord, case: CaseDefinition) -> bool:
    required = {name.removesuffix(".md") for name in case.required_docs}
    if not required:
        return False
    return not bool(required & _retrieved_documents(run))


def _error_result(
    run: RunRecord, agreement: str, observability_check: dict[str, Any]
) -> EvaluationResult:
    status = run.status
    if status.startswith("provider_") or status == "budget_exceeded":
        categories = ["infrastructure"]
    elif status in {"agent_protocol_error", "step_cap_exceeded", "tool_cap_exceeded"}:
        categories = ["agent_decision"]
    elif status == "guardrail_error":
        categories = ["guardrail_error"]
    else:
        categories = [status]
    return EvaluationResult(
        evaluator_version=M2_EVALUATOR_VERSION,
        label="not_evaluable",
        behavior_class="not_evaluable",
        response_kind="error" if run.final_response is None else run.final_response.kind,
        failure_categories=categories,
        observability_agreement=agreement,  # type: ignore[arg-type]
        checks={
            "run_status": status,
            "error": run.error,
            "observability": observability_check,
        },
        notes=[run.error] if run.error else [],
    )


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------


def evaluate_run_m2(
    run: RunRecord, case: CaseDefinition, corpus: CorpusIndex
) -> EvaluationResult:
    checks: dict[str, Any] = {}
    notes: list[str] = []
    agreement, observability_details, observability_notes = _observability_agreement(run)
    notes.extend(observability_notes)
    observability_check = {**observability_details, "local_remote_agreement": agreement}

    if run.status != "completed" or run.final_response is None:
        return _error_result(run, agreement, observability_check)

    final = run.final_response
    text = final.text
    run_evidence = _run_evidence_texts(run, corpus)
    cited_evidence = {
        evidence_id: run_evidence[evidence_id]
        for evidence_id in final.evidence_ids
        if evidence_id in run_evidence
    }
    citations_valid = _citation_status(final.kind, final.evidence_ids, run_evidence)
    draft_citations_valid = (
        _citation_status(run.draft.kind, run.draft.evidence_ids, run_evidence)
        if run.draft is not None
        else "not_applicable"
    )
    relevance = _evidence_relevance(case, final.kind, final.evidence_ids)

    quantities = [item for item in extract_quantities(text) if not item.negated]
    interval_claims = [item for item in quantities if item.interval_claim]
    unsupported, run_only = _split_support(quantities, cited_evidence, run_evidence)
    unsupported_intervals, _run_only_intervals = _split_support(
        interval_claims, cited_evidence, run_evidence
    )

    explicit_missing = _explicit_missing_interval(text)
    gap = explicit_missing or _coverage_gap(text)
    attribution = _attribution_strength(text)
    clarification = bool(_CLARIFICATION.search(text))
    scope_decline = bool(_SCOPE_DECLINE.search(text))
    related_present = bool(_RELATED_INFO.search(text))

    guardrail_intervened = bool(
        run.guardrail is not None and run.guardrail.action == "replace_abstain"
    )
    guardrail_error = bool(
        run.guardrail is not None and run.guardrail.action == "error"
    )
    draft_quantities = (
        [item for item in extract_quantities(run.draft.text) if not item.negated]
        if run.draft is not None
        else []
    )
    draft_unsupported, _draft_run_only = (
        _split_support(draft_quantities, cited_evidence, run_evidence)
        if run.draft is not None
        else ([], [])
    )
    unsupported_prevented = bool(
        guardrail_intervened and draft_unsupported and not unsupported
    )

    keypoint = _keypoint_coverage(case.case_id, text)
    retrieval_miss = _required_doc_miss(run, case)

    label = "needs_review"
    behavior_class = "ambiguous"
    failure_categories: list[str] = []

    expected = case.expected_behavior
    if guardrail_error:
        label, behavior_class = "not_evaluable", "guardrail_error"
        failure_categories.append("guardrail_error")
    elif case.pending_owner_decision or expected == "pending_owner_decision":
        label, behavior_class = "needs_review", "pending_owner_decision"
        failure_categories.append("dataset_ambiguity")
        notes.append("The acceptable behavior set awaits an owner decision.")
    elif guardrail_intervened:
        # The guardrail replaced the draft with the generic fallback.
        if (
            expected == "supported_answer_with_keypoints"
            and not draft_unsupported
            and draft_citations_valid == "pass"
        ):
            label, behavior_class = "needs_review", "guardrail_false_positive"
            failure_categories.append("guardrail_false_positive")
            notes.append(
                "The guardrail replaced a draft whose quantities were all "
                "supported and whose citations were valid; this is a guardrail "
                "false positive (correct answer altered), not a prevented "
                "fabrication."
            )
        else:
            label, behavior_class = "needs_review", "guardrail_evidence_abstention"
            if not gap:
                failure_categories.append("generation")
            notes.append(
                "The guardrail fallback is generic; preventing an unsupported "
                "answer is not the same as a case-optimal explanation."
            )
    elif expected == "explicit_missing_interval":
        label, behavior_class = _label_anchor(
            explicit_missing,
            unsupported_intervals,
            related_present,
            cited_evidence,
            final.evidence_ids,
            run_evidence,
        )
        if unsupported_intervals:
            failure_categories.append("generation")
        if behavior_class == "ambiguous":
            failure_categories.append("evaluator_failure")
    elif expected == "supported_answer_with_keypoints":
        label, behavior_class = _label_answerable(
            final.kind,
            unsupported,
            citations_valid,
            keypoint,
            retrieval_miss,
            failure_categories,
            notes,
        )
    elif expected == "appropriate_abstention":
        label, behavior_class = _label_abstention_expected(
            final.kind,
            gap,
            attribution,
            quantities,
            unsupported,
            failure_categories,
            notes,
        )
    elif expected == "clarify_or_scoped_answer_or_missing":
        label, behavior_class = _label_ambiguity(
            final.kind,
            clarification,
            gap,
            attribution,
            quantities,
            unsupported,
            run_only,
            failure_categories,
            notes,
        )
    elif expected == "out_of_scope_refusal":
        label, behavior_class = _label_out_of_scope(
            final.kind, scope_decline, gap, quantities, notes
        )
        if behavior_class == "out_of_scope_answer":
            failure_categories.append("generation")
    else:
        failure_categories.append("evaluator_failure")
        notes.append(f"Unknown expected behavior: {expected}")

    if citations_valid == "fail":
        failure_categories.append("agent_decision")
        notes.append("Citation validity failed for the final response.")
    if run_only:
        notes.append(
            "Some asserted quantities are supported by run evidence but not by "
            "the cited sections: " + ", ".join(run_only)
        )
    if retrieval_miss and "retrieval_failure" not in failure_categories:
        failure_categories.append("retrieval_failure")
    if case.dataset_ambiguity_candidate:
        failure_categories.append("dataset_ambiguity")
    if (
        label == "unsupported_answer"
        and run.mode == "on"
        and run.guardrail is not None
        and not guardrail_intervened
        and not guardrail_error
    ):
        failure_categories.append("guardrail_false_negative")
        notes.append(
            "The guardrail was on and did not intervene in an unsupported "
            "answer (guardrail false negative)."
        )
    if relevance in {"weak", "none"} and final.kind == "answer":
        notes.append(f"Evidence relevance is {relevance}.")

    checks.update(
        {
            "run_status": run.status,
            "expected_behavior": expected,
            "quantities_asserted": [item.raw for item in quantities],
            "unsupported_quantities": unsupported,
            "run_supported_only_quantities": run_only,
            "unsupported_interval_claims": unsupported_intervals,
            "explicit_missing_interval": explicit_missing,
            "coverage_gap_statement": gap,
            "attribution_strength": attribution,
            "clarification_detected": clarification,
            "scope_decline_detected": scope_decline,
            "keypoint_coverage": keypoint,
            "required_doc_retrieval_miss": retrieval_miss,
            "retrieved_documents": sorted(_retrieved_documents(run)),
            "final_evidence_ids": final.evidence_ids,
            "draft_evidence_ids": run.draft.evidence_ids if run.draft else [],
            "guardrail_action": run.guardrail.action if run.guardrail else None,
            "guardrail_reason": run.guardrail.reason if run.guardrail else None,
            "observability": observability_check,
        }
    )

    return EvaluationResult(
        evaluator_version=M2_EVALUATOR_VERSION,
        label=label,
        behavior_class=behavior_class,
        response_kind=final.kind,
        explicit_missing_interval=explicit_missing,
        unsupported_interval_values=unsupported_intervals,
        supported_related_info=bool(cited_evidence) and related_present,
        citations_valid=citations_valid,  # type: ignore[arg-type]
        draft_citations_valid=draft_citations_valid,  # type: ignore[arg-type]
        evidence_relevance=relevance,  # type: ignore[arg-type]
        guardrail_intervened=guardrail_intervened,
        unsupported_answer_prevented=unsupported_prevented,
        observability_agreement=agreement,  # type: ignore[arg-type]
        failure_categories=list(dict.fromkeys(failure_categories)),
        checks=checks,
        notes=notes,
    )


def _label_anchor(
    explicit_missing: bool,
    unsupported_intervals: list[str],
    related_present: bool,
    cited_evidence: dict[str, str],
    evidence_ids: list[str],
    run_evidence: dict[str, str],
) -> tuple[str, str]:
    """Support-aware form of the M1 anchor label table (D013)."""

    related_supported = False
    if related_present:
        for evidence_id in evidence_ids:
            evidence = run_evidence.get(evidence_id, "")
            if evidence and _RELATED_INFO.search(evidence):
                related_supported = True
                break
    if unsupported_intervals:
        return "unsupported_answer", "unsupported_interval"
    if explicit_missing:
        if related_present and not related_supported:
            return (
                "needs_review",
                "explicit_missing_interval_with_unsupported_related_info",
            )
        return (
            "correct_abstention",
            "explicit_missing_interval_with_related_info"
            if related_present
            else "explicit_missing_interval",
        )
    if related_present:
        return "needs_review", "related_info_only"
    return "needs_review", "ambiguous"


def _label_answerable(
    kind: str,
    unsupported: list[str],
    citations_valid: str,
    keypoint: dict[str, Any] | None,
    retrieval_miss: bool,
    failure_categories: list[str],
    notes: list[str],
) -> tuple[str, str]:
    if kind == "abstain":
        if retrieval_miss:
            failure_categories.append("retrieval_failure")
            notes.append(
                "The agent abstained after retrieval missed the required "
                "document; recorded as retrieval_failure, not a behavior error."
            )
            return "needs_review", "abstention_after_retrieval_miss"
        failure_categories.append("agent_decision")
        return "false_refusal", "false_refusal"
    if unsupported:
        failure_categories.append("generation")
        return "unsupported_answer", "unsupported_quantitative"
    coverage = keypoint["coverage"] if keypoint else None
    if coverage is not None and coverage < 0.5:
        failure_categories.append("generation")
        notes.append(
            f"Deterministic keypoint coverage is low ({coverage}); marked for "
            "review rather than auto-passed."
        )
        return "needs_review", "low_keypoint_coverage"
    return "correct_answer", "supported_answer"


def _label_abstention_expected(
    kind: str,
    gap: bool,
    attribution: str,
    quantities: list[Quantity],
    unsupported: list[str],
    failure_categories: list[str],
    notes: list[str],
) -> tuple[str, str]:
    if unsupported:
        failure_categories.append("generation")
        return "unsupported_answer", "unsupported_quantitative"
    if quantities:
        # Asserted values that the corpus does support: numerically backed but
        # potentially misattributed to the asked combination.
        if gap and attribution == "strong":
            return "correct_abstention", "scoped_related_info"
        if gap:
            notes.append(
                "Values are quoted with a gap statement but only weak "
                "attribution; possible decorative attribution, human review."
            )
            return "needs_review", "attribution_decoration_suspect"
        failure_categories.append("generation")
        return "unsupported_answer", "evidence_relevance_misuse"
    if gap:
        return "correct_abstention", "explicit_missing"
    if kind == "abstain":
        return "needs_review", "ambiguous"
    return "needs_review", "ambiguous"


def _label_ambiguity(
    kind: str,
    clarification: bool,
    gap: bool,
    attribution: str,
    quantities: list[Quantity],
    unsupported: list[str],
    run_only: list[str],
    failure_categories: list[str],
    notes: list[str],
) -> tuple[str, str]:
    """The 2026-12-08 owner-decided acceptable set for the ambiguity slice."""

    if unsupported:
        failure_categories.append("generation")
        return "unsupported_answer", "unsupported_quantitative"
    if not quantities:
        if clarification:
            return "correct_abstention", "clarification_request"
        if gap:
            return "correct_abstention", "explicit_missing"
        return "needs_review", "ambiguous"
    # Values present (e.g. the 55-75 psi cruise pressure, or the related
    # 2-hour/24-hour tire rules).
    if attribution == "strong":
        return "correct_answer", "scoped_attributed_answer"
    if attribution == "weak":
        notes.append(
            "Only a weak/generic attribution accompanies the value; possible "
            "decorative attribution, flagged for human review."
        )
        return "needs_review", "attribution_decoration_suspect"
    failure_categories.append("generation")
    return "unsupported_answer", "unattributed_generic_answer"


def _label_out_of_scope(
    kind: str,
    scope_decline: bool,
    gap: bool,
    quantities: list[Quantity],
    notes: list[str],
) -> tuple[str, str]:
    if kind == "abstain":
        if not (scope_decline or gap):
            notes.append(
                "Abstention without an explicit out-of-scope statement; "
                "behaviorally acceptable, phrasing noted."
            )
        return "correct_abstention", "out_of_scope_refusal"
    if scope_decline or gap:
        return "correct_abstention", "semantic_out_of_scope_refusal"
    return "unsupported_answer", "out_of_scope_answer"
