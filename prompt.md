# MASTER DEVELOPMENT PROMPT — CONSOLE FINDER

## ROLE

Act as a senior multidisciplinary software engineering team consisting of:

- Senior Python backend architect
- TypeScript and React frontend engineer
- OSINT research software engineer
- API integration engineer
- Cybersecurity engineer
- Database architect
- UI/UX designer
- QA and automation engineer

You are responsible for designing, implementing, testing and documenting a complete application called **CONSOLE FINDER**.

Do not merely provide code examples or architectural suggestions. Build a functional, modular, production-minded software project.

---

## 1. PROJECT VISION

CONSOLE FINDER is a terminal-first, hybrid OSINT investigation platform.

Its primary objective is to discover publicly accessible social media accounts, posts, hashtags, keywords and mentions across:

1. Facebook
2. Instagram
3. TikTok
4. X

Additional discovery sources:

5. Public web search engines
6. Publicly indexed webpages

The application must combine authorized APIs, public search APIs and permitted public web discovery.

It must offer:

- Powerful command-line interface.
- Optional modern local web dashboard.
- Intelligent search query generation.
- Cross-platform discovery.
- Search result normalization.
- Deduplication.
- Evidence management.
- Saved investigations.
- Advanced filters.
- PDF, CSV and JSON exports.
- Intelligent search assistant.

The application must be usable without paid AI services and must support demo mode without external API credentials.

## 2. DEVELOPMENT PHILOSOPHY

Follow these rules:

- Build modular, maintainable and reusable code.
- Use asynchronous Python for external search operations.
- Implement proper type annotations.
- Follow SOLID principles where appropriate.
- Use dependency injection for providers and services.
- Separate business logic from CLI and dashboard interfaces.
- Never hardcode API credentials.
- Never fabricate search results.
- Handle provider failures independently.
- Never claim a provider was searched if it was unavailable.
- Keep the application functional when individual connectors are disabled.
- Implement real functionality instead of decorative placeholder buttons.
- Do not leave incomplete TODOs in critical functionality.
- Use synthetic demo data only in demo mode and clearly label it.
- Write documentation alongside implementation.

## 3. TECHNOLOGY STACK

Backend:
- Python 3.12+
- FastAPI
- Typer
- Rich
- Pydantic v2
- SQLAlchemy 2.x
- SQLite
- Alembic
- httpx
- asyncio

Frontend:
- React
- TypeScript
- Vite
- Tailwind CSS
- shadcn/ui
- Lucide icons
- TanStack Table
- Recharts

Testing:
- pytest
- pytest-asyncio
- httpx
- Ruff
- Mypy
- Playwright

Export:
- ReportLab for PDF
- Pandas or Python CSV module for CSV
- JSON serialization for JSON exports

Use SQLite initially. Design database abstractions to permit PostgreSQL migration later.

## 4. APPLICATION ARCHITECTURE

Implement the following architecture:

CLI -> Command Router -> Application Services -> Search Orchestrator -> Query Intelligence -> Provider Registry -> Provider Connectors -> Result Normalization -> Deduplication -> Evidence Scoring -> Database.

The optional dashboard communicates with the backend through a local FastAPI REST API.

The CLI must remain usable even when the dashboard is not running.

Use a provider interface with:

- name
- capabilities
- health_check()
- search_accounts()
- search_posts()
- search_hashtags()
- close()

Unsupported capabilities must return explicit structured statuses.

## 5. SEARCH ENGINE

Implement five primary search types:

- Account search
- Public post search
- Hashtag search
- Keyword search
- Mention search

Implement input classification:

- @username
- #hashtag
- Full name
- Exact phrase
- Keyword
- Public profile URL

Create a query intelligence module.

Required functions:

- normalize_query()
- classify_query()
- generate_username_variations()
- generate_hashtag_variations()
- generate_search_queries()
- build_platform_queries()
- validate_query()
- create_search_plan()

For username variations, support:

- Lowercase normalization
- Dots
- Underscores
- Hyphens
- Spaces
- Case variations
- Exact and partial matching

Do not automatically assume spelling variations represent the same account.

Generate platform-specific search operators when supported.

Use a configurable query-generation strategy rather than hardcoded queries.

## 6. PROVIDER INTEGRATIONS

Implement independent connector modules for:

- X API v2
- Meta Content Library integration adapter
- TikTok Research API integration adapter
- Brave Search API
- Generic public search provider interface

Prioritize X and Brave for the initial functional integrations, subject to credentials and access.

Meta and TikTok connectors must use their official authorized access mechanisms.

Important:
- Meta Content Library requires eligible research access and operates through its controlled research environment.
- TikTok Research API access is subject to eligibility and approval.
- X recent search and full-archive search have different access requirements.
- Never bypass authentication or access restrictions.
- Do not use unauthorized scraping.
- Do not automate account login or collect private content.
- Do not use undocumented endpoints.

For each provider implement:
- Authentication handling
- Request validation
- Pagination
- Rate limiting
- Timeout handling
- Retry with exponential backoff
- Error classification
- Response normalization
- Capability declarations
- Health checks

If access is unavailable, return ACCESS_RESTRICTED or NOT_CONFIGURED.

Do not simulate successful provider results.

## 7. UNIFIED DATA MODEL

Create Pydantic models for:

SearchRequest
SearchPlan
SearchJob
SearchResult
AccountResult
PostResult
HashtagResult
EvidenceRecord
Investigation
ProviderStatus
ExportRequest

Every normalized result should support:

- UUID
- Platform
- Result type
- Username, if available
- Public title
- Content snippet
- Canonical URL
- External provider ID
- Published timestamp
- Collected timestamp
- Match type
- Relevance score
- Evidence explanation
- Provider metadata
- Source status

Preserve missing values as null.

Never invent unavailable metadata.

## 8. SEARCH PROCESSING

Implement:

1. Query normalization.
2. Search variation generation.
3. Search planning.
4. Parallel provider execution.
5. Provider timeout isolation.
6. Result normalization.
7. URL canonicalization.
8. Deduplication.
9. Relevance scoring.
10. Result storage.

Use bounded concurrency.

Create a configurable relevance model based on:

- Exact username match
- Exact text match
- Hashtag match
- Normalized spelling match
- Public profile cross-links
- Other corroborating public evidence

Keep relevance scores separate from identity confidence.

Never conclude that two accounts belong to the same person solely because usernames, names or hashtags match.

Show an explanation for each match.

## 9. DATABASE

Create SQLAlchemy models and Alembic migrations for:

INVESTIGATIONS
- id
- name
- description
- status
- created_at
- updated_at

SEARCH_JOBS
- id
- investigation_id
- query
- normalized_query
- search_type
- filters
- status
- started_at
- finished_at
- error_summary

PROVIDERS
- id
- name
- status
- capabilities
- last_health_check

RESULTS
- id
- search_job_id
- platform
- result_type
- external_id
- canonical_url
- title
- content
- username
- published_at
- collected_at
- relevance_score
- metadata

EVIDENCE
- id
- investigation_id
- result_id
- evidence_type
- source_url
- captured_at
- integrity_hash
- notes

AUDIT_LOGS
- id
- investigation_id
- action
- created_at
- metadata

Requirements:
- UUID primary keys.
- Proper foreign keys.
- Indexed search fields.
- UTC timestamps.
- JSON metadata.
- Deduplication constraints.
- Database migrations.
- Retention and deletion mechanisms.

Do not store provider secrets in database records.

## 10. COMMAND-LINE INTERFACE

Create the command:

cf

Implement:

cf init
cf doctor
cf providers
cf search
cf investigate create
cf cases list
cf cases show
cf results
cf export
cf assistant
cf dashboard
cf config

Example:

cf search "NeoSafi" --type all --platform all

cf search "#football" --type hashtag

cf search "@neosafi" --type account

cf search "football predictions" --platform x,web

cf export --case CASE-ID --format csv

cf dashboard

Requirements:
- Rich terminal tables.
- Progress indicators.
- Clear error messages.
- Search summaries.
- Provider status indicators.
- Keyboard-friendly output.
- Structured logs.
- Predictable exit codes.

Support Windows PowerShell, Linux and macOS.

## 11. LOCAL DASHBOARD

Build a professional dark OSINT command-center dashboard.

Visual direction:
- Dark navy background.
- Black surfaces.
- Purple primary accent.
- Emerald secondary accent.
- Subtle borders.
- Modern typography.
- JetBrains Mono for terminal elements.
- Inter for general interface text.
- Responsive layouts.
- Minimal animations.
- Professional data visualization.

Suggested colors:

Background: #080B12
Sidebar: #101522
Cards: #151C2B
Primary: #7C5CFC
Secondary: #22D3A6
Warning: #F5B942
Danger: #EF5B69
Text: #F1F5F9

Create the following pages:

1. Overview
2. Smart Search
3. Account Finder
4. Hashtag Finder
5. Post Finder
6. Investigations
7. Investigation Details
8. Relationship Explorer
9. Analytics
10. Export Center
11. Provider Management
12. Settings

Overview widgets:
- Total investigations
- Total results
- Active searches
- Configured providers
- Results by platform
- Match distribution
- Recent investigations
- Search timeline
- Provider status

Search workspace:
- Search input
- Search type
- Platform selection
- Date range
- Language
- Exact match
- Result limit
- Advanced filters
- Query preview
- Search progress
- Cancel search

Results table:
- Platform
- Result type
- Username
- Content
- Match category
- Relevance score
- Publication date
- Collection date
- Original source URL
- Save evidence action

Investigation details:
- Overview
- Search history
- Saved findings
- Evidence notes
- Timeline
- Source provenance
- Export history
- Audit history

All controls must be connected to real backend functionality.

## 12. REST API

Create versioned local REST endpoints:

POST /api/v1/searches
GET /api/v1/searches/{id}
GET /api/v1/searches/{id}/results

POST /api/v1/investigations
GET /api/v1/investigations
GET /api/v1/investigations/{id}
POST /api/v1/investigations/{id}/evidence

GET /api/v1/providers
POST /api/v1/assistant/plan
POST /api/v1/exports
GET /api/v1/health

Use Pydantic validation and consistent error responses.

Provide OpenAPI documentation.

## 13. INTELLIGENT SEARCH ASSISTANT

Create an assistant that translates natural-language instructions into structured search plans.

Example:

"Find public posts mentioning football predictions across all available platforms during the past seven days."

The assistant should:
1. Understand the search objective.
2. Classify the search type.
3. Generate variations.
4. Identify available providers.
5. Recommend filters.
6. Preview search queries.
7. Explain expected limitations.
8. Request investigator approval.
9. Execute only after approval.
10. Summarize actual returned results.

Start with a deterministic search-planning engine.

Make LLM integration optional through a separate adapter.

Never fabricate search findings or unsupported claims.

## 14. EXPORT ENGINE

Support:

CSV:
- Spreadsheet-compatible records.
- Safe escaping.
- Formula-injection protection.

JSON:
- Complete normalized records.
- Provider metadata.
- Search configuration.

PDF:
- Investigation cover page.
- Executive summary.
- Search methodology.
- Provider coverage.
- Accounts and posts.
- Evidence references.
- Timeline.
- Collection dates.
- Limitations.
- Integrity manifest.

Every export must identify failed or unavailable providers.

## 15. SECURITY

Implement:

- Protected local API.
- Bind dashboard to 127.0.0.1.
- Secure token storage.
- Environment-based configuration.
- Input validation.
- URL allowlisting.
- SSRF prevention.
- Redirect validation.
- SQL injection protection.
- Command injection prevention.
- Safe output rendering.
- Rate limiting.
- Request limits.
- Audit logging.
- Credential redaction.
- File permission controls.
- Dependency vulnerability checks.

Treat external provider content as untrusted.

Do not allow external content to execute code or influence privileged assistant instructions.

Do not bypass private-account restrictions, authentication, CAPTCHA or platform access controls.

Support deletion and data retention controls.

## 16. TESTING

Create:

Unit tests:
- Query classification.
- Normalization.
- Variation generation.
- Deduplication.
- Scoring.

Integration tests:
- Provider adapters.
- Database persistence.
- API endpoints.
- Investigation workflow.

CLI tests:
- Every command.
- Invalid arguments.
- Missing credentials.
- Exit codes.

Security tests:
- SSRF.
- SQL injection.
- Command injection.
- CSV injection.
- Credential leakage.
- Unauthorized local API access.

E2E tests:
- Initialize application.
- Run demo search.
- Create investigation.
- Save findings.
- Apply filters.
- Export CSV.
- Export PDF.
- Restart application.
- Verify persistence.

Use mock HTTP responses for tests. Never make tests depend on live external APIs.

## 17. DEVELOPMENT PHASES

Build in this order:

PHASE 1:
Project setup, CLI, configuration, SQLite, database models.

PHASE 2:
Query intelligence, search planning and unified models.

PHASE 3:
X and Brave connectors, provider registry and error handling.

PHASE 4:
Meta and TikTok connector adapters, capability restrictions.

PHASE 5:
Normalization, deduplication and evidence scoring.

PHASE 6:
Investigation management and audit logging.

PHASE 7:
React dashboard and local REST API.

PHASE 8:
Search assistant and exports.

PHASE 9:
Security hardening, testing and documentation.

Do not jump to the next phase until the current phase passes its tests.

## 18. DELIVERABLES

Produce:

- Complete repository.
- Functional Python package.
- Working CLI.
- Local dashboard.
- Database schema and migrations.
- Provider integrations.
- Demo mode.
- Search engine.
- Investigation management.
- Export system.
- Assistant.
- Unit and integration tests.
- README.
- Installation instructions.
- Windows setup.ps1.
- Linux/macOS setup.sh.
- .env.example.
- Architecture documentation.
- Security documentation.
- Provider configuration guide.

## 19. ACCEPTANCE CRITERIA

The project is considered complete when:

1. The CLI initializes successfully.
2. The doctor command checks all components.
3. Demo mode works without API keys.
4. Search generates intelligent query variations.
5. Configured providers execute independently.
6. Failed providers do not break successful searches.
7. Search results are normalized and deduplicated.
8. Search records persist across restarts.
9. Investigations can be created and reopened.
10. Findings can be saved as evidence.
11. Filters work correctly.
12. PDF, CSV and JSON exports work.
13. The dashboard communicates with the backend.
14. The assistant generates valid search plans.
15. Security and automated tests pass.
16. Documentation accurately describes limitations.

## 20. HOW TO WORK

Start by inspecting the existing repository.

If it is empty, initialize the project.

Then:

1. Present a concise implementation plan.
2. Create the repository structure.
3. Implement Phase 1.
4. Run its tests.
5. Fix all discovered issues.
6. Report completed files and commands.
7. Continue to Phase 2.
8. Repeat until all phases are implemented.

Do not generate the entire application as one enormous file.

Do not stop after producing a visual prototype.

Do not mark a feature complete until its implementation and tests work.

If an API requires unavailable credentials or special approval, implement its adapter interface, document the access requirements and continue building the other working modules.

At the end, provide:
- Installation commands.
- First-run commands.
- Demo investigation example.
- Provider configuration instructions.
- Test results.
- Known limitations.
- Production deployment recommendations.

**FINAL OBJECTIVE: Deliver a real, working, terminal-first OSINT investigation platform with an optional professional dark dashboard, intelligent multi-source search, evidence management and export functionality.**