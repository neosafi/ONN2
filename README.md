# Console Finder

Console Finder is a terminal-first platform for organizing searches of publicly accessible, indexed material through authorized providers. It includes a protected local API and an optional React dashboard.

It does not scrape social platforms, automate logins, bypass access controls, or assert that matching usernames identify the same person. The demo provider returns synthetic records labeled `DEMO`; it never reports those as live findings.

## Requirements

- Python 3.12 or newer
- Node.js 20 or newer for the dashboard build
- Provider credentials only for live API searches

## Install

Windows PowerShell:

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\setup.ps1
```

Linux or macOS:

```sh
chmod +x setup.sh
./setup.sh
```

Manual Python installation:

```sh
python -m venv .venv
# Windows: .venv\Scripts\Activate.ps1
# Linux/macOS: . .venv/bin/activate
python -m pip install -e '.[dev]'
cf init
```

`cf init` creates the local SQLite database and an API bearer token in the Console Finder data directory. On Windows the default data directory is `%USERPROFILE%\.console-finder`; on Linux/macOS it is `~/.console-finder`. Set `CF_DATA_DIR` to choose another directory.

## First run

```text
cf doctor
cf providers
cf search "football predictions" --type keyword --platform all --demo
```

Demo records are synthetic and marked as such. For a live search, omit `--demo`; each configured provider then reports whether it actually ran.

## Example investigation

```text
cf investigate create "Public football predictions review" --description "Review publicly indexed posts"
cf cases list
cf search "football predictions" --type post --platform x,web --case <INVESTIGATION-UUID>
cf results <SEARCH-UUID>
cf export --case <INVESTIGATION-UUID> --format json
cf export --case <INVESTIGATION-UUID> --format csv
cf export --case <INVESTIGATION-UUID> --format pdf
```

## Provider setup

Copy `.env.example` to `.env` for reference, then set environment variables in the shell that launches `cf`:

```powershell
$env:BRAVE_API_KEY = "your-key"
$env:X_BEARER_TOKEN = "your-bearer-token"
```

Brave uses its official Web Search API. X uses official X API v2 recent post search; it does not provide full-archive access through this connector. Meta Content Library and TikTok Research API adapters report restricted access until their eligible, approved research mechanisms are available. See [Provider configuration](docs/providers.md).

## Dashboard

Run `cf dashboard`, then open `http://127.0.0.1:8765`. Enter the bearer token from the local `api-token` file in the dashboard token panel. The API binds to loopback, requires a bearer token, limits request size, and applies a basic per-client request limit. The dashboard works independently from the CLI process and does not require an external AI service.

Searches show an in-progress state. **Cancel search** aborts the API request, cancels the provider tasks, and records the job as cancelled.

To build the frontend:

```sh
cd frontend
npm install
npm run build
```

The API serves `frontend/dist` when that directory exists. The Vite development origin on port 5173 is allowed by local CORS configuration for development.

## Assistant

```text
cf assistant "Find public posts mentioning football predictions across all platforms during the past seven days"
cf assistant "Find public posts mentioning football predictions across all platforms during the past seven days" --execute
```

The first command prints a deterministic search plan. `--execute` explicitly approves and runs that plan. Provider limitations are included in the output.

## Database and migrations

SQLite is the default. SQLAlchemy models use generic JSON columns and foreign keys so a PostgreSQL URL can be configured later with `CF_DATABASE_URL`. To apply Alembic migrations:

```text
alembic upgrade head
```

`cf init` also initializes a fresh schema for a first run. Never put provider secrets in SQLite.

## Exports

CSV is UTF-8 with a BOM, protects formula-leading cells, and includes separate provider-status records. JSON contains normalized records, search configuration, per-search provider coverage and evidence. PDF includes methodology, limitations, per-search provider coverage, results, evidence references and a SHA-256 manifest of the report data. Every export records failed and unavailable providers. Investigation exports appear in the case audit history.

## Retention and deletion

`cf investigate delete <UUID>` deletes an investigation and its evidence after confirmation. `cf retention purge --older-than-days 90` permanently removes older search jobs and dependent results/evidence after confirmation. Add `--yes` for scripted operation. The audit log records the deletion action and count.

## Verification

```text
python -m pytest
ruff check src tests
mypy src
```

Tests use local SQLite and mocked HTTP responses. They do not call live providers.

## Known limits

- Public search indexes are incomplete and may be stale.
- Live provider coverage depends on each provider's current access plan and credentials.
- X recent search covers the recent window exposed by the account's API access; full archive access is separate.
- Meta and TikTok research adapters do not substitute scraping for approved access.
- Relationship exploration, identity resolution and public-page capture are intentionally limited. Relevance is not identity confidence, and provider URLs are recorded without fetching the target page.
- SQLite is intended for a local investigator workflow. For multi-user deployment, review the security guide and migrate to PostgreSQL with TLS, stronger access control, backups and retention controls.

## Security and architecture

See [Architecture](docs/architecture.md), [Security](docs/security.md), and [Provider configuration](docs/providers.md).
