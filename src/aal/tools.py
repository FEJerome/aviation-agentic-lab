"""Corpus loading, byte-integrity checks, sectioning, and read-only tools."""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from pathlib import Path

from .contracts import (
    Section,
    SearchResult,
    ToolError,
    load_json,
    normalize_newlines,
    sha256_bytes,
    sha256_canonical,
)

WARNING = "SYNTHETIC SAMPLE — NOT FOR REAL MAINTENANCE USE"
METADATA_FILES = {"manifest.json", "LICENSE", "PROVENANCE.md", "README.md"}

_IDENTIFIER_RE = re.compile(r"[A-Za-z][A-Za-z0-9]*(?:[-_][A-Za-z0-9]+)+")
_LATIN_RE = re.compile(r"[a-z][a-z0-9]{1,}")
_CJK_RE = re.compile(r"[㐀-䶿一-鿿豈-﫿]+")
_H2_PREFIX = "## "


class CorpusIntegrityError(Exception):
    """The corpus does not match its manifest or synthetic-data contract."""


def _normalize(text: str) -> str:
    return unicodedata.normalize("NFKC", text).casefold()


def tokenize(text: str) -> list[str]:
    """Deterministic lexical tokenization for the transparent retrieval baseline."""

    normalized = _normalize(text)
    tokens: list[str] = []
    identifiers = _IDENTIFIER_RE.findall(normalized)
    tokens.extend(identifiers)
    without_identifiers = _IDENTIFIER_RE.sub(" ", normalized)

    tokens.extend(_LATIN_RE.findall(without_identifiers))

    for run in _CJK_RE.findall(normalized):
        if len(run) == 1:
            tokens.append(run)
        else:
            tokens.extend(run[index : index + 2] for index in range(len(run) - 1))
    return tokens


def _heading_for(text: str, document_id: str) -> str:
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("# "):
            return stripped[2:].strip()
    return document_id


def _snippet(text: str, limit: int = 240) -> str:
    collapsed = " ".join(text.split())
    if len(collapsed) <= limit:
        return collapsed
    return collapsed[: limit - 1].rstrip() + "…"


class CorpusIndex:
    """In-memory, section-level lexical index over the pinned synthetic corpus."""

    def __init__(
        self,
        root: Path,
        manifest: dict,
        sections: list[Section],
        documents: dict[str, str],
        license_sha256: str,
    ) -> None:
        self.root = root
        self.manifest = manifest
        self.license_sha256 = license_sha256
        self.documents = documents
        self.sections = sections
        self.sections_by_id = {section.evidence_id: section for section in sections}
        self.sections_by_document: dict[str, list[Section]] = {}
        for section in sections:
            self.sections_by_document.setdefault(section.document_id, []).append(section)

        self._section_tokens: dict[str, Counter[str]] = {}
        self._heading_tokens: dict[str, set[str]] = {}
        self._document_tokens: dict[str, set[str]] = {}
        self._document_count = len(sections)
        self._df: Counter[str] = Counter()

        for document_id, text in documents.items():
            doc_tokens: set[str] = set(tokenize(document_id))
            for section in self.sections_by_document.get(document_id, []):
                doc_tokens.update(tokenize(section.text))
            self._document_tokens[document_id] = doc_tokens

        for section in sections:
            body = Counter(tokenize(section.text))
            heading = set(tokenize(section.heading))
            self._section_tokens[section.evidence_id] = body
            self._heading_tokens[section.evidence_id] = heading
            for token in set(body) | heading:
                self._df[token] += 1

    # ------------------------------------------------------------------
    # Loading and integrity
    # ------------------------------------------------------------------

    @classmethod
    def load(cls, root: Path) -> "CorpusIndex":
        root = Path(root)
        manifest_path = root / "manifest.json"
        if not manifest_path.is_file():
            raise CorpusIntegrityError(f"missing manifest: {manifest_path}")
        manifest = load_json(manifest_path)
        warning = manifest.get("synthetic_warning", WARNING)
        if warning != WARNING:
            raise CorpusIntegrityError("manifest synthetic warning mismatch")

        license_meta = manifest.get("license") or {}
        license_path = root / str(license_meta.get("file", "LICENSE"))
        if not license_path.is_file():
            raise CorpusIntegrityError("missing upstream LICENSE")
        license_bytes = license_path.read_bytes()
        license_sha = sha256_bytes(license_bytes)
        if license_sha != license_meta.get("sha256"):
            raise CorpusIntegrityError("LICENSE SHA-256 mismatch")

        file_entries = manifest.get("files") or []
        if not file_entries:
            raise CorpusIntegrityError("manifest contains no corpus files")
        declared_paths = {entry["path"] for entry in file_entries}
        declared_names = {Path(path).name for path in declared_paths}

        for path in sorted(root.iterdir()):
            if path.is_file() and path.name not in METADATA_FILES and path.name not in declared_names:
                raise CorpusIntegrityError(f"unexpected corpus file: {path.name}")

        documents: dict[str, str] = {}
        sections: list[Section] = []
        seen_documents: set[str] = set()

        for entry in file_entries:
            relative = str(entry["path"])
            if Path(relative).is_absolute() or ".." in Path(relative).parts:
                raise CorpusIntegrityError(f"unsafe corpus path: {relative}")
            path = root / relative
            if not path.is_file():
                raise CorpusIntegrityError(f"missing corpus file: {relative}")
            data = path.read_bytes()
            if sha256_bytes(data) != entry.get("sha256"):
                raise CorpusIntegrityError(f"SHA-256 mismatch: {relative}")
            if "bytes" in entry and len(data) != int(entry["bytes"]):
                raise CorpusIntegrityError(f"byte length mismatch: {relative}")

            try:
                text = data.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise CorpusIntegrityError(f"not UTF-8: {relative}") from exc
            normalized = normalize_newlines(text)
            first_line = next(
                (line.strip() for line in normalized.splitlines() if line.strip()), ""
            )
            if first_line != warning:
                raise CorpusIntegrityError(f"missing first-line synthetic warning: {relative}")

            document_id = Path(relative).stem
            if document_id in seen_documents:
                raise CorpusIntegrityError(f"duplicate document id: {document_id}")
            seen_documents.add(document_id)
            documents[document_id] = normalized

            lines = normalized.splitlines(keepends=True)
            h2_indices = [
                index for index, line in enumerate(lines) if line.startswith(_H2_PREFIX)
            ]
            chunks: list[str] = []
            if not h2_indices:
                chunks = [normalized]
            else:
                chunks.append("".join(lines[: h2_indices[0]]))
                for position, start in enumerate(h2_indices):
                    end = (
                        h2_indices[position + 1]
                        if position + 1 < len(h2_indices)
                        else len(lines)
                    )
                    chunks.append("".join(lines[start:end]))

            for index, chunk in enumerate(chunks):
                canonical = chunk.strip("\n")
                if not canonical.strip():
                    continue
                if index == 0:
                    heading = _heading_for(canonical, document_id)
                else:
                    first = canonical.splitlines()[0]
                    heading = first[len(_H2_PREFIX) :].strip() if first.startswith(_H2_PREFIX) else document_id
                sections.append(
                    Section(
                        evidence_id=f"{document_id}#s{index}",
                        document_id=document_id,
                        heading=heading,
                        text=canonical,
                        content_hash=sha256_bytes(canonical.encode("utf-8")),
                        synthetic_warning=True,
                    )
                )

        return cls(
            root=root,
            manifest=manifest,
            sections=sections,
            documents=documents,
            license_sha256=license_sha,
        )

    # ------------------------------------------------------------------
    # Hashes and accessors
    # ------------------------------------------------------------------

    @property
    def manifest_hash(self) -> str:
        return sha256_canonical(self.manifest)

    @property
    def document_ids(self) -> list[str]:
        return list(self.documents)

    @property
    def evidence_ids(self) -> list[str]:
        return [section.evidence_id for section in self.sections]

    def section(self, evidence_id: str) -> Section | ToolError:
        found = self.sections_by_id.get(evidence_id)
        if found is None:
            return ToolError(
                error="unknown_section_id",
                detail=f"No section with id {evidence_id!r}.",
                available_section_ids=self.evidence_ids,
            )
        return found

    def get_section(self, evidence_id: str) -> Section:
        found = self.sections_by_id.get(evidence_id)
        if found is None:
            raise KeyError(evidence_id)
        return found

    # ------------------------------------------------------------------
    # Retrieval
    # ------------------------------------------------------------------

    def _idf(self, token: str) -> float:
        return math.log((self._document_count + 1) / (self._df.get(token, 0) + 1)) + 1.0

    def search(self, query: str, top_k: int = 5) -> list[SearchResult]:
        query_tokens = list(dict.fromkeys(tokenize(query)))
        if not query_tokens:
            return []

        scored: list[tuple[float, Section, list[str]]] = []
        for section in self.sections:
            body = self._section_tokens[section.evidence_id]
            heading = self._heading_tokens[section.evidence_id]
            doc_tokens = self._document_tokens.get(section.document_id, set())
            score = 0.0
            matched: list[str] = []
            for token in query_tokens:
                idf = self._idf(token)
                contributed = False
                if token in body:
                    score += idf * (1.0 + 0.5 * (body[token] - 1))
                    contributed = True
                if token in heading:
                    score += idf * 0.75
                    contributed = True
                elif token in doc_tokens:
                    score += idf * 0.25
                    contributed = True
                if contributed:
                    matched.append(token)
            if score > 0:
                scored.append((round(score, 6), section, sorted(matched)))

        scored.sort(key=lambda item: (-item[0], item[1].evidence_id))
        results: list[SearchResult] = []
        for score, section, matched in scored[:top_k]:
            results.append(
                SearchResult(
                    evidence_id=section.evidence_id,
                    document_id=section.document_id,
                    heading=section.heading,
                    snippet=_snippet(section.text),
                    score=score,
                    matched_terms=matched,
                    synthetic_warning=section.synthetic_warning,
                )
            )
        return results

    def search_manual(self, query: str) -> list[SearchResult]:
        return self.search(query)

    def read_section(self, section_id: str) -> Section | ToolError:
        return self.section(section_id)

    def section_texts(self) -> dict[str, str]:
        return {section.evidence_id: section.text for section in self.sections}
