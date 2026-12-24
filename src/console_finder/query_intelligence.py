"""Deterministic query classification and provider query construction."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from urllib.parse import urlparse

from console_finder.schemas import SearchPlan, SearchRequest

_SPACE = re.compile(r"\s+")
_USERNAME = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_PLATFORMS = ("facebook", "instagram", "tiktok", "x", "web")
_PROFILE_HOSTS = {
    "facebook.com": "facebook",
    "instagram.com": "instagram",
    "tiktok.com": "tiktok",
    "x.com": "x",
    "twitter.com": "x",
}


@dataclass(frozen=True, slots=True)
class QueryStrategy:
    username_separators: tuple[str, ...] = (".", "_", "-")
    include_case_variants: bool = True
    max_variations: int = 12
    split_compact_handles: bool = True
    web_site_operators: bool = True


def normalize_query(query: str) -> str:
    """Normalize whitespace and casing while retaining a leading @ or # marker."""
    compact = _SPACE.sub(" ", query.strip())
    if compact[:1] in {"@", "#"}:
        return compact[0] + compact[1:].casefold()
    return compact.casefold()


def validate_query(query: str) -> str:
    value = query.strip()
    if not value or len(value) > 500:
        raise ValueError("query must contain 1 to 500 characters")
    if any(ord(char) < 32 and char not in "\t\n\r" for char in value):
        raise ValueError("query contains control characters")
    return _SPACE.sub(" ", value)


def classify_query(query: str) -> str:
    value = validate_query(query)
    if value.startswith("#"):
        return "hashtag"
    if value.startswith("@"):
        return "account"
    parsed = urlparse(value)
    if parsed.scheme in {"http", "https"} and parsed.hostname:
        host = parsed.hostname.casefold().removeprefix("www.")
        if any(host == domain or host.endswith("." + domain) for domain in _PROFILE_HOSTS):
            return "account"
        return "keyword"
    if len(value) >= 2 and value[0] == value[-1] == '"':
        return "post"
    if len(value.split()) >= 2 and all(part[:1].isupper() for part in value.split() if part):
        return "account"
    return "keyword"


def _username_seed(query: str) -> str:
    value = query.strip().lstrip("@").strip()
    parsed = urlparse(value)
    if parsed.hostname:
        value = parsed.path.strip("/").split("/")[0]
    return value


def generate_username_variations(query: str, strategy: QueryStrategy | None = None) -> list[str]:
    strategy = strategy or QueryStrategy()
    seed = _username_seed(query)
    compact = re.sub(r"[\s._-]+", "", seed).casefold()
    if not compact or not _USERNAME.fullmatch(compact):
        return [seed] if seed else []
    candidates = [seed, seed.casefold(), compact]
    words = [w.casefold() for w in re.split(r"[\s._-]+", seed) if w]
    if strategy.split_compact_handles and len(words) == 1 and len(compact) >= 6:
        middle = len(compact) // 2
        words = [compact[:middle], compact[middle:]]
    candidates.extend(
        "".join(words[:i] + [sep] + words[i:])
        for sep in strategy.username_separators
        for i in range(1, len(words))
    )
    if len(words) > 1:
        candidates.extend(sep.join(words) for sep in strategy.username_separators)
    if strategy.include_case_variants:
        candidates.extend([seed.lower(), seed.upper(), seed[:1].upper() + seed[1:].lower()])
    unique: list[str] = []
    seen: set[str] = set()
    for item in candidates:
        if item and item not in seen:
            seen.add(item)
            unique.append(item)
        if len(unique) >= strategy.max_variations:
            break
    return unique


def generate_hashtag_variations(query: str) -> list[str]:
    seed = query.strip().lstrip("#").strip()
    if not seed:
        return []
    compact = re.sub(r"\s+", "", seed)
    candidates = ["#" + compact, "#" + compact.casefold()]
    return list(dict.fromkeys(candidates))


def generate_search_queries(
    query: str, search_type: str = "auto", strategy: QueryStrategy | None = None
) -> list[str]:
    inferred = classify_query(query) if search_type == "auto" else search_type
    if inferred == "account":
        values = generate_username_variations(query, strategy)
        return ["@" + value.lstrip("@") for value in values]
    if inferred == "hashtag":
        return generate_hashtag_variations(query)
    seed = query.strip().strip('"')
    return [seed] if seed else []


def build_platform_queries(
    query: str,
    search_type: str = "auto",
    platforms: Sequence[str] | None = None,
    strategy: QueryStrategy | None = None,
    exact_match: bool = False,
) -> dict[str, list[str]]:
    inferred = classify_query(query) if search_type == "auto" else search_type
    selected = (
        _PLATFORMS
        if not platforms or "all" in platforms
        else tuple(p for p in platforms if p in _PLATFORMS)
    )
    variations = generate_search_queries(query, inferred, strategy)
    output: dict[str, list[str]] = {}
    for platform in selected:
        platform_queries = []
        for value in variations:
            if exact_match and inferred in {"post", "keyword", "mention"}:
                value = f'"{value.strip(chr(34))}"'
            if platform == "web" and inferred == "account":
                handle = value.lstrip("@")
                site = {
                    "instagram": "instagram.com",
                    "facebook": "facebook.com",
                    "tiktok": "tiktok.com",
                    "x": "x.com",
                }
                if strategy is None or strategy.web_site_operators:
                    platform_queries.append(f'site:{site["instagram"]} "{handle}"')
                    platform_queries.append(f'site:{site["facebook"]} "{handle}"')
                    platform_queries.append(f'site:{site["tiktok"]} "{handle}"')
                    platform_queries.append(f'site:{site["x"]} "{handle}"')
                else:
                    platform_queries.append(handle)
                break
            if platform == "x" and inferred in {"post", "keyword", "mention", "hashtag"}:
                platform_queries.append(f"{value} -is:retweet")
            elif platform == "web" and inferred == "hashtag":
                platform_queries.append(f'"{value}"')
            else:
                platform_queries.append(value)
        output[platform] = list(dict.fromkeys(platform_queries))
    return output


def create_search_plan(
    request: SearchRequest,
    available_providers: list[str] | None = None,
    strategy: QueryStrategy | None = None,
) -> SearchPlan:
    query = validate_query(request.query)
    inferred = (
        classify_query(query) if request.search_type in {"auto", "all"} else request.search_type
    )
    variations = generate_search_queries(query, inferred, strategy)
    platform_queries = build_platform_queries(
        query, inferred, request.platforms, strategy, request.exact_match
    )
    providers = available_providers or []
    limitations = [
        "Search covers only configured, authorized providers and publicly indexed material."
    ]
    if any(
        platform in request.platforms or "all" in request.platforms
        for platform in ("facebook", "instagram", "tiktok")
    ):
        limitations.append(
            "Platform-restricted sources may require approved research access "
            "and can be unavailable."
        )
    return SearchPlan(
        query=query,
        normalized_query=normalize_query(query),
        inferred_type=inferred,
        variations=variations,
        platform_queries=platform_queries,
        providers=providers,
        limitations=limitations,
    )
