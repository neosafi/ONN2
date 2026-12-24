"""Typer command line interface."""

from __future__ import annotations

import asyncio
import json
import sys
from collections.abc import Coroutine, Sequence
from pathlib import Path
from typing import Any, cast
from uuid import UUID

import typer
import uvicorn
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.table import Table
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from console_finder.assistant import plan_instruction
from console_finder.config import Settings
from console_finder.database import initialize_database, make_session_factory
from console_finder.exports import ExportService
from console_finder.providers import (
    BraveSearchProvider,
    DemoProvider,
    MetaContentLibraryAdapter,
    TikTokResearchAdapter,
    XApiProvider,
)
from console_finder.schemas import ProviderStatus, SearchRequest, SearchType
from console_finder.services import InvestigationService, SearchService

app = typer.Typer(help="Terminal-first public-source OSINT investigations.", no_args_is_help=True)
investigate_app = typer.Typer(help="Create and manage investigations.")
cases_app = typer.Typer(help="List and inspect investigations.")
retention_app = typer.Typer(help="Apply local data retention controls.")
app.add_typer(investigate_app, name="investigate")
app.add_typer(cases_app, name="cases")
app.add_typer(retention_app, name="retention")
console = Console()


def _services() -> tuple[
    Settings, sessionmaker[Session], SearchService, InvestigationService, ExportService
]:
    settings = Settings.from_env()
    settings.prepare()
    initialize_database(settings.database_url)
    sessions = make_session_factory(settings.database_url)
    providers = [
        BraveSearchProvider(settings),
        XApiProvider(settings),
        MetaContentLibraryAdapter(),
        TikTokResearchAdapter(),
        DemoProvider(),
    ]
    search = SearchService(sessions, providers, settings.request_timeout, settings.max_concurrency)
    return (
        settings,
        sessions,
        search,
        InvestigationService(sessions),
        ExportService(sessions, settings.data_dir / "exports"),
    )


def _run[T](coro: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(coro)


def _show_providers(statuses: Sequence[ProviderStatus]) -> None:
    table = Table(title="Provider status")
    table.add_column("Provider")
    table.add_column("Status")
    table.add_column("Capabilities")
    table.add_column("Message", overflow="fold", max_width=54)
    for item in statuses:
        table.add_row(item.name, item.status, ", ".join(item.capabilities), item.message or "")
    console.print(table)


def _redact_database_url(database_url: str) -> str:
    try:
        return make_url(database_url).render_as_string(hide_password=True)
    except (ValueError, TypeError):
        return "<configured>"


@app.command()
def init() -> None:
    """Initialize local storage and create a protected API token."""
    settings = Settings.from_env()
    settings.prepare()
    initialize_database(settings.database_url)
    token_path = settings.data_dir / "api-token"
    settings.ensure_api_token()
    console.print(f"[green]Initialized[/green] {settings.data_dir}")
    console.print(f"Database: {_redact_database_url(settings.database_url)}")
    console.print(f"Local API token stored at: {token_path}")


@app.command()
def doctor() -> None:
    """Check Python, database and provider configuration."""
    settings, _, search, _, _ = _services()
    console.print(f"Python {sys.version.split()[0]} (requires 3.12+)")
    console.print(f"Data directory: {settings.data_dir}")
    console.print("SQLite: initialized")
    _show_providers(_run(search.provider_statuses()))


@app.command()
def providers() -> None:
    """Show configured providers and their current health states."""
    _, _, search, _, _ = _services()
    _show_providers(_run(search.provider_statuses()))


@app.command()
def search(
    query: str = typer.Argument(..., help="Public account, post, hashtag, mention or keyword."),
    search_type: str = typer.Option(
        "auto", "--type", help="auto, account, post, hashtag, keyword, mention, all"
    ),
    platform: str = typer.Option(
        "all", "--platform", help="Comma-separated: facebook,instagram,tiktok,x,web,all"
    ),
    limit: int = typer.Option(25, min=1, max=100),
    investigation: str | None = typer.Option(
        None, "--case", help="Attach search to an investigation UUID."
    ),
    exact: bool = typer.Option(False, "--exact", help="Request exact matching where supported."),
    demo: bool = typer.Option(
        False, "--demo", help="Use clearly labeled synthetic demo data only."
    ),
) -> None:
    """Search configured providers and save the actual provider outcome."""
    try:
        investigation_id = UUID(investigation) if investigation else None
        platforms = [part.strip().lower() for part in platform.split(",") if part.strip()]
        request = SearchRequest(
            query=query,
            search_type=cast(SearchType, search_type),
            platforms=platforms or ["all"],
            limit=limit,
            exact_match=exact,
            investigation_id=investigation_id,
        )
    except (ValueError, TypeError) as exc:
        console.print(f"[red]Invalid search request:[/red] {exc}")
        raise typer.Exit(code=2) from exc
    _, _, service, investigation_service, _ = _services()
    if investigation_id and investigation_service.get(investigation_id) is None:
        console.print("[red]Investigation not found.[/red]")
        raise typer.Exit(code=2)
    with Progress(
        SpinnerColumn(),
        TextColumn("Searching providers independently…"),
        console=console,
        transient=True,
    ):
        outcome = _run(service.search(request, demo=demo))
    console.print(
        f"[bold]Plan[/bold] {outcome.plan.inferred_type}: {outcome.plan.normalized_query}"
    )
    console.print(f"Providers: {', '.join(outcome.plan.providers) or 'none'}")
    _show_providers(outcome.job.provider_statuses)
    if outcome.results:
        table = Table(title=f"Results ({len(outcome.results)})")
        table.add_column("Platform")
        table.add_column("Type")
        table.add_column("Username / title", max_width=30)
        table.add_column("Match")
        table.add_column("Score", justify="right")
        table.add_column("Source", max_width=45)
        for item in outcome.results:
            table.add_row(
                item.platform,
                item.result_type,
                item.username or item.title or "—",
                item.match_type,
                f"{item.relevance_score:.2f}",
                str(item.canonical_url or "—"),
            )
        console.print(table)
    else:
        console.print("No results were returned by configured providers.")
    console.print(f"Search ID: {outcome.job.id} ({outcome.job.status})")
    if outcome.job.error_summary:
        console.print(f"Provider notes: {outcome.job.error_summary}")


@investigate_app.command("create")
def investigation_create(
    name: str = typer.Argument(...),
    description: str | None = typer.Option(None, "--description"),
) -> None:
    """Create a saved investigation."""
    _, _, _, investigations, _ = _services()
    try:
        item = investigations.create(name, description)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=2) from exc
    console.print(f"Created [bold]{item.name}[/bold] ({item.id})")


@investigate_app.command("delete")
def investigation_delete(
    case_id: str = typer.Argument(...),
    yes: bool = typer.Option(
        False, "--yes", help="Confirm deletion without an interactive prompt."
    ),
) -> None:
    """Delete an investigation and its evidence. Search jobs remain unattached."""
    try:
        identifier = UUID(case_id)
    except ValueError as exc:
        console.print("[red]Case ID must be a UUID.[/red]")
        raise typer.Exit(code=2) from exc
    _, _, _, investigations, _ = _services()
    if not yes and not typer.confirm(f"Delete investigation {identifier} and its saved evidence?"):
        raise typer.Exit(code=1)
    if not investigations.delete(identifier):
        console.print("[red]Investigation not found.[/red]")
        raise typer.Exit(code=2)
    console.print("Investigation and evidence deleted.")


@cases_app.command("list")
def cases_list() -> None:
    """List saved investigations."""
    _, _, _, investigations, _ = _services()
    table = Table(title="Investigations")
    table.add_column("ID")
    table.add_column("Name")
    table.add_column("Status")
    table.add_column("Updated")
    items = investigations.list()
    for item in items:
        table.add_row(str(item.id), item.name, item.status, item.updated_at.isoformat())
    console.print(
        table if items else "No investigations yet. Create one with `cf investigate create`. "
    )


@cases_app.command("show")
def cases_show(case_id: str = typer.Argument(...)) -> None:
    """Show one investigation."""
    try:
        value = UUID(case_id)
    except ValueError as exc:
        console.print("[red]Case ID must be a UUID.[/red]")
        raise typer.Exit(code=2) from exc
    _, _, _, investigations, _ = _services()
    item = investigations.get(value)
    if not item:
        console.print("[red]Investigation not found.[/red]")
        raise typer.Exit(code=2)
    console.print(
        f"[bold]{item.name}[/bold]\nID: {item.id}\nStatus: {item.status}\n"
        f"Created: {item.created_at}\nDescription: {item.description or '—'}"
    )


@app.command()
def results(job_id: str = typer.Argument(..., help="Search UUID.")) -> None:
    """Show persisted results for a search."""
    try:
        identifier = UUID(job_id)
    except ValueError as exc:
        console.print("[red]Search ID must be a UUID.[/red]")
        raise typer.Exit(code=2) from exc
    _, _, search_service, _, _ = _services()
    items = search_service.get_results(identifier)
    if items is None:
        console.print("[red]Search not found.[/red]")
        raise typer.Exit(code=2)
    for item in items:
        summary = item["title"] or item["username"] or item["content"] or "—"
        console.print(
            f"[{item['platform']}] {item['result_type']} · {item['match_type']} · "
            f"{item['relevance_score']:.2f}\n{summary}\n{item['canonical_url'] or 'No URL'}\n"
        )
    if not items:
        console.print("No results were persisted for this search.")


@app.command()
def export(
    case: str | None = typer.Option(None, "--case"),
    job: str | None = typer.Option(None, "--job"),
    format: str = typer.Option(..., "--format", help="csv, json or pdf"),
    output: Path | None = typer.Option(None, "--output"),
) -> None:
    """Export an investigation or search to CSV, JSON or PDF."""
    try:
        case_id, job_id = UUID(case) if case else None, UUID(job) if job else None
    except ValueError as exc:
        console.print("[red]IDs must be UUIDs.[/red]")
        raise typer.Exit(code=2) from exc
    if (case_id is None) == (job_id is None):
        console.print("[red]Specify exactly one of --case or --job.[/red]")
        raise typer.Exit(code=2)
    _, _, _, _, exports = _services()
    try:
        result = exports.export(format.lower(), case_id, job_id, str(output) if output else None)
    except (ValueError, OSError) as exc:
        console.print(f"[red]Export failed:[/red] {exc}")
        raise typer.Exit(code=2) from exc
    console.print(f"Exported {result['result_count']} result(s) to {result['path']}")
    console.print(f"SHA-256: {result['sha256']}")


@app.command()
def assistant(
    instruction: str = typer.Argument(...),
    execute: bool = typer.Option(
        False, "--execute", help="Execute the proposed search after reviewing the printed plan."
    ),
    demo: bool = typer.Option(False, "--demo"),
) -> None:
    """Plan a search from natural language; execution requires --execute."""
    _, _, search_service, _, _ = _services()
    statuses = _run(search_service.provider_statuses())
    available = [
        item.name for item in statuses if item.status == "READY" and item.name != "demo_synthetic"
    ]
    try:
        request, plan, limitations = plan_instruction(instruction, available)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=2) from exc
    console.print(
        f"[bold]Proposed plan[/bold]\nType: {plan.inferred_type}\nQuery: {request.query}\n"
        f"Providers: {', '.join(plan.providers) or 'none'}"
    )
    console.print_json(json.dumps(plan.model_dump(mode="json"), indent=2))
    for note in limitations:
        console.print(f"• {note}")
    if not execute:
        console.print("Review the plan, then rerun with `--execute` to approve and run it.")
        return
    outcome = _run(search_service.search(request, demo=demo))
    console.print(
        f"Completed {outcome.job.id}: {outcome.job.status}, "
        f"{len(outcome.results)} returned results."
    )


@app.command()
def dashboard(
    host: str = typer.Option("127.0.0.1", help="The API binds to loopback only."),
    port: int = typer.Option(8765, min=1024, max=65535),
) -> None:
    """Run the protected local dashboard API."""
    if host not in {"127.0.0.1", "localhost", "::1"}:
        console.print("[red]Dashboard must bind to loopback (127.0.0.1).[/red]")
        raise typer.Exit(code=2)
    settings = Settings.from_env()
    if not settings.api_token:
        settings.ensure_api_token()
        settings = Settings.from_env()
    console.print(f"Dashboard/API listening at http://127.0.0.1:{port}")
    console.print(f"API token file: {settings.data_dir / 'api-token'}")
    uvicorn.run("console_finder.api:app", host="127.0.0.1", port=port, log_level="info")


@app.command()
def config() -> None:
    """Show active local configuration without revealing credentials."""
    settings = Settings.from_env()
    console.print(
        f"Data directory: {settings.data_dir}\n"
        f"Database: {_redact_database_url(settings.database_url)}\n"
        f"Brave: {'configured' if settings.brave_api_key else 'not configured'}\n"
        f"X API: {'configured' if settings.x_bearer_token else 'not configured'}\n"
        f"Local API token: {'configured' if settings.api_token else 'not initialized'}"
    )


@retention_app.command("purge")
def retention_purge(
    older_than_days: int = typer.Option(..., "--older-than-days", min=1, max=3650),
    yes: bool = typer.Option(
        False, "--yes", help="Confirm deletion without an interactive prompt."
    ),
) -> None:
    """Delete search jobs older than a chosen age, including their results and evidence."""
    _, _, _, investigations, _ = _services()
    if not yes and not typer.confirm(
        f"Permanently delete search jobs older than {older_than_days} days, "
        "including linked results and evidence?"
    ):
        raise typer.Exit(code=1)
    count = investigations.purge_search_jobs(older_than_days)
    console.print(f"Purged {count} old search job(s) and dependent records.")
