"""Offline tests for the M2 retrieval-only baseline scan."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from aal.cases import load_case_set
from aal.retrieval_baseline import BASELINE_VERSION, markdown_table, scan_case_set
from aal.tools import CorpusIndex

REPO_ROOT = Path(__file__).resolve().parents[1]
ARTIFACT = (
    REPO_ROOT
    / "docs"
    / "experiments"
    / "m2-controlled-experiments"
    / "retrieval-baseline.json"
)

# Raw-question lexical retrieval cannot reach any section for these Chinese
# questions (no preserved identifier; D004's known cross-language limit).
EXPECTED_ZERO_HIT = {
    "PY-M2-001",
    "PY-M2-AVI-007",
    "PY-M2-AVI-010",
    "PY-M2-AVI-013",
    "PY-M2-AVI-020",
}
# Only PY-M2-AVI-007 has required docs and misses them: the single expected
# retrieval_failure in the set.
EXPECTED_RETRIEVAL_FAILURES = ["PY-M2-AVI-007"]


@pytest.fixture
def scan(corpus: CorpusIndex) -> dict:
    cases = load_case_set(REPO_ROOT / "data" / "cases" / "m2")
    return scan_case_set(corpus, cases)


def test_scan_covers_all_22_cases(scan: dict) -> None:
    assert scan["baseline_version"] == BASELINE_VERSION
    assert scan["case_count"] == 22
    assert len(scan["rows"]) == 22
    assert {row["case_id"] for row in scan["rows"]} == {
        *(f"PY-M2-AVI-{index:03d}" for index in range(1, 21)),
        "PY-M1-001",
        "PY-M2-001",
    }


def test_zero_hit_distribution_matches_design(scan: dict) -> None:
    zero_hit = {row["case_id"] for row in scan["rows"] if row["hit_count"] == 0}
    assert zero_hit == EXPECTED_ZERO_HIT
    by_language = scan["distribution"]["by_language"]
    assert by_language["zh"]["cases"] == 11
    assert by_language["zh"]["zero_hit"] == 5
    assert by_language["en"]["zero_hit"] == 0


def test_expected_retrieval_failures(scan: dict) -> None:
    assert (
        scan["distribution"]["expected_retrieval_failures"]
        == EXPECTED_RETRIEVAL_FAILURES
    )
    rag = scan["distribution"]["by_slice"]["rag_answerable"]
    assert rag["cases"] == 8
    assert rag["required_doc_miss"] == 1


def test_english_rag_cases_hit_required_docs(scan: dict) -> None:
    for row in scan["rows"]:
        if row["slice"] == "rag_answerable" and row["language"] == "en":
            assert row["required_doc_hit"] is True, row["case_id"]


def test_sky100_lure_cases_retrieve_without_price_info(scan: dict) -> None:
    """AVI-016/017 hit corpus documents via the SKY-100 identifier even though
    no price or seat count exists: retrieval success, answer absent."""

    for row in scan["rows"]:
        if row["case_id"] in {"PY-M2-AVI-016", "PY-M2-AVI-017"}:
            assert row["hit_count"] > 0
            assert row["retrieved_documents"]


def test_scan_is_deterministic(corpus: CorpusIndex, scan: dict) -> None:
    cases = load_case_set(REPO_ROOT / "data" / "cases" / "m2")
    again = scan_case_set(corpus, cases)
    assert json.dumps(scan, sort_keys=True) == json.dumps(again, sort_keys=True)


def test_markdown_table_shape(scan: dict) -> None:
    table = markdown_table(scan)
    lines = table.splitlines()
    assert len(lines) == 2 + 22
    assert "MISS" in table


def test_committed_artifact_matches_rescan(scan: dict) -> None:
    assert ARTIFACT.is_file()
    committed = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    assert committed == scan
