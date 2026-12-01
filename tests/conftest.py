from __future__ import annotations

import socket
from pathlib import Path

import pytest

from aal.cli import execute_run
from aal.contracts import BudgetLimits, CaseDefinition, PricingConfig, load_json
from aal.provider import FakeProvider
from aal.tools import CorpusIndex

REPO_ROOT = Path(__file__).resolve().parents[1]
FIXTURES = REPO_ROOT / "tests" / "fixtures" / "fake_turns"


@pytest.fixture(autouse=True)
def block_network(monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("network access is blocked in offline tests")

    monkeypatch.setattr(socket.socket, "connect", fail)
    monkeypatch.setattr(socket.socket, "connect_ex", fail)
    monkeypatch.setattr(socket, "create_connection", fail)


@pytest.fixture
def repo_root() -> Path:
    return REPO_ROOT


@pytest.fixture
def corpus() -> CorpusIndex:
    return CorpusIndex.load(REPO_ROOT / "data" / "corpus")


@pytest.fixture
def case() -> CaseDefinition:
    return CaseDefinition.model_validate(
        load_json(REPO_ROOT / "data" / "cases" / "PY-M1-001.json")
    )


@pytest.fixture
def prompt_text() -> str:
    return (REPO_ROOT / "data" / "prompts" / "m1-v1.txt").read_text(encoding="utf-8")


@pytest.fixture
def pricing() -> PricingConfig:
    return PricingConfig.model_validate(
        load_json(REPO_ROOT / "config" / "pricing.json")
    )


@pytest.fixture
def verified_pricing(pricing: PricingConfig) -> PricingConfig:
    return pricing


@pytest.fixture
def unverified_pricing(pricing: PricingConfig) -> PricingConfig:
    rule = pricing.off_peak_rule.model_copy(
        update={"holiday_calendar_verified": False}
    )
    return pricing.model_copy(update={"off_peak_rule": rule})


@pytest.fixture
def limits() -> BudgetLimits:
    return BudgetLimits()


@pytest.fixture
def make_run(
    tmp_path: Path,
    corpus: CorpusIndex,
    case: CaseDefinition,
    prompt_text: str,
    pricing: PricingConfig,
    limits: BudgetLimits,
):
    def _make(
        fixture_name: str,
        mode: str = "on",
        *,
        pricing_config: PricingConfig | None = None,
        budget=None,
        executor_role: str = "implementation",
        run_order: str | None = None,
    ):
        fixture = FIXTURES / (
            fixture_name if fixture_name.endswith(".json") else f"{fixture_name}.json"
        )
        provider = FakeProvider.from_file(fixture)
        return execute_run(
            provider=provider,
            mode=mode,
            case=case,
            corpus=corpus,
            prompt_text=prompt_text,
            pricing=pricing_config or pricing,
            limits=limits,
            artifacts_root=tmp_path / "artifacts",
            executor_role=executor_role,
            run_order=run_order,
            budget=budget,
            enable_langfuse=False,
        )

    return _make
