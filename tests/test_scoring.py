from console_finder.schemas import SearchRequest, SearchResult
from console_finder.scoring import canonicalize_url, deduplicate, relevance_score


def test_canonical_url_removes_tracking_and_fragment() -> None:
    assert (
        canonicalize_url("https://www.example.com/a/?utm_source=x&keep=1#section")
        == "https://example.com/a?keep=1"
    )
    assert canonicalize_url("javascript:alert(1)") is None


def test_relevance_is_explained_and_not_identity_confidence() -> None:
    score, match, explanation = relevance_score(
        SearchRequest(query="@alice"),
        username="alice",
        title=None,
        content=None,
        result_type="account",
    )
    assert score == 1.0
    assert match == "exact_username"
    assert "not identity confirmation" in explanation


def test_hashtag_has_its_own_match_category() -> None:
    score, match, _ = relevance_score(
        SearchRequest(query="#football"),
        username=None,
        title=None,
        content="A public #football post",
        result_type="hashtag",
    )
    assert score == 0.82
    assert match == "hashtag_match"


def test_dedup_keeps_highest_scoring_canonical_url() -> None:
    low = SearchResult(
        platform="web",
        result_type="webpage",
        canonical_url="https://www.example.com/page?utm_source=x",
        match_type="related",
        relevance_score=0.35,
        evidence_explanation="related",
        provider="brave",
    )
    high = SearchResult(
        platform="x",
        result_type="post",
        canonical_url="https://example.com/page",
        match_type="exact",
        relevance_score=0.9,
        evidence_explanation="exact",
        provider="x_api_v2",
    )
    result = deduplicate([low, high])
    assert len(result) == 1
    assert result[0].provider == "x_api_v2"
