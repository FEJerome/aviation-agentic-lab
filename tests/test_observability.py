from __future__ import annotations

import json
import sys
import types

from aal.cli import export_pair_files
from aal.observability import (
    EventRecorder,
    LangfuseSink,
    public_event_payload,
    public_run_payload,
    write_public_evidence,
)


def test_event_recorder_writes_local_evidence(make_run) -> None:
    executed = make_run("direct_abstain_explicit", "on")
    events = [
        json.loads(line)
        for line in executed.events_path.read_text(encoding="utf-8").splitlines()
    ]
    assert events[0]["type"] == "run.start"
    assert events[-1]["type"] == "run.end"
    assert [event["seq"] for event in events] == list(range(1, len(events) + 1))
    types = [event["type"] for event in events]
    for expected in (
        "agent.model_call",
        "tool.read_section",
        "guardrail.check",
        "final_response",
        "evaluation",
    ):
        assert expected in types
    trace = json.loads(executed.trace_path.read_text(encoding="utf-8"))
    assert trace["trace_kind"] == "local_fake"
    assert trace["run_id"] == executed.record.run_id
    assert trace["spans"]
    assert executed.record.langfuse_status == "disabled_fake_run"


def test_fake_trace_span_types(make_run) -> None:
    executed = make_run("direct_unsupported_50h", "on")
    trace = json.loads(executed.trace_path.read_text(encoding="utf-8"))
    by_name = {span["name"]: span["type"] for span in trace["spans"]}
    assert by_name["agent.model_call"] == "generation"
    assert by_name["tool.read_section"] == "tool"
    assert by_name["guardrail.check"] == "guardrail"
    assert by_name["evaluation"] == "evaluator"


def test_langfuse_is_disabled_without_credentials() -> None:
    sink = LangfuseSink("run", "deepseek-flash", "api.deepseek.com", env={})
    sink.start({})
    assert sink.status == "disabled_missing_credentials"
    sink.emit({"type": "run.start", "payload": {}})
    sink.close()
    assert sink.status == "disabled_missing_credentials"


def test_langfuse_is_disabled_when_host_missing() -> None:
    sink = LangfuseSink(
        "run",
        "deepseek-flash",
        "api.deepseek.com",
        env={
            "LANGFUSE_PUBLIC_KEY": "pk-lf-test-sentinel",
            "LANGFUSE_SECRET_KEY": "sk-lf-test-sentinel",
        },
    )
    sink.start({})
    assert sink.status == "disabled_missing_credentials"


def test_public_run_payload_redacts_and_omits_local_fields(make_run) -> None:
    executed = make_run(
        "direct_abstain_explicit",
        "on",
        run_order="internal-order-123",
    )
    record = executed.record.model_copy(
        update={
            "error": "failed with sk-test-sentinel-123456 at C:\\Users\\Alice\\secret.txt",
            "owner_budget_cny": "1",
        }
    )
    payload = public_run_payload(record)
    serialized = json.dumps(payload, ensure_ascii=False)
    assert "sk-test-sentinel" not in serialized
    assert "C:\\Users\\Alice" not in serialized
    assert "run_order_hash" not in payload
    assert "owner_budget_cny" not in payload
    assert payload["synthetic_warning"].startswith("SYNTHETIC SAMPLE")


def test_public_event_payload_redacts_sentinel() -> None:
    event = {
        "type": "run.error",
        "payload": {
            "error": "sk-test-sentinel-123456",
            "path": "C:\\Users\\Alice\\file.txt",
        },
    }
    payload = public_event_payload(event)
    serialized = json.dumps(payload, ensure_ascii=False)
    assert "sk-test-sentinel" not in serialized
    assert "C:\\Users\\Alice" not in serialized


def test_reasoning_content_is_not_persisted(make_run) -> None:
    executed = make_run("reasoning_direct", "on")
    events_text = executed.events_path.read_text(encoding="utf-8")
    run_text = (executed.run_path).read_text(encoding="utf-8")
    assert "hidden reasoning sentinel" not in events_text
    assert "hidden reasoning sentinel" not in run_text
    record = json.loads(run_text)
    assert record["model_calls"][0]["reasoning_present"] is True


def test_write_public_evidence_omits_local_fields(make_run, tmp_path) -> None:
    executed = make_run(
        "direct_abstain_explicit",
        "on",
        run_order="internal-order-123",
    )
    events = [
        json.loads(line)
        for line in executed.events_path.read_text(encoding="utf-8").splitlines()
    ]
    paths = write_public_evidence(
        executed.record, events, tmp_path / "public", "off"
    )
    run_text = paths["run"].read_text(encoding="utf-8")
    events_text = paths["events"].read_text(encoding="utf-8")
    assert "run_order_hash" not in run_text
    assert "internal-order-123" not in run_text
    assert "internal-order-123" not in events_text
    assert "SYNTHETIC SAMPLE" in run_text


def test_event_recorder_close_is_idempotent(tmp_path) -> None:
    recorder = EventRecorder("run-x", "off", tmp_path)
    recorder.emit("run.start", {})
    recorder.close()
    recorder.close()


def test_langfuse_sink_with_fake_client(monkeypatch) -> None:
    calls: list[object] = []

    class FakeObservation:
        id = "obs-1"

        def end(self) -> None:
            calls.append("end")

    class FakeLangfuse:
        def __init__(self, **kwargs) -> None:
            calls.append(("init", kwargs))

        def create_trace_id(self, seed=None) -> str:
            calls.append(("trace", seed))
            return "trace-1"

        def start_observation(self, **kwargs):
            calls.append(("start", kwargs.get("name"), kwargs.get("as_type")))
            return FakeObservation()

        def flush(self) -> None:
            calls.append("flush")

        def shutdown(self) -> None:
            calls.append("shutdown")

    monkeypatch.setitem(sys.modules, "langfuse", types.SimpleNamespace(Langfuse=FakeLangfuse))
    sink = LangfuseSink(
        "run",
        "deepseek-flash",
        "api.deepseek.com",
        env={
            "LANGFUSE_PUBLIC_KEY": "pk-lf-test-sentinel",
            "LANGFUSE_SECRET_KEY": "sk-lf-test-sentinel",
            "LANGFUSE_HOST": "https://langfuse.example",
        },
    )
    sink.start({"mode": "on"})
    assert sink.status == "ok"
    sink.emit(
        {
            "type": "agent.model_call",
            "seq": 1,
            "mode": "on",
            "payload": {
                "usage": {
                    "prompt_tokens": 1,
                    "completion_tokens": 2,
                    "total_tokens": 3,
                }
            },
        }
    )
    sink.close()
    assert sink.status == "ok"
    assert any(item == "flush" for item in calls)
    assert any(
        isinstance(item, tuple) and item[0] == "start" and item[2] == "generation"
        for item in calls
    )


def test_export_pair_files_writes_public_evaluation(make_run, tmp_path) -> None:
    off = make_run("direct_unsupported_50h", "off")
    on = make_run("direct_abstain_explicit", "on")
    paths = export_pair_files(
        off.run_path,
        on.run_path,
        off.events_path,
        on.events_path,
        tmp_path / "public",
    )
    assert paths["off_run"].is_file()
    evaluation = json.loads(paths["evaluation"].read_text(encoding="utf-8"))
    assert evaluation["off"]["label"] == "unsupported_answer"
    assert evaluation["on"]["label"] == "correct_abstention"
    assert evaluation["synthetic_warning"].startswith("SYNTHETIC SAMPLE")
    for name in ("off-run.json", "on-run.json", "off-events.jsonl", "on-events.jsonl", "evaluation.json"):
        assert (tmp_path / "public" / name).is_file()
