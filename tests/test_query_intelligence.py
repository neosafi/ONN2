from console_finder.query_intelligence import (
    build_platform_queries,
    classify_query,
    create_search_plan,
    generate_hashtag_variations,
    generate_username_variations,
    normalize_query,
    validate_query,
)
from console_finder.schemas import SearchRequest


def test_normalize_and_classify_queries() -> None:
    assert normalize_query("  @Neo   Safi ") == "@neo safi"
    assert classify_query("@neosafi") == "account"
    assert classify_query("#football") == "hashtag"
    assert classify_query('"football predictions"') == "post"
    assert classify_query("Ada Lovelace") == "account"
    assert classify_query("football predictions") == "keyword"
    assert classify_query("https://www.instagram.com/example/") == "account"


def test_generate_username_and_hashtag_variations() -> None:
    variants = generate_username_variations("Alice Smith")
    assert "Alice Smith" in variants
    assert "alicesmith" in variants
    assert "alice.smith" in variants
    assert "alice_smith" in variants
    assert "alice-smith" in variants
    assert generate_hashtag_variations("#Foot Ball") == ["#FootBall", "#football"]


def test_platform_query_plan_is_scoped_and_explained() -> None:
    request = SearchRequest(query="#football", platforms=["x", "web"])
    plan = create_search_plan(request, ["x_api_v2", "brave"])
    assert set(plan.platform_queries) == {"x", "web"}
    assert plan.platform_queries["x"] == ["#football -is:retweet"]
    assert plan.platform_queries["web"] == ['"#football"']
    assert plan.providers == ["x_api_v2", "brave"]
    assert plan.limitations
    assert set(build_platform_queries("test", platforms=["x"])) == {"x"}


def test_exact_match_builds_quoted_provider_queries() -> None:
    request = SearchRequest(query="football predictions", platforms=["x", "web"], exact_match=True)
    plan = create_search_plan(request)
    assert plan.platform_queries["x"] == ['"football predictions" -is:retweet']
    assert plan.platform_queries["web"] == ['"football predictions"']


def test_invalid_query_is_rejected() -> None:
    try:
        validate_query("bad\x00query")
    except ValueError as exc:
        assert "control characters" in str(exc)
    else:
        raise AssertionError("control characters should be rejected")
