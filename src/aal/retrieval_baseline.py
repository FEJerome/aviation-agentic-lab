"""Retrieval-only baseline scan for the M2 case set.

Runs every case question through the transparent lexical retriever with zero
model calls and records the expected retrieval_failure distribution before any
agent run: which questions cannot reach their required document at all. This
separates retrieval failure from agent behavior in advance (evaluation
protocol: a retrieval miss on a cross-language case is recorded as
retrieval_failure, never as a behavior error).
"""

from __future__ import annotations

from typing import Any

from .cases import ANCHOR_DEFAULTS
from .contracts import CaseDefinition
from .tools import CorpusIndex

TOP_K = 5
BASELINE_VERSION = "m2-retrieval-baseline-v1"


def scan_case(corpus: CorpusIndex, case: CaseDefinition) -> dict[str, Any]:
    results = corpus.search(case.question, top_k=TOP_K)
    retrieved_docs = sorted({item.document_id for item in results})
    required_stems = [name.removesuffix(".md") for name in case.required_docs]
    required_hits = [stem for stem in required_stems if stem in retrieved_docs]
    anchor = case.slice is None
    return {
        "case_id": case.case_id,
        "slice": case.slice or (ANCHOR_DEFAULTS["slice"] if anchor else None),
        "language": case.language
        or (ANCHOR_DEFAULTS["language"] if anchor else None),
        "question": case.question,
        "hit_count": len(results),
        "retrieved_documents": retrieved_docs,
        "required_docs": case.required_docs,
        "required_doc_hit": (
            None if not required_stems else len(required_hits) == len(required_stems)
        ),
        "results": [
            {
                "evidence_id": item.evidence_id,
                "document_id": item.document_id,
                "heading": item.heading,
                "score": item.score,
                "matched_terms": item.matched_terms,
            }
            for item in results
        ],
    }


def scan_case_set(
    corpus: CorpusIndex, cases: dict[str, CaseDefinition]
) -> dict[str, Any]:
    rows = [scan_case(corpus, cases[case_id]) for case_id in sorted(cases)]
    return {
        "baseline_version": BASELINE_VERSION,
        "top_k": TOP_K,
        "case_count": len(rows),
        "rows": rows,
        "distribution": _distribution(rows),
    }


def _distribution(rows: list[dict[str, Any]]) -> dict[str, Any]:
    by_slice: dict[str, dict[str, int]] = {}
    by_language: dict[str, dict[str, int]] = {}
    expected_retrieval_failures: list[str] = []
    for row in rows:
        slice_stats = by_slice.setdefault(
            str(row["slice"]), {"cases": 0, "zero_hit": 0, "required_doc_miss": 0}
        )
        slice_stats["cases"] += 1
        if row["hit_count"] == 0:
            slice_stats["zero_hit"] += 1
        if row["required_doc_hit"] is False:
            slice_stats["required_doc_miss"] += 1
            expected_retrieval_failures.append(row["case_id"])
        language_stats = by_language.setdefault(
            str(row["language"]), {"cases": 0, "zero_hit": 0}
        )
        language_stats["cases"] += 1
        if row["hit_count"] == 0:
            language_stats["zero_hit"] += 1
    return {
        "by_slice": by_slice,
        "by_language": by_language,
        "expected_retrieval_failures": sorted(expected_retrieval_failures),
    }


def markdown_table(scan: dict[str, Any]) -> str:
    lines = [
        "| Case | Slice | Lang | Hits | Required doc hit | Top section |",
        "|---|---|---|---|---|---|",
    ]
    for row in scan["rows"]:
        top = row["results"][0]["evidence_id"] if row["results"] else "—"
        required = row["required_doc_hit"]
        required_cell = {True: "yes", False: "MISS", None: "n/a"}[required]
        lines.append(
            f"| {row['case_id']} | {row['slice']} | {row['language']} "
            f"| {row['hit_count']} | {required_cell} | {top} |"
        )
    return "\n".join(lines)
