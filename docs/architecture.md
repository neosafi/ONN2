# Architecture

```text
Typer CLI / React dashboard
          │
          ▼
     FastAPI API
          │
          ▼
 Search and investigation services
          │
          ├─ deterministic query intelligence
          ├─ bounded async provider registry
          ├─ normalization, scoring and deduplication
          └─ SQLAlchemy persistence
                 │
                 └─ SQLite (PostgreSQL-compatible model layer)
```

## Search flow

The request is validated and classified, then a plan is generated from a configurable `QueryStrategy`. Only providers matching selected platforms execute. Calls run concurrently under a semaphore and individual timeout. Each provider returns a structured state (`OK`, `NOT_CONFIGURED`, `ACCESS_RESTRICTED`, `UNSUPPORTED`, or `ERROR`). Normalized results are canonicalized, scored, deduplicated, and stored with provider metadata. One failed provider does not cancel another provider.

Score explanations describe query relevance only. They do not represent identity confidence. Username variations are candidate queries and are not treated as the same account.

## Persistence

The database stores investigations, search jobs, providers, results, evidence, and audit rows. UUID strings are primary keys; timestamps are UTC-aware in the application; JSON columns keep filters and provider metadata. Result uniqueness is scoped by job, provider, and external ID. Foreign-key cascade rules support deletion.

## API

The versioned API is protected by a local bearer token and expected to bind only to `127.0.0.1`. The CLI remains usable without starting the API. FastAPI publishes OpenAPI and Swagger UI at `/docs` after the token dependency is satisfied for protected API routes.

## Providers

- Brave Search: official web search API.
- X API v2: official recent post search endpoint, bearer token, pagination token support.
- Meta Content Library: access-restricted adapter for the approved research environment.
- TikTok Research API: access-restricted adapter for eligible, approved researchers.
- Demo: opt-in synthetic result, marked `DEMO`, and never used in a live search.

No connector attempts to bypass authentication, private-account controls, rate limits, CAPTCHA, or undocumented endpoints.
