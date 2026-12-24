"""Official access adapters for research programs with restricted onboarding."""

from __future__ import annotations

from console_finder.providers.base import SearchProvider
from console_finder.schemas import ProviderSearchResponse, ProviderStatus, SearchPlan, SearchRequest


class ResearchAccessAdapter(SearchProvider):
    """Honest adapter boundary; never scrapes or simulates a successful search."""

    platform = "unknown"
    access_note = "Official research access is required."

    async def health_check(self) -> ProviderStatus:
        return ProviderStatus(
            name=self.name,
            status="ACCESS_RESTRICTED",
            capabilities=list(self.capabilities),
            message=self.access_note,
        )

    async def search(self, request: SearchRequest, plan: SearchPlan) -> ProviderSearchResponse:
        return ProviderSearchResponse(
            provider=self.name, status="ACCESS_RESTRICTED", message=self.access_note
        )

    async def close(self) -> None:
        return None


class MetaContentLibraryAdapter(ResearchAccessAdapter):
    name = "meta_content_library"
    platform = "facebook_instagram"
    platforms = ("facebook", "instagram")
    capabilities = ("public_content", "research_access_required")
    access_note = (
        "Meta Content Library is available only through eligible, approved research access "
        "and its controlled environment. No scraping fallback is used."
    )


class TikTokResearchAdapter(ResearchAccessAdapter):
    name = "tiktok_research_api"
    platform = "tiktok"
    platforms = ("tiktok",)
    capabilities = ("public_research_data", "research_access_required")
    access_note = (
        "TikTok Research API requires eligibility and approval. No login automation "
        "or undocumented endpoint is used."
    )
