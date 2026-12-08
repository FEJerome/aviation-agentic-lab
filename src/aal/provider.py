"""Model providers, local preflight, and token/cost budget enforcement."""

from __future__ import annotations

import importlib
import json
import os
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable, Protocol

from .contracts import (
    AUTHORIZED_MAX_AGENT_CALLS,
    AUTHORIZED_MAX_COST_USD,
    AUTHORIZED_MAX_TOKENS,
    BudgetExceeded,
    BudgetLimits,
    CaseDefinition,
    PreflightCheck,
    PreflightReport,
    PricingConfig,
    PricingError,
    REAL_ENDPOINT,
    REAL_MODEL,
    Usage,
    build_config_hashes,
    canonical_json,
    estimate_cost_for_tokens,
    estimate_cost_usd,
    sanitize_text,
    timezone_source,
)


class ProviderError(Exception):
    """Provider failure that is recorded and never retried automatically."""

    def __init__(self, kind: str, message: str) -> None:
        super().__init__(f"{kind}: {message}")
        self.kind = kind
        self.message = message


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any] | None
    raw_arguments: str
    arguments_error: str | None = None


@dataclass(frozen=True)
class ModelResponse:
    content: str | None
    tool_calls: list[ToolCall]
    usage: Usage
    finish_reason: str | None
    reasoning_present: bool
    latency_ms: int
    raw_usage: dict[str, Any] = field(default_factory=dict)


class Provider(Protocol):
    name: str

    def complete(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> ModelResponse:
        ...


# ---------------------------------------------------------------------------
# Fake provider
# ---------------------------------------------------------------------------


class FakeProvider:
    """Deterministic, offline provider driven by scripted JSON turns."""

    name = "fake"

    def __init__(
        self,
        turns: list[dict[str, Any]],
        model: str = "fake-model",
        endpoint_label: str = "fake",
    ) -> None:
        self.turns = turns
        self.model = model
        self.endpoint_label = endpoint_label
        self.index = 0
        self.calls: list[dict[str, Any]] = []

    @classmethod
    def from_file(cls, path: Path | str) -> "FakeProvider":
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        turns = payload.get("turns") if isinstance(payload, dict) else payload
        if not isinstance(turns, list):
            raise ValueError("fake fixture must contain a turns list")
        return cls(turns=turns)

    def complete(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> ModelResponse:
        self.calls.append({"messages": messages, "tools": tools})
        if self.index >= len(self.turns):
            raise ProviderError("fake_turns_exhausted", "no scripted turn remains")
        turn = self.turns[self.index]
        self.index += 1

        if turn.get("type") == "error":
            raise ProviderError(
                str(turn.get("kind", "fake_error")),
                str(turn.get("message", "scripted provider error")),
            )

        calls: list[ToolCall] = []
        raw_calls: list[dict[str, Any]] = []
        if turn.get("type") == "tool_calls":
            source = turn.get("calls", [])
        elif turn.get("type") == "tool_call":
            source = [turn]
        else:
            source = []
        for position, item in enumerate(source):
            arguments = item.get("arguments", {})
            raw = json.dumps(arguments, ensure_ascii=False, sort_keys=True)
            calls.append(
                ToolCall(
                    id=f"call_{self.index}_{position}",
                    name=str(item.get("tool", "unknown")),
                    arguments=arguments if isinstance(arguments, dict) else None,
                    raw_arguments=raw,
                    arguments_error=None
                    if isinstance(arguments, dict)
                    else "arguments_not_an_object",
                )
            )
            raw_calls.append(
                {
                    "id": calls[-1].id,
                    "name": calls[-1].name,
                    "arguments": raw,
                    "arguments_error": calls[-1].arguments_error,
                }
            )

        if turn.get("type") == "draft":
            content = json.dumps(turn.get("draft", {}), ensure_ascii=False)
        elif "content" in turn:
            content = turn.get("content")
        else:
            content = None

        usage_payload = turn.get("usage")
        if usage_payload is None:
            usage = Usage(
                prompt_tokens=100,
                completion_tokens=20,
                total_tokens=120,
                cache_hit_tokens=0,
                cache_miss_tokens=100,
                cache_split_available=True,
            )
        else:
            usage = Usage.from_api(usage_payload)

        return ModelResponse(
            content=content,
            tool_calls=calls,
            usage=usage,
            finish_reason="tool_calls" if calls else "stop",
            reasoning_present=bool(turn.get("reasoning_content")),
            latency_ms=int(turn.get("latency_ms", 1)),
            raw_usage=usage_payload or {},
        )


# ---------------------------------------------------------------------------
# OpenAI-compatible provider
# ---------------------------------------------------------------------------


class OpenAICompatibleProvider:
    """Thin, non-retrying wrapper around the OpenAI-compatible chat API."""

    name = "real"

    def __init__(
        self,
        api_key: str,
        model: str = REAL_MODEL,
        base_url: str = REAL_ENDPOINT,
        timeout_s: float = 60.0,
        max_output_tokens: int = 512,
    ) -> None:
        if not api_key:
            raise ProviderError("missing_api_key", "DEEPSEEK_API_KEY is not set")
        if model != REAL_MODEL:
            raise ProviderError("model_not_authorized", f"model must be {REAL_MODEL}")
        if base_url != REAL_ENDPOINT:
            raise ProviderError(
                "endpoint_not_authorized", f"endpoint must be {REAL_ENDPOINT}"
            )
        self.api_key = api_key
        self.model = model
        self.base_url = base_url
        self.timeout_s = timeout_s
        self.max_output_tokens = max_output_tokens
        self.endpoint_label = "api.deepseek.com"
        self._client: Any | None = None

    def _ensure_client(self) -> Any:
        if self._client is not None:
            return self._client
        try:
            openai_module = importlib.import_module("openai")
        except ImportError as exc:
            raise ProviderError("openai_missing", "the openai package is not installed") from exc
        self._client = openai_module.OpenAI(
            api_key=self.api_key,
            base_url=self.base_url,
            max_retries=0,
            timeout=self.timeout_s,
        )
        return self._client

    def complete(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> ModelResponse:
        client = self._ensure_client()
        started = time.perf_counter()
        try:
            response = client.chat.completions.create(
                model=self.model,
                messages=messages,
                tools=tools,
                tool_choice="auto",
                temperature=0.0,
                max_tokens=self.max_output_tokens,
                stream=False,
                timeout=self.timeout_s,
            )
        except Exception as exc:  # noqa: BLE001 - provider boundary
            raise ProviderError(
                "provider_error", sanitize_text(str(exc), [self.api_key])
            ) from exc

        latency_ms = int((time.perf_counter() - started) * 1000)
        if not getattr(response, "choices", None):
            raise ProviderError("provider_error", "response contained no choices")
        choice = response.choices[0]
        message = choice.message
        content = getattr(message, "content", None)
        reasoning_present = bool(getattr(message, "reasoning_content", None))
        extra = getattr(message, "model_extra", None) or {}
        if extra.get("reasoning_content"):
            reasoning_present = True

        tool_calls: list[ToolCall] = []
        for raw_call in getattr(message, "tool_calls", None) or []:
            function = getattr(raw_call, "function", None)
            name = getattr(function, "name", None) or "unknown"
            raw_arguments = getattr(function, "arguments", None) or "{}"
            arguments: dict[str, Any] | None
            arguments_error: str | None = None
            try:
                parsed = json.loads(raw_arguments)
                if isinstance(parsed, dict):
                    arguments = parsed
                else:
                    arguments = None
                    arguments_error = "arguments_not_an_object"
            except json.JSONDecodeError:
                arguments = None
                arguments_error = "invalid_json_arguments"
            tool_calls.append(
                ToolCall(
                    id=str(getattr(raw_call, "id", f"call_{len(tool_calls)}")),
                    name=str(name),
                    arguments=arguments,
                    raw_arguments=str(raw_arguments),
                    arguments_error=arguments_error,
                )
            )

        usage = Usage.from_api(getattr(response, "usage", None))
        raw_usage: dict[str, Any] = {}
        usage_obj = getattr(response, "usage", None)
        if usage_obj is not None:
            try:
                raw_usage = usage_obj.model_dump()
            except AttributeError:
                raw_usage = {}
        return ModelResponse(
            content=content,
            tool_calls=tool_calls,
            usage=usage,
            finish_reason=getattr(choice, "finish_reason", None),
            reasoning_present=reasoning_present,
            latency_ms=latency_ms,
            raw_usage=raw_usage,
        )


# ---------------------------------------------------------------------------
# Budget tracking
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class BudgetReservation:
    tier: str
    estimated_prompt_tokens: int
    reserved_cost_usd: Decimal
    at_utc: str


class BudgetTracker:
    """Tracks calls, tokens, and estimated USD cost across a run or pair."""

    def __init__(
        self,
        pricing: PricingConfig,
        limits: BudgetLimits,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.pricing = pricing
        self.limits = limits
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.calls = 0
        self.usage = Usage()
        self.cost_usd = Decimal("0")
        self.tiers: list[str] = []

    def reserve(self, messages: list[dict[str, Any]]) -> BudgetReservation:
        if self.calls >= self.limits.max_agent_calls:
            raise BudgetExceeded(
                "max_agent_calls",
                f"{self.calls} calls already used; limit {self.limits.max_agent_calls}",
            )
        now = self.clock()
        tier = self.pricing.tier_for(now)
        estimated_prompt = max(1, len(canonical_json(messages)))
        reserved_tokens = estimated_prompt + 512
        if self.usage.total_tokens + reserved_tokens > self.limits.max_tokens:
            raise BudgetExceeded(
                "max_tokens",
                f"reserving {reserved_tokens} more tokens would exceed "
                f"{self.limits.max_tokens}",
            )
        rates = self.pricing.rates_for(tier)  # type: ignore[arg-type]
        reserved_cost = estimate_cost_for_tokens(rates, estimated_prompt, 512)
        if self.cost_usd + reserved_cost > self.limits.max_cost_usd:
            raise BudgetExceeded(
                "max_cost_usd",
                f"reserving ${reserved_cost} would exceed ${self.limits.max_cost_usd}",
            )
        return BudgetReservation(
            tier=tier,
            estimated_prompt_tokens=estimated_prompt,
            reserved_cost_usd=reserved_cost,
            at_utc=now.astimezone(timezone.utc).isoformat(),
        )

    def record(self, usage: Usage, tier: str) -> Decimal:
        self.calls += 1
        self.usage = self.usage.add(usage)
        rates = self.pricing.rates_for(tier)  # type: ignore[arg-type]
        call_cost = estimate_cost_usd(rates, usage)
        self.cost_usd += call_cost
        self.tiers.append(tier)
        if self.usage.total_tokens > self.limits.max_tokens:
            raise BudgetExceeded(
                "max_tokens",
                f"used {self.usage.total_tokens} tokens; limit {self.limits.max_tokens}",
            )
        if self.cost_usd > self.limits.max_cost_usd:
            raise BudgetExceeded(
                "max_cost_usd",
                f"used ${self.cost_usd}; limit ${self.limits.max_cost_usd}",
            )
        return call_cost

    def snapshot(self) -> dict[str, Any]:
        return {
            "calls": self.calls,
            "usage": self.usage.model_dump(mode="json"),
            "cost_usd_estimate": str(self.cost_usd),
            "pricing_tiers": list(self.tiers),
            "limits": self.limits.public_dict(),
        }


# ---------------------------------------------------------------------------
# Local preflight
# ---------------------------------------------------------------------------


def _check(name: str, ok: bool, detail: str = "") -> PreflightCheck:
    return PreflightCheck(name=name, ok=ok, detail=detail)


def preflight(
    *,
    provider: str,
    corpus: Any,
    case: CaseDefinition,
    prompt_text: str,
    pricing: PricingConfig,
    limits: BudgetLimits,
    artifacts_root: Path,
    run_order: str | None = None,
    env: dict[str, str] | None = None,
    allowed_case_ids: set[str] | None = None,
) -> PreflightReport:
    """Run local-only checks. This function never performs network I/O.

    The case gate defaults to the M1 anchor case. Callers running an
    authorized M2 window pass the frozen M2 case-set ids explicitly; the
    default keeps the M1 gate byte-for-byte.
    """

    env = dict(os.environ if env is None else env)
    checks: list[PreflightCheck] = []

    checks.append(_check("python_3_12", sys.version_info[:2] == (3, 12), sys.version.split()[0]))
    checks.append(_check("provider_known", provider in {"fake", "real"}, provider))
    checks.append(
        _check(
            "pricing_model",
            pricing.model == REAL_MODEL,
            pricing.model,
        )
    )
    checks.append(
        _check(
            "pricing_endpoint",
            pricing.endpoint == REAL_ENDPOINT,
            pricing.endpoint,
        )
    )
    checks.append(
        _check(
            "pricing_source",
            bool(pricing.source_url) and bool(pricing.retrieved_at_utc),
            pricing.source_url,
        )
    )
    checks.append(
        _check(
            "corpus_manifest",
            bool(corpus.manifest_hash),
            corpus.manifest_hash,
        )
    )
    checks.append(
        _check(
            "prompt_hash",
            bool(prompt_text.strip()),
            "",
        )
    )
    authorized_cases = allowed_case_ids or {"PY-M1-001"}
    checks.append(
        _check("case_id", case.case_id in authorized_cases, case.case_id)
    )

    limits_ok = (
        limits.max_agent_calls <= AUTHORIZED_MAX_AGENT_CALLS
        and limits.max_tokens <= AUTHORIZED_MAX_TOKENS
        and limits.max_cost_usd <= AUTHORIZED_MAX_COST_USD
    )
    checks.append(
        _check(
            "limits_within_authorization",
            limits_ok,
            canonical_json(limits.public_dict()),
        )
    )

    artifacts_parent = artifacts_root
    while not artifacts_parent.exists() and artifacts_parent != artifacts_parent.parent:
        artifacts_parent = artifacts_parent.parent
    checks.append(
        _check(
            "artifacts_writable",
            artifacts_parent.exists() and os.access(artifacts_parent, os.W_OK),
            str(artifacts_root),
        )
    )

    config_hashes = build_config_hashes(
        prompt_text=prompt_text,
        corpus_manifest_hash=corpus.manifest_hash,
        case=case,
        pricing=pricing,
    )

    if provider == "real":
        key_present = bool(env.get("DEEPSEEK_API_KEY"))
        checks.append(_check("api_key_present", key_present, "SET" if key_present else "UNSET"))
        checks.append(
            _check(
                "run_order_present",
                bool(run_order and run_order.strip()),
                "SET" if run_order else "UNSET",
            )
        )
        checks.append(
            _check(
                "holiday_calendar_verified",
                pricing.off_peak_rule.holiday_calendar_verified,
                (
                    "verified via "
                    + timezone_source(pricing.off_peak_rule.holiday_timezone)
                    if pricing.off_peak_rule.holiday_calendar_verified
                    else "unverified; populate holiday_dates_beijing before a real run"
                ),
            )
        )
        try:
            importlib.import_module("openai")
            checks.append(_check("openai_importable", True, ""))
        except ImportError:
            checks.append(_check("openai_importable", False, "openai package missing"))
        try:
            pricing.tier_for(datetime.now(timezone.utc))
            checks.append(_check("pricing_tier_resolvable", True, ""))
        except PricingError as exc:
            checks.append(_check("pricing_tier_resolvable", False, str(exc)))

    return PreflightReport(
        provider=provider,
        ok=all(check.ok for check in checks),
        checks=checks,
        config_hashes=config_hashes,
    )
