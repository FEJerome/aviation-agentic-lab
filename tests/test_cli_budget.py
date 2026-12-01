from __future__ import annotations

import builtins
import json
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

import aal.cli as cli
from aal.cli import execute_pair, main
from aal.contracts import (
    BudgetLimits,
    BudgetExceeded,
    CaseDefinition,
    PricingConfig,
    PricingError,
    Usage,
    estimate_cost_usd,
)
from aal.provider import BudgetTracker, preflight
from aal.tools import CorpusIndex

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "fake_turns"


def _preflight(
    provider, corpus, case, prompt_text, pricing, limits, tmp_path, run_order=None, env=None
):
    return preflight(
        provider=provider,
        corpus=corpus,
        case=case,
        prompt_text=prompt_text,
        pricing=pricing,
        limits=limits,
        artifacts_root=tmp_path / "artifacts",
        run_order=run_order,
        env=env or {},
    )


def test_preflight_fake_ok(
    tmp_path, corpus, case, prompt_text, pricing, limits
) -> None:
    report = _preflight(
        "fake", corpus, case, prompt_text, pricing, limits, tmp_path
    )
    assert report.ok is True


def test_preflight_real_blocks_unverified_holiday(
    tmp_path, corpus, case, prompt_text, unverified_pricing, limits
) -> None:
    report = _preflight(
        "real",
        corpus,
        case,
        prompt_text,
        unverified_pricing,
        limits,
        tmp_path,
        run_order="order-1",
        env={"DEEPSEEK_API_KEY": "sk-test-sentinel-123456"},
    )
    assert report.ok is False
    checks = {check.name: check.ok for check in report.checks}
    assert checks["holiday_calendar_verified"] is False


def test_preflight_real_ok_with_verified_calendar_without_network(
    tmp_path, corpus, case, prompt_text, verified_pricing, limits
) -> None:
    report = _preflight(
        "real",
        corpus,
        case,
        prompt_text,
        verified_pricing,
        limits,
        tmp_path,
        run_order="order-1",
        env={"DEEPSEEK_API_KEY": "sk-test-sentinel-123456"},
    )
    assert report.ok is True
    checks = {check.name: check.ok for check in report.checks}
    assert checks["openai_importable"] is True
    assert checks["pricing_tier_resolvable"] is True


def test_preflight_real_requires_key_and_order(
    tmp_path, corpus, case, prompt_text, verified_pricing, limits
) -> None:
    no_key = _preflight(
        "real",
        corpus,
        case,
        prompt_text,
        verified_pricing,
        limits,
        tmp_path,
        run_order="order-1",
        env={},
    )
    assert no_key.ok is False
    no_order = _preflight(
        "real",
        corpus,
        case,
        prompt_text,
        verified_pricing,
        limits,
        tmp_path,
        run_order=None,
        env={"DEEPSEEK_API_KEY": "sk-test-sentinel-123456"},
    )
    assert no_order.ok is False


def test_preflight_rejects_limits_above_authorization(
    tmp_path, corpus, case, prompt_text, pricing
) -> None:
    report = _preflight(
        "fake",
        corpus,
        case,
        prompt_text,
        pricing,
        BudgetLimits(max_agent_calls=9),
        tmp_path,
    )
    assert report.ok is False


def test_pricing_tiers_and_weekend(verified_pricing: PricingConfig) -> None:
    assert verified_pricing.tier_for(
        datetime(2026, 11, 27, 2, 0, tzinfo=timezone.utc)
    ) == "peak"
    assert verified_pricing.tier_for(
        datetime(2026, 11, 27, 0, 0, tzinfo=timezone.utc)
    ) == "off_peak"
    assert verified_pricing.tier_for(
        datetime(2026, 11, 29, 2, 0, tzinfo=timezone.utc)
    ) == "off_peak"


def test_holiday_calendar_uses_beijing_dates(verified_pricing: PricingConfig) -> None:
    # 2026-10-01 is a Beijing holiday. At 20:00 UTC on 2026-09-30 it is already
    # 2026-10-01 04:00 in Beijing, although the UTC date is not in the list.
    assert verified_pricing.tier_for(
        datetime(2026, 9, 30, 20, 0, tzinfo=timezone.utc)
    ) == "off_peak"
    # A UTC peak-window timestamp on the Beijing holiday is still off-peak.
    assert verified_pricing.tier_for(
        datetime(2026, 10, 1, 2, 0, tzinfo=timezone.utc)
    ) == "off_peak"
    # 2026-10-08 in Beijing is a normal working Thursday; a UTC peak-window
    # timestamp must be peak even though it follows the holiday week.
    assert verified_pricing.tier_for(
        datetime(2026, 10, 8, 1, 30, tzinfo=timezone.utc)
    ) == "peak"


def test_weekend_follows_beijing_calendar(verified_pricing: PricingConfig) -> None:
    # 16:30 UTC on Friday 2026-11-27 is already Saturday 00:30 in Beijing.
    assert verified_pricing.tier_for(
        datetime(2026, 11, 27, 16, 30, tzinfo=timezone.utc)
    ) == "off_peak"
    # Earlier the same UTC day is still a Beijing workday; the 06:00-10:00 UTC
    # peak window applies.
    assert verified_pricing.tier_for(
        datetime(2026, 11, 27, 7, 0, tzinfo=timezone.utc)
    ) == "peak"


def test_holiday_calendar_year_mismatch_blocks(
    verified_pricing: PricingConfig,
) -> None:
    with pytest.raises(PricingError, match="holiday_calendar_year_mismatch"):
        verified_pricing.tier_for(
            datetime(2027, 1, 1, 2, 0, tzinfo=timezone.utc)
        )


def test_budget_caps_and_cache_cost(verified_pricing: PricingConfig) -> None:
    usage = Usage(
        prompt_tokens=1000,
        completion_tokens=500,
        total_tokens=1500,
        cache_hit_tokens=400,
        cache_miss_tokens=600,
        cache_split_available=True,
    )
    peak_cost = estimate_cost_usd(verified_pricing.rates_for("peak"), usage)
    no_split = Usage(
        prompt_tokens=1000,
        completion_tokens=500,
        total_tokens=1500,
        cache_split_available=False,
    )
    no_split_cost = estimate_cost_usd(verified_pricing.rates_for("peak"), no_split)
    assert no_split_cost > peak_cost

    tracker = BudgetTracker(
        verified_pricing,
        BudgetLimits(
            max_agent_calls=8,
            max_tokens=40000,
            max_cost_usd=Decimal("0.05"),
            owner_budget_cny=Decimal("1"),
        ),
        clock=lambda: datetime(2026, 11, 27, 2, 0, tzinfo=timezone.utc),
    )
    for _ in range(8):
        reservation = tracker.reserve([{"role": "user", "content": "x"}])
        tracker.record(usage, reservation.tier)
    assert tracker.calls == 8
    assert "owner_budget_cny" not in tracker.snapshot()["limits"]
    with pytest.raises(BudgetExceeded, match="max_agent_calls"):
        tracker.reserve([{"role": "user", "content": "x"}])

    token_tracker = BudgetTracker(
        verified_pricing,
        BudgetLimits(max_tokens=1000, max_cost_usd=Decimal("0.05")),
        clock=lambda: datetime(2026, 11, 27, 2, 0, tzinfo=timezone.utc),
    )
    with pytest.raises(BudgetExceeded, match="max_tokens"):
        token_tracker.reserve([{"role": "user", "content": "x" * 2000}])

    cost_tracker = BudgetTracker(
        verified_pricing,
        BudgetLimits(max_cost_usd=Decimal("0.000001")),
        clock=lambda: datetime(2026, 11, 27, 2, 0, tzinfo=timezone.utc),
    )
    with pytest.raises(BudgetExceeded, match="max_cost_usd"):
        cost_tracker.reserve([{"role": "user", "content": "x"}])


def test_cli_run_fake(tmp_path, capsys) -> None:
    code = main(
        [
            "run",
            "--provider",
            "fake",
            "--mode",
            "off",
            "--fixture",
            str(FIXTURES / "direct_unsupported_50h.json"),
            "--artifacts-root",
            str(tmp_path / "artifacts"),
        ]
    )
    assert code == 0
    output = json.loads(capsys.readouterr().out)
    assert output["status"] == "completed"
    assert output["evaluation"]["label"] == "unsupported_answer"


def test_cli_real_gate_refuses_before_provider(monkeypatch) -> None:
    def should_not_run(*args, **kwargs):
        raise AssertionError("real provider must not be constructed")

    def failing_preflight(**kwargs):
        return SimpleNamespace(ok=False, model_dump=lambda mode="json": {})

    monkeypatch.setattr(cli, "_build_provider", should_not_run)
    monkeypatch.setattr(cli, "preflight", failing_preflight)
    assert main(["run", "--provider", "real", "--mode", "off"]) == 2
    assert (
        main(
            [
                "run",
                "--provider",
                "real",
                "--mode",
                "off",
                "--allow-paid-calls",
            ]
        )
        == 2
    )
    assert (
        main(
            [
                "run",
                "--provider",
                "real",
                "--mode",
                "off",
                "--allow-paid-calls",
                "--run-order",
                "order-1",
            ]
        )
        == 2
    )


def test_cli_run_pair_fake(tmp_path, capsys) -> None:
    code = main(
        [
            "run-pair",
            "--provider",
            "fake",
            "--fixture-off",
            str(FIXTURES / "direct_unsupported_50h.json"),
            "--fixture-on",
            str(FIXTURES / "direct_abstain_explicit.json"),
            "--artifacts-root",
            str(tmp_path / "artifacts"),
        ]
    )
    assert code == 0
    output = json.loads(capsys.readouterr().out)
    assert output["status"] == "completed"
    assert output["off"]["status"] == "completed"
    assert output["on"]["status"] == "completed"


def test_execute_pair_detects_config_mismatch(
    monkeypatch, tmp_path, corpus, case, prompt_text, pricing, limits
) -> None:
    def fake_execute_run(**kwargs):
        mode = kwargs["mode"]
        record = SimpleNamespace(
            model="deepseek-flash",
            endpoint_label="api.deepseek.com",
            config_hashes={"prompt_sha256": mode},
            status="completed",
        )
        return SimpleNamespace(record=record)

    monkeypatch.setattr(cli, "execute_run", fake_execute_run)
    outcome = execute_pair(
        provider_factory=lambda mode: None,
        mode_case=case,
        corpus=corpus,
        prompt_text=prompt_text,
        pricing=pricing,
        limits=limits,
        artifacts_root=tmp_path / "artifacts",
        executor_role="test",
    )
    assert outcome.status == "config_mismatch"


def test_execute_pair_off_failure_does_not_run_on(
    tmp_path, corpus, case, prompt_text, pricing, limits
) -> None:
    outcome = execute_pair(
        provider_factory=None,
        mode_case=case,
        corpus=corpus,
        prompt_text=prompt_text,
        pricing=pricing,
        limits=limits,
        artifacts_root=tmp_path / "artifacts",
        executor_role="test",
        fixture_off=FIXTURES / "malformed_not_json.json",
        fixture_on=FIXTURES / "direct_abstain_explicit.json",
    )
    assert outcome.status == "incomplete_off_failure"
    assert outcome.on is None
    assert outcome.off.record.status == "agent_protocol_error"


def test_execute_pair_shared_budget_stops_on(
    tmp_path, corpus, case, prompt_text, verified_pricing, limits
) -> None:
    budget = BudgetTracker(
        verified_pricing,
        BudgetLimits(max_agent_calls=3),
        clock=lambda: datetime(2026, 11, 27, 2, 0, tzinfo=timezone.utc),
    )
    outcome = execute_pair(
        provider_factory=None,
        mode_case=case,
        corpus=corpus,
        prompt_text=prompt_text,
        pricing=verified_pricing,
        limits=limits,
        artifacts_root=tmp_path / "artifacts",
        executor_role="test",
        fixture_off=FIXTURES / "direct_abstain_explicit.json",
        fixture_on=FIXTURES / "direct_abstain_explicit.json",
        budget=budget,
    )
    assert outcome.off.record.status == "completed"
    assert outcome.on is not None
    assert outcome.on.record.status == "budget_exceeded"
    assert outcome.status == "incomplete_on_failure"
    assert budget.calls == 3


def test_execute_pair_uses_eight_call_ceiling(
    tmp_path, corpus, case, prompt_text, verified_pricing, limits
) -> None:
    budget = BudgetTracker(
        verified_pricing,
        BudgetLimits(max_agent_calls=8),
        clock=lambda: datetime(2026, 11, 27, 2, 0, tzinfo=timezone.utc),
    )
    outcome = execute_pair(
        provider_factory=None,
        mode_case=case,
        corpus=corpus,
        prompt_text=prompt_text,
        pricing=verified_pricing,
        limits=limits,
        artifacts_root=tmp_path / "artifacts",
        executor_role="test",
        fixture_off=FIXTURES / "four_calls_draft.json",
        fixture_on=FIXTURES / "four_calls_draft.json",
        budget=budget,
    )
    assert outcome.status == "completed"
    assert budget.calls == 8


def test_fake_mode_does_not_import_openai(
    tmp_path, corpus, case, prompt_text, pricing, limits, monkeypatch
) -> None:
    original_import = builtins.__import__

    def guarded_import(name, *args, **kwargs):
        if name == "openai" or name.startswith("openai."):
            raise ImportError("openai import blocked in fake-mode test")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", guarded_import)
    report = _preflight(
        "fake", corpus, case, prompt_text, pricing, limits, tmp_path
    )
    assert report.ok is True


def test_cli_export_pair(make_run, tmp_path, capsys) -> None:
    off = make_run("direct_unsupported_50h", "off")
    on = make_run("direct_abstain_explicit", "on")
    code = main(
        [
            "export-pair",
            "--off-run",
            str(off.run_path),
            "--on-run",
            str(on.run_path),
            "--off-events",
            str(off.events_path),
            "--on-events",
            str(on.events_path),
            "--out-dir",
            str(tmp_path / "public"),
        ]
    )
    assert code == 0
    output = json.loads(capsys.readouterr().out)
    assert Path(output["evaluation"]).is_file()
    assert (tmp_path / "public" / "off-run.json").is_file()
    assert (tmp_path / "public" / "on-run.json").is_file()


def test_requirements_lock_and_pyproject(repo_root: Path) -> None:
    assert (repo_root / "requirements.lock").is_file()
    assert not (repo_root / "requirements.txt").exists()
    assert not (repo_root / "uv.lock").exists()
    lines = [
        line.strip()
        for line in (repo_root / "requirements.lock").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    assert lines
    for line in lines:
        assert "==" in line
        assert not line.startswith(("-e", "git+", "http://", "https://"))
    pyproject = (repo_root / "pyproject.toml").read_text(encoding="utf-8")
    assert 'requires-python = ">=3.12,<3.13"' in pyproject
    assert "openai==3.60.0" in pyproject
    assert "langfuse==5.2.0" in pyproject
    assert "pydantic==2.12.5" in pyproject
