from __future__ import annotations

import json
import sys
import types
from pathlib import Path

import aal.cli as cli_module
from aal.cli import execute_run, export_pair_files
from aal.observability import (
    EventRecorder,
    LangfuseSink,
    public_event_payload,
    public_run_payload,
    write_public_evidence,
)
from aal.provider import FakeProvider
from aal.contracts import sanitize_text

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "fake_turns"


def _win_abs(*parts: str) -> str:
    return "D:" + "\\" + "\\".join(parts)


def _posix_abs(*parts: str) -> str:
    return "/" + "/".join(parts)


def _fake_key(prefix: str, body: str) -> str:
    return prefix + body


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


class _FakeSinkOk:
    """Fake Langfuse sink that stays healthy through close."""

    def __init__(self, *args, **kwargs) -> None:
        self.status = "ok"
        self.trace_id = "trace-real-ok"
        self.error = None

    def start(self, metadata=None) -> None:
        return None

    def emit(self, event) -> None:
        return None

    def close(self) -> None:
        return None


class _FakeSinkCloseFails(_FakeSinkOk):
    """Fake Langfuse sink whose flush/shutdown fails at close time."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.trace_id = "trace-real-fail"

    def close(self) -> None:
        self.status = "error"
        self.error = "flush failed"


def _execute_real_like(monkeypatch, tmp_path, corpus, case, prompt_text, pricing, limits, sink_cls):
    monkeypatch.setattr(cli_module, "LangfuseSink", sink_cls)
    provider = FakeProvider.from_file(FIXTURES / "direct_abstain_explicit.json")
    provider.name = "real"
    return execute_run(
        provider=provider,
        mode="on",
        case=case,
        corpus=corpus,
        prompt_text=prompt_text,
        pricing=pricing,
        limits=limits,
        artifacts_root=tmp_path / "artifacts",
        executor_role="implementation",
        enable_langfuse=True,
    )


def test_real_like_run_trace_is_never_labelled_local_fake(
    monkeypatch, tmp_path, corpus, case, prompt_text, pricing, limits
) -> None:
    executed = _execute_real_like(
        monkeypatch, tmp_path, corpus, case, prompt_text, pricing, limits, _FakeSinkOk
    )
    trace = json.loads(executed.trace_path.read_text(encoding="utf-8"))
    assert trace["trace_kind"] == "local+langfuse"
    assert executed.record.trace_kind == "local+langfuse"
    run_payload = json.loads(executed.run_path.read_text(encoding="utf-8"))
    assert run_payload["trace_kind"] == "local+langfuse"
    events = [
        json.loads(line)
        for line in executed.events_path.read_text(encoding="utf-8").splitlines()
    ]
    assert events[-1]["payload"]["trace_kind"] == "local+langfuse"


def test_run_end_reflects_post_close_sink_status(
    monkeypatch, tmp_path, corpus, case, prompt_text, pricing, limits
) -> None:
    executed = _execute_real_like(
        monkeypatch,
        tmp_path,
        corpus,
        case,
        prompt_text,
        pricing,
        limits,
        _FakeSinkCloseFails,
    )
    assert executed.record.langfuse_status == "error"
    assert executed.record.langfuse_error == "flush failed"
    assert executed.record.trace_kind == "local"
    events = [
        json.loads(line)
        for line in executed.events_path.read_text(encoding="utf-8").splitlines()
    ]
    run_end = events[-1]
    assert run_end["type"] == "run.end"
    assert run_end["payload"]["langfuse_status"] == "error"
    assert run_end["payload"]["langfuse_error"] == "flush failed"
    assert run_end["payload"]["trace_kind"] == "local"


def test_public_export_strips_non_null_trace_id(make_run, tmp_path) -> None:
    executed = make_run("direct_abstain_explicit", "on")
    record = executed.record.model_copy(
        update={
            "trace_id": "trace-real-ok",
            "langfuse_status": "ok",
            "trace_kind": "local+langfuse",
        }
    )
    payload = public_run_payload(record)
    assert "trace_id" not in payload
    assert "trace-real-ok" not in json.dumps(payload, ensure_ascii=False)
    event = {
        "type": "run.end",
        "payload": {"status": "completed", "trace_id": "trace-real-ok"},
    }
    public_event = public_event_payload(event)
    assert "trace-real-ok" not in json.dumps(public_event, ensure_ascii=False)
    paths = write_public_evidence(record, [event], tmp_path / "public", "off")
    assert "trace-real-ok" not in paths["run"].read_text(encoding="utf-8")
    assert "trace-real-ok" not in paths["events"].read_text(encoding="utf-8")


def test_sanitize_redacts_non_home_absolute_paths() -> None:
    win = _win_abs("projects", "repo", "secret.txt")
    posix = _posix_abs("opt", "service", "config.yml")
    sentinel = _fake_key("sk-", "sentinel0123456789")
    text = f"boom at {win} and {posix} with {sentinel}"
    sanitized = sanitize_text(text)
    assert win not in sanitized
    assert posix not in sanitized
    assert sentinel not in sanitized
    assert sanitized.count("<local-path>") == 2


def test_public_run_payload_redacts_non_home_paths(make_run) -> None:
    executed = make_run("direct_abstain_explicit", "on")
    win = _win_abs("projects", "repo", "error.log")
    posix = _posix_abs("srv", "jobs", "trace.txt")
    record = executed.record.model_copy(
        update={"error": f"failed at {win} and {posix}"}
    )
    serialized = json.dumps(public_run_payload(record), ensure_ascii=False)
    assert win not in serialized
    assert posix not in serialized
    assert "<local-path>" in serialized
