"""Brave Search API connector; makes no request when unconfigured."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any, cast
from urllib.parse import urlsplit

import httpx

from console_finder.config import Settings
from console_finder.providers.base import SearchProvider
from console_finder.schemas import (
    Platform,
    ProviderSearchResponse,
    ProviderState,
    ProviderStatus,
    ResultType,
    SearchPlan,
    SearchRequest,
    SearchResult,
)
from console_finder.scoring import canonicalize_url, relevance_score, to_http_url

_SOCIAL_DOMAINS = {
    "facebook.com": "facebook",
    "instagram.com": "instagram",
    "tiktok.com": "tiktok",
    "x.com": "x",
    "twitter.com": "x",
}


class BraveSearchProvider(SearchProvider):
    name = "brave"
    capabilities = ("web_search", "accounts", "posts", "hashtags")
    platforms = ("web",)

    def __init__(self, settings: Settings, client: httpx.AsyncClient | None = None) -> None:
        self.settings = settings
        self.client = client or httpx.AsyncClient(
            timeout=settings.request_timeout, follow_redirects=False
        )

    async def health_check(self) -> ProviderStatus:
        status: ProviderState = "READY" if self.settings.brave_api_key else "NOT_CONFIGURED"
        return ProviderStatus(
            name=self.name,
            status=status,
            capabilities=list(self.capabilities),
            message=None if status == "READY" else "Set BRAVE_API_KEY to enable Brave Search.",
        )

    async def search(self, request: SearchRequest, plan: SearchPlan) -> ProviderSearchResponse:
        if not self.settings.brave_api_key:
            return ProviderSearchResponse(
                provider=self.name,
                status="NOT_CONFIGURED",
                message="Set BRAVE_API_KEY to enable Brave Search.",
            )
        queries = plan.platform_queries.get("web", [request.query])
        query = queries[0] if queries else request.query
        if request.language:
            query = f"{query} lang:{request.language}"
        page_size = min(request.limit, 20)
        params: dict[str, Any] = {"q": query, "count": page_size, "offset": 0}
        if request.published_after:
            params["freshness"] = (
                "pm" if (datetime.now(UTC) - request.published_after).days <= 30 else "py"
            )
        results: list[SearchResult] = []
        pages = min(10, (request.limit + page_size - 1) // page_size)
        for offset in range(pages):
            params["offset"] = offset
            payload, error = await self._request_page(params)
            if error:
                error.results = results
                return error
            assert payload is not None
            items = payload.get("web", {}).get("results", [])
            results.extend(
                self._normalize(item, request) for item in items if isinstance(item, dict)
            )
            if len(items) < page_size or len(results) >= request.limit:
                break
        return ProviderSearchResponse(
            provider=self.name, status="OK", results=results[: request.limit]
        )

    async def _request_page(
        self, params: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, ProviderSearchResponse | None]:
        response: httpx.Response | None = None
        for attempt in range(3):
            try:
                response = await self.client.get(
                    "https://api.search.brave.com/res/v1/web/search",
                    params=params,
                    headers={
                        "X-Subscription-Token": self.settings.brave_api_key or "",
                        "Accept": "application/json",
                    },
                )
                if response.status_code not in {429, 500, 502, 503, 504} or attempt == 2:
                    break
            except httpx.TimeoutException:
                if attempt == 2:
                    return None, ProviderSearchResponse(
                        provider=self.name,
                        status="ERROR",
                        message="Brave request timed out after retries.",
                    )
            except httpx.HTTPError as exc:
                return None, ProviderSearchResponse(
                    provider=self.name,
                    status="ERROR",
                    message=f"Brave transport error: {type(exc).__name__}.",
                )
            await asyncio.sleep(0.25 * 2**attempt)
        assert response is not None
        if response.status_code in {401, 403}:
            return None, ProviderSearchResponse(
                provider=self.name,
                status="ACCESS_RESTRICTED",
                message=f"Brave rejected the configured credentials (HTTP {response.status_code}).",
            )
        if response.is_error:
            return None, ProviderSearchResponse(
                provider=self.name,
                status="ERROR",
                message=f"Brave returned HTTP {response.status_code}.",
            )
        try:
            return response.json(), None
        except ValueError:
            return None, ProviderSearchResponse(
                provider=self.name, status="ERROR", message="Brave returned invalid JSON."
            )

    def _normalize(self, item: dict[str, Any], request: SearchRequest) -> SearchResult:
        url = canonicalize_url(str(item.get("url", "")))
        host = (urlsplit(url).hostname or "").casefold() if url else ""
        platform = next(
            (
                value
                for domain, value in _SOCIAL_DOMAINS.items()
                if host == domain or host.endswith("." + domain)
            ),
            "web",
        )
        title = _clean(item.get("title"))
        content = _clean(item.get("description"))
        result_type = (
            "account"
            if request.search_type == "account"
            else "hashtag"
            if request.search_type == "hashtag"
            else "post"
            if platform != "web"
            else "webpage"
        )
        username = None
        if platform != "web" and url:
            parts = urlsplit(url).path.strip("/").split("/")
            if parts:
                username = parts[0].removeprefix("@")
        score, match, explanation = relevance_score(
            request, username=username, title=title, content=content, result_type=result_type
        )
        return SearchResult(
            platform=cast(Platform, platform),
            result_type=cast(ResultType, result_type),
            username=username,
            title=title,
            content=content,
            canonical_url=to_http_url(url),
            external_id=str(item.get("id")) if item.get("id") else None,
            match_type=match,
            relevance_score=score,
            evidence_explanation=explanation,
            provider=self.name,
            provider_metadata={"provider": self.name},
        )

    async def close(self) -> None:
        await self.client.aclose()


def _clean(value: object) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None
