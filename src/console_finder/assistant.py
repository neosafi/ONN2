"""Deterministic natural-language search planning."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from typing import cast

from console_finder.query_intelligence import create_search_plan
from console_finder.schemas import SearchPlan, SearchRequest, SearchType


def plan_instruction(
    instruction: str, available_providers: list[str]
) -> tuple[SearchRequest, SearchPlan, list[str]]:
    text = " ".join(instruction.strip().split())
    if not text or len(text) > 1000:
        raise ValueError("instruction must contain 1 to 1000 characters")
    normalized = text.casefold()
    search_type = (
        "hashtag"
        if "hashtag" in normalized or re.search(r"#[\w]+", text)
        else "account"
        if "account" in normalized or "profile" in normalized
        else "mention"
        if "mention" in normalized or "mentioning" in normalized
        else "post"
        if "post" in normalized
        else "keyword"
    )
    query = text
    for phrase in (
        "find public posts mentioning",
        "find public posts about",
        "find posts mentioning",
        "search for",
        "find",
        "look for",
    ):
        if normalized.startswith(phrase):
            query = text[len(phrase) :].strip(" .")
            break
    date_after = None
    if re.search(r"past (?:the )?seven days|last week", normalized):
        date_after = datetime.now(UTC) - timedelta(days=7)
        query = re.sub(
            r"\s+(?:during|in) the (?:past|last) (?:seven days|week)\.?$", "", query, flags=re.I
        ).strip()
    query = re.sub(
        r"\s+across all(?: available)? platforms\.?$", "", query, flags=re.IGNORECASE
    ).strip()
    platforms = ["all"]
    mentioned = [
        name
        for name in ("facebook", "instagram", "tiktok", "x", "web")
        if re.search(rf"\b{name}\b", normalized)
    ]
    if mentioned:
        platforms = mentioned
    request = SearchRequest(
        query=query or text,
        search_type=cast(SearchType, search_type),
        platforms=platforms,
        published_after=date_after,
    )
    plan = create_search_plan(request, available_providers)
    limitations = list(plan.limitations)
    if not available_providers:
        limitations.append("No live providers are available in the current configuration.")
    limitations.append("Review this plan and explicitly approve a search before running it.")
    return request, plan, limitations
