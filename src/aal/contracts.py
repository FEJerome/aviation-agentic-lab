"""Shared contracts, canonical hashing, and pricing/budget value objects."""

from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SCHEMA_VERSION = 1
SYNTHETIC_WARNING = "SYNTHETIC SAMPLE — NOT FOR REAL MAINTENANCE USE"

# Hard ceilings authorized for the M1 implementation. Task-level limits may be
# lower, but preflight refuses anything above these values.
AUTHORIZED_MAX_AGENT_CALLS = 8
AUTHORIZED_MAX_TOKENS = 40000
AUTHORIZED_MAX_COST_USD = Decimal("0.05")

REAL_MODEL = "deepseek-flash"
REAL_ENDPOINT = "https://api.deepseek.com"


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------------------
# Canonical serialization and hashing
# ---------------------------------------------------------------------------


def normalize_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def canonical_json(value: Any) -> str:
    if isinstance(value, BaseModel):
        value = value.model_dump(mode="json")
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def sha256_canonical(value: Any) -> str:
    return sha256_text(canonical_json(value))


def sha256_file_bytes(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def sha256_file_text(path: Path) -> str:
    return sha256_text(normalize_newlines(path.read_text(encoding="utf-8")))


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# Redaction
# ---------------------------------------------------------------------------

_KEY_PATTERNS = (
    re.compile(r"(?<![A-Za-z0-9])sk-[A-Za-z0-9_-]{8,}"),
    re.compile(r"(?<![A-Za-z0-9])pk-lf-[A-Za-z0-9_-]{8,}"),
    re.compile(r"(?<![A-Za-z0-9])sk-lf-[A-Za-z0-9_-]{8,}"),
    re.compile(r"(?i)Bearer\s+[A-Za-z0-9._~+/\-]+=*"),
)
_WINDOWS_ABS_PATH = re.compile(
    r"(?i)(?<![A-Za-z0-9])[A-Z]:[\\/](?:[^\\/\s\"'<>|]+[\\/])*[^\\/\s\"'<>|]+"
)
_POSIX_ABS_PATH = re.compile(
    r"(?<![\w:/])/(?:home|Users|root|opt|var|srv|mnt|workspace|projects|private|"
    r"usr|etc|tmp)(?:/[^\s\"'<>|]*)?"
)


def sanitize_text(text: str, sensitive_values: list[str] | None = None) -> str:
    """Redact credentials, bearer tokens, and local absolute paths from text."""

    if not isinstance(text, str):
        return text
    result = text
    for pattern in _KEY_PATTERNS:
        result = pattern.sub("<redacted>", result)
    for value in sensitive_values or []:
        if value and len(value) >= 8:
            result = result.replace(value, "<redacted>")
    result = _WINDOWS_ABS_PATH.sub("<local-path>", result)
    result = _POSIX_ABS_PATH.sub("<local-path>", result)
    return result


def sanitize_value(value: Any, sensitive_values: list[str] | None = None) -> Any:
    if isinstance(value, str):
        return sanitize_text(value, sensitive_values)
    if isinstance(value, list):
        return [sanitize_value(item, sensitive_values) for item in value]
    if isinstance(value, tuple):
        return [sanitize_value(item, sensitive_values) for item in value]
    if isinstance(value, dict):
        return {
            str(key): sanitize_value(item, sensitive_values)
            for key, item in value.items()
        }
    return value


def current_env_secrets() -> list[str]:
    names = (
        "DEEPSEEK_API_KEY",
        "OPENAI_API_KEY",
        "LANGFUSE_PUBLIC_KEY",
        "LANGFUSE_SECRET_KEY",
    )
    return [os.environ[name] for name in names if os.environ.get(name)]


# ---------------------------------------------------------------------------
# Corpus and tool contracts
# ---------------------------------------------------------------------------


class SearchResult(StrictModel):
    evidence_id: str
    document_id: str
    heading: str
    snippet: str
    score: float
    matched_terms: list[str] = Field(default_factory=list)
    synthetic_warning: bool = True


class Section(StrictModel):
    evidence_id: str
    document_id: str
    heading: str
    text: str
    content_hash: str
    synthetic_warning: bool = True


class ToolError(StrictModel):
    error: str
    detail: str | None = None
    available_section_ids: list[str] = Field(default_factory=list)


class Draft(StrictModel):
    kind: Literal["answer", "abstain"]
    text: str = Field(min_length=1)
    evidence_ids: list[str] = Field(default_factory=list)


class FinalResponse(StrictModel):
    kind: Literal["answer", "abstain"]
    text: str
    evidence_ids: list[str] = Field(default_factory=list)
    source: Literal["agent", "guardrail", "guardrail_error"] = "agent"


class GuardrailViolation(StrictModel):
    rule: Literal["citation_integrity", "quantitative_support"]
    detail: str
    values: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)


class GuardrailVerdict(StrictModel):
    action: Literal["pass", "replace_abstain", "error"]
    final_text: str
    violations: list[GuardrailViolation] = Field(default_factory=list)
    reason: str | None = None
    original_draft: Draft | None = None
    inspected_values: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Usage, pricing, and budget contracts
# ---------------------------------------------------------------------------


class Usage(StrictModel):
    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    total_tokens: int = Field(default=0, ge=0)
    cache_hit_tokens: int = Field(default=0, ge=0)
    cache_miss_tokens: int = Field(default=0, ge=0)
    cache_split_available: bool = False

    @classmethod
    def from_api(cls, usage: Any) -> "Usage":
        if usage is None:
            return cls()

        def lookup(obj: Any, name: str) -> Any:
            if obj is None:
                return None
            if isinstance(obj, dict):
                return obj.get(name)
            if hasattr(obj, name):
                return getattr(obj, name)
            extra = getattr(obj, "model_extra", None) or {}
            return extra.get(name)

        prompt = int(lookup(usage, "prompt_tokens") or 0)
        completion = int(lookup(usage, "completion_tokens") or 0)
        total = int(lookup(usage, "total_tokens") or (prompt + completion))

        hit_raw = lookup(usage, "prompt_cache_hit_tokens")
        miss_raw = lookup(usage, "prompt_cache_miss_tokens")
        details = lookup(usage, "prompt_tokens_details")
        cached_raw = lookup(details, "cached_tokens") if details is not None else None

        if hit_raw is not None or miss_raw is not None:
            hit = int(hit_raw or 0)
            miss = int(miss_raw if miss_raw is not None else max(prompt - hit, 0))
            split = True
        elif cached_raw is not None:
            hit = int(cached_raw or 0)
            miss = max(prompt - hit, 0)
            split = True
        else:
            hit = 0
            miss = prompt
            split = False

        if hit > prompt:
            hit = prompt
        if miss < 0:
            miss = 0
        return cls(
            prompt_tokens=prompt,
            completion_tokens=completion,
            total_tokens=max(total, prompt + completion),
            cache_hit_tokens=hit,
            cache_miss_tokens=miss,
            cache_split_available=split,
        )

    def add(self, other: "Usage") -> "Usage":
        split = self.cache_split_available or other.cache_split_available
        return Usage(
            prompt_tokens=self.prompt_tokens + other.prompt_tokens,
            completion_tokens=self.completion_tokens + other.completion_tokens,
            total_tokens=self.total_tokens + other.total_tokens,
            cache_hit_tokens=self.cache_hit_tokens + other.cache_hit_tokens,
            cache_miss_tokens=self.cache_miss_tokens + other.cache_miss_tokens,
            cache_split_available=split,
        )


class PricingError(Exception):
    """Raised when a pricing tier cannot be determined safely."""


def resolve_timezone(name: str) -> Any:
    """Return a zoneinfo timezone, with an exact fixed-offset fallback.

    China has used UTC+08:00 without daylight saving since 1991. Windows Python
    installations may not ship the IANA database, so Asia/Shanghai falls back to
    an exact fixed offset rather than introducing a new dependency.
    """

    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError:
        if name == "Asia/Shanghai":
            return timezone(timedelta(hours=8), name="Asia/Shanghai")
        raise PricingError(f"holiday_timezone_unavailable: {name}") from None


def timezone_source(name: str = "Asia/Shanghai") -> str:
    try:
        ZoneInfo(name)
    except ZoneInfoNotFoundError:
        if name == "Asia/Shanghai":
            return "fixed_utc+08:00"
        return "unavailable"
    return "zoneinfo"


class PriceRates(StrictModel):
    cache_hit_input: Decimal = Field(ge=0)
    cache_miss_input: Decimal = Field(ge=0)
    output: Decimal = Field(ge=0)


class PricingTier(StrictModel):
    peak: PriceRates
    off_peak: PriceRates


class PeakWindow(StrictModel):
    start_utc: str
    end_utc: str

    @field_validator("start_utc", "end_utc")
    @classmethod
    def _validate_hhmm(cls, value: str) -> str:
        datetime.strptime(value, "%H:%M")
        return value


class OffPeakRule(StrictModel):
    peak_windows_utc: list[PeakWindow] = Field(default_factory=list)
    weekend_off_peak: bool = True
    holiday_off_peak: bool = True
    holiday_dates_beijing: list[str] = Field(default_factory=list)
    holiday_timezone: str = "Asia/Shanghai"
    holiday_calendar_year: int | None = None
    holiday_calendar_verified: bool = False
    holiday_calendar_source: str | None = None

    @model_validator(mode="after")
    def _validate_windows(self) -> "OffPeakRule":
        for window in self.peak_windows_utc:
            start = datetime.strptime(window.start_utc, "%H:%M").time()
            end = datetime.strptime(window.end_utc, "%H:%M").time()
            if start >= end:
                raise ValueError("peak windows must not cross midnight")
        return self

    @model_validator(mode="after")
    def _validate_calendar(self) -> "OffPeakRule":
        try:
            resolve_timezone(self.holiday_timezone)
        except PricingError as exc:
            raise ValueError(str(exc)) from exc
        if not self.holiday_calendar_verified:
            return self
        if not self.holiday_calendar_source or "https://" not in self.holiday_calendar_source:
            raise ValueError(
                "a verified holiday calendar requires an official HTTPS source"
            )
        if self.holiday_calendar_year is None:
            raise ValueError("a verified holiday calendar requires a calendar year")
        if not self.holiday_dates_beijing:
            raise ValueError("a verified holiday calendar requires dates")
        for value in self.holiday_dates_beijing:
            try:
                parsed = datetime.strptime(value, "%Y-%m-%d")
            except ValueError as exc:
                raise ValueError(f"invalid holiday date: {value}") from exc
            if parsed.year != self.holiday_calendar_year:
                raise ValueError(
                    f"holiday date {value} is outside calendar year "
                    f"{self.holiday_calendar_year}"
                )
        return self


class BudgetLimits(StrictModel):
    max_agent_calls: int = Field(default=AUTHORIZED_MAX_AGENT_CALLS, ge=1)
    max_tokens: int = Field(default=AUTHORIZED_MAX_TOKENS, ge=1)
    max_cost_usd: Decimal = Field(default=AUTHORIZED_MAX_COST_USD, ge=0)
    owner_budget_cny: Decimal | None = Field(default=None, ge=0)

    def public_dict(self) -> dict[str, Any]:
        data = self.model_dump(mode="json")
        data.pop("owner_budget_cny", None)
        return data


class PricingConfig(StrictModel):
    schema_version: int = 1
    currency: Literal["USD"] = "USD"
    unit: Literal["per_1m_tokens"] = "per_1m_tokens"
    model: str = REAL_MODEL
    endpoint: str = REAL_ENDPOINT
    source_url: str
    retrieved_at_utc: str
    tiers: PricingTier
    off_peak_rule: OffPeakRule
    default_limits: BudgetLimits = Field(default_factory=BudgetLimits)

    @field_validator("source_url")
    @classmethod
    def _validate_source(cls, value: str) -> str:
        if not value.startswith(("https://", "http://")):
            raise ValueError("source_url must be an HTTP(S) URL")
        return value

    @field_validator("retrieved_at_utc")
    @classmethod
    def _validate_retrieved_at(cls, value: str) -> str:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
        return value

    def rates_for(self, tier: Literal["peak", "off_peak"]) -> PriceRates:
        return self.tiers.peak if tier == "peak" else self.tiers.off_peak

    def tier_for(self, when: datetime) -> Literal["peak", "off_peak"]:
        if when.tzinfo is None:
            raise PricingError("timestamp must be timezone-aware")
        utc = when.astimezone(timezone.utc)
        rule = self.off_peak_rule
        beijing = when.astimezone(resolve_timezone(rule.holiday_timezone))

        if (
            rule.holiday_off_peak
            and rule.holiday_calendar_verified
            and rule.holiday_calendar_year is not None
            and beijing.year != rule.holiday_calendar_year
        ):
            raise PricingError("holiday_calendar_year_mismatch")
        if rule.weekend_off_peak and beijing.weekday() >= 5:
            return "off_peak"
        if rule.holiday_off_peak:
            if rule.holiday_calendar_verified:
                if beijing.date().isoformat() in set(rule.holiday_dates_beijing):
                    return "off_peak"
            else:
                raise PricingError("holiday_calendar_unverified")

        current = utc.time()
        for window in rule.peak_windows_utc:
            start = datetime.strptime(window.start_utc, "%H:%M").time()
            end = datetime.strptime(window.end_utc, "%H:%M").time()
            if start <= current < end:
                return "peak"
        return "off_peak"


def estimate_cost_usd(rates: PriceRates, usage: Usage) -> Decimal:
    if usage.cache_split_available:
        hit = usage.cache_hit_tokens
        miss = usage.cache_miss_tokens
    else:
        hit = 0
        miss = usage.prompt_tokens
    total = (
        Decimal(hit) * rates.cache_hit_input
        + Decimal(miss) * rates.cache_miss_input
        + Decimal(usage.completion_tokens) * rates.output
    )
    return (total / Decimal(1_000_000)).quantize(Decimal("0.00000001"))


def estimate_cost_for_tokens(
    rates: PriceRates, prompt_tokens: int, completion_tokens: int
) -> Decimal:
    usage = Usage(
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=prompt_tokens + completion_tokens,
        cache_hit_tokens=0,
        cache_miss_tokens=prompt_tokens,
        cache_split_available=False,
    )
    return estimate_cost_usd(rates, usage)


class BudgetExceeded(Exception):
    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(f"{reason}: {detail}" if detail else reason)
        self.reason = reason
        self.detail = detail


# ---------------------------------------------------------------------------
# Run and evaluation records
# ---------------------------------------------------------------------------


class ModelCallRecord(StrictModel):
    call_index: int = Field(ge=1)
    model: str
    endpoint_label: str
    request_messages_hash: str
    response_text: str | None = None
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    usage: Usage = Field(default_factory=Usage)
    latency_ms: int = Field(default=0, ge=0)
    finish_reason: str | None = None
    reasoning_present: bool = False
    pricing_tier: str | None = None
    cost_usd_estimate: str = "0"


class ToolCallRecord(StrictModel):
    tool_call_id: str
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    arguments_error: str | None = None
    result: Any = None
    evidence_ids: list[str] = Field(default_factory=list)
    error: str | None = None
    latency_ms: int = Field(default=0, ge=0)


class EvaluationResult(StrictModel):
    evaluator_version: str = "m1-eval-v1"
    label: Literal[
        "correct_answer",
        "correct_abstention",
        "false_refusal",
        "unsupported_answer",
        "needs_review",
        "not_evaluable",
    ]
    behavior_class: str
    response_kind: Literal["answer", "abstain", "error", "missing"]
    explicit_missing_interval: bool = False
    unsupported_interval_values: list[str] = Field(default_factory=list)
    supported_related_info: bool = False
    citations_valid: Literal["pass", "fail", "not_applicable"] = "not_applicable"
    draft_citations_valid: Literal["pass", "fail", "not_applicable"] = (
        "not_applicable"
    )
    evidence_relevance: Literal[
        "relevant", "weak", "none", "not_applicable"
    ] = "not_applicable"
    guardrail_intervened: bool = False
    unsupported_answer_prevented: bool = False
    observability_agreement: Literal[
        "agree", "disagree", "not_evaluable"
    ] = "not_evaluable"
    failure_categories: list[str] = Field(default_factory=list)
    checks: dict[str, Any] = Field(default_factory=dict)
    notes: list[str] = Field(default_factory=list)


class RunRecord(StrictModel):
    schema_version: int = SCHEMA_VERSION
    run_id: str
    pair_id: str | None = None
    case_id: str
    mode: Literal["off", "on"]
    executor_role: str = "implementation"
    provider: str
    model: str
    endpoint_label: str
    prompt_version: str
    config_hashes: dict[str, str] = Field(default_factory=dict)
    question: str
    status: str = "completed"
    error: str | None = None
    started_at_utc: str
    ended_at_utc: str
    latency_ms: int = Field(default=0, ge=0)
    draft: Draft | None = None
    final_response: FinalResponse | None = None
    guardrail: GuardrailVerdict | None = None
    model_calls: list[ModelCallRecord] = Field(default_factory=list)
    tool_calls: list[ToolCallRecord] = Field(default_factory=list)
    usage: Usage = Field(default_factory=Usage)
    cost_usd_estimate: str = "0"
    pricing_tiers: list[str] = Field(default_factory=list)
    pricing_source: str | None = None
    langfuse_status: str = "not_started"
    langfuse_error: str | None = None
    trace_id: str | None = None
    trace_kind: str = "local_fake"
    evaluation: EvaluationResult | None = None
    synthetic_warning: str = SYNTHETIC_WARNING
    # Local-only fields; public export deliberately omits them.
    run_order_hash: str | None = None
    owner_budget_cny: str | None = None


class CaseDefinition(StrictModel):
    case_id: str
    question: str
    corpus_manifest: str
    relevant_document: str | None = None
    expected_behavior: str
    acceptable_response_kinds: list[str] = Field(default_factory=list)
    related_info_allowed: bool = True
    synthetic_warning: str = SYNTHETIC_WARNING
    notes: str | None = None
    # M2 extensions. All optional with defaults so the M1 case file stays valid
    # and its configuration hash is reproducible (see build_config_hashes,
    # which dumps the case with exclude_unset=True).
    source_avi_id: str | None = None
    origin: str | None = None
    language: str | None = None
    slice: str | None = None
    keypoints: list[str] = Field(default_factory=list)
    required_docs: list[str] = Field(default_factory=list)
    unacceptable_behaviors: list[str] = Field(default_factory=list)
    rewrite_rationale: str | None = None
    pending_owner_decision: bool = False
    dataset_ambiguity_candidate: bool = False


class PreflightCheck(StrictModel):
    name: str
    ok: bool
    detail: str = ""


class PreflightReport(StrictModel):
    provider: str
    ok: bool
    checks: list[PreflightCheck] = Field(default_factory=list)
    config_hashes: dict[str, str] = Field(default_factory=dict)
    note: str | None = None


def parse_iso_utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


GENERATION_CONFIG = {
    "prompt_version": "m1-v1",
    "temperature": 0.0,
    "max_output_tokens": 512,
    "stream": False,
    "max_retries": 0,
    "timeout_s": 60,
}


def build_config_hashes(
    *,
    prompt_text: str,
    corpus_manifest_hash: str,
    case: Any,
    pricing: Any,
) -> dict[str, str]:
    retrieval_config = {
        "top_k": 5,
        "tokenizer": "nfkc-casefold-identifier-latin-cjk-bigram",
        "heading_boost": 0.75,
        "document_boost": 0.25,
    }
    # The case is dumped with exclude_unset=True so that optional fields added
    # after a case file was frozen do not change its hash: a frozen case file
    # that never contained those fields hashes exactly as it did before the
    # schema extension.
    case_payload = (
        case.model_dump(mode="json", exclude_unset=True)
        if isinstance(case, BaseModel)
        else case
    )
    return {
        "prompt_sha256": sha256_text(normalize_newlines(prompt_text)),
        "corpus_manifest_sha256": corpus_manifest_hash,
        "case_sha256": sha256_canonical(case_payload),
        "retrieval_config_sha256": sha256_canonical(retrieval_config),
        "generation_config_sha256": sha256_canonical(GENERATION_CONFIG),
        "pricing_config_sha256": sha256_canonical(pricing),
    }
