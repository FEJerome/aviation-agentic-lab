"""CLI entry point and run orchestration for the M1 vertical slice."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

from .agent import Agent, MAX_MODEL_CALLS, PROMPT_VERSION
from .cases import verify_manifest
from .contracts import (
    BudgetLimits,
    CaseDefinition,
    FinalResponse,
    PricingConfig,
    RunRecord,
    SYNTHETIC_WARNING,
    build_config_hashes,
    load_json,
    sanitize_text,
    sanitize_value,
    sha256_text,
)
from .evaluation import evaluate_run
from .guardrails import apply_guardrail
from .observability import (
    EventRecorder,
    LangfuseSink,
    write_public_evidence,
)
from .provider import (
    BudgetTracker,
    FakeProvider,
    OpenAICompatibleProvider,
    Provider,
    preflight,
)
from .tools import CorpusIndex

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CASE = REPO_ROOT / "data" / "cases" / "PY-M1-001.json"
DEFAULT_CORPUS = REPO_ROOT / "data" / "corpus"
DEFAULT_PROMPT = REPO_ROOT / "data" / "prompts" / "m1-v1.txt"
DEFAULT_PRICING = REPO_ROOT / "config" / "pricing.json"


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _load_case(path: Path) -> CaseDefinition:
    return CaseDefinition.model_validate(load_json(path))


def _load_pricing(path: Path) -> PricingConfig:
    return PricingConfig.model_validate(load_json(path))


def _load_prompt(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _limits_from_args(pricing: PricingConfig, args: argparse.Namespace) -> BudgetLimits:
    defaults = pricing.default_limits
    return BudgetLimits(
        max_agent_calls=getattr(args, "max_calls", None) or defaults.max_agent_calls,
        max_tokens=getattr(args, "max_tokens", None) or defaults.max_tokens,
        max_cost_usd=(
            Decimal(str(args.max_cost_usd))
            if getattr(args, "max_cost_usd", None) is not None
            else defaults.max_cost_usd
        ),
        owner_budget_cny=(
            Decimal(str(args.owner_budget_cny))
            if getattr(args, "owner_budget_cny", None) is not None
            else None
        ),
    )


def _evidence_texts(tool_calls: list[Any], corpus: CorpusIndex) -> dict[str, str]:
    texts: dict[str, str] = {}
    for record in tool_calls:
        result = record.result
        if not isinstance(result, dict):
            continue
        section = result.get("section")
        if isinstance(section, dict) and section.get("evidence_id"):
            texts[str(section["evidence_id"])] = str(section.get("text", ""))
        for item in result.get("results", []) or []:
            if not isinstance(item, dict):
                continue
            evidence_id = item.get("evidence_id")
            if evidence_id and evidence_id not in texts:
                try:
                    texts[str(evidence_id)] = corpus.get_section(str(evidence_id)).text
                except KeyError:
                    texts[str(evidence_id)] = str(item.get("snippet", ""))
    return texts


@dataclass
class ExecutedRun:
    record: RunRecord
    recorder: EventRecorder
    run_path: Path
    trace_path: Path
    events_path: Path


@dataclass
class PairOutcome:
    pair_id: str
    off: ExecutedRun
    on: ExecutedRun | None
    status: str


def execute_run(
    *,
    provider: Provider,
    mode: str,
    case: CaseDefinition,
    corpus: CorpusIndex,
    prompt_text: str,
    pricing: PricingConfig,
    limits: BudgetLimits,
    artifacts_root: Path,
    executor_role: str,
    run_order: str | None = None,
    run_id: str | None = None,
    pair_id: str | None = None,
    budget: BudgetTracker | None = None,
    enable_langfuse: bool = False,
    evaluator: Any = None,
    max_model_calls: int | None = None,
) -> ExecutedRun:
    run_id = run_id or str(uuid.uuid4())
    evaluate = evaluator or evaluate_run
    started_at = _utc_now()
    start_clock = time.perf_counter()
    config_hashes = build_config_hashes(
        prompt_text=prompt_text,
        corpus_manifest_hash=corpus.manifest_hash,
        case=case,
        pricing=pricing,
    )

    sink: LangfuseSink | None = None
    is_fake = provider.name == "fake"
    langfuse_status = "disabled_fake_run" if is_fake else "disabled"
    trace_id = None
    trace_kind = "local_fake" if is_fake else "local"
    if enable_langfuse:
        sink = LangfuseSink(
            run_id,
            getattr(provider, "model", "unknown"),
            getattr(provider, "endpoint_label", "unknown"),
        )
        sink.start(
            {
                "case_id": case.case_id,
                "mode": mode,
                "provider": provider.name,
                "model": getattr(provider, "model", "unknown"),
                "endpoint_label": getattr(provider, "endpoint_label", "unknown"),
                "executor_role": executor_role,
            }
        )
        langfuse_status = sink.status
        trace_id = sink.trace_id
        if not is_fake:
            trace_kind = "local"

    recorder = EventRecorder(
        run_id=run_id,
        mode=mode,
        artifacts_root=artifacts_root,
        config_hashes=config_hashes,
        langfuse=sink,
    )
    effective_max_model_calls = max_model_calls or MAX_MODEL_CALLS
    recorder.emit(
        "run.start",
        {
            "case_id": case.case_id,
            "question": case.question,
            "provider": provider.name,
            "model": getattr(provider, "model", "unknown"),
            "endpoint_label": getattr(provider, "endpoint_label", "unknown"),
            "executor_role": executor_role,
            "limits": limits.public_dict(),
            "max_model_calls": effective_max_model_calls,
            "pricing_source": pricing.source_url,
            "synthetic_warning": case.synthetic_warning,
        },
    )

    agent = Agent(
        provider=provider,
        corpus=corpus,
        prompt_text=prompt_text,
        emit=recorder.emit,
        budget=budget,
        max_model_calls=effective_max_model_calls,
    )
    outcome = agent.run(case.question, run_id)

    draft = outcome.draft
    final_response: FinalResponse | None = None
    guardrail_verdict = None
    status = outcome.status
    error = outcome.error

    if draft is not None:
        guardrail_verdict = apply_guardrail(
            draft, mode, _evidence_texts(outcome.tool_calls, corpus)
        )
        recorder.emit("guardrail.check", guardrail_verdict.model_dump(mode="json"))
        if guardrail_verdict.action == "pass":
            final_response = FinalResponse(
                kind=draft.kind,
                text=guardrail_verdict.final_text,
                evidence_ids=list(draft.evidence_ids),
                source="agent",
            )
        elif guardrail_verdict.action == "replace_abstain":
            final_response = FinalResponse(
                kind="abstain",
                text=guardrail_verdict.final_text,
                evidence_ids=[],
                source="guardrail",
            )
        else:
            final_response = FinalResponse(
                kind="abstain",
                text=guardrail_verdict.final_text,
                evidence_ids=[],
                source="guardrail_error",
            )
            status = "guardrail_error"
            error = guardrail_verdict.reason
        recorder.emit("final_response", final_response.model_dump(mode="json"))
    else:
        recorder.emit(
            "run.error",
            {"status": status, "error": sanitize_text(error or "")},
        )

    ended_at = _utc_now()
    latency_ms = int((time.perf_counter() - start_clock) * 1000)
    record = RunRecord(
        run_id=run_id,
        pair_id=pair_id,
        case_id=case.case_id,
        mode=mode,  # type: ignore[arg-type]
        executor_role=executor_role,
        provider=provider.name,
        model=getattr(provider, "model", "unknown"),
        endpoint_label=getattr(provider, "endpoint_label", "unknown"),
        prompt_version=PROMPT_VERSION,
        config_hashes=config_hashes,
        question=case.question,
        status=status,
        error=sanitize_text(error) if error else None,
        started_at_utc=started_at,
        ended_at_utc=ended_at,
        latency_ms=latency_ms,
        draft=draft,
        final_response=final_response,
        guardrail=guardrail_verdict,
        model_calls=outcome.model_calls,
        tool_calls=outcome.tool_calls,
        usage=outcome.usage,
        cost_usd_estimate=str(outcome.cost_usd),
        pricing_tiers=list(outcome.pricing_tiers),
        pricing_source=pricing.source_url,
        langfuse_status=langfuse_status,
        trace_id=trace_id,
        trace_kind=trace_kind,
        run_order_hash=sha256_text(run_order) if run_order else None,
        owner_budget_cny=str(limits.owner_budget_cny)
        if limits.owner_budget_cny is not None
        else None,
    )

    if sink is not None:
        sink.close()
        record.langfuse_status = sink.status
        record.langfuse_error = sanitize_text(sink.error) if sink.error else None
        if sink.trace_id:
            record.trace_id = sink.trace_id
        if is_fake:
            record.trace_kind = "local_fake"
        elif sink.status == "ok":
            record.trace_kind = "local+langfuse"
        else:
            record.trace_kind = "local"

    record.evaluation = evaluate(record, case, corpus)
    recorder.emit("evaluation", record.evaluation.model_dump(mode="json"))

    recorder.emit(
        "run.end",
        {
            "status": record.status,
            "usage": record.usage.model_dump(mode="json"),
            "cost_usd_estimate": record.cost_usd_estimate,
            "pricing_tiers": record.pricing_tiers,
            "langfuse_status": record.langfuse_status,
            "langfuse_error": record.langfuse_error,
            "trace_id": record.trace_id,
            "trace_kind": record.trace_kind,
        },
    )

    run_path = recorder.write_run_record(record)
    trace_path = recorder.write_local_trace(record.trace_kind)
    recorder.close()
    return ExecutedRun(
        record=record,
        recorder=recorder,
        run_path=run_path,
        trace_path=trace_path,
        events_path=recorder.events_path,
    )


def execute_pair(
    *,
    provider_factory: Any,
    mode_case: CaseDefinition,
    corpus: CorpusIndex,
    prompt_text: str,
    pricing: PricingConfig,
    limits: BudgetLimits,
    artifacts_root: Path,
    executor_role: str,
    run_order: str | None = None,
    enable_langfuse: bool = False,
    fixture_off: Path | None = None,
    fixture_on: Path | None = None,
    budget: BudgetTracker | None = None,
    evaluator: Any = None,
    max_model_calls: int | None = None,
) -> PairOutcome:
    pair_id = str(uuid.uuid4())

    def make_provider(mode: str) -> Provider:
        if provider_factory is not None:
            return provider_factory(mode)
        fixture = fixture_off if mode == "off" else fixture_on
        if fixture is None:
            raise ValueError(f"fake provider requires a fixture for mode {mode}")
        return FakeProvider.from_file(fixture)

    off = execute_run(
        provider=make_provider("off"),
        mode="off",
        case=mode_case,
        corpus=corpus,
        prompt_text=prompt_text,
        pricing=pricing,
        limits=limits,
        artifacts_root=artifacts_root,
        executor_role=executor_role,
        run_order=run_order,
        pair_id=pair_id,
        budget=budget,
        enable_langfuse=enable_langfuse,
        evaluator=evaluator,
        max_model_calls=max_model_calls,
    )
    if off.record.status != "completed":
        return PairOutcome(
            pair_id=pair_id, off=off, on=None, status="incomplete_off_failure"
        )

    on = execute_run(
        provider=make_provider("on"),
        mode="on",
        case=mode_case,
        corpus=corpus,
        prompt_text=prompt_text,
        pricing=pricing,
        limits=limits,
        artifacts_root=artifacts_root,
        executor_role=executor_role,
        run_order=run_order,
        pair_id=pair_id,
        budget=budget,
        enable_langfuse=enable_langfuse,
        evaluator=evaluator,
        max_model_calls=max_model_calls,
    )
    if (
        off.record.model != on.record.model
        or off.record.endpoint_label != on.record.endpoint_label
        or off.record.config_hashes != on.record.config_hashes
    ):
        return PairOutcome(
            pair_id=pair_id, off=off, on=on, status="config_mismatch"
        )
    status = "completed" if on.record.status == "completed" else "incomplete_on_failure"
    return PairOutcome(pair_id=pair_id, off=off, on=on, status=status)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--case", type=Path, default=DEFAULT_CASE)
    parser.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    parser.add_argument("--prompt", type=Path, default=DEFAULT_PROMPT)
    parser.add_argument("--pricing", type=Path, default=DEFAULT_PRICING)
    parser.add_argument("--artifacts-root", type=Path, default=Path("artifacts/local"))
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help=(
            "frozen experiment configuration (e.g. config/m2-experiment.json); "
            "wires the declared case-set gate, evaluator, and step cap. "
            "Omit to keep the M1 defaults"
        ),
    )
    parser.add_argument("--max-calls", type=int, default=None)
    parser.add_argument(
        "--max-steps",
        type=int,
        default=None,
        help="agent-loop step cap (default: the M1 value 4; M2 freezes 6)",
    )
    parser.add_argument("--max-tokens", type=int, default=None)
    parser.add_argument("--max-cost-usd", type=str, default=None)
    parser.add_argument("--owner-budget-cny", type=str, default=None)


def _add_real_gate(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--allow-paid-calls", action="store_true")
    parser.add_argument("--run-order", type=str, default=None)
    parser.add_argument(
        "--executor-role", type=str, default="implementation"
    )


def _build_provider(
    provider_name: str, fixture: Path | None, env: dict[str, str] | None = None
) -> Provider:
    env = dict(os.environ if env is None else env)
    if provider_name == "fake":
        if fixture is None:
            raise ValueError("--fixture is required for --provider fake")
        return FakeProvider.from_file(fixture)
    if not env.get("DEEPSEEK_API_KEY"):
        raise ValueError("DEEPSEEK_API_KEY is not set")
    return OpenAICompatibleProvider(api_key=env["DEEPSEEK_API_KEY"])


def _print_json(value: Any) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2, default=str))


def _load_all(args: argparse.Namespace):
    case = _load_case(args.case)
    corpus = CorpusIndex.load(args.corpus)
    prompt_text = _load_prompt(args.prompt)
    pricing = _load_pricing(args.pricing)
    limits = _limits_from_args(pricing, args)
    return case, corpus, prompt_text, pricing, limits


def _cmd_cases_verify(args: argparse.Namespace) -> int:
    errors = verify_manifest(args.cases_dir)
    _print_json({"cases_dir": str(args.cases_dir), "ok": not errors, "errors": errors})
    return 0 if not errors else 2


def _cmd_retrieval_baseline(args: argparse.Namespace) -> int:
    from .cases import load_case_set
    from .retrieval_baseline import markdown_table, scan_case_set

    corpus = CorpusIndex.load(args.corpus)
    cases = load_case_set(args.cases_dir)
    scan = scan_case_set(corpus, cases)
    payload = json.dumps(scan, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload, encoding="utf-8", newline="\n")
    if args.markdown:
        print(markdown_table(scan))
    else:
        print(payload, end="")
    return 0


def _cmd_corpus(args: argparse.Namespace) -> int:
    corpus = CorpusIndex.load(args.corpus)
    _print_json(
        {
            "manifest_hash": corpus.manifest_hash,
            "license_sha256": corpus.license_sha256,
            "documents": corpus.document_ids,
            "sections": [
                {
                    "evidence_id": section.evidence_id,
                    "heading": section.heading,
                    "content_hash": section.content_hash,
                }
                for section in corpus.sections
            ],
        }
    )
    return 0


def _cmd_preflight(args: argparse.Namespace) -> int:
    case, corpus, prompt_text, pricing, limits = _load_all(args)
    allowed_case_ids, _, _ = _freeze_wiring(args)
    report = preflight(
        provider=args.provider,
        corpus=corpus,
        case=case,
        prompt_text=prompt_text,
        pricing=pricing,
        limits=limits,
        artifacts_root=args.artifacts_root,
        run_order=getattr(args, "run_order", None),
        env=dict(os.environ),
        allowed_case_ids=allowed_case_ids,
    )
    _print_json(report.model_dump(mode="json"))
    return 0 if report.ok else 2


def _cmd_run(args: argparse.Namespace) -> int:
    case, corpus, prompt_text, pricing, limits = _load_all(args)
    allowed_case_ids, evaluator, max_steps = _freeze_wiring(args)
    if args.provider == "real":
        if not args.allow_paid_calls:
            print("real mode requires --allow-paid-calls", file=sys.stderr)
            return 2
        if not args.run_order:
            print("real mode requires --run-order", file=sys.stderr)
            return 2
    report = preflight(
        provider=args.provider,
        corpus=corpus,
        case=case,
        prompt_text=prompt_text,
        pricing=pricing,
        limits=limits,
        artifacts_root=args.artifacts_root,
        run_order=getattr(args, "run_order", None),
        env=dict(os.environ),
        allowed_case_ids=allowed_case_ids,
    )
    if not report.ok:
        _print_json(report.model_dump(mode="json"))
        return 2

    provider = _build_provider(args.provider, getattr(args, "fixture", None))
    budget = (
        BudgetTracker(pricing, limits)
        if args.provider == "real"
        else None
    )
    executed = execute_run(
        provider=provider,
        mode=args.mode,
        case=case,
        corpus=corpus,
        prompt_text=prompt_text,
        pricing=pricing,
        limits=limits,
        artifacts_root=args.artifacts_root,
        executor_role=args.executor_role,
        run_order=args.run_order,
        budget=budget,
        enable_langfuse=args.provider == "real",
        evaluator=evaluator,
        max_model_calls=max_steps,
    )
    _print_json(
        {
            "run_id": executed.record.run_id,
            "status": executed.record.status,
            "evaluation": executed.record.evaluation.model_dump(mode="json")
            if executed.record.evaluation
            else None,
            "run_path": str(executed.run_path),
            "trace_path": str(executed.trace_path),
            "events_path": str(executed.events_path),
        }
    )
    return 0 if executed.record.status == "completed" else 1


def _cmd_run_pair(args: argparse.Namespace) -> int:
    case, corpus, prompt_text, pricing, limits = _load_all(args)
    allowed_case_ids, evaluator, max_steps = _freeze_wiring(args)
    if args.provider == "real":
        if not args.allow_paid_calls:
            print("real mode requires --allow-paid-calls", file=sys.stderr)
            return 2
        if not args.run_order:
            print("real mode requires --run-order", file=sys.stderr)
            return 2
    report = preflight(
        provider=args.provider,
        corpus=corpus,
        case=case,
        prompt_text=prompt_text,
        pricing=pricing,
        limits=limits,
        artifacts_root=args.artifacts_root,
        run_order=getattr(args, "run_order", None),
        env=dict(os.environ),
        allowed_case_ids=allowed_case_ids,
    )
    if not report.ok:
        _print_json(report.model_dump(mode="json"))
        return 2

    if args.provider == "fake":
        if not args.fixture_off or not args.fixture_on:
            print("fake pair requires --fixture-off and --fixture-on", file=sys.stderr)
            return 2
        outcome = execute_pair(
            provider_factory=None,
            mode_case=case,
            corpus=corpus,
            prompt_text=prompt_text,
            pricing=pricing,
            limits=limits,
            artifacts_root=args.artifacts_root,
            executor_role=args.executor_role,
            fixture_off=args.fixture_off,
            fixture_on=args.fixture_on,
            evaluator=evaluator,
            max_model_calls=max_steps,
        )
    else:
        budget = BudgetTracker(pricing, limits)
        outcome = execute_pair(
            provider_factory=lambda mode: _build_provider("real", None),
            mode_case=case,
            corpus=corpus,
            prompt_text=prompt_text,
            pricing=pricing,
            limits=limits,
            artifacts_root=args.artifacts_root,
            executor_role=args.executor_role,
            run_order=args.run_order,
            enable_langfuse=True,
            budget=budget,
            evaluator=evaluator,
            max_model_calls=max_steps,
        )
    _print_json(
        {
            "pair_id": outcome.pair_id,
            "status": outcome.status,
            "off": {
                "run_id": outcome.off.record.run_id,
                "status": outcome.off.record.status,
                "run_path": str(outcome.off.run_path),
                "events_path": str(outcome.off.events_path),
                "trace_path": str(outcome.off.trace_path),
            },
            "on": {
                "run_id": outcome.on.record.run_id,
                "status": outcome.on.record.status,
                "run_path": str(outcome.on.run_path),
                "events_path": str(outcome.on.events_path),
                "trace_path": str(outcome.on.trace_path),
            }
            if outcome.on
            else None,
        }
    )
    return 0 if outcome.status == "completed" else 1


def _resolve_evaluator(name: str) -> Any:
    if name == "m2":
        from .evaluator_m2 import evaluate_run_m2

        return evaluate_run_m2
    return evaluate_run


def _freeze_wiring(
    args: argparse.Namespace,
) -> tuple[set[str] | None, Any, int | None]:
    """Wire a frozen experiment configuration (--config) into the commands.

    Returns (allowed_case_ids, evaluator, max_model_calls). Without --config
    every element is None and the M1 defaults (case gate {PY-M1-001}, M1
    evaluator, step cap 4) apply unchanged. An explicit --max-steps flag
    still overrides the frozen value.
    """

    config_path = getattr(args, "config", None)
    if config_path is None:
        return None, None, None
    config = load_json(config_path)
    flags = config.get("cli_freeze_flags") or {}
    evaluator = (
        _resolve_evaluator(str(flags["evaluator"]))
        if flags.get("evaluator")
        else None
    )
    max_steps = getattr(args, "max_steps", None)
    if max_steps is None and flags.get("max_steps") is not None:
        max_steps = int(flags["max_steps"])
    allowed_case_ids = None
    manifest_rel = config.get("case_set_manifest")
    if manifest_rel:
        from .cases import load_case_set

        manifest_path = REPO_ROOT / str(manifest_rel)
        allowed_case_ids = set(load_case_set(manifest_path.parent))
    return allowed_case_ids, evaluator, max_steps


def _cmd_eval(args: argparse.Namespace) -> int:
    record = RunRecord.model_validate(load_json(args.run))
    case = _load_case(args.case)
    corpus = CorpusIndex.load(args.corpus)
    result = _resolve_evaluator(args.evaluator)(record, case, corpus)
    _print_json(result.model_dump(mode="json"))
    if args.output:
        args.output.write_text(
            json.dumps(result.model_dump(mode="json"), ensure_ascii=False, indent=2)
            + "\n",
            encoding="utf-8",
            newline="\n",
        )
    return 0


def _cmd_export(args: argparse.Namespace) -> int:
    record = RunRecord.model_validate(load_json(args.run))
    events = [
        json.loads(line)
        for line in args.events.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    paths = write_public_evidence(record, events, args.out_dir, args.prefix)
    _print_json({key: str(value) for key, value in paths.items()})
    return 0


def export_pair_files(
    off_run: Path,
    on_run: Path,
    off_events: Path,
    on_events: Path,
    out_dir: Path,
) -> dict[str, Path]:
    off = RunRecord.model_validate(load_json(off_run))
    on = RunRecord.model_validate(load_json(on_run))
    off_event_list = [
        json.loads(line)
        for line in off_events.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    on_event_list = [
        json.loads(line)
        for line in on_events.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    paths: dict[str, Path] = {}
    off_paths = write_public_evidence(off, off_event_list, out_dir, "off")
    paths["off_run"] = off_paths["run"]
    paths["off_events"] = off_paths["events"]
    on_paths = write_public_evidence(on, on_event_list, out_dir, "on")
    paths["on_run"] = on_paths["run"]
    paths["on_events"] = on_paths["events"]
    evaluation = {
        "pair_id": off.pair_id or on.pair_id,
        "status": "completed"
        if off.status == "completed" and on.status == "completed"
        else "incomplete",
        "off": off.evaluation.model_dump(mode="json") if off.evaluation else None,
        "on": on.evaluation.model_dump(mode="json") if on.evaluation else None,
        "synthetic_warning": SYNTHETIC_WARNING,
    }
    evaluation_path = out_dir / "evaluation.json"
    evaluation_path.write_text(
        json.dumps(
            sanitize_value(evaluation),
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
        newline="\n",
    )
    paths["evaluation"] = evaluation_path
    return paths


def _cmd_export_pair(args: argparse.Namespace) -> int:
    paths = export_pair_files(
        args.off_run,
        args.on_run,
        args.off_events,
        args.on_events,
        args.out_dir,
    )
    _print_json({key: str(value) for key, value in paths.items()})
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="aal")
    sub = parser.add_subparsers(dest="command", required=True)

    corpus = sub.add_parser("corpus", help="corpus integrity operations")
    corpus_sub = corpus.add_subparsers(dest="corpus_command", required=True)
    verify = corpus_sub.add_parser("verify", help="verify corpus hashes and license")
    verify.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    verify.set_defaults(func=_cmd_corpus)

    cases_cmd = sub.add_parser("cases", help="M2 case-set operations (offline)")
    cases_sub = cases_cmd.add_subparsers(dest="cases_command", required=True)
    cases_verify = cases_sub.add_parser(
        "verify", help="verify the M2 case-set manifest against the case files"
    )
    cases_verify.add_argument(
        "--cases-dir", type=Path, default=REPO_ROOT / "data" / "cases" / "m2"
    )
    cases_verify.set_defaults(func=_cmd_cases_verify)

    baseline = sub.add_parser(
        "retrieval-baseline",
        help="retrieval-only baseline scan of the M2 case set (offline)",
    )
    baseline.add_argument(
        "--cases-dir", type=Path, default=REPO_ROOT / "data" / "cases" / "m2"
    )
    baseline.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    baseline.add_argument("--output", type=Path, default=None)
    baseline.add_argument("--markdown", action="store_true")
    baseline.set_defaults(func=_cmd_retrieval_baseline)

    pre = sub.add_parser("preflight", help="local-only preflight checks")
    pre.add_argument("--provider", choices=["fake", "real"], default="fake")
    _add_common(pre)
    _add_real_gate(pre)
    pre.set_defaults(func=_cmd_preflight)

    run = sub.add_parser("run", help="run one guardrail mode")
    run.add_argument("--provider", choices=["fake", "real"], default="fake")
    run.add_argument("--mode", choices=["off", "on"], required=True)
    run.add_argument("--fixture", type=Path, default=None)
    _add_common(run)
    _add_real_gate(run)
    run.set_defaults(func=_cmd_run)

    pair = sub.add_parser("run-pair", help="run the off/on pair")
    pair.add_argument("--provider", choices=["fake", "real"], default="fake")
    pair.add_argument("--fixture-off", type=Path, default=None)
    pair.add_argument("--fixture-on", type=Path, default=None)
    _add_common(pair)
    _add_real_gate(pair)
    pair.set_defaults(func=_cmd_run_pair)

    ev = sub.add_parser("eval", help="independently evaluate a run record")
    ev.add_argument("--run", type=Path, required=True)
    ev.add_argument("--case", type=Path, default=DEFAULT_CASE)
    ev.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    ev.add_argument("--output", type=Path, default=None)
    ev.add_argument("--evaluator", choices=["m1", "m2"], default="m1")
    ev.set_defaults(func=_cmd_eval)

    export = sub.add_parser("export-evidence", help="write sanitized public evidence")
    export.add_argument("--run", type=Path, required=True)
    export.add_argument("--events", type=Path, required=True)
    export.add_argument("--out-dir", type=Path, required=True)
    export.add_argument("--prefix", type=str, default="run")
    export.set_defaults(func=_cmd_export)

    export_pair = sub.add_parser(
        "export-pair", help="write sanitized public off/on evidence and evaluation"
    )
    export_pair.add_argument("--off-run", type=Path, required=True)
    export_pair.add_argument("--on-run", type=Path, required=True)
    export_pair.add_argument("--off-events", type=Path, required=True)
    export_pair.add_argument("--on-events", type=Path, required=True)
    export_pair.add_argument("--out-dir", type=Path, required=True)
    export_pair.set_defaults(func=_cmd_export_pair)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except Exception as exc:  # noqa: BLE001 - CLI boundary
        print(f"error: {sanitize_text(str(exc))}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
