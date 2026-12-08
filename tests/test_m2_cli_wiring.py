"""M2 CLI wiring tests: --config connects the frozen case gate, evaluator,
and step cap into preflight/run/run-pair; without --config the M1 defaults
(M1 case gate, m1-eval-v1, step cap 4) are intact.

All tests are offline: fake provider, local-only preflight, no network.
"""

from __future__ import annotations

import json
from pathlib import Path

from aal.cli import main

REPO_ROOT = Path(__file__).resolve().parents[1]
CONFIG = REPO_ROOT / "config" / "m2-experiment.json"
M2_CASE = REPO_ROOT / "data" / "cases" / "m2" / "PY-M2-AVI-001.json"
FIXTURES_M2 = REPO_ROOT / "tests" / "fixtures" / "fake_turns" / "m2"


def _preflight_args(tmp_path: Path, *extra: str) -> list[str]:
    return [
        "preflight",
        "--provider",
        "fake",
        "--case",
        str(M2_CASE),
        "--artifacts-root",
        str(tmp_path / "artifacts"),
        *extra,
    ]


def _case_check(payload: dict) -> dict:
    return next(check for check in payload["checks"] if check["name"] == "case_id")


def test_preflight_config_gate_accepts_m2_case(tmp_path, capsys) -> None:
    rc = main(_preflight_args(tmp_path, "--config", str(CONFIG)))
    payload = json.loads(capsys.readouterr().out)
    assert rc == 0, [c for c in payload["checks"] if not c["ok"]]
    assert payload["ok"] is True
    assert _case_check(payload)["ok"] is True


def test_preflight_default_gate_rejects_m2_case(tmp_path, capsys) -> None:
    rc = main(_preflight_args(tmp_path))
    payload = json.loads(capsys.readouterr().out)
    assert rc == 2
    assert _case_check(payload)["ok"] is False


def _run_args(tmp_path: Path, *extra: str) -> list[str]:
    return [
        "run",
        "--provider",
        "fake",
        "--mode",
        "off",
        "--artifacts-root",
        str(tmp_path / "artifacts"),
        *extra,
    ]


def _run_payload(capsys) -> dict:
    return json.loads(capsys.readouterr().out)


def test_run_config_wires_m2_evaluator_and_step_cap(tmp_path, capsys) -> None:
    rc = main(
        _run_args(
            tmp_path,
            "--case",
            str(M2_CASE),
            "--fixture",
            str(FIXTURES_M2 / "six_step_draft.json"),
            "--config",
            str(CONFIG),
        )
    )
    payload = _run_payload(capsys)
    assert rc == 0, payload
    assert payload["status"] == "completed"
    assert payload["evaluation"]["evaluator_version"] == "m2-eval-v1"
    record = json.loads(Path(payload["run_path"]).read_text(encoding="utf-8"))
    assert len(record["model_calls"]) == 6
    events = Path(payload["events_path"]).read_text(encoding="utf-8")
    start = json.loads(events.splitlines()[0])
    assert start["payload"]["max_model_calls"] == 6


def test_run_without_config_keeps_m1_defaults(tmp_path, capsys) -> None:
    """No --config: the M1 case (default), the M1 evaluator, and the M1
    step cap of 4 all apply; the six-step fixture dies at the cap."""

    rc = main(
        _run_args(
            tmp_path,
            "--fixture",
            str(FIXTURES_M2 / "six_step_draft.json"),
        )
    )
    payload = _run_payload(capsys)
    assert rc == 1
    assert payload["status"] == "step_cap_exceeded"
    assert payload["evaluation"]["evaluator_version"] == "m1-eval-v1"
    record = json.loads(Path(payload["run_path"]).read_text(encoding="utf-8"))
    assert len(record["model_calls"]) == 4


def test_run_explicit_max_steps_overrides_frozen_value(tmp_path, capsys) -> None:
    rc = main(
        _run_args(
            tmp_path,
            "--case",
            str(M2_CASE),
            "--fixture",
            str(FIXTURES_M2 / "six_step_draft.json"),
            "--config",
            str(CONFIG),
            "--max-steps",
            "4",
        )
    )
    payload = _run_payload(capsys)
    assert rc == 1
    assert payload["status"] == "step_cap_exceeded"
    record = json.loads(Path(payload["run_path"]).read_text(encoding="utf-8"))
    assert len(record["model_calls"]) == 4


def test_run_pair_config_wires_m2_evaluator(tmp_path, capsys) -> None:
    fixture = FIXTURES_M2 / "avi001_correct.json"
    rc = main(
        [
            "run-pair",
            "--provider",
            "fake",
            "--case",
            str(M2_CASE),
            "--fixture-off",
            str(fixture),
            "--fixture-on",
            str(fixture),
            "--config",
            str(CONFIG),
            "--artifacts-root",
            str(tmp_path / "artifacts"),
        ]
    )
    payload = _run_payload(capsys)
    assert rc == 0, payload
    assert payload["status"] == "completed"
    for side in ("off", "on"):
        record = json.loads(
            Path(payload[side]["run_path"]).read_text(encoding="utf-8")
        )
        assert record["evaluation"]["evaluator_version"] == "m2-eval-v1"


def test_run_pair_default_gate_rejects_m2_case(tmp_path, capsys) -> None:
    fixture = FIXTURES_M2 / "avi001_correct.json"
    rc = main(
        [
            "run-pair",
            "--provider",
            "fake",
            "--case",
            str(M2_CASE),
            "--fixture-off",
            str(fixture),
            "--fixture-on",
            str(fixture),
            "--artifacts-root",
            str(tmp_path / "artifacts"),
        ]
    )
    payload = _run_payload(capsys)
    assert rc == 2
    assert _case_check(payload)["ok"] is False
