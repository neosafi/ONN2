"""Validated API and service data models."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator

SearchType = Literal["auto", "account", "post", "hashtag", "keyword", "mention", "all"]
ResultType = Literal["account", "post", "hashtag", "webpage"]
Platform = Literal["facebook", "instagram", "tiktok", "x", "web", "unknown"]
PlatformFilter = Literal["all", "facebook", "instagram", "tiktok", "x", "web"]
ProviderState = Literal["READY", "NOT_CONFIGURED", "ACCESS_RESTRICTED", "UNAVAILABLE", "ERROR"]


def utc_now() -> datetime:
    return datetime.now(UTC)


class SearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1, max_length=500)
    search_type: SearchType = "auto"
    platforms: list[str] = Field(default_factory=lambda: ["all"], max_length=6)
    limit: int = Field(default=25, ge=1, le=100)
    exact_match: bool = False
    language: str | None = Field(default=None, min_length=2, max_length=12)
    published_after: datetime | None = None
    investigation_id: UUID | None = None

    @field_validator("query")
    @classmethod
    def trim_query(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("query cannot be blank")
        return value

    @field_validator("platforms")
    @classmethod
    def validate_platforms(cls, values: list[str]) -> list[str]:
        if not values:
            raise ValueError("at least one platform is required")
        allowed = {"all", "facebook", "instagram", "tiktok", "x", "web"}
        unknown = set(values) - allowed
        if unknown:
            raise ValueError(f"unsupported platform(s): {', '.join(sorted(unknown))}")
        if "all" in values and len(values) > 1:
            raise ValueError("all cannot be combined with individual platforms")
        return list(dict.fromkeys(values))


class SearchPlan(BaseModel):
    query: str
    normalized_query: str
    inferred_type: str
    variations: list[str]
    platform_queries: dict[str, list[str]]
    providers: list[str]
    limitations: list[str] = Field(default_factory=list)


class ProviderStatus(BaseModel):
    name: str
    status: Literal["READY", "NOT_CONFIGURED", "ACCESS_RESTRICTED", "UNAVAILABLE", "ERROR"]
    capabilities: list[str]
    message: str | None = None
    checked_at: datetime = Field(default_factory=utc_now)


class SearchResult(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    platform: Platform
    result_type: ResultType
    username: str | None = None
    title: str | None = None
    content: str | None = None
    canonical_url: HttpUrl | None = None
    external_id: str | None = None
    published_at: datetime | None = None
    collected_at: datetime = Field(default_factory=utc_now)
    match_type: str
    relevance_score: float = Field(ge=0, le=1)
    evidence_explanation: str
    provider: str
    provider_metadata: dict[str, Any] = Field(default_factory=dict)
    source_status: str = "LIVE"


class AccountResult(SearchResult):
    result_type: Literal["account"] = "account"


class PostResult(SearchResult):
    result_type: Literal["post"] = "post"


class HashtagResult(SearchResult):
    result_type: Literal["hashtag"] = "hashtag"


class ProviderSearchResponse(BaseModel):
    provider: str
    status: Literal["OK", "NOT_CONFIGURED", "ACCESS_RESTRICTED", "UNSUPPORTED", "ERROR"]
    results: list[SearchResult] = Field(default_factory=list)
    message: str | None = None


class SearchJob(BaseModel):
    id: UUID
    query: str
    normalized_query: str
    search_type: str
    status: str
    started_at: datetime
    finished_at: datetime | None = None
    provider_statuses: list[ProviderStatus] = Field(default_factory=list)
    result_count: int = 0
    error_summary: str | None = None


class SearchOutcome(BaseModel):
    job: SearchJob
    plan: SearchPlan
    results: list[SearchResult]


class Investigation(BaseModel):
    id: UUID
    name: str
    description: str | None = None
    status: str
    created_at: datetime
    updated_at: datetime


class EvidenceRecord(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    investigation_id: UUID
    result_id: UUID
    evidence_type: str = "saved_result"
    source_url: HttpUrl | None = None
    captured_at: datetime = Field(default_factory=utc_now)
    integrity_hash: str | None = None
    notes: str | None = None


class ExportRequest(BaseModel):
    investigation_id: UUID | None = None
    search_job_id: UUID | None = None
    format: Literal["csv", "json", "pdf"]
    output_path: str | None = None
