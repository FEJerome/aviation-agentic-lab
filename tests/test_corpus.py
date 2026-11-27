from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

import pytest

from aal.contracts import load_json
from aal.tools import CorpusIndex, CorpusIntegrityError

EXPECTED = {
    "sample-engine-oil-check.md": "b6e0e78f4813fc41a01ca5a10c8ba9c901ec619d08c35f5826c35cdd70e276e0",
    "sample-daily-inspection.md": "05326d4b62600f932f52937737812229063a35d13e47108fdb71207820575f2b",
    "sample-tire-inspection.md": "fec3870363934774323be33b41169bed0275390b454548fe74559c36c4615ec3",
}
LICENSE_SHA = "1317b24b6faaaaf94a8c2c306eb190ea2ff88d529320ad160e213c592452bf06"


def test_corpus_hashes_bytes_and_manifest(repo_root: Path) -> None:
    root = repo_root / "data" / "corpus"
    manifest = load_json(root / "manifest.json")
    assert manifest["license"]["spdx"] == "MIT"
    assert manifest["license"]["copyright"] == "Copyright (c) 2026 Ma Haoyu"
    assert manifest["license"]["sha256"] == LICENSE_SHA
    assert manifest["synthetic_warning"].startswith("SYNTHETIC SAMPLE")

    entries = {entry["path"]: entry for entry in manifest["files"]}
    assert set(entries) == set(EXPECTED)
    for name, expected_sha in EXPECTED.items():
        data = (root / name).read_bytes()
        assert hashlib.sha256(data).hexdigest() == expected_sha
        assert len(data) == entries[name]["bytes"]
        assert data.decode("utf-8").splitlines()[0] == manifest["synthetic_warning"]


def test_license_is_complete_mit_not_a_label(repo_root: Path) -> None:
    text = (repo_root / "data" / "corpus" / "LICENSE").read_text(encoding="utf-8")
    assert "MIT License" in text
    assert "Copyright (c) 2026 Ma Haoyu" in text
    assert "Permission is hereby granted" in text
    assert "THE SOFTWARE IS PROVIDED" in text
    assert "WITHOUT WARRANTY OF ANY KIND" in text


def test_provenance_and_gitattributes(repo_root: Path) -> None:
    provenance = (repo_root / "data" / "corpus" / "PROVENANCE.md").read_text(
        encoding="utf-8"
    )
    assert "daf1229bebb9384b71a4fa7c30e6e7383bcd81ee" in provenance
    assert "Copyright (c) 2026 Ma Haoyu" in provenance
    assert "LICENSE" in provenance
    assert "SYNTHETIC SAMPLE" in provenance
    attributes = (repo_root / ".gitattributes").read_text(encoding="utf-8")
    assert "data/corpus/** -text" in attributes


def test_index_sections_and_warning(corpus: CorpusIndex) -> None:
    assert len(corpus.documents) == 3
    assert len(corpus.sections) == 22
    oil = corpus.sections_by_document["sample-engine-oil-check"]
    assert [section.evidence_id for section in oil] == [
        f"sample-engine-oil-check#s{index}" for index in range(7)
    ]
    assert all(section.synthetic_warning for section in corpus.sections)
    assert "SYNTHETIC SAMPLE" in oil[0].text
    specs = corpus.get_section("sample-engine-oil-check#s2")
    assert "6.0 US quarts" in specs.text
    assert "50 hours" not in specs.text


def test_index_rejects_corrupt_byte_copy(repo_root: Path, tmp_path: Path) -> None:
    target = tmp_path / "corpus"
    shutil.copytree(repo_root / "data" / "corpus", target)
    path = target / "sample-engine-oil-check.md"
    data = bytearray(path.read_bytes())
    data[-1] ^= 0x01
    path.write_bytes(bytes(data))
    with pytest.raises(CorpusIntegrityError, match="SHA-256 mismatch"):
        CorpusIndex.load(target)


def test_index_rejects_extra_document(repo_root: Path, tmp_path: Path) -> None:
    target = tmp_path / "corpus"
    shutil.copytree(repo_root / "data" / "corpus", target)
    (target / "extra.md").write_text("SYNTHETIC SAMPLE — NOT FOR REAL MAINTENANCE USE\n", encoding="utf-8")
    with pytest.raises(CorpusIntegrityError, match="unexpected corpus file"):
        CorpusIndex.load(target)


def test_index_rejects_missing_license(repo_root: Path, tmp_path: Path) -> None:
    target = tmp_path / "corpus"
    shutil.copytree(repo_root / "data" / "corpus", target)
    (target / "LICENSE").unlink()
    with pytest.raises(CorpusIntegrityError, match="LICENSE"):
        CorpusIndex.load(target)
