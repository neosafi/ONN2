"""Clearly labeled synthetic data provider for offline demos."""

from __future__ import annotations

from typing import cast

from console_finder.providers.base import SearchProvider
from console_finder.schemas import (
    Platform,
    ProviderSearchResponse,
    ProviderStatus,
    ResultType,
    SearchPlan,
    SearchRequest,
    SearchResult,
)
from console_finder.scoring import to_http_url


class DemoProvider(SearchProvider):
    name = "demo_synthetic"
    capabilities = ("accounts", "posts", "hashtags", "synthetic_demo")

    async def health_check(self) -> ProviderStatus:
        return ProviderStatus(
            name=self.name,
            status="READY",
            capabilities=list(self.capabilities),
            message="Synthetic examples only; no external provider was searched.",
        )

    async def search(self, request: SearchRequest, plan: SearchPlan) -> ProviderSearchResponse:
        query = request.query.lstrip("@#").strip('"')
        result_type = (
            "account"
            if plan.inferred_type == "account"
            else "hashtag"
            if plan.inferred_type == "hashtag"
            else "post"
        )
        platform = (
            "x"
            if "x" in request.platforms or "all" in request.platforms
            else (request.platforms[0] if request.platforms[0] != "all" else "web")
        )
        if platform not in {"facebook", "instagram", "tiktok", "x", "web"}:
            platform = "web"
        title = f"Synthetic demo match for {query}"
        result = SearchResult(
            platform=cast(Platform, platform),
            result_type=cast(ResultType, result_type),
            username=query if result_type == "account" else None,
            title=title,
            content=(
                f"Synthetic example associated with the query '{query}'. "
                "This is not a live search result."
            ),
            canonical_url=to_http_url(f"https://demo.invalid/results/{query.replace(' ', '-')}"),
            external_id=f"demo:{plan.normalized_query}",
            match_type="demo_example",
            relevance_score=0.5,
            evidence_explanation=(
                "Synthetic demo example. It does not indicate that this result exists "
                "on the selected platform."
            ),
            provider=self.name,
            provider_metadata={"synthetic": True},
            source_status="DEMO",
        )
        return ProviderSearchResponse(provider=self.name, status="OK", results=[result])

    async def close(self) -> None:
        return None
