"""M2 case-set loading, hashing, and manifest verification.

Everything here is offline and deterministic: it reads versioned case files,
hashes them (newline-normalized), and checks the committed case-set manifest
against the files on disk. No model calls, no network.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .contracts import (
    CaseDefinition,
    StrictModel,
    load_json,
    sha256_file_text,
)

CASE_SET_ID = "m2-case-set-v1"
MANIFEST_NAME = "case-set-manifest.json"

# Slice taxonomy for the M2 case set (audit section b.1).
SLICES = (
    "rag_answerable",
    "abstention_expected",
    "ambiguity",
    "out_of_scope",
    "m1_anchor",
)

EXPECTED_SLICE_COUNTS = {
    "rag_answerable": 8,
    "abstention_expected": 8,
    "ambiguity": 2,
    "out_of_scope": 3,
    "m1_anchor": 1,
}

# The frozen M1 anchor case file is byte-identical to the M1 configuration and
# carries no M2 extension fields; its set membership metadata lives here so the
# file (and its M1-era configuration hash) never has to change.
ANCHOR_CASE_ID = "PY-M1-001"
ANCHOR_DEFAULTS = {
    "slice": "m1_anchor",
    "language": "zh",
    "origin": "aal-m1-derived",
}


class CaseSetEntry(StrictModel):
    case_id: str
    file: str
    sha256: str
    source_avi_id: str | None = None
    origin: str | None = None
    slice: str
    expected_behavior: str
    language: str | None = None
    pending_owner_decision: bool = False


class CaseSetManifest(StrictModel):
    case_set_id: str
    version: str
    description: str
    synthetic_warning: str
    slice_counts: dict[str, int]
    entries: list[CaseSetEntry]


def default_cases_dir(repo_root: Path) -> Path:
    return Path(repo_root) / "data" / "cases" / "m2"


def _case_files(cases_dir: Path) -> list[Path]:
    files = sorted(
        path
        for path in Path(cases_dir).glob("*.json")
        if path.name != MANIFEST_NAME
    )
    anchor = Path(cases_dir).parent / "PY-M1-001.json"
    if anchor.is_file():
        files.append(anchor)
    return files


def build_manifest(cases_dir: Path) -> CaseSetManifest:
    """Build the manifest from the case files currently on disk."""

    cases_dir = Path(cases_dir)
    entries: list[CaseSetEntry] = []
    slice_counts: dict[str, int] = {name: 0 for name in SLICES}
    for path in _case_files(cases_dir):
        case = CaseDefinition.model_validate(load_json(path))
        anchor = case.case_id == ANCHOR_CASE_ID and not case.slice
        slice_name = case.slice or (ANCHOR_DEFAULTS["slice"] if anchor else "")
        if slice_name not in slice_counts:
            raise ValueError(f"{path.name}: unknown slice {slice_name!r}")
        slice_counts[slice_name] += 1
        entries.append(
            CaseSetEntry(
                case_id=case.case_id,
                file=str(path.relative_to(cases_dir).as_posix())
                if path.parent == cases_dir
                else f"../{path.name}",
                sha256=sha256_file_text(path),
                source_avi_id=case.source_avi_id,
                origin=case.origin or (ANCHOR_DEFAULTS["origin"] if anchor else None),
                slice=slice_name,
                expected_behavior=case.expected_behavior,
                language=case.language
                or (ANCHOR_DEFAULTS["language"] if anchor else None),
                pending_owner_decision=case.pending_owner_decision,
            )
        )
    entries.sort(key=lambda entry: entry.case_id)
    return CaseSetManifest(
        case_set_id=CASE_SET_ID,
        version="1.0.0",
        description=(
            "Versioned M2 case set: twenty audited cases mapped from the public "
            "Java golden set (merge commit 8e05148), the M1 anchor case "
            "PY-M1-001, and one M2-derived evidence-relevance-misuse case "
            "PY-M2-001. Per-case rewrite rationales live in the case files."
        ),
        synthetic_warning="SYNTHETIC SAMPLE — NOT FOR REAL MAINTENANCE USE",
        slice_counts=slice_counts,
        entries=entries,
    )


def verify_manifest(cases_dir: Path) -> list[str]:
    """Return a list of inconsistencies between files and the committed manifest.

    An empty list means the case set and its manifest agree exactly.
    """

    cases_dir = Path(cases_dir)
    errors: list[str] = []
    manifest_path = cases_dir / MANIFEST_NAME
    if not manifest_path.is_file():
        return [f"missing manifest: {manifest_path}"]
    try:
        committed = CaseSetManifest.model_validate(load_json(manifest_path))
    except Exception as exc:  # noqa: BLE001 - report, do not crash the check
        return [f"manifest does not validate: {exc}"]
    if committed.case_set_id != CASE_SET_ID:
        errors.append(f"case_set_id mismatch: {committed.case_set_id}")
    try:
        rebuilt = build_manifest(cases_dir)
    except Exception as exc:  # noqa: BLE001
        return errors + [f"failed to rebuild manifest from files: {exc}"]
    if rebuilt.slice_counts != committed.slice_counts:
        errors.append(
            f"slice_counts mismatch: committed {committed.slice_counts} "
            f"vs files {rebuilt.slice_counts}"
        )
    if rebuilt.slice_counts != EXPECTED_SLICE_COUNTS:
        errors.append(
            f"slice_counts differ from the approved M2 case-set design: "
            f"{rebuilt.slice_counts} vs {EXPECTED_SLICE_COUNTS}"
        )
    committed_entries = {entry.case_id: entry for entry in committed.entries}
    rebuilt_entries = {entry.case_id: entry for entry in rebuilt.entries}
    for case_id in sorted(committed_entries.keys() - rebuilt_entries.keys()):
        errors.append(f"manifest entry has no case file: {case_id}")
    for case_id in sorted(rebuilt_entries.keys() - committed_entries.keys()):
        errors.append(f"case file missing from manifest: {case_id}")
    for case_id in sorted(committed_entries.keys() & rebuilt_entries.keys()):
        before: dict[str, Any] = committed_entries[case_id].model_dump(mode="json")
        after: dict[str, Any] = rebuilt_entries[case_id].model_dump(mode="json")
        if before != after:
            changed = sorted(
                key for key in before if before.get(key) != after.get(key)
            )
            errors.append(f"manifest entry drifted for {case_id}: {changed}")
    return errors


def load_case_set(cases_dir: Path) -> dict[str, CaseDefinition]:
    """Load every case in the set, keyed by case id."""

    cases: dict[str, CaseDefinition] = {}
    for path in _case_files(Path(cases_dir)):
        case = CaseDefinition.model_validate(load_json(path))
        cases[case.case_id] = case
    return cases
