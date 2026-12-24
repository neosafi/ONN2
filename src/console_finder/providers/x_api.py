"""Official X API v2 recent search connector."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from console_finder.config import Settings
from console_finder.providers.base import SearchProvider
from console_finder.schemas import (
    ProviderSearchResponse,
    ProviderState,
    ProviderStatus,
    SearchPlan,
    SearchRequest,
    SearchResult,
)
from console_finder.scoring import relevance_score, to_http_url


class XApiProvider(SearchProvider):
    name = "x_api_v2"
    capabilities = ("posts", "hashtags", "mentions", "recent_search")
    platforms = ("x",)

    def __init__(self, settings: Settings, client: httpx.AsyncClient | None = None) -> None:
        self.settings = settings
        self.client = client or httpx.AsyncClient(
            timeout=settings.request_timeout, follow_redirects=False
        )

    async def health_check(self) -> ProviderStatus:
        status: ProviderState = "READY" if self.settings.x_bearer_token else "NOT_CONFIGURED"
        return ProviderStatus(
            name=self.name,
            status=status,
            capabilities=list(self.capabilities),
            message=None
            if status == "READY"
            else (
                "Set X_BEARER_TOKEN. Search availability depends on the token's X API access tier."
            ),
        )

    async def search_accounts(
        self, request: SearchRequest, plan: SearchPlan
    ) -> ProviderSearchResponse:
        return ProviderSearchResponse(
            provider=self.name,
            status="UNSUPPORTED",
            message="The X API v2 recent search endpoint searches posts, not account directories.",
        )

    async def search_posts(
        self, request: SearchRequest, plan: SearchPlan
    ) -> ProviderSearchResponse:
        return await self._search(request, plan)

    async def search_hashtags(
        self, request: SearchRequest, plan: SearchPlan
    ) -> ProviderSearchResponse:
        return await self._search(request, plan)

    async def _search(self, request: SearchRequest, plan: SearchPlan) -> ProviderSearchResponse:
        token = self.settings.x_bearer_token
        if not token:
            return ProviderSearchResponse(
                provider=self.name,
                status="NOT_CONFIGURED",
                message="Set X_BEARER_TOKEN to enable X API v2.",
            )
        if request.published_after and request.published_after < datetime.now(UTC) - timedelta(
            days=7
        ):
            return ProviderSearchResponse(
                provider=self.name,
                status="UNSUPPORTED",
                message=(
                    "X recent search covers the last seven days. Full-archive search "
                    "requires separate X API access."
                ),
            )
        query = (plan.platform_queries.get("x") or [request.query])[0]
        params: dict[str, Any] = {
            "query": query,
            "max_results": min(max(10, request.limit), 100),
            "tweet.fields": "created_at,author_id,lang,public_metrics",
            "expansions": "author_id",
            "user.fields": "username",
        }
        if request.language:
            params["query"] = f"{query} lang:{request.language}"
        if request.published_after:
            params["start_time"] = (
                request.published_after.astimezone(UTC).isoformat().replace("+00:00", "Z")
            )
        results: list[SearchResult] = []
        for _page in range(5):
            payload, error = await self._request_page(params, token)
            if error:
                return error
            assert payload is not None
            users = {
                str(user.get("id")): str(user.get("username"))
                for user in payload.get("includes", {}).get("users", [])
                if isinstance(user, dict) and user.get("id") and user.get("username")
            }
            results.extend(
                self._normalize(item, request, users)
                for item in payload.get("data", [])
                if isinstance(item, dict)
            )
            next_token = payload.get("meta", {}).get("next_token")
            if not next_token or len(results) >= request.limit:
                break
            params["pagination_token"] = next_token
        return ProviderSearchResponse(
            provider=self.name, status="OK", results=results[: request.limit]
        )

    async def _request_page(
        self, params: dict[str, Any], token: str
    ) -> tuple[dict[str, Any] | None, ProviderSearchResponse | None]:
        response: httpx.Response | None = None
        for attempt in range(3):
            try:
                response = await self.client.get(
                    "https://api.x.com/2/tweets/search/recent",
                    params=params,
                    headers={"Authorization": f"Bearer {token}"},
                )
                if response.status_code not in {429, 500, 502, 503, 504} or attempt == 2:
                    break
            except httpx.TimeoutException:
                if attempt == 2:
                    return None, ProviderSearchResponse(
                        provider=self.name,
                        status="ERROR",
                        message="X API request timed out after retries.",
                    )
            except httpx.HTTPError as exc:
                return None, ProviderSearchResponse(
                    provider=self.name,
                    status="ERROR",
                    message=f"X API transport error: {type(exc).__name__}.",
                )
            await asyncio.sleep(0.25 * 2**attempt)
        assert response is not None
        if response.status_code in {401, 403}:
            return None, ProviderSearchResponse(
                provider=self.name,
                status="ACCESS_RESTRICTED",
                message=(
                    f"X API denied access (HTTP {response.status_code}); "
                    "verify token scope and access tier."
                ),
            )
        if response.is_error:
            return None, ProviderSearchResponse(
                provider=self.name,
                status="ERROR",
                message=f"X API returned HTTP {response.status_code}.",
            )
        try:
            return response.json(), None
        except ValueError:
            return None, ProviderSearchResponse(
                provider=self.name, status="ERROR", message="X API returned invalid JSON."
            )

    def _normalize(
        self, item: dict[str, Any], request: SearchRequest, users: dict[str, str]
    ) -> SearchResult:
        external_id = str(item.get("id", "")) or None
        text = _clean(item.get("text"))
        username = users.get(str(item.get("author_id"))) if item.get("author_id") else None
        score, match, explanation = relevance_score(
            request, username=username, title=None, content=text, result_type="post"
        )
        published = None
        if isinstance(item.get("created_at"), str):
            try:
                published = datetime.fromisoformat(item["created_at"].replace("Z", "+00:00"))
            except ValueError:
                published = None
        return SearchResult(
            platform="x",
            result_type="post",
            username=username,
            content=text,
            canonical_url=to_http_url(
                f"https://x.com/i/web/status/{external_id}" if external_id else None
            ),
            external_id=external_id,
            published_at=published,
            match_type=match,
            relevance_score=score,
            evidence_explanation=explanation,
            provider=self.name,
            provider_metadata={"language": item.get("lang")},
        )

    async def close(self) -> None:
        await self.client.aclose()


def _clean(value: object) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None
