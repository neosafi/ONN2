"""Provider interface shared by authorized connectors."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import ClassVar

from console_finder.schemas import ProviderSearchResponse, ProviderStatus, SearchPlan, SearchRequest


class SearchProvider(ABC):
    name: ClassVar[str] = "provider"
    capabilities: ClassVar[tuple[str, ...]] = ()

    @abstractmethod
    async def health_check(self) -> ProviderStatus: ...

    async def search(self, request: SearchRequest, plan: SearchPlan) -> ProviderSearchResponse:
        kind = plan.inferred_type
        if kind == "account":
            return await self.search_accounts(request, plan)
        if kind == "hashtag":
            return await self.search_hashtags(request, plan)
        return await self.search_posts(request, plan)

    async def search_accounts(
        self, request: SearchRequest, plan: SearchPlan
    ) -> ProviderSearchResponse:
        return ProviderSearchResponse(
            provider=self.name,
            status="UNSUPPORTED",
            message="Account search is not supported by this provider.",
        )

    async def search_posts(
        self, request: SearchRequest, plan: SearchPlan
    ) -> ProviderSearchResponse:
        return ProviderSearchResponse(
            provider=self.name,
            status="UNSUPPORTED",
            message="Post search is not supported by this provider.",
        )

    async def search_hashtags(
        self, request: SearchRequest, plan: SearchPlan
    ) -> ProviderSearchResponse:
        return ProviderSearchResponse(
            provider=self.name,
            status="UNSUPPORTED",
            message="Hashtag search is not supported by this provider.",
        )

    @abstractmethod
    async def close(self) -> None: ...
