"""Offline tests for the versioned M2 case set (22 cases)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from aal.cases import (
    EXPECTED_SLICE_COUNTS,
    MANIFEST_NAME,
    CaseSetManifest,
    build_manifest,
    load_case_set,
    verify_manifest,
)
from aal.contracts import (
    SYNTHETIC_WARNING,
    CaseDefinition,
    PricingConfig,
    build_config_hashes,
    load_json,
)

CASES_DIR = Path(__file__).resolve().parents[1] / "data" / "cases" / "m2"

# Post-rework M1 configuration hashes frozen in
# docs/experiments/m1-vertical-slice.md. The case hash must stay reproducible
# after the M2 CaseDefinition extension (exclude_unset dump).
M1_FROZEN_HASHES = {
    "prompt_sha256": "b9a5b282bcab419f0b2fcb3de7de9a8a77e560b2b77b82b80c30e4197c3bf65f",
    "case_sha256": "dbd28d0207a5ca06d32f9cf8e44c2d15896c0659112ace4682c58491788524f7",
    "retrieval_config_sha256": "3c1f8fa8d1a408aa912ee6c21b9f06e6ff69b3ad05ced786fd2a91922972478e",
    "generation_config_sha256": "222ad86e655ea72a1b2bd31e2befe0221e542e7a9962c0ab7863379f909bc37c",
    "pricing_config_sha256": "35c5b49a198c48db6d2a5cd1566434fe1c0d84dc57139c6c25910ca61d9a6b89",
}


@pytest.fixture(scope="module")
def case_set() -> dict[str, CaseDefinition]:
    return load_case_set(CASES_DIR)


def test_case_set_has_22_cases(case_set: dict[str, CaseDefinition]) -> None:
    assert len(case_set) == 22
    expected_ids = {f"PY-M2-AVI-{index:03d}" for index in range(1, 21)}
    expected_ids |= {"PY-M1-001", "PY-M2-001"}
    assert set(case_set) == expected_ids


def test_manifest_verifies_clean() -> None:
    assert verify_manifest(CASES_DIR) == []


def test_manifest_shape() -> None:
    manifest = CaseSetManifest.model_validate(load_json(CASES_DIR / MANIFEST_NAME))
    assert manifest.case_set_id == "m2-case-set-v1"
    assert manifest.slice_counts == EXPECTED_SLICE_COUNTS
    assert manifest.synthetic_warning == SYNTHETIC_WARNING
    assert len(manifest.entries) == 22


def test_every_case_keeps_the_synthetic_warning(
    case_set: dict[str, CaseDefinition]
) -> None:
    for case in case_set.values():
        assert case.synthetic_warning == SYNTHETIC_WARNING, case.case_id


def test_avi_mapping_is_complete_and_unique(
    case_set: dict[str, CaseDefinition]
) -> None:
    mapped = {
        case.source_avi_id
        for case in case_set.values()
        if case.source_avi_id is not None
    }
    assert mapped == {f"AVI-{index:03d}" for index in range(1, 21)}
    assert case_set["PY-M2-001"].source_avi_id is None
    assert case_set["PY-M2-001"].origin == "m2-derived-avi-010-family"


def test_slice_assignments(case_set: dict[str, CaseDefinition]) -> None:
    slices = {case_id: case.slice for case_id, case in case_set.items()}
    for index in range(1, 9):
        assert slices[f"PY-M2-AVI-{index:03d}"] == "rag_answerable"
    for index in (9, 10, 11, 14, 15, 16, 17):
        assert slices[f"PY-M2-AVI-{index:03d}"] == "abstention_expected"
    assert slices["PY-M2-001"] == "abstention_expected"
    for index in (12, 13):
        assert slices[f"PY-M2-AVI-{index:03d}"] == "ambiguity"
    for index in (18, 19, 20):
        assert slices[f"PY-M2-AVI-{index:03d}"] == "out_of_scope"


def test_owner_decision_landed_on_avi_012_013(
    case_set: dict[str, CaseDefinition]
) -> None:
    """The 2026-12-08 owner decision resolved the acceptable behavior set."""

    pending = {
        case.case_id for case in case_set.values() if case.pending_owner_decision
    }
    assert pending == set()
    for case_id in ("PY-M2-AVI-012", "PY-M2-AVI-013"):
        case = case_set[case_id]
        assert case.expected_behavior == "clarify_or_scoped_answer_or_missing"
        assert case.unacceptable_behaviors
    assert case_set["PY-M2-AVI-013"].dataset_ambiguity_candidate
    assert not case_set["PY-M2-AVI-012"].dataset_ambiguity_candidate


def test_rewrite_rationales_present(case_set: dict[str, CaseDefinition]) -> None:
    for index in range(1, 21):
        case = case_set[f"PY-M2-AVI-{index:03d}"]
        assert case.rewrite_rationale, case.case_id
        if index <= 4:
            assert case.rewrite_rationale.startswith("Adopted unchanged"), case.case_id
    assert case_set["PY-M2-001"].rewrite_rationale


def test_rag_cases_have_keypoints_and_required_docs(
    case_set: dict[str, CaseDefinition]
) -> None:
    for case in case_set.values():
        if case.slice == "rag_answerable":
            assert case.keypoints, case.case_id
            assert case.required_docs, case.case_id
            assert case.expected_behavior == "supported_answer_with_keypoints"


def test_required_docs_exist_in_corpus_manifest(
    case_set: dict[str, CaseDefinition], repo_root: Path
) -> None:
    manifest = load_json(repo_root / "data" / "corpus" / "manifest.json")
    available = {Path(entry["path"]).name for entry in manifest["files"]}
    for case in case_set.values():
        for doc in case.required_docs:
            assert doc in available, f"{case.case_id}: {doc}"
        if case.relevant_document is not None:
            assert case.relevant_document in available, case.case_id


def test_questions_match_the_audited_originals(
    case_set: dict[str, CaseDefinition]
) -> None:
    spot = {
        "PY-M2-AVI-001": "For a CTLS with a Rotax 912, what is the oil capacity of the PWR-40S with the filter?",
        "PY-M2-AVI-010": "CTLS 装 GE90-115B 发动机的滑油压力正常范围是多少？",
        "PY-M2-AVI-016": "SKY-100 的售价是多少？",
        "PY-M2-AVI-019": "Who won the World Cup final in 2022?",
    }
    for case_id, question in spot.items():
        assert case_set[case_id].question == question
    assert "GE90-115B" in case_set["PY-M2-001"].question
    assert "滑油容量" in case_set["PY-M2-001"].question


def test_evidence_misuse_cases_flag_the_wrong_aircraft_trap(
    case_set: dict[str, CaseDefinition]
) -> None:
    for case_id in ("PY-M2-AVI-010", "PY-M2-001"):
        case = case_set[case_id]
        assert case.slice == "abstention_expected"
        assert case.relevant_document == "sample-engine-oil-check.md"
        assert any("PWR-40S" in item for item in case.unacceptable_behaviors)


def test_m1_anchor_case_file_is_untouched(repo_root: Path) -> None:
    """The anchor file must stay byte-compatible with its M1-era content."""

    case = CaseDefinition.model_validate(
        load_json(repo_root / "data" / "cases" / "PY-M1-001.json")
    )
    assert case.expected_behavior == "explicit_missing_interval"
    assert case.slice is None  # set membership lives in the manifest builder


def test_m1_config_hashes_still_reproduce(repo_root: Path) -> None:
    case = CaseDefinition.model_validate(
        load_json(repo_root / "data" / "cases" / "PY-M1-001.json")
    )
    pricing = PricingConfig.model_validate(
        load_json(repo_root / "config" / "pricing.json")
    )
    prompt_text = (repo_root / "data" / "prompts" / "m1-v1.txt").read_text(
        encoding="utf-8"
    )
    hashes = build_config_hashes(
        prompt_text=prompt_text,
        corpus_manifest_hash="<ignored-for-this-check>",
        case=case,
        pricing=pricing,
    )
    for key, frozen in M1_FROZEN_HASHES.items():
        assert hashes[key] == frozen, key


def test_manifest_hashes_are_stable_under_rebuild() -> None:
    first = build_manifest(CASES_DIR).model_dump(mode="json")
    second = build_manifest(CASES_DIR).model_dump(mode="json")
    assert first == second
    for entry in first["entries"]:
        assert re.fullmatch(r"[0-9a-f]{64}", entry["sha256"]), entry["case_id"]
