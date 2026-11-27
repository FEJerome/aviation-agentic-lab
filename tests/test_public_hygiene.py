from __future__ import annotations

import json
import re
from pathlib import Path

FORBIDDEN = [
    re.compile(r"AAL-\d"),
    re.compile(r"redacted-name-a|redacted-name-b"),
    re.compile(r"C:\\Users\\", re.IGNORECASE),
    re.compile(r"/home/[^/\s]+/"),
    re.compile(r"(?<![A-Za-z0-9])sk-[A-Za-z0-9_-]{8,}"),
    re.compile(r"(?<![A-Za-z0-9])pk-lf-[A-Za-z0-9_-]{8,}"),
    re.compile(r"(?<![A-Za-z0-9])sk-lf-[A-Za-z0-9_-]{8,}"),
    re.compile(r"run_order", re.IGNORECASE),
]


def _scan(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    return [pattern.pattern for pattern in FORBIDDEN if pattern.search(text)]


def test_experiment_report_exists_and_is_labeled(repo_root: Path) -> None:
    report = repo_root / "docs" / "experiments" / "m1-vertical-slice.md"
    assert report.is_file()
    text = report.read_text(encoding="utf-8")
    assert "SYNTHETIC SAMPLE — NOT FOR REAL MAINTENANCE USE" in text
    assert "not complete" in text.lower()
    assert "pending" in text.lower()
    assert _scan(report) == []


def test_public_directories_contain_no_internal_identifiers(repo_root: Path) -> None:
    paths = [
        repo_root / "docs" / "experiments",
        repo_root / "data",
        repo_root / "config",
    ]
    for base in paths:
        for path in base.rglob("*"):
            if path.is_file() and path.suffix in {".md", ".json", ".txt", ".yaml", ".yml"}:
                assert _scan(path) == [], f"forbidden public content in {path}"


def test_no_real_run_records_are_committed_before_the_real_pair(repo_root: Path) -> None:
    evidence_dir = repo_root / "docs" / "experiments" / "m1-vertical-slice"
    for path in evidence_dir.glob("*.json"):
        payload = json.loads(path.read_text(encoding="utf-8"))
        assert payload.get("provider") != "real", f"unexpected real run record: {path}"


def test_pricing_config_is_public_and_has_no_private_budget(repo_root: Path) -> None:
    payload = json.loads(
        (repo_root / "config" / "pricing.json").read_text(encoding="utf-8")
    )
    assert payload["source_url"] == "https://api-docs.deepseek.com/quick_start/pricing"
    assert payload["tiers"]["peak"]["output"] == "1.200"
    assert payload["tiers"]["off_peak"]["output"] == "0.600"
    assert "owner_budget_cny" not in json.dumps(payload)
    assert "private" not in json.dumps(payload)


def test_canonical_documents_record_the_approved_changes(repo_root: Path) -> None:
    architecture = (repo_root / "docs" / "architecture.md").read_text(encoding="utf-8")
    assert "requirements.lock" in architecture
    assert "venv" in architecture
    assert "uv" in architecture
    evaluation = (repo_root / "docs" / "evaluation.md").read_text(encoding="utf-8")
    assert "correct_abstention" in evaluation
    assert "needs_review" in evaluation
    assert "unsupported_answer" in evaluation
    decisions = (repo_root / "docs" / "decisions.md").read_text(encoding="utf-8")
    for decision in ("D011", "D012", "D013", "D014"):
        assert decision in decisions
