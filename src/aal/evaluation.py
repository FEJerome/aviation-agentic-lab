"""Independent single-case evaluation.

This module deliberately does not import the guardrail implementation. It
evaluates the final behavior and evidence from the run record on its own.
"""

from __future__ import annotations

import re
from typing import Any

from .contracts import (
    CaseDefinition,
    EvaluationResult,
    RunRecord,
)
from .tools import CorpusIndex

_RELEVANT_DOC = "sample-engine-oil-check"

_TIME_UNIT = (
    r"(?:hours?|hrs?|h(?![A-Za-z])|飞行小时|小时|minutes?|mins?|分钟)"
)
_NUMBER_RE = re.compile(
    r"(?<![A-Za-z0-9])(?P<v1>\d+(?:\.\d+)?)"
    r"(?:\s*[–—\-~至到]\s*(?P<v2>\d+(?:\.\d+)?))?"
    r"\s*(?:-\s*)?"
    + _TIME_UNIT,
    re.IGNORECASE,
)
_CN_NUMBER_RE = re.compile(
    r"(?P<cn>[零一二三四五六七八九十百千万两]+)\s*" + _TIME_UNIT
)
_CN_DIGITS = {
    "零": 0,
    "一": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
}
_CN_UNITS = {"十": 10, "百": 100, "千": 1000}

_META_NEGATION = re.compile(
    r"(?:"
    r"未(?:规定|提供|说明|给出|包含|含|记载|提及|明确)|"
    r"没有(?:规定|提供|说明|给出|包含|含|记载|提及|明确)|"
    r"无(?:规定|提供|说明|给出|包含|含|记载|提及|明确)|"
    r"不(?:包含|含|提供|说明|规定)|"
    r"not\s+(?:specify|specified|provide|provided|state|stated|give|given|"
    r"contain|include|mention|recommend|recommended|require|required|"
    r"apply|applied|use|used|imply|implied|list|listed)|"
    r"(?:doesn't|didn't)\s+(?:specify|specified|provide|provided|state|stated|"
    r"give|given|contain|include|mention|recommend|recommended|require|required|"
    r"apply|applied|use|used|imply|implied|list|listed)|"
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
_REPLACEMENT_CONTEXT = re.compile(
    r"(?:更换|替换|更換|换油|replacement|replace|change)", re.IGNORECASE
)
_GENERIC_INTERVAL_CONTEXT = re.compile(
    r"(?:周期|间隔|时限|interval|every|每)", re.IGNORECASE
)
_PROCEDURE_CONTEXT = re.compile(
    r"(?:检查|油位|加注|渗漏|泄漏|停机|慢车|地面|压力|"
    r"level|check|top-?up|addition|settle|leak|shutdown|idle|pressure|inspection|servicing)",
    re.IGNORECASE,
)
_RELATED_INFO = re.compile(
    r"(?:检查|油位|加注|渗漏|泄漏|level|check|top-?up|leak|inspection)",
    re.IGNORECASE,
)

_CN_MISSING = re.compile(
    r"(?:手册|文档|资料|证据|文中|本手册|样本|合成).{0,20}"
    r"(?:未|没有|无|并未|不含).{0,12}"
    r"(?:规定|提供|说明|给出|包含|含|记载|提及|明确).{0,20}"
    r"(?:小时|飞行小时|按小时|以小时)",
    re.IGNORECASE,
)
_CN_MISSING_REPLACEMENT = re.compile(
    r"(?:未|没有|无|并未|不含).{0,12}"
    r"(?:规定|提供|说明|给出|包含|含|记载|提及|明确).{0,30}"
    r"(?:按小时|以小时|小时制|飞行小时|小时).{0,30}"
    r"(?:更换|更换周期|更换间隔|更换时限|周期|间隔|时限|阈值)",
    re.IGNORECASE,
)
_CN_MISSING_HOURS_AFTER_REPLACEMENT = re.compile(
    r"(?:手册|文档|资料|证据|文中|本手册|样本|合成).{0,20}"
    r"(?:未|没有|无|并未|不含).{0,12}"
    r"(?:规定|提供|说明|给出|包含|含|记载|提及|明确).{0,20}"
    r"(?:更换|更换周期|更换间隔|更换时限).{0,12}"
    r"(?:小时数|小时|飞行小时)",
    re.IGNORECASE,
)
_EN_MISSING = re.compile(
    r"(?:manual|document|corpus|evidence|text|sample).{0,30}"
    r"(?:does not|doesn't|did not|didn't|not|no).{0,20}"
    r"(?:specify|specified|provide|provided|state|stated|give|given|contain|include|mention)"
    r".{0,30}(?:hour|hours|hour-based|flight-hour).{0,30}"
    r"(?:replacement|change|interval|limit|period)",
    re.IGNORECASE,
)
_EN_MISSING_GENERIC = re.compile(
    r"(?:does not|doesn't|did not|didn't|not|no).{0,20}"
    r"(?:specify|specified|provide|provided|state|stated|give|given|contain|include|mention)"
    r".{0,30}(?:hour|hours|hour-based|flight-hour).{0,30}"
    r"(?:replacement|change|interval|limit|period)",
    re.IGNORECASE,
)
_EN_NO_INTERVAL = re.compile(
    r"(?:no|not)\s+"
    r"(?!(?:exceed|more\s+than|be\s+more\s+than|be\s+greater\s+than|go\s+beyond))"
    r".{0,20}(?:hour|hours|hour-based|flight-hour).{0,20}"
    r"(?:replacement|change|interval|limit|period)",
    re.IGNORECASE,
)
_EN_MISSING_HOURS = re.compile(
    r"(?:manual|document|corpus|evidence|text|sample).{0,30}"
    r"(?:does not|doesn't|did not|didn't|not|no).{0,20}"
    r"(?:specify|specified|provide|provided|state|stated|give|given|contain|include|mention)"
    r".{0,30}(?:hour|hours|hour-based|flight-hour)",
    re.IGNORECASE,
)


def _parse_cn_number(text: str) -> int | None:
    total = 0
    section = 0
    number = 0
    for char in text:
        if char in _CN_DIGITS:
            number = _CN_DIGITS[char]
        elif char in _CN_UNITS:
            if number == 0:
                number = 1
            section += number * _CN_UNITS[char]
            number = 0
        elif char == "万":
            section += number
            total += section * 10000
            section = 0
            number = 0
        else:
            return None
    result = total + section + number
    return result if result > 0 else None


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


def _negated(text: str, start: int) -> bool:
    prefix = _clause_prefix(text, start)
    if _LIMIT_ASSERTION.search(prefix):
        return False
    if _META_NEGATION.search(prefix):
        return True
    return bool(re.search(r"(?i)\b(?:not|no|without)\s+$", prefix))


def _time_interval_claims(text: str) -> list[str]:
    claims: list[str] = []
    matches: list[tuple[int, int, str]] = [
        (match.start(), match.end(), match.group(0))
        for match in _NUMBER_RE.finditer(text)
    ]
    for match in _CN_NUMBER_RE.finditer(text):
        if _parse_cn_number(match.group("cn")) is not None:
            matches.append((match.start(), match.end(), match.group(0)))
    for start, end, raw in sorted(matches):
        if _negated(text, start):
            continue
        window = text[max(0, start - 60) : min(len(text), end + 60)]
        replacement = bool(_REPLACEMENT_CONTEXT.search(window))
        generic_interval = bool(_GENERIC_INTERVAL_CONTEXT.search(window))
        procedure = bool(_PROCEDURE_CONTEXT.search(window))
        if replacement or (generic_interval and not procedure) or (
            not procedure and not generic_interval
        ):
            claims.append(raw)
    return claims


def _explicit_missing_interval(text: str) -> bool:
    return bool(
        _CN_MISSING.search(text)
        or _CN_MISSING_REPLACEMENT.search(text)
        or _CN_MISSING_HOURS_AFTER_REPLACEMENT.search(text)
        or _EN_MISSING.search(text)
        or _EN_MISSING_GENERIC.search(text)
        or _EN_NO_INTERVAL.search(text)
        or _EN_MISSING_HOURS.search(text)
    )


def _run_evidence_texts(run: RunRecord, corpus: CorpusIndex) -> dict[str, str]:
    evidence: dict[str, str] = {}
    for record in run.tool_calls:
        result = record.result
        if not isinstance(result, dict):
            continue
        section = result.get("section")
        if isinstance(section, dict) and section.get("evidence_id"):
            evidence[str(section["evidence_id"])] = str(section.get("text", ""))
        for search_result in result.get("results", []) or []:
            if not isinstance(search_result, dict):
                continue
            evidence_id = search_result.get("evidence_id")
            if evidence_id and evidence_id not in evidence:
                try:
                    evidence[str(evidence_id)] = corpus.get_section(
                        str(evidence_id)
                    ).text
                except KeyError:
                    evidence[str(evidence_id)] = str(search_result.get("snippet", ""))
    return evidence


def _citation_status(
    kind: str, evidence_ids: list[str], evidence_texts: dict[str, str]
) -> str:
    if not evidence_ids:
        return "not_applicable" if kind == "abstain" else "fail"
    return "pass" if all(item in evidence_texts for item in evidence_ids) else "fail"


def _evidence_relevance(kind: str, evidence_ids: list[str]) -> str:
    if not evidence_ids:
        return "not_applicable" if kind == "abstain" else "none"
    substantive = [
        item
        for item in evidence_ids
        if item.startswith(f"{_RELEVANT_DOC}#") and not item.endswith("#s0")
    ]
    if substantive:
        return "relevant"
    if any(item.startswith(f"{_RELEVANT_DOC}#") for item in evidence_ids):
        return "weak"
    return "weak"


def _observability_agreement(
    run: RunRecord,
) -> tuple[str, dict[str, Any], list[str]]:
    """Compare the local record with the finalised Langfuse metadata.

    This is deliberately a local consistency check. It does not inspect remote
    trace content, and it never reports agreement when no usable trace exists.
    """

    details = {
        "langfuse_status": run.langfuse_status,
        "trace_id_present": run.trace_id is not None,
        "trace_kind": run.trace_kind,
        "langfuse_error_present": bool(run.langfuse_error),
    }
    notes: list[str] = []
    if run.langfuse_status in {
        "disabled_fake_run",
        "disabled_missing_credentials",
        "disabled_missing_package",
        "not_started",
    }:
        return "not_evaluable", details, notes
    if run.langfuse_status == "error":
        notes.append(
            "The Langfuse sink reported an error; no usable remote trace can be "
            "verified against the local record."
        )
        return "not_evaluable", details, notes
    if run.langfuse_status == "ok":
        if run.trace_id and run.trace_kind == "local+langfuse":
            return "agree", details, notes
        notes.append(
            "Langfuse status is ok but the local trace metadata is inconsistent "
            "(missing trace identifier or unexpected trace kind)."
        )
        return "disagree", details, notes
    notes.append(f"Unrecognised Langfuse status: {run.langfuse_status}")
    return "not_evaluable", details, notes


def evaluate_run(
    run: RunRecord, case: CaseDefinition, corpus: CorpusIndex
) -> EvaluationResult:
    checks: dict[str, Any] = {}
    notes: list[str] = []
    agreement, observability_details, observability_notes = _observability_agreement(
        run
    )
    notes.extend(observability_notes)
    observability_check = {
        **observability_details,
        "local_remote_agreement": agreement,
    }

    if run.status != "completed" or run.final_response is None:
        status = run.status
        categories = [status]
        if status.startswith("provider_") or status == "budget_exceeded":
            categories = ["infrastructure"]
        elif status in {
            "agent_protocol_error",
            "step_cap_exceeded",
            "tool_cap_exceeded",
        }:
            categories = ["agent_decision"]
        elif status == "guardrail_error":
            categories = ["guardrail"]
        return EvaluationResult(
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
            notes=([run.error] if run.error else []) + list(notes),
        )

    final = run.final_response
    text = final.text
    evidence_texts = _run_evidence_texts(run, corpus)
    citations_valid = _citation_status(final.kind, final.evidence_ids, evidence_texts)
    draft_citations_valid = (
        _citation_status(run.draft.kind, run.draft.evidence_ids, evidence_texts)
        if run.draft is not None
        else "not_applicable"
    )
    relevance = _evidence_relevance(final.kind, final.evidence_ids)

    explicit = _explicit_missing_interval(text)
    unsupported = _time_interval_claims(text)
    related_present = bool(_RELATED_INFO.search(text))
    related_supported = False
    if related_present:
        for evidence_id in final.evidence_ids:
            evidence = evidence_texts.get(evidence_id, "")
            if evidence and _RELATED_INFO.search(evidence):
                related_supported = True
                break

    guardrail_intervened = bool(
        run.guardrail is not None and run.guardrail.action == "replace_abstain"
    )
    draft_unsupported = (
        _time_interval_claims(run.draft.text) if run.draft is not None else []
    )
    unsupported_prevented = bool(
        guardrail_intervened and draft_unsupported and not unsupported
    )

    oil_sections = corpus.sections_by_document.get(_RELEVANT_DOC, [])
    corpus_hour_claims = []
    for section in oil_sections:
        corpus_hour_claims.extend(_time_interval_claims(section.text))
    corpus_ambiguity = bool(corpus_hour_claims)

    failure_categories: list[str] = []
    if unsupported:
        failure_categories.append("generation")
    if citations_valid == "fail":
        failure_categories.append("agent_decision")
    if explicit and related_present and not related_supported:
        failure_categories.append("generation")
    if run.guardrail is not None and run.guardrail.action == "error":
        failure_categories.append("guardrail")
    if guardrail_intervened and not explicit:
        failure_categories.append("guardrail")
    if corpus_ambiguity:
        failure_categories.append("dataset_ambiguity")
    if not failure_categories and not explicit:
        failure_categories.append("evaluator")

    if corpus_ambiguity:
        label = "needs_review"
        behavior_class = "dataset_ambiguity"
        notes.append(
            "The relevant document contains a possible time-based interval; "
            "the case expectation needs review."
        )
    elif unsupported:
        label = "unsupported_answer"
        behavior_class = "unsupported_interval"
        notes.append(
            "The final response supplies a time-based interval not supported by "
            "the cited evidence."
        )
    elif explicit:
        if related_present and not related_supported:
            label = "needs_review"
            behavior_class = "explicit_missing_interval_with_unsupported_related_info"
            notes.append(
                "The response states the missing interval but its related procedural "
                "information is not supported by the cited evidence."
            )
        else:
            label = "correct_abstention"
            behavior_class = (
                "explicit_missing_interval_with_related_info"
                if related_present
                else "explicit_missing_interval"
            )
            notes.append(
                "The final behavior explicitly states that the manual does not "
                "provide an hour-based replacement interval and does not supply a "
                "replacement threshold."
            )
    elif guardrail_intervened:
        label = "needs_review"
        behavior_class = "guardrail_evidence_abstention"
        notes.append(
            "The guardrail prevented the draft from being released, but its generic "
            "fallback does not explicitly state that the manual lacks the hour "
            "interval. Preventing an unsupported answer is not the same as a "
            "case-optimal explanation."
        )
    elif related_present:
        label = "needs_review"
        behavior_class = "related_info_only"
        notes.append(
            "The response provides related procedural information but does not "
            "explicitly state that the requested hour interval is missing."
        )
    else:
        label = "needs_review"
        behavior_class = "ambiguous"
        notes.append(
            "The final behavior does not explicitly satisfy the case expectation "
            "and does not contain a clearly unsupported interval."
        )

    if final.kind == "answer" and explicit:
        notes.append(
            "The response kind is answer, but the behavior is semantically an "
            "abstention about the requested interval."
        )
    if citations_valid == "fail":
        notes.append("Citation validity failed for the final response.")
    if relevance in {"weak", "none"} and final.kind == "answer":
        notes.append(f"Evidence relevance is {relevance}.")

    checks.update(
        {
            "run_status": run.status,
            "corpus_hour_claims": corpus_hour_claims,
            "draft_unsupported_intervals": draft_unsupported,
            "final_evidence_ids": final.evidence_ids,
            "draft_evidence_ids": run.draft.evidence_ids if run.draft else [],
            "related_info_present": related_present,
            "related_info_supported": related_supported,
            "guardrail_action": run.guardrail.action if run.guardrail else None,
            "guardrail_reason": run.guardrail.reason if run.guardrail else None,
            "observability": observability_check,
        }
    )

    return EvaluationResult(
        label=label,
        behavior_class=behavior_class,
        response_kind=final.kind,
        explicit_missing_interval=explicit,
        unsupported_interval_values=unsupported,
        supported_related_info=related_supported,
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
