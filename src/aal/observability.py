"""Local event records, optional Langfuse tracing, and sanitized public export."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .contracts import (
    SCHEMA_VERSION,
    RunRecord,
    current_env_secrets,
    sanitize_text,
    sanitize_value,
    sha256_text,
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


class LangfuseSink:
    """Optional Langfuse exporter. Missing credentials disable it without I/O."""

    def __init__(
        self,
        run_id: str,
        model: str,
        endpoint_label: str,
        env: dict[str, str] | None = None,
    ) -> None:
        self.run_id = run_id
        self.model = model
        self.endpoint_label = endpoint_label
        self.env = dict(os.environ if env is None else env)
        self.status = "disabled_missing_credentials"
        self.trace_id: str | None = None
        self.error: str | None = None
        self._client: Any | None = None
        self._root: Any | None = None
        self._root_id: str | None = None
        self._started = False
        self._closed = False

    def start(self, metadata: dict[str, Any] | None = None) -> None:
        public_key = self.env.get("LANGFUSE_PUBLIC_KEY")
        secret_key = self.env.get("LANGFUSE_SECRET_KEY")
        host = self.env.get("LANGFUSE_HOST")
        if not (public_key and secret_key and host):
            self.status = "disabled_missing_credentials"
            return
        try:
            from langfuse import Langfuse  # type: ignore
        except ImportError:
            self.status = "disabled_missing_package"
            return
        try:
            self._client = Langfuse(
                public_key=public_key,
                secret_key=secret_key,
                host=host,
            )
            self.trace_id = self._client.create_trace_id(seed=self.run_id)
            self._root = self._client.start_observation(
                trace_context={"trace_id": self.trace_id},
                name="run",
                as_type="span",
                input={"run_id": self.run_id},
                metadata=metadata or {},
            )
            self._root_id = getattr(self._root, "id", None)
            self.status = "ok"
            self._started = True
        except Exception as exc:  # noqa: BLE001 - tracing must not block the run
            self.status = "error"
            self.error = sanitize_text(str(exc), current_env_secrets())
            self._client = None

    def emit(self, event: dict[str, Any]) -> None:
        if self._closed or self._client is None or self.trace_id is None:
            return
        event_type = str(event.get("type", "event"))
        payload = event.get("payload") or {}
        as_type = "span"
        if event_type == "agent.model_call":
            as_type = "generation"
        elif event_type.startswith("tool."):
            as_type = "tool"
        elif event_type == "guardrail.check":
            as_type = "guardrail"
        elif event_type == "evaluation":
            as_type = "evaluator"

        usage = payload.get("usage") if isinstance(payload, dict) else None
        usage_details = None
        if isinstance(usage, dict):
            usage_details = {
                "input": usage.get("prompt_tokens", 0),
                "output": usage.get("completion_tokens", 0),
                "total": usage.get("total_tokens", 0),
            }
        trace_context: dict[str, Any] = {"trace_id": self.trace_id}
        if self._root_id:
            trace_context["parent_span_id"] = self._root_id
        try:
            observation = self._client.start_observation(
                trace_context=trace_context,
                name=event_type,
                as_type=as_type,
                input=payload,
                output=None,
                metadata={
                    "seq": event.get("seq"),
                    "mode": event.get("mode"),
                    "pricing_tier": payload.get("pricing_tier")
                    if isinstance(payload, dict)
                    else None,
                },
                model=self.model if as_type == "generation" else None,
                usage_details=usage_details,
            )
            observation.end()
        except Exception:  # noqa: BLE001 - tracing failures are non-fatal
            self.status = "error"

    def close(self) -> None:
        if self._closed or self._client is None:
            self._closed = True
            return
        self._closed = True
        try:
            if self._root is not None:
                self._root.end()
            self._client.flush()
            self._client.shutdown()
        except Exception as exc:  # noqa: BLE001
            self.status = "error"
            self.error = sanitize_text(str(exc), current_env_secrets())


class EventRecorder:
    """Writes local JSONL events and the final run record; never the sole store."""

    def __init__(
        self,
        run_id: str,
        mode: str,
        artifacts_root: Path | str = Path("artifacts/local"),
        config_hashes: dict[str, str] | None = None,
        langfuse: LangfuseSink | None = None,
        sensitive_values: list[str] | None = None,
    ) -> None:
        self.run_id = run_id
        self.mode = mode
        self.config_hashes = config_hashes or {}
        self.langfuse = langfuse
        self.sensitive_values = list(sensitive_values or current_env_secrets())
        self.run_dir = Path(artifacts_root) / "runs" / run_id
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.events_path = self.run_dir / "events.jsonl"
        self.events: list[dict[str, Any]] = []
        self.seq = 0
        self._closed = False
        self._events_file = self.events_path.open("w", encoding="utf-8", newline="\n")

    def emit(self, event_type: str, payload: dict[str, Any]) -> dict[str, Any]:
        self.seq += 1
        event = {
            "schema_version": SCHEMA_VERSION,
            "run_id": self.run_id,
            "seq": self.seq,
            "ts_utc": _utc_now(),
            "type": event_type,
            "mode": self.mode,
            "payload": sanitize_value(payload, self.sensitive_values),
            "config_hashes": self.config_hashes,
        }
        self.events.append(event)
        self._events_file.write(_json_dumps(event) + "\n")
        self._events_file.flush()
        if self.langfuse is not None:
            self.langfuse.emit(event)
        return event

    def write_run_record(self, record: RunRecord) -> Path:
        path = self.run_dir / "run.json"
        path.write_text(
            json.dumps(
                record.model_dump(mode="json"),
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
                default=str,
            )
            + "\n",
            encoding="utf-8",
            newline="\n",
        )
        return path

    def build_local_trace(self, trace_kind: str) -> dict[str, Any]:
        trace_id = f"local-{self.run_id}"
        spans = []
        for event in self.events:
            event_type = event["type"]
            as_type = "span"
            if event_type == "agent.model_call":
                as_type = "generation"
            elif event_type.startswith("tool."):
                as_type = "tool"
            elif event_type == "guardrail.check":
                as_type = "guardrail"
            elif event_type == "evaluation":
                as_type = "evaluator"
            spans.append(
                {
                    "name": event_type,
                    "type": as_type,
                    "seq": event["seq"],
                    "ts_utc": event["ts_utc"],
                    "payload": event["payload"],
                }
            )
        return {
            "schema_version": SCHEMA_VERSION,
            "trace_kind": trace_kind,
            "trace_id": trace_id,
            "run_id": self.run_id,
            "mode": self.mode,
            "config_hashes": self.config_hashes,
            "spans": spans,
        }

    def write_local_trace(self, trace_kind: str) -> Path:
        path = self.run_dir / "trace.json"
        path.write_text(
            json.dumps(
                self.build_local_trace(trace_kind),
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
                default=str,
            )
            + "\n",
            encoding="utf-8",
            newline="\n",
        )
        return path

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._events_file.close()
        if self.langfuse is not None:
            self.langfuse.close()


def _strip_private_public(value: Any) -> Any:
    private_keys = {
        "run_order",
        "run_order_hash",
        "owner_budget_cny",
        "api_key",
        "authorization",
        "secret_key",
        "public_key",
        "langfuse_host",
        "langfuse_error",
        "trace_id",
        "trace_url",
    }
    if isinstance(value, dict):
        return {
            str(key): _strip_private_public(item)
            for key, item in value.items()
            if str(key).lower() not in private_keys
        }
    if isinstance(value, list):
        return [_strip_private_public(item) for item in value]
    return value


def public_run_payload(record: RunRecord, sensitive_values: list[str] | None = None) -> dict[str, Any]:
    values = list(sensitive_values or current_env_secrets())
    payload = record.model_dump(mode="json")
    payload = _strip_private_public(payload)
    payload = sanitize_value(payload, values)
    payload["synthetic_warning"] = (
        "SYNTHETIC SAMPLE — NOT FOR REAL MAINTENANCE USE"
    )
    payload["executor_role"] = record.executor_role
    return payload


def public_event_payload(
    event: dict[str, Any], sensitive_values: list[str] | None = None
) -> dict[str, Any]:
    values = list(sensitive_values or current_env_secrets())
    return _strip_private_public(sanitize_value(event, values))


def write_public_evidence(
    record: RunRecord,
    events: list[dict[str, Any]],
    out_dir: Path | str,
    prefix: str,
) -> dict[str, Path]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    values = current_env_secrets()

    run_path = out_dir / f"{prefix}-run.json"
    run_path.write_text(
        json.dumps(public_run_payload(record, values), ensure_ascii=False, indent=2)
        + "\n",
        encoding="utf-8",
        newline="\n",
    )

    events_path = out_dir / f"{prefix}-events.jsonl"
    with events_path.open("w", encoding="utf-8", newline="\n") as handle:
        for event in events:
            handle.write(
                json.dumps(public_event_payload(event, values), ensure_ascii=False)
                + "\n"
            )

    return {"run": run_path, "events": events_path}


def event_file_sha256(path: Path) -> str:
    return sha256_text(path.read_text(encoding="utf-8"))
