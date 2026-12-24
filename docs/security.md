# Security notes

- Bind the local API to loopback only. `cf dashboard` rejects non-loopback host requests.
- All versioned API routes require a bearer token. `cf init` creates a random token in the application data directory; on POSIX it applies mode `0600`. Windows permissions inherit from the user's application-data directory ACL.
- Do not commit `.env` files or paste credentials into logs or investigation notes. Provider secrets are loaded from environment variables and are not stored in SQLite.
- The API applies a 1 MiB request-body limit and a basic 120-request-per-minute per-client limiter. It is a local single-process limiter, not a distributed gateway.
- Browser CORS is limited to the two loopback Vite development origins. API export paths are restricted to the local exports directory; the CLI can write to an explicitly supplied path.
- External provider content is rendered as text in the UI. Result URLs are canonicalized and recorded but never fetched by the backend, which avoids URL-driven SSRF in this workflow.
- SQLAlchemy binds values through parameterized statements. Search text is never sent to a shell.
- CSV export prefixes cells that could be interpreted as spreadsheet formulas.
- Export writes are local filesystem writes. Protect the data directory and exported reports as sensitive research records.
- Evidence records store source references and notes, not screenshots or scraped page archives.
- `cf investigate delete` removes an investigation and linked evidence. `cf retention purge` removes old jobs and their dependent results/evidence; export and database backups should follow the same retention policy.
- Use only public material available through authorized provider access. Do not use these tools to evade platform restrictions or collect private content.

## Production deployment

This project is designed for a single local investigator. A production multi-user service needs a real identity layer, per-user authorization, CSRF protection for cookie-based sessions, a reverse proxy, TLS, centralized rate limits, audited secret management, encrypted backups, retention workflows, operational monitoring, and a database migration plan. Do not expose the local development API directly to a public network.
