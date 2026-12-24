# Provider configuration

## Brave Search API

Set `BRAVE_API_KEY` in the launching process. Console Finder calls the official [`GET /res/v1/web/search` endpoint](https://api-dashboard.search.brave.com/api-reference/web/search/get) with `X-Subscription-Token`, uses the documented page offset, validates the JSON envelope, and maps returned public result links and snippets. Configure account, plan and rate limits with Brave. If the key is absent or rejected, the provider is reported as unavailable or access restricted.

## X API v2

Set `X_BEARER_TOKEN` for an app authorized to read recent search. The connector calls the official [recent post search endpoint](https://docs.x.com/x-api/posts/search-posts-recent) and follows `next_token` pagination. Recent search covers the last seven days; full-archive access is separate. A missing token reports `NOT_CONFIGURED`; an authorization or tier denial reports `ACCESS_RESTRICTED`. The connector does not search full archive.

## Meta Content Library

Meta Content Library and API access requires eligible research approval and a controlled research environment, such as the Meta Secure Research Environment. See [Meta's access overview](https://developers.facebook.com/documentation/meta-content-library) and [access requirements](https://developers.facebook.com/documentation/meta-content-library/get-access). The adapter currently reports `ACCESS_RESTRICTED` and does not scrape Facebook or Instagram. Implementing an approved transport requires credentials and environment details supplied by the approved program.

## TikTok Research API

TikTok Research API access is subject to eligibility and approval. See [TikTok's Research API eligibility](https://developers.tiktok.com/products/research-api/) and [official API guide](https://developers.tiktok.com/docs/en/research-api-get-started). The adapter reports `ACCESS_RESTRICTED`; it does not automate login or use undocumented endpoints. Implementing an approved transport requires the official approved credentials and endpoint details.

## Generic public search and demo

Brave is the initial public search integration. The provider interface allows additional authorized search APIs. Demo mode is explicit (`cf search ... --demo`) and uses synthetic records only. It is not evidence and is marked `DEMO` in persistence and exports.

## Environment variables

| Variable | Purpose |
| --- | --- |
| `BRAVE_API_KEY` | Brave Search API key |
| `X_BEARER_TOKEN` | X API v2 bearer token |
| `CF_API_TOKEN` | Optional override for local API token |
| `CF_DATA_DIR` | Console Finder data and exports directory |
| `CF_DATABASE_URL` | SQLAlchemy database URL |
| `CF_REQUEST_TIMEOUT` | Provider timeout in seconds |
| `CF_MAX_CONCURRENCY` | Maximum concurrent provider tasks |
