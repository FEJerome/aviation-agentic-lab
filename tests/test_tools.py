from __future__ import annotations

from aal.tools import CorpusIndex


def test_search_pwr40s_returns_oil_document(corpus: CorpusIndex) -> None:
    results = corpus.search_manual("PWR-40S")
    assert results
    assert len(results) <= 5
    assert results[0].document_id == "sample-engine-oil-check"
    assert all(result.document_id == "sample-engine-oil-check" for result in results)
    assert results[0].evidence_id == "sample-engine-oil-check#s1"
    assert "pwr-40s" in results[0].matched_terms
    assert [result.score for result in results] == sorted(
        [result.score for result in results], reverse=True
    )


def test_search_sky100_prefers_tire_document(corpus: CorpusIndex) -> None:
    results = corpus.search_manual("SKY-100 tire")
    assert results
    assert results[0].document_id == "sample-tire-inspection"


def test_search_english_oil_query(corpus: CorpusIndex) -> None:
    results = corpus.search_manual("oil replacement interval")
    assert results
    assert results[0].document_id == "sample-engine-oil-check"


def test_search_no_match_is_empty(corpus: CorpusIndex) -> None:
    assert corpus.search_manual("zzzzqqqq") == []


def test_search_cross_language_limitation_is_visible(corpus: CorpusIndex) -> None:
    # Chinese-only lexical queries do not match the English corpus in M1.
    assert corpus.search_manual("滑油更换周期") == []


def test_search_is_deterministic(corpus: CorpusIndex) -> None:
    first = corpus.search_manual("PWR-40S oil")
    second = corpus.search_manual("PWR-40S oil")
    assert [item.model_dump() for item in first] == [item.model_dump() for item in second]


def test_read_section_returns_full_text_and_hash(corpus: CorpusIndex) -> None:
    section = corpus.read_section("sample-engine-oil-check#s2")
    assert not hasattr(section, "error")
    assert section.evidence_id == "sample-engine-oil-check#s2"
    assert "6.0 US quarts" in section.text
    assert section.content_hash
    assert section.synthetic_warning is True


def test_read_section_unknown_id_is_structured_error(corpus: CorpusIndex) -> None:
    result = corpus.read_section("sample-engine-oil-check#s99")
    assert result.error == "unknown_section_id"
    assert "sample-engine-oil-check#s2" in result.available_section_ids
