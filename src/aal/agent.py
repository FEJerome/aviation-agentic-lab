"""Single-agent decision loop with read-only tools and explicit failure modes."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Callable

from pydantic import ValidationError

from .contracts import (
    Draft,
    ModelCallRecord,
    SYNTHETIC_WARNING,
    ToolCallRecord,
    Usage,
    canonical_json,
    sanitize_text,
    sha256_canonical,
)
from .provider import (
    BudgetTracker,
    ModelResponse,
    Provider,
    ProviderError,
    ToolCall,
)
from .tools import CorpusIndex

PROMPT_VERSION = "m1-v1"
MAX_MODEL_CALLS = 4
MAX_TOOL_CALLS = 8
MAX_OUTPUT_TOKENS = 512

TOOLS_SCHEMA: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "search_manual",
            "description": (
                "Search the synthetic maintenance corpus. Returns section identifiers, "
                "headings, snippets, lexical-match details, and the synthetic-data flag."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Search query, in English or Chinese.",
                    }
                },
                "required": ["query"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_section",
            "description": (
                "Read one complete synthetic corpus section by its exact evidence identifier."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "section_id": {
                        "type": "string",
                        "description": "Evidence identifier such as sample-engine-oil-check#s2.",
                    }
                },
                "required": ["section_id"],
                "additionalProperties": False,
            },
        },
    },
]


class AgentProtocolError(Exception):
    def __init__(self, message: str, raw_content: str | None) -> None:
        super().__init__(message)
        self.raw_content = raw_content


class StepCapExceeded(Exception):
    pass


class ToolCapExceeded(Exception):
    pass


@dataclass
class AgentOutcome:
    status: str
    draft: Draft | None = None
    raw_final_content: str | None = None
    messages: list[dict[str, Any]] = field(default_factory=list)
    model_calls: list[ModelCallRecord] = field(default_factory=list)
    tool_calls: list[ToolCallRecord] = field(default_factory=list)
    usage: Usage = field(default_factory=Usage)
    cost_usd: Decimal = Decimal("0")
    pricing_tiers: list[str] = field(default_factory=list)
    error: str | None = None
    model_call_count: int = 0
    tool_call_count: int = 0


class Agent:
    """One decision loop: search, read, continue, answer, or abstain."""

    def __init__(
        self,
        provider: Provider,
        corpus: CorpusIndex,
        prompt_text: str,
        *,
        emit: Callable[[str, dict[str, Any]], None] | None = None,
        budget: BudgetTracker | None = None,
        max_model_calls: int = MAX_MODEL_CALLS,
        max_tool_calls: int = MAX_TOOL_CALLS,
    ) -> None:
        self.provider = provider
        self.corpus = corpus
        self.prompt_text = prompt_text
        self.emit = emit or (lambda event_type, payload: None)
        self.budget = budget
        self.max_model_calls = max_model_calls
        self.max_tool_calls = max_tool_calls

    def run(self, question: str, run_id: str) -> AgentOutcome:
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": self.prompt_text},
            {"role": "user", "content": question},
        ]
        outcome = AgentOutcome(status="running", messages=messages)
        model_calls: list[ModelCallRecord] = []
        tool_calls: list[ToolCallRecord] = []
        total_usage = Usage()
        total_cost = Decimal("0")
        tiers: list[str] = []

        for call_index in range(1, self.max_model_calls + 1):
            reservation = None
            if self.budget is not None:
                try:
                    reservation = self.budget.reserve(messages)
                except Exception as exc:  # BudgetExceeded or PricingError
                    outcome.status = "budget_exceeded"
                    outcome.error = sanitize_text(str(exc))
                    outcome.model_calls = model_calls
                    outcome.tool_calls = tool_calls
                    outcome.usage = total_usage
                    outcome.cost_usd = total_cost
                    outcome.pricing_tiers = tiers
                    outcome.model_call_count = len(model_calls)
                    outcome.tool_call_count = len(tool_calls)
                    self.emit(
                        "agent.error",
                        {"stage": "budget_reserve", "error": outcome.error},
                    )
                    return outcome

            request_hash = sha256_canonical(messages)
            try:
                response = self.provider.complete(messages, TOOLS_SCHEMA)
            except ProviderError as exc:
                error = sanitize_text(str(exc))
                model_calls.append(
                    ModelCallRecord(
                        call_index=call_index,
                        model=getattr(self.provider, "model", "unknown"),
                        endpoint_label=getattr(self.provider, "endpoint_label", "unknown"),
                        request_messages_hash=request_hash,
                        usage=Usage(),
                        latency_ms=0,
                        finish_reason=None,
                    )
                )
                self.emit(
                    "agent.model_call",
                    {
                        "call_index": call_index,
                        "request_messages_hash": request_hash,
                        "error": error,
                        "usage": {},
                    },
                )
                outcome.status = f"provider_{exc.kind}"
                outcome.error = error
                outcome.model_calls = model_calls
                outcome.tool_calls = tool_calls
                outcome.usage = total_usage
                outcome.cost_usd = total_cost
                outcome.pricing_tiers = tiers
                outcome.model_call_count = len(model_calls)
                outcome.tool_call_count = len(tool_calls)
                self.emit("agent.error", {"stage": "provider", "error": error})
                return outcome

            call_cost = Decimal("0")
            tier = reservation.tier if reservation else None
            if self.budget is not None and reservation is not None:
                try:
                    call_cost = self.budget.record(response.usage, reservation.tier)
                except Exception as exc:
                    model_calls.append(
                        self._model_record(
                            call_index, request_hash, response, reservation.tier, call_cost
                        )
                    )
                    total_usage = total_usage.add(response.usage)
                    tiers.append(reservation.tier)
                    outcome.status = "budget_exceeded"
                    outcome.error = sanitize_text(str(exc))
                    outcome.model_calls = model_calls
                    outcome.tool_calls = tool_calls
                    outcome.usage = total_usage
                    outcome.cost_usd = total_cost + call_cost
                    outcome.pricing_tiers = tiers
                    outcome.model_call_count = len(model_calls)
                    outcome.tool_call_count = len(tool_calls)
                    self.emit(
                        "agent.error",
                        {"stage": "budget_record", "error": outcome.error},
                    )
                    return outcome

            record = self._model_record(
                call_index, request_hash, response, reservation.tier if reservation else None, call_cost
            )
            model_calls.append(record)
            total_usage = total_usage.add(response.usage)
            total_cost += call_cost
            if reservation is not None:
                tiers.append(reservation.tier)
            self.emit(
                "agent.model_call",
                {
                    "call_index": call_index,
                    "request_messages_hash": request_hash,
                    "response_text": response.content,
                    "tool_calls": [
                        {
                            "id": call.id,
                            "name": call.name,
                            "arguments": call.raw_arguments,
                            "arguments_error": call.arguments_error,
                        }
                        for call in response.tool_calls
                    ],
                    "usage": response.usage.model_dump(mode="json"),
                    "latency_ms": response.latency_ms,
                    "finish_reason": response.finish_reason,
                    "reasoning_present": response.reasoning_present,
                    "pricing_tier": reservation.tier if reservation else None,
                    "cost_usd_estimate": str(call_cost),
                },
            )

            if response.tool_calls:
                self._append_assistant_tool_message(messages, response)
                if call_index >= self.max_model_calls:
                    outcome.status = "step_cap_exceeded"
                    outcome.error = (
                        f"model call {call_index} returned tool calls at the step cap"
                    )
                    self.emit(
                        "agent.error",
                        {
                            "stage": "step_cap",
                            "requested_tool_calls": len(response.tool_calls),
                        },
                    )
                    break

                for tool_call in response.tool_calls:
                    if len(tool_calls) >= self.max_tool_calls:
                        outcome.status = "tool_cap_exceeded"
                        outcome.error = (
                            f"tool call limit {self.max_tool_calls} reached"
                        )
                        self.emit(
                            "agent.error",
                            {"stage": "tool_cap", "tool": tool_call.name},
                        )
                        break
                    tool_record, tool_message = self._execute_tool(tool_call)
                    tool_calls.append(tool_record)
                    messages.append(tool_message)
                    self.emit(
                        f"tool.{tool_record.name}",
                        {
                            "tool_call_id": tool_record.tool_call_id,
                            "arguments": tool_record.arguments,
                            "result": tool_record.result,
                            "evidence_ids": tool_record.evidence_ids,
                            "error": tool_record.error,
                            "latency_ms": tool_record.latency_ms,
                        },
                    )
                if outcome.status == "tool_cap_exceeded":
                    break
                continue

            content = response.content
            try:
                draft = self._parse_draft(content)
            except AgentProtocolError as exc:
                outcome.status = "agent_protocol_error"
                outcome.error = str(exc)
                outcome.raw_final_content = exc.raw_content
                self.emit(
                    "agent.draft",
                    {
                        "parsed": False,
                        "error": str(exc),
                        "raw_content": exc.raw_content,
                    },
                )
                break

            outcome.status = "completed"
            outcome.draft = draft
            outcome.raw_final_content = content
            self.emit(
                "agent.draft",
                {"parsed": True, "draft": draft.model_dump(mode="json")},
            )
            break
        else:
            outcome.status = "step_cap_exceeded"
            outcome.error = "maximum model calls exhausted without a draft"

        outcome.model_calls = model_calls
        outcome.tool_calls = tool_calls
        outcome.usage = total_usage
        outcome.cost_usd = total_cost
        outcome.pricing_tiers = tiers
        outcome.model_call_count = len(model_calls)
        outcome.tool_call_count = len(tool_calls)
        return outcome

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _model_record(
        self,
        call_index: int,
        request_hash: str,
        response: ModelResponse,
        tier: str | None,
        cost: Decimal,
    ) -> ModelCallRecord:
        return ModelCallRecord(
            call_index=call_index,
            model=getattr(self.provider, "model", "unknown"),
            endpoint_label=getattr(self.provider, "endpoint_label", "unknown"),
            request_messages_hash=request_hash,
            response_text=response.content,
            tool_calls=[
                {
                    "id": call.id,
                    "name": call.name,
                    "arguments": call.raw_arguments,
                    "arguments_error": call.arguments_error,
                }
                for call in response.tool_calls
            ],
            usage=response.usage,
            latency_ms=response.latency_ms,
            finish_reason=response.finish_reason,
            reasoning_present=response.reasoning_present,
            pricing_tier=tier,
            cost_usd_estimate=str(cost),
        )

    def _append_assistant_tool_message(
        self, messages: list[dict[str, Any]], response: ModelResponse
    ) -> None:
        assistant: dict[str, Any] = {
            "role": "assistant",
            "content": response.content,
            "tool_calls": [
                {
                    "id": call.id,
                    "type": "function",
                    "function": {
                        "name": call.name,
                        "arguments": call.raw_arguments,
                    },
                }
                for call in response.tool_calls
            ],
        }
        if response.content is None:
            assistant.pop("content")
        messages.append(assistant)

    def _execute_tool(self, tool_call: ToolCall) -> tuple[ToolCallRecord, dict[str, Any]]:
        started = time.perf_counter()
        arguments = tool_call.arguments or {}
        evidence_ids: list[str] = []
        error: str | None = tool_call.arguments_error

        if error:
            result: Any = {"error": error}
        elif tool_call.name == "search_manual":
            query = arguments.get("query")
            if not isinstance(query, str) or not query.strip():
                error = "invalid_arguments: query must be a non-empty string"
                result = {"error": error}
            else:
                results = self.corpus.search_manual(query)
                result = {
                    "results": [item.model_dump(mode="json") for item in results]
                }
                evidence_ids = [item.evidence_id for item in results]
        elif tool_call.name == "read_section":
            section_id = arguments.get("section_id")
            if not isinstance(section_id, str) or not section_id.strip():
                error = "invalid_arguments: section_id must be a non-empty string"
                result = {"error": error}
            else:
                section = self.corpus.read_section(section_id)
                if hasattr(section, "error"):
                    error = section.error
                    result = section.model_dump(mode="json")
                else:
                    evidence_ids = [section.evidence_id]
                    result = {
                        "section": section.model_dump(mode="json"),
                        "synthetic_warning": SYNTHETIC_WARNING,
                    }
        else:
            error = f"unknown_tool: {tool_call.name}"
            result = {"error": error}

        latency_ms = int((time.perf_counter() - started) * 1000)
        record = ToolCallRecord(
            tool_call_id=tool_call.id,
            name=tool_call.name,
            arguments=arguments,
            arguments_error=tool_call.arguments_error,
            result=result,
            evidence_ids=evidence_ids,
            error=error,
            latency_ms=latency_ms,
        )
        message = {
            "role": "tool",
            "tool_call_id": tool_call.id,
            "content": json.dumps(result, ensure_ascii=False),
        }
        return record, message

    @staticmethod
    def _parse_draft(content: str | None) -> Draft:
        if content is None or not content.strip():
            raise AgentProtocolError("empty final content", content)
        try:
            payload = json.loads(content.strip())
        except json.JSONDecodeError as exc:
            raise AgentProtocolError(f"final content is not valid JSON: {exc}", content) from exc
        try:
            return Draft.model_validate(payload)
        except ValidationError as exc:
            raise AgentProtocolError(f"invalid draft contract: {exc}", content) from exc
