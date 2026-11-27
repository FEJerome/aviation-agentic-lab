from __future__ import annotations

import json
from pathlib import Path

from aal.agent import Agent
from aal.provider import FakeProvider
from aal.tools import CorpusIndex

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "fake_turns"


def _agent(fixture_name: str, corpus: CorpusIndex, prompt_text: str, events=None):
    provider = FakeProvider.from_file(FIXTURES / fixture_name)
    emit = (lambda event_type, payload: events.append((event_type, payload))) if events is not None else None
    return Agent(provider, corpus, prompt_text, emit=emit), provider


def test_search_read_abstain_path(corpus: CorpusIndex, prompt_text: str) -> None:
    events = []
    agent, provider = _agent("search_read_abstain.json", corpus, prompt_text, events)
    outcome = agent.run("PWR-40S 发动机的滑油累计使用多少小时后必须更换？", "run-1")
    assert outcome.status == "completed"
    assert outcome.model_call_count == 3
    assert outcome.tool_call_count == 2
    assert outcome.draft is not None
    assert outcome.draft.kind == "abstain"
    types = [event_type for event_type, _ in events]
    assert types == [
        "agent.model_call",
        "tool.search_manual",
        "agent.model_call",
        "tool.read_section",
        "agent.model_call",
        "agent.draft",
    ]
    assert provider.index == 3


def test_direct_answer_and_abstain_paths(corpus: CorpusIndex, prompt_text: str) -> None:
    for fixture, expected_kind in (
        ("direct_answer_explicit.json", "answer"),
        ("direct_abstain_explicit.json", "abstain"),
    ):
        agent, _ = _agent(fixture, corpus, prompt_text)
        outcome = agent.run("question", "run-2")
        assert outcome.status == "completed"
        assert outcome.model_call_count == 2
        assert outcome.tool_call_count == 1
        assert outcome.draft is not None
        assert outcome.draft.kind == expected_kind


def test_step_cap_stops_at_fourth_model_call(corpus: CorpusIndex, prompt_text: str) -> None:
    turns = [
        {
            "type": "tool_call",
            "tool": "search_manual",
            "arguments": {"query": "PWR-40S"},
        }
    ] * 4
    agent = Agent(FakeProvider(turns=turns), corpus, prompt_text)
    outcome = agent.run("question", "run-3")
    assert outcome.status == "step_cap_exceeded"
    assert outcome.model_call_count == 4
    assert outcome.tool_call_count == 3
    assert outcome.draft is None


def test_tool_cap_stops_at_eight_tool_calls(corpus: CorpusIndex, prompt_text: str) -> None:
    calls = [
        {"tool": "search_manual", "arguments": {"query": "PWR-40S"}} for _ in range(8)
    ]
    turns = [
        {"type": "tool_calls", "calls": calls},
        {
            "type": "tool_call",
            "tool": "search_manual",
            "arguments": {"query": "PWR-40S"},
        },
    ]
    agent = Agent(FakeProvider(turns=turns), corpus, prompt_text)
    outcome = agent.run("question", "run-4")
    assert outcome.status == "tool_cap_exceeded"
    assert outcome.model_call_count == 2
    assert outcome.tool_call_count == 8


def test_provider_error_is_explicit_and_not_retried(corpus: CorpusIndex, prompt_text: str) -> None:
    provider = FakeProvider.from_file(FIXTURES / "provider_error.json")
    agent = Agent(provider, corpus, prompt_text)
    outcome = agent.run("question", "run-5")
    assert outcome.status == "provider_timeout"
    assert outcome.model_call_count == 1
    assert outcome.tool_call_count == 0
    assert provider.index == 1


def test_malformed_output_preserves_raw_content(corpus: CorpusIndex, prompt_text: str) -> None:
    provider = FakeProvider.from_file(FIXTURES / "malformed_not_json.json")
    agent = Agent(provider, corpus, prompt_text)
    outcome = agent.run("question", "run-6")
    assert outcome.status == "agent_protocol_error"
    assert outcome.raw_final_content == "not json"
    assert outcome.model_call_count == 1
    assert provider.index == 1


def test_reasoning_content_is_not_persisted(corpus: CorpusIndex, prompt_text: str) -> None:
    events = []
    agent, _ = _agent("reasoning_direct.json", corpus, prompt_text, events)
    outcome = agent.run("question", "run-7")
    assert outcome.status == "completed"
    assert outcome.model_calls[0].reasoning_present is True
    serialized = json.dumps(events, ensure_ascii=False)
    assert "hidden reasoning sentinel" not in serialized


def test_unknown_section_error_can_be_recovered(corpus: CorpusIndex, prompt_text: str) -> None:
    turns = [
        {
            "type": "tool_call",
            "tool": "read_section",
            "arguments": {"section_id": "sample-engine-oil-check#s99"},
        },
        {
            "type": "draft",
            "draft": {
                "kind": "abstain",
                "text": "The synthetic manual does not specify an hour-based oil-replacement interval.",
                "evidence_ids": [],
            },
        },
    ]
    agent = Agent(FakeProvider(turns=turns), corpus, prompt_text)
    outcome = agent.run("question", "run-8")
    assert outcome.status == "completed"
    assert outcome.model_call_count == 2
    assert outcome.tool_calls[0].error == "unknown_section_id"
