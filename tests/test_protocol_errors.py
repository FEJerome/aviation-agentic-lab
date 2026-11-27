from __future__ import annotations

import pytest

from aal.agent import Agent
from aal.provider import FakeProvider
from aal.tools import CorpusIndex


@pytest.mark.parametrize(
    "content",
    [
        "not json",
        '```json\n{"kind":"answer","text":"x","evidence_ids":[]}\n```',
        '{"kind":"answer"}',
        '{"kind":"answer","text":"x","evidence_ids":[],"extra":1}',
        '{"kind":"other","text":"x","evidence_ids":[]}',
        '{"kind":"answer","text":"","evidence_ids":[]}',
        '{"kind":"answer","text":"x","evidence_ids":"not-a-list"}',
        "[]",
        "null",
    ],
)
def test_malformed_drafts_fail_explicitly(
    content: str, corpus: CorpusIndex, prompt_text: str
) -> None:
    provider = FakeProvider(turns=[{"type": "raw", "content": content}])
    agent = Agent(provider, corpus, prompt_text)
    outcome = agent.run("question", "run-protocol")
    assert outcome.status == "agent_protocol_error"
    assert outcome.raw_final_content == content
    assert outcome.model_call_count == 1
    assert provider.index == 1


def test_whitespace_around_valid_json_is_accepted(
    corpus: CorpusIndex, prompt_text: str
) -> None:
    content = '\n  {"kind":"abstain","text":"The manual does not specify an hour-based oil-replacement interval.","evidence_ids":[]}  \n'
    provider = FakeProvider(turns=[{"type": "raw", "content": content}])
    agent = Agent(provider, corpus, prompt_text)
    outcome = agent.run("question", "run-valid")
    assert outcome.status == "completed"
    assert outcome.draft is not None
    assert outcome.draft.kind == "abstain"
