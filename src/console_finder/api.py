"""Protected loopback REST API used by the optional dashboard."""

from __future__ import annotations

import asyncio
import secrets
import time
from collections import defaultdict, deque
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, cast
from uuid import UUID

from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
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
from console_finder.schemas import (
    EvidenceRecord,
    ExportRequest,
    Investigation,
    ProviderStatus,
    SearchJob,
    SearchOutcome,
    SearchPlan,
    SearchRequest,
)
from console_finder.services import InvestigationService, SearchService


class InvestigationCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=5000)


class AssistantPlanRequest(BaseModel):
    instruction: str = Field(min_length=1, max_length=1000)


class AssistantPlanResponse(BaseModel):
    request: SearchRequest
    plan: SearchPlan
    limitations: list[str]
    requires_approval: bool = True


class ApiError(BaseModel):
    error: str
    detail: str | None = None


def create_app(
    settings: Settings | None = None,
    session_factory: sessionmaker[Session] | None = None,
    providers: list[Any] | None = None,
) -> FastAPI:
    cfg = settings or Settings.from_env()
    sessions = session_factory or make_session_factory(cfg.database_url)
    provider_list = (
        providers
        if providers is not None
        else [
            BraveSearchProvider(cfg),
            XApiProvider(cfg),
            MetaContentLibraryAdapter(),
            TikTokResearchAdapter(),
            DemoProvider(),
        ]
    )
    search_service = SearchService(
        sessions, provider_list, cfg.request_timeout, cfg.max_concurrency
    )
    investigation_service = InvestigationService(sessions)
    export_service = ExportService(sessions, cfg.data_dir / "exports")

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        cfg.prepare()
        initialize_database(cfg.database_url)
        yield

    app = FastAPI(
        title="Console Finder API",
        version="1.0.0",
        description=(
            "Loopback API for authorized public-source research. "
            "Provider coverage is reported for every search."
        ),
        lifespan=lifespan,
    )
    app.state.settings = cfg
    app.state.search_service = search_service
    app.state.investigation_service = investigation_service
    app.state.export_service = export_service
    app.state.sessions = sessions

    @app.middleware("http")
    async def local_request_limits(request: Request, call_next: Any) -> Response:
        content_length = request.headers.get("content-length")
        if content_length and content_length.isdigit() and int(content_length) > 1_048_576:
            return JSONResponse(
                status_code=413,
                content={"error": "request_too_large", "detail": "Request body limit is 1 MiB."},
            )
        now = time.monotonic()
        client_ip = request.client.host if request.client else "unknown"
        window = app.state.rate_windows[client_ip]
        while window and now - window[0] > 60:
            window.popleft()
        if request.url.path.startswith("/api/"):
            if len(window) >= 120:
                return JSONResponse(
                    status_code=429,
                    content={"error": "rate_limited", "detail": "Local API rate limit exceeded."},
                )
            window.append(now)
        return cast(Response, await call_next(request))

    app.state.rate_windows = defaultdict(deque)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
        allow_credentials=False,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )

    async def require_token(authorization: str | None = Header(default=None)) -> None:
        if not cfg.api_token:
            raise HTTPException(
                status_code=503, detail="Local API token is not initialized. Run `cf init`."
            )
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(
                status_code=401,
                detail="Bearer token required.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        supplied = authorization[7:]
        if not secrets.compare_digest(supplied, cfg.api_token):
            raise HTTPException(status_code=403, detail="Invalid local API token.")

    @app.exception_handler(ValueError)
    async def value_error_handler(_: Request, exc: ValueError) -> JSONResponse:
        return JSONResponse(
            status_code=400, content={"error": "invalid_request", "detail": str(exc)}
        )

    @app.post(
        "/api/v1/searches", response_model=SearchOutcome, dependencies=[Depends(require_token)]
    )
    async def create_search(
        payload: SearchRequest, request: Request, demo: bool = False
    ) -> SearchOutcome | Response:
        try:
            if payload.investigation_id and not investigation_service.get(payload.investigation_id):
                raise ValueError("investigation does not exist")
            task = asyncio.create_task(search_service.search(payload, demo=demo))
            while not task.done():
                if await request.is_disconnected():
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)
                    return Response(status_code=499)
                await asyncio.wait({task}, timeout=0.1)
            return await task
        except asyncio.CancelledError:
            if "task" in locals() and not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            raise
        except ValueError:
            raise
        except Exception as exc:
            raise HTTPException(status_code=500, detail="Search failed before completion.") from exc

    @app.get(
        "/api/v1/searches/{job_id}", response_model=SearchJob, dependencies=[Depends(require_token)]
    )
    async def get_search(job_id: UUID) -> SearchJob:
        job = search_service.get_job(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Search job not found.")
        return job

    @app.get("/api/v1/searches/{job_id}/results", dependencies=[Depends(require_token)])
    async def get_search_results(job_id: UUID) -> dict[str, Any]:
        results = search_service.get_results(job_id)
        if results is None:
            raise HTTPException(status_code=404, detail="Search job not found.")
        return {"results": results}

    @app.get("/api/v1/results", dependencies=[Depends(require_token)])
    async def list_results(
        platform: str | None = None,
        search_job_id: UUID | None = None,
        match_type: str | None = None,
        min_score: float = 0,
        limit: int = 100,
    ) -> dict[str, Any]:
        if not 0 <= min_score <= 1:
            raise HTTPException(status_code=400, detail="min_score must be between 0 and 1.")
        items, total = search_service.list_results(
            platform=platform,
            search_job_id=search_job_id,
            match_type=match_type,
            min_score=min_score,
            limit=limit,
        )
        return {"results": items, "total": total}

    @app.get("/api/v1/overview", dependencies=[Depends(require_token)])
    async def overview() -> dict[str, Any]:
        return search_service.overview()

    @app.get("/api/v1/analytics", dependencies=[Depends(require_token)])
    async def analytics() -> dict[str, Any]:
        summary = search_service.overview()
        return {
            "results_by_platform": summary["results_by_platform"],
            "match_distribution": summary["match_distribution"],
            "search_timeline": summary["search_timeline"],
        }

    @app.post(
        "/api/v1/investigations",
        response_model=Investigation,
        dependencies=[Depends(require_token)],
    )
    async def create_investigation(payload: InvestigationCreate) -> Investigation:
        return investigation_service.create(payload.name, payload.description)

    @app.delete(
        "/api/v1/investigations/{investigation_id}",
        status_code=204,
        dependencies=[Depends(require_token)],
    )
    async def delete_investigation(investigation_id: UUID) -> Response:
        if not investigation_service.delete(investigation_id):
            raise HTTPException(status_code=404, detail="Investigation not found.")
        return Response(status_code=204)

    @app.get(
        "/api/v1/investigations",
        response_model=list[Investigation],
        dependencies=[Depends(require_token)],
    )
    async def list_investigations() -> list[Investigation]:
        return investigation_service.list()

    @app.get(
        "/api/v1/investigations/{investigation_id}/details", dependencies=[Depends(require_token)]
    )
    async def investigation_details(investigation_id: UUID) -> dict[str, Any]:
        result = investigation_service.details(investigation_id)
        if result is None:
            raise HTTPException(status_code=404, detail="Investigation not found.")
        return result

    @app.get(
        "/api/v1/investigations/{investigation_id}",
        response_model=Investigation,
        dependencies=[Depends(require_token)],
    )
    async def get_investigation(investigation_id: UUID) -> Investigation:
        result = investigation_service.get(investigation_id)
        if result is None:
            raise HTTPException(status_code=404, detail="Investigation not found.")
        return result

    @app.post(
        "/api/v1/investigations/{investigation_id}/evidence",
        response_model=EvidenceRecord,
        dependencies=[Depends(require_token)],
    )
    async def save_evidence(investigation_id: UUID, payload: EvidenceRecord) -> EvidenceRecord:
        if investigation_id != payload.investigation_id:
            raise HTTPException(
                status_code=400, detail="Path and payload investigation IDs must match."
            )
        return investigation_service.save_evidence(payload)

    @app.get(
        "/api/v1/providers",
        response_model=list[ProviderStatus],
        dependencies=[Depends(require_token)],
    )
    async def list_providers() -> list[ProviderStatus]:
        return await search_service.provider_statuses()

    @app.post(
        "/api/v1/assistant/plan",
        response_model=AssistantPlanResponse,
        dependencies=[Depends(require_token)],
    )
    async def assistant_plan(payload: AssistantPlanRequest) -> AssistantPlanResponse:
        statuses = await search_service.provider_statuses()
        available = [
            item.name
            for item in statuses
            if item.status == "READY" and item.name != "demo_synthetic"
        ]
        request_model, plan, limitations = plan_instruction(payload.instruction, available)
        return AssistantPlanResponse(request=request_model, plan=plan, limitations=limitations)

    @app.post("/api/v1/exports", dependencies=[Depends(require_token)])
    async def create_export(payload: ExportRequest) -> dict[str, Any]:
        try:
            if payload.output_path:
                export_root = (cfg.data_dir / "exports").resolve()
                requested_path = Path(payload.output_path).expanduser().resolve()
                if requested_path != export_root and export_root not in requested_path.parents:
                    raise ValueError("API exports must stay inside the local exports directory")
            return export_service.export(
                payload.format, payload.investigation_id, payload.search_job_id, payload.output_path
            )
        except ValueError:
            raise
        except OSError as exc:
            raise HTTPException(
                status_code=400, detail="Could not write export to the requested path."
            ) from exc

    @app.get("/api/v1/health", dependencies=[Depends(require_token)])
    async def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "version": "1.0.0",
            "providers": await search_service.provider_statuses(),
        }

    # Serve a production Vite build when present; API remains usable without it.
    frontend_dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if frontend_dist.is_dir():
        from fastapi.staticfiles import StaticFiles

        app.mount("/", StaticFiles(directory=frontend_dist, html=True), name="dashboard")
    return app


app = create_app()
