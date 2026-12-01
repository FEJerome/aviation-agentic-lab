from __future__ import annotations

import json
import re
from pathlib import Path

# Generic public-hygiene patterns. Internal identifiers that name private
# sessions or personnel must NOT be hard-coded here: this file is tracked and
# public. Those tokens live in the local-only file
# tests/fixtures/private_tokens.local.txt (ignored by Git) and are scanned by
# test_private_tokens_absent_from_public_tree below.
FORBIDDEN = [
    re.compile(r"AAL-\d"),
    re.compile(r"C:\\Users\\", re.IGNORECASE),
    re.compile(r"/home/[^/\s]+/"),
    re.compile(r"(?<![A-Za-z0-9])sk-[A-Za-z0-9_-]{8,}"),
    re.compile(r"(?<![A-Za-z0-9])pk-lf-[A-Za-z0-9_-]{8,}"),
    re.compile(r"(?<![A-Za-z0-9])sk-lf-[A-Za-z0-9_-]{8,}"),
    re.compile(r"run_order", re.IGNORECASE),
]

PRIVATE_TOKEN_FILE = (
    Path(__file__).resolve().parent / "fixtures" / "private_tokens.local.txt"
)

# Public prose/data tree scanned with the generic patterns above.
PUBLIC_CONTENT_DIRS = ("docs", "data", "config")
# Whole public tree scanned with the private literal tokens.
PRIVATE_SCAN_DIRS = ("docs", "data", "config", "src", "tests")
SCAN_SUFFIXES = {".md", ".json", ".py", ".txt", ".yaml", ".yml", ".toml"}


def _scan(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    return [pattern.pattern for pattern in FORBIDDEN if pattern.search(text)]


def _private_tokens() -> list[str]:
    """Load local-only private tokens; empty when the file is absent."""

    if not PRIVATE_TOKEN_FILE.is_file():
        return []
    return [
        line.strip()
        for line in PRIVATE_TOKEN_FILE.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    ]


def test_experiment_report_exists_and_is_labeled(repo_root: Path) -> None:
    report = repo_root / "docs" / "experiments" / "m1-vertical-slice.md"
    assert report.is_file()
    text = report.read_text(encoding="utf-8")
    assert "SYNTHETIC SAMPLE — NOT FOR REAL MAINTENANCE USE" in text
    assert "not complete" in text.lower()
    assert "pending" in text.lower()
    assert _scan(report) == []


def test_public_directories_contain_no_internal_identifiers(repo_root: Path) -> None:
    for base_name in PUBLIC_CONTENT_DIRS:
        for path in (repo_root / base_name).rglob("*"):
            if path.is_file() and path.suffix in SCAN_SUFFIXES:
                assert _scan(path) == [], f"forbidden public content in {path}"


def test_private_tokens_absent_from_public_tree(repo_root: Path) -> None:
    tokens = _private_tokens()
    if not tokens:
        # Fresh public clones have no private token list; the generic scan
        # above still applies. Local working copies keep the real regression.
        return
    for base_name in PRIVATE_SCAN_DIRS:
        for path in (repo_root / base_name).rglob("*"):
            if not path.is_file() or path.suffix not in SCAN_SUFFIXES:
                continue
            if path == PRIVATE_TOKEN_FILE:
                continue
            text = path.read_text(encoding="utf-8")
            for token in tokens:
                assert token not in text, f"private token leaked into {path}"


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
