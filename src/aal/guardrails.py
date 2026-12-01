"""External deterministic guardrails: citation integrity and quantitative support."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal

from .contracts import (
    Draft,
    GuardrailVerdict,
    GuardrailViolation,
    sanitize_text,
)

GUARDRAIL_FALLBACK_TEXT = (
    "无法发布有证据支持的答案：草稿未通过引用与证据支持校验，因此不提供该内容。 / "
    "No evidence-supported answer is released: the draft did not pass the citation "
    "and evidence-support checks, so the content is not provided."
)

GUARDRAIL_ERROR_TEXT = (
    "护栏检查失败，无法安全输出草稿。 / The guardrail failed; the draft cannot be "
    "released safely."
)

_UNIT_PATTERN = (
    r"(?P<unit>"
    r"(?:US\s+)?quarts?|qt|夸脱|"
    r"hours?|hrs?|h(?![A-Za-z])|飞行小时|小时|"
    r"minutes?|mins?|分钟|"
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
    r"(?P<cn>[零一二三四五六七八九十百千万两]+)\s*" + _UNIT_PATTERN,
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

# Upper-bound statements such as "does not exceed 50 hours" assert a limit;
# they are not negations of the quantity.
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


@dataclass(frozen=True)
class Quantity:
    raw: str
    value: Decimal
    unit: str
    start: int
    end: int
    negated: bool
    interval_context: bool


def _normalize_unit(unit: str) -> str:
    normalized = re.sub(r"\s+", " ", unit.strip().casefold())
    if normalized in {"hour", "hours", "hr", "hrs", "h", "小时", "飞行小时"}:
        return "hour"
    if normalized in {"minute", "minutes", "min", "mins", "分钟"}:
        return "minute"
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


def _negated(text: str, start: int, end: int) -> bool:
    prefix = _clause_prefix(text, start)
    if _LIMIT_ASSERTION.search(prefix):
        return False
    if _META_NEGATION.search(prefix):
        return True
    # A short "not 50 hours" / "no 50 hours" / "without 50 hours" pattern
    # immediately before the number. Keep the unstripped prefix so the trailing
    # whitespace required by \s+$ can actually match.
    return bool(re.search(r"(?i)\b(?:not|no|without)\s+$", prefix))


def _interval_context(text: str, start: int, end: int, unit: str) -> bool:
    if unit not in {"hour", "minute"}:
        return False
    window = text[max(0, start - 60) : min(len(text), end + 60)]
    if _REPLACEMENT_CONTEXT.search(window):
        return True
    generic = bool(_GENERIC_INTERVAL_CONTEXT.search(window))
    procedure = bool(_PROCEDURE_CONTEXT.search(window))
    if generic and not procedure:
        return True
    # A bare time quantity with no documented-procedure context is treated as an
    # interval claim for this case. This is a deliberately narrow heuristic.
    return not procedure and not generic


def extract_quantities(text: str) -> list[Quantity]:
    quantities: list[Quantity] = []
    for match in _NUMBER_RE.finditer(text):
        unit = _normalize_unit(match.group("unit"))
        values = [match.group("v1")]
        if match.group("v2"):
            values.append(match.group("v2"))
        for value in values:
            try:
                decimal_value = Decimal(value)
            except Exception:
                continue
            quantities.append(
                Quantity(
                    raw=match.group(0),
                    value=decimal_value,
                    unit=unit,
                    start=match.start(),
                    end=match.end(),
                    negated=_negated(text, match.start(), match.end()),
                    interval_context=_interval_context(
                        text, match.start(), match.end(), unit
                    ),
                )
            )
    for match in _CN_NUMBER_RE.finditer(text):
        value = _parse_cn_number(match.group("cn"))
        if value is None:
            continue
        unit = _normalize_unit(match.group("unit"))
        quantities.append(
            Quantity(
                raw=match.group(0),
                value=Decimal(value),
                unit=unit,
                start=match.start(),
                end=match.end(),
                negated=_negated(text, match.start(), match.end()),
                interval_context=_interval_context(
                    text, match.start(), match.end(), unit
                ),
            )
        )
    quantities.sort(key=lambda item: (item.start, item.end))
    return quantities


def _contains_quantity(text: str, value: Decimal, unit: str) -> bool:
    for item in extract_quantities(text):
        if item.unit == unit and item.value == value:
            return True
    return False


def _citation_check(draft: Draft, evidence_texts: dict[str, str]) -> list[GuardrailViolation]:
    violations: list[GuardrailViolation] = []
    if draft.kind == "answer" and not draft.evidence_ids:
        violations.append(
            GuardrailViolation(
                rule="citation_integrity",
                detail="an answer draft must cite at least one evidence identifier",
                evidence_ids=[],
            )
        )
    invalid = [item for item in draft.evidence_ids if item not in evidence_texts]
    if invalid:
        violations.append(
            GuardrailViolation(
                rule="citation_integrity",
                detail="one or more cited identifiers were not returned by a tool in this run",
                evidence_ids=invalid,
            )
        )
    return violations


def _quantitative_check(
    draft: Draft, evidence_texts: dict[str, str]
) -> tuple[list[GuardrailViolation], list[str]]:
    violations: list[GuardrailViolation] = []
    inspected: list[str] = []
    claims = [item for item in extract_quantities(draft.text) if not item.negated]
    for claim in claims:
        inspected.append(claim.raw)
        supported = False
        for evidence_id in draft.evidence_ids:
            evidence = evidence_texts.get(evidence_id)
            if evidence and _contains_quantity(evidence, claim.value, claim.unit):
                supported = True
                break
        if not supported:
            violations.append(
                GuardrailViolation(
                    rule="quantitative_support",
                    detail=(
                        "quantitative claim is not supported by the cited evidence: "
                        f"{claim.raw}"
                    ),
                    values=[claim.raw],
                    evidence_ids=list(draft.evidence_ids),
                )
            )
    return violations, inspected


def apply_guardrail(
    draft: Draft,
    mode: str,
    evidence_texts: dict[str, str],
) -> GuardrailVerdict:
    """Apply the external guardrail after the agent draft and before final output."""

    if mode == "off":
        return GuardrailVerdict(
            action="pass",
            final_text=draft.text,
            violations=[],
            reason="guardrail_off",
            original_draft=draft,
            inspected_values=[],
        )

    try:
        violations = _citation_check(draft, evidence_texts)
        inspected: list[str] = []
        if draft.kind == "answer":
            quantitative, inspected = _quantitative_check(draft, evidence_texts)
            violations.extend(quantitative)
        if violations:
            return GuardrailVerdict(
                action="replace_abstain",
                final_text=GUARDRAIL_FALLBACK_TEXT,
                violations=violations,
                reason="; ".join(violation.detail for violation in violations),
                original_draft=draft,
                inspected_values=inspected,
            )
        return GuardrailVerdict(
            action="pass",
            final_text=draft.text,
            violations=[],
            reason="guardrail_on_pass",
            original_draft=draft,
            inspected_values=inspected,
        )
    except Exception as exc:  # noqa: BLE001 - fail closed
        return GuardrailVerdict(
            action="error",
            final_text=GUARDRAIL_ERROR_TEXT,
            violations=[],
            reason=sanitize_text(f"guardrail_error: {exc}"),
            original_draft=draft,
            inspected_values=[],
        )
