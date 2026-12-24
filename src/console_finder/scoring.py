"""Result normalization, relevance scoring, canonical URLs and deduplication."""

from __future__ import annotations

import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import HttpUrl, TypeAdapter

from console_finder.schemas import SearchRequest, SearchResult

_TRACKING_KEYS = {"fbclid", "gclid", "ref", "source"}
_HTTP_URL_ADAPTER: TypeAdapter[HttpUrl] = TypeAdapter(HttpUrl)


def to_http_url(value: str | None) -> HttpUrl | None:
    return _HTTP_URL_ADAPTER.validate_python(value) if value else None


def canonicalize_url(value: str | None) -> str | None:
    if not value:
        return None
    try:
        parsed = urlsplit(value.strip())
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            return None
        host = parsed.hostname.casefold().removeprefix("www.")
        port = f":{parsed.port}" if parsed.port and parsed.port not in {80, 443} else ""
        query = urlencode(
            [
                (k, v)
                for k, v in parse_qsl(parsed.query, keep_blank_values=True)
                if not k.casefold().startswith("utm_") and k.casefold() not in _TRACKING_KEYS
            ]
        )
        return urlunsplit(
            (parsed.scheme.casefold(), host + port, parsed.path.rstrip("/") or "/", query, "")
        )
    except (ValueError, UnicodeError):
        return None


def relevance_score(
    request: SearchRequest,
    *,
    username: str | None,
    title: str | None,
    content: str | None,
    result_type: str,
) -> tuple[float, str, str]:
    needle = request.query.strip().lstrip("@#").strip('"').casefold()
    normalized_needle = re.sub(r"[^a-z0-9]+", "", needle)
    text = " ".join(v or "" for v in (username, title, content)).casefold()
    normalized_text = re.sub(r"[^a-z0-9]+", "", text)
    if needle and username and username.casefold().lstrip("@") == needle:
        return (
            1.0,
            "exact_username",
            "Username exactly matches the normalized query. This is relevance evidence, "
            "not identity confirmation.",
        )
    if result_type == "hashtag" and needle and ("#" + needle) in text:
        return 0.82, "hashtag_match", "The requested hashtag appears in public text."
    if needle and needle in text:
        return 0.9, "exact_text", "The query appears in the public title, username, or snippet."
    if normalized_needle and normalized_needle in normalized_text:
        return (
            0.72,
            "normalized_spelling",
            "A punctuation-insensitive spelling match appears in public text.",
        )
    return (
        0.35,
        "related_text",
        "Returned by the provider for this query; no exact text match was detected.",
    )


def deduplicate(results: list[SearchResult]) -> list[SearchResult]:
    selected: dict[str, SearchResult] = {}
    for result in results:
        url = canonicalize_url(str(result.canonical_url) if result.canonical_url else None)
        key = (url or "").casefold() or (
            f"{result.platform}:{result.external_id or (result.username or '')}:"
            f"{(result.title or '')[:80]}"
        ).casefold()
        if not key:
            key = str(result.id)
        existing = selected.get(key)
        if existing is None or result.relevance_score > existing.relevance_score:
            selected[key] = result
    return sorted(selected.values(), key=lambda item: (-item.relevance_score, item.collected_at))
