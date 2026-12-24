import asyncio
from datetime import UTC, datetime

import httpx

from console_finder.config import Settings
from console_finder.providers.brave import BraveSearchProvider
from console_finder.providers.restricted import MetaContentLibraryAdapter, TikTokResearchAdapter
from console_finder.providers.x_api import XApiProvider
from console_finder.query_intelligence import create_search_plan
from console_finder.schemas import SearchRequest


def settings(tmp_path, *, brave=None, x=None) -> Settings:
    return Settings(
        data_dir=tmp_path,
        database_url=f"sqlite:///{tmp_path / 'test.db'}",
        api_token="test-token",
        brave_api_key=brave,
        x_bearer_token=x,
    )


def test_provider_status_reports_missing_credentials(tmp_path) -> None:
    cfg = settings(tmp_path)
    brave = BraveSearchProvider(cfg)
    x = XApiProvider(cfg)
    assert asyncio.run(brave.health_check()).status == "NOT_CONFIGURED"
    assert asyncio.run(x.health_check()).status == "NOT_CONFIGURED"
    assert asyncio.run(MetaContentLibraryAdapter().health_check()).status == "ACCESS_RESTRICTED"
    assert asyncio.run(TikTokResearchAdapter().health_check()).status == "ACCESS_RESTRICTED"
    asyncio.run(brave.close())
    asyncio.run(x.close())


def test_brave_search_uses_authenticated_pagination(tmp_path) -> None:
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        offset = int(httpx.QueryParams(request.url.query).get("offset", "0"))
        if offset == 0:
            items = [
                {
                    "url": f"https://example.com/{index}",
                    "title": f"football {index}",
                    "description": "public listing",
                }
                for index in range(20)
            ]
        else:
            items = [
                {
                    "url": "https://example.com/20",
                    "title": "football 20",
                    "description": "public listing",
                }
            ]
        return httpx.Response(200, json={"web": {"results": items}})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    provider = BraveSearchProvider(settings(tmp_path, brave="secret"), client)
    request = SearchRequest(query="football", platforms=["web"], limit=25)
    plan = create_search_plan(request, [provider.name])
    response = asyncio.run(provider.search(request, plan))
    assert response.status == "OK"
    assert len(response.results) == 21
    assert len(calls) == 2
    assert calls[0].headers["X-Subscription-Token"] == "secret"
    assert httpx.QueryParams(calls[1].url.query).get("offset") == "1"
    asyncio.run(provider.close())


def test_x_recent_search_uses_authorized_endpoint_and_pagination(tmp_path) -> None:
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        query = httpx.QueryParams(request.url.query)
        if query.get("pagination_token") == "next":
            return httpx.Response(
                200,
                json={
                    "data": [{"id": "2", "text": "football again", "author_id": "u2"}],
                    "includes": {"users": [{"id": "u2", "username": "bob"}]},
                },
            )
        return httpx.Response(
            200,
            json={
                "data": [{"id": "1", "text": "football match", "author_id": "u1"}],
                "includes": {"users": [{"id": "u1", "username": "alice"}]},
                "meta": {"next_token": "next"},
            },
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    provider = XApiProvider(settings(tmp_path, x="secret"), client)
    request = SearchRequest(query="football", platforms=["x"], limit=20)
    response = asyncio.run(provider.search(request, create_search_plan(request, [provider.name])))
    assert response.status == "OK"
    assert len(response.results) == 2
    assert response.results[0].username == "alice"
    assert len(calls) == 2
    assert calls[0].url.host == "api.x.com"
    assert calls[0].headers["Authorization"] == "Bearer secret"
    asyncio.run(provider.close())


def test_x_recent_search_rejects_unsupported_archive_range(tmp_path) -> None:
    provider = XApiProvider(
        settings(tmp_path, x="secret"),
        httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(500))),
    )
    request = SearchRequest(
        query="older posts",
        platforms=["x"],
        published_after=datetime(2020, 1, 1, tzinfo=UTC),
    )
    result = asyncio.run(provider.search(request, create_search_plan(request, [provider.name])))
    assert result.status == "UNSUPPORTED"
    assert "Full-archive" in result.message
    asyncio.run(provider.close())
