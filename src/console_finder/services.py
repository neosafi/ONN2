"""Application services for search, investigations, and provider health."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any, cast
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from console_finder.database import (
    AuditLogRow,
    EvidenceRow,
    InvestigationRow,
    ProviderRow,
    ResultRow,
    SearchJobRow,
)
from console_finder.providers.base import SearchProvider
from console_finder.query_intelligence import create_search_plan, normalize_query
from console_finder.schemas import (
    EvidenceRecord,
    Investigation,
    ProviderSearchResponse,
    ProviderState,
    ProviderStatus,
    SearchJob,
    SearchOutcome,
    SearchRequest,
)
from console_finder.scoring import canonicalize_url, deduplicate, to_http_url


class SearchService:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        providers: list[SearchProvider],
        timeout: float = 20,
        max_concurrency: int = 5,
    ) -> None:
        self.session_factory = session_factory
        self.providers = providers
        self.timeout = timeout
        self.max_concurrency = max(1, max_concurrency)

    async def provider_statuses(self) -> list[ProviderStatus]:
        semaphore = asyncio.Semaphore(self.max_concurrency)

        async def check(provider: SearchProvider) -> ProviderStatus:
            async with semaphore:
                try:
                    return await asyncio.wait_for(provider.health_check(), timeout=self.timeout)
                except TimeoutError:
                    return ProviderStatus(
                        name=provider.name,
                        status="UNAVAILABLE",
                        capabilities=list(provider.capabilities),
                        message="Health check timed out.",
                    )
                except Exception as exc:  # provider failures remain isolated
                    return ProviderStatus(
                        name=provider.name,
                        status="ERROR",
                        capabilities=list(provider.capabilities),
                        message=f"Health check failed: {type(exc).__name__}.",
                    )

        statuses = await asyncio.gather(*(check(provider) for provider in self.providers))
        with self.session_factory() as session:
            for status in statuses:
                row = session.scalar(select(ProviderRow).where(ProviderRow.name == status.name))
                if row is None:
                    row = ProviderRow(
                        name=status.name,
                        status=status.status,
                        capabilities=status.capabilities,
                        last_health_check=status.checked_at,
                    )
                    session.add(row)
                else:
                    row.status = status.status
                    row.capabilities = status.capabilities
                    row.last_health_check = status.checked_at
            session.commit()
        return statuses

    async def search(self, request: SearchRequest, demo: bool = False) -> SearchOutcome:
        started_at = datetime.now(UTC)
        selected = set(request.platforms)
        if demo:
            providers = [p for p in self.providers if p.name == "demo_synthetic"]
        else:
            providers = [
                p
                for p in self.providers
                if p.name != "demo_synthetic"
                and (
                    "all" in selected
                    or any(platform in selected for platform in getattr(p, "platforms", ()))
                )
            ]
        with self.session_factory() as session:
            job = SearchJobRow(
                id=str(uuid4()),
                investigation_id=str(request.investigation_id)
                if request.investigation_id
                else None,
                query=request.query,
                normalized_query=normalize_query(request.query),
                search_type=request.search_type,
                filters={
                    "platforms": request.platforms,
                    "limit": request.limit,
                    "exact_match": request.exact_match,
                    "language": request.language,
                    "published_after": request.published_after.isoformat()
                    if request.published_after
                    else None,
                    "demo": demo,
                },
                status="running",
                started_at=started_at,
            )
            session.add(job)
            session.commit()
            job_id = job.id

        plan = create_search_plan(request, [provider.name for provider in providers])
        semaphore = asyncio.Semaphore(self.max_concurrency)

        async def run(provider: SearchProvider) -> ProviderSearchResponse:
            async with semaphore:
                try:
                    return await asyncio.wait_for(
                        provider.search(request, plan), timeout=self.timeout
                    )
                except TimeoutError:
                    return ProviderSearchResponse(
                        provider=provider.name, status="ERROR", message="Provider search timed out."
                    )
                except Exception as exc:  # isolate third-party/provider failures
                    return ProviderSearchResponse(
                        provider=provider.name,
                        status="ERROR",
                        message=f"Provider failed: {type(exc).__name__}.",
                    )

        try:
            responses = await asyncio.gather(*(run(provider) for provider in providers))
        except asyncio.CancelledError:
            with self.session_factory() as session:
                cancelled_job = session.get(SearchJobRow, job_id)
                if cancelled_job is not None:
                    cancelled_job.status = "cancelled"
                    cancelled_job.finished_at = datetime.now(UTC)
                    cancelled_job.error_summary = "Search cancelled by investigator."
                    session.commit()
            raise
        results = deduplicate([result for response in responses for result in response.results])[
            : request.limit
        ]
        now = datetime.now(UTC)
        statuses = [
            ProviderStatus(
                name=response.provider,
                status=cast(
                    ProviderState,
                    {
                        "OK": "READY",
                        "NOT_CONFIGURED": "NOT_CONFIGURED",
                        "ACCESS_RESTRICTED": "ACCESS_RESTRICTED",
                        "ERROR": "ERROR",
                        "UNSUPPORTED": "UNAVAILABLE",
                    }[response.status],
                ),
                capabilities=list(
                    next(
                        (
                            provider.capabilities
                            for provider in providers
                            if provider.name == response.provider
                        ),
                        (),
                    )
                ),
                message=response.message,
                checked_at=now,
            )
            for response in responses
        ]
        job_status = (
            "completed" if any(response.status == "OK" for response in responses) else "failed"
        )
        error_summary = (
            "; ".join(
                f"{response.provider}: {response.message}"
                for response in responses
                if response.status != "OK" and response.message
            )
            or None
        )
        with self.session_factory() as session:
            stored_job = session.get(SearchJobRow, job_id)
            assert stored_job is not None
            stored_job.status = job_status
            stored_job.finished_at = now
            stored_job.error_summary = error_summary
            stored_job.filters = {
                **stored_job.filters,
                "provider_statuses": [status.model_dump(mode="json") for status in statuses],
            }
            for result in results:
                session.add(
                    ResultRow(
                        id=str(result.id),
                        search_job_id=job_id,
                        platform=result.platform,
                        result_type=result.result_type,
                        provider=result.provider,
                        external_id=result.external_id,
                        canonical_url=canonicalize_url(
                            str(result.canonical_url) if result.canonical_url else None
                        ),
                        title=result.title,
                        content=result.content,
                        username=result.username,
                        published_at=result.published_at,
                        collected_at=result.collected_at,
                        match_type=result.match_type,
                        relevance_score=result.relevance_score,
                        evidence_explanation=result.evidence_explanation,
                        provider_metadata=result.provider_metadata,
                        source_status=result.source_status,
                    )
                )
            for status in statuses:
                provider_row = session.scalar(
                    select(ProviderRow).where(ProviderRow.name == status.name)
                )
                if provider_row is None:
                    session.add(
                        ProviderRow(
                            name=status.name,
                            status=status.status,
                            capabilities=status.capabilities,
                            last_health_check=status.checked_at,
                        )
                    )
                else:
                    provider_row.status = status.status
                    provider_row.capabilities = status.capabilities
                    provider_row.last_health_check = status.checked_at
            if request.investigation_id:
                investigation = session.get(InvestigationRow, str(request.investigation_id))
                if investigation is not None:
                    investigation.updated_at = now
                session.add(
                    AuditLogRow(
                        investigation_id=str(request.investigation_id),
                        action="search.completed",
                        metadata_json={"search_job_id": job_id, "result_count": len(results)},
                    )
                )
            session.commit()
        job_model = SearchJob(
            id=UUID(job_id),
            query=request.query,
            normalized_query=normalize_query(request.query),
            search_type=plan.inferred_type,
            status=job_status,
            started_at=started_at,
            finished_at=now,
            provider_statuses=statuses,
            result_count=len(results),
            error_summary=error_summary,
        )
        return SearchOutcome(job=job_model, plan=plan, results=results)

    def get_job(self, job_id: UUID) -> SearchJob | None:
        with self.session_factory() as session:
            row = session.get(SearchJobRow, str(job_id))
            if row is None:
                return None
            results = list(row.results)
            return SearchJob(
                id=UUID(row.id),
                query=row.query,
                normalized_query=row.normalized_query,
                search_type=row.search_type,
                status=row.status,
                started_at=row.started_at,
                finished_at=row.finished_at,
                result_count=len(results),
                error_summary=row.error_summary,
            )

    def get_results(self, job_id: UUID) -> list[dict[str, Any]] | None:
        with self.session_factory() as session:
            job = session.get(SearchJobRow, str(job_id))
            if job is None:
                return None
            return [_result_dict(row) for row in job.results]

    def list_results(
        self,
        *,
        platform: str | None = None,
        search_job_id: UUID | None = None,
        match_type: str | None = None,
        min_score: float = 0,
        limit: int = 100,
    ) -> tuple[list[dict[str, Any]], int]:
        with self.session_factory() as session:
            query = select(ResultRow)
            if platform:
                query = query.where(ResultRow.platform == platform)
            if search_job_id:
                query = query.where(ResultRow.search_job_id == str(search_job_id))
            if match_type:
                query = query.where(ResultRow.match_type == match_type)
            query = query.where(ResultRow.relevance_score >= min_score)
            total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
            rows = list(
                session.scalars(
                    query.order_by(ResultRow.collected_at.desc()).limit(min(max(limit, 1), 500))
                )
            )
            return [_result_dict(row) for row in rows], total

    def overview(self) -> dict[str, Any]:
        with self.session_factory() as session:
            counts = {
                "investigations": session.scalar(select(func.count()).select_from(InvestigationRow))
                or 0,
                "results": session.scalar(select(func.count()).select_from(ResultRow)) or 0,
                "search_jobs": session.scalar(select(func.count()).select_from(SearchJobRow)) or 0,
                "active_searches": session.scalar(
                    select(func.count())
                    .select_from(SearchJobRow)
                    .where(SearchJobRow.status == "running")
                )
                or 0,
                "configured_providers": session.scalar(
                    select(func.count())
                    .select_from(ProviderRow)
                    .where(
                        ProviderRow.status == "READY",
                        ProviderRow.name != "demo_synthetic",
                    )
                )
                or 0,
            }
            by_platform = [
                {"platform": platform, "count": count}
                for platform, count in session.execute(
                    select(ResultRow.platform, func.count())
                    .group_by(ResultRow.platform)
                    .order_by(func.count().desc())
                )
            ]
            match_distribution = [
                {"match_type": match_type, "count": count}
                for match_type, count in session.execute(
                    select(ResultRow.match_type, func.count())
                    .group_by(ResultRow.match_type)
                    .order_by(func.count().desc())
                )
            ]
            recent_cases = [
                _investigation_model(row).model_dump(mode="json")
                for row in session.scalars(
                    select(InvestigationRow).order_by(InvestigationRow.updated_at.desc()).limit(8)
                )
            ]
            timeline = [
                {
                    "id": row.id,
                    "query": row.query,
                    "status": row.status,
                    "started_at": row.started_at.isoformat(),
                    "result_count": len(row.results),
                }
                for row in session.scalars(
                    select(SearchJobRow).order_by(SearchJobRow.started_at.desc()).limit(20)
                )
            ]
            provider_statuses = [
                {
                    "name": row.name,
                    "status": row.status,
                    "capabilities": row.capabilities,
                    "last_health_check": row.last_health_check.isoformat(),
                }
                for row in session.scalars(select(ProviderRow).order_by(ProviderRow.name))
            ]
            return {
                "counts": counts,
                "results_by_platform": by_platform,
                "match_distribution": match_distribution,
                "recent_investigations": recent_cases,
                "search_timeline": timeline,
                "providers": provider_statuses,
            }


class InvestigationService:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self.session_factory = session_factory

    def create(self, name: str, description: str | None = None) -> Investigation:
        clean_name = name.strip()
        if not clean_name or len(clean_name) > 200:
            raise ValueError("investigation name must contain 1 to 200 characters")
        with self.session_factory() as session:
            row = InvestigationRow(
                name=clean_name,
                description=description.strip() if description and description.strip() else None,
            )
            session.add(row)
            session.flush()
            session.add(
                AuditLogRow(
                    investigation_id=row.id,
                    action="investigation.created",
                    metadata_json={"name": clean_name},
                )
            )
            session.commit()
            return _investigation_model(row)

    def list(self) -> list[Investigation]:
        with self.session_factory() as session:
            return [
                _investigation_model(row)
                for row in session.scalars(
                    select(InvestigationRow).order_by(InvestigationRow.updated_at.desc())
                )
            ]

    def get(self, investigation_id: UUID) -> Investigation | None:
        with self.session_factory() as session:
            row = session.get(InvestigationRow, str(investigation_id))
            return _investigation_model(row) if row else None

    def details(self, investigation_id: UUID) -> dict[str, Any] | None:
        with self.session_factory() as session:
            row = session.get(InvestigationRow, str(investigation_id))
            if row is None:
                return None
            jobs = list(
                session.scalars(
                    select(SearchJobRow)
                    .where(SearchJobRow.investigation_id == row.id)
                    .order_by(SearchJobRow.started_at.desc())
                )
            )
            job_ids = [job.id for job in jobs]
            results = (
                list(
                    session.scalars(
                        select(ResultRow)
                        .where(ResultRow.search_job_id.in_(job_ids))
                        .order_by(ResultRow.collected_at.desc())
                    )
                )
                if job_ids
                else []
            )
            evidence = list(
                session.scalars(
                    select(EvidenceRow)
                    .where(EvidenceRow.investigation_id == row.id)
                    .order_by(EvidenceRow.captured_at.desc())
                )
            )
            audit = list(
                session.scalars(
                    select(AuditLogRow)
                    .where(AuditLogRow.investigation_id == row.id)
                    .order_by(AuditLogRow.created_at.desc())
                    .limit(200)
                )
            )
            return {
                "investigation": _investigation_model(row).model_dump(mode="json"),
                "searches": [
                    {
                        "id": job.id,
                        "query": job.query,
                        "search_type": job.search_type,
                        "status": job.status,
                        "started_at": job.started_at.isoformat(),
                        "finished_at": job.finished_at.isoformat() if job.finished_at else None,
                        "error_summary": job.error_summary,
                        "result_count": len(job.results),
                    }
                    for job in jobs
                ],
                "results": [_result_dict(result) for result in results],
                "evidence": [
                    {
                        "id": item.id,
                        "result_id": item.result_id,
                        "evidence_type": item.evidence_type,
                        "source_url": item.source_url,
                        "captured_at": item.captured_at.isoformat(),
                        "integrity_hash": item.integrity_hash,
                        "notes": item.notes,
                    }
                    for item in evidence
                ],
                "audit_history": [
                    {
                        "id": item.id,
                        "action": item.action,
                        "created_at": item.created_at.isoformat(),
                        "metadata": item.metadata_json,
                    }
                    for item in audit
                ],
            }

    def delete(self, investigation_id: UUID) -> bool:
        with self.session_factory() as session:
            row = session.get(InvestigationRow, str(investigation_id))
            if row is None:
                return False
            session.add(
                AuditLogRow(
                    investigation_id=None,
                    action="investigation.deleted",
                    metadata_json={"investigation_id": row.id, "name": row.name},
                )
            )
            session.delete(row)
            session.commit()
            return True

    def purge_search_jobs(self, older_than_days: int) -> int:
        if not 1 <= older_than_days <= 3650:
            raise ValueError("older_than_days must be between 1 and 3650")
        cutoff = datetime.now(UTC) - timedelta(days=older_than_days)
        with self.session_factory() as session:
            rows = list(
                session.scalars(select(SearchJobRow).where(SearchJobRow.started_at < cutoff))
            )
            for row in rows:
                session.delete(row)
            session.add(
                AuditLogRow(
                    action="retention.search_jobs_purged",
                    metadata_json={"count": len(rows), "older_than_days": older_than_days},
                )
            )
            session.commit()
            return len(rows)

    def save_evidence(self, evidence: EvidenceRecord) -> EvidenceRecord:
        with self.session_factory() as session:
            investigation = session.get(InvestigationRow, str(evidence.investigation_id))
            result = session.get(ResultRow, str(evidence.result_id))
            if investigation is None or result is None:
                raise ValueError("investigation or result does not exist")
            if result.source_status.upper() == "DEMO":
                raise ValueError("synthetic demo results cannot be saved as evidence")
            exists = session.scalar(
                select(EvidenceRow).where(
                    EvidenceRow.investigation_id == str(evidence.investigation_id),
                    EvidenceRow.result_id == str(evidence.result_id),
                )
            )
            if exists:
                return EvidenceRecord(
                    id=UUID(exists.id),
                    investigation_id=UUID(exists.investigation_id),
                    result_id=UUID(exists.result_id),
                    evidence_type=exists.evidence_type,
                    source_url=to_http_url(exists.source_url),
                    captured_at=exists.captured_at,
                    integrity_hash=exists.integrity_hash,
                    notes=exists.notes,
                )
            row = EvidenceRow(
                id=str(evidence.id),
                investigation_id=str(evidence.investigation_id),
                result_id=str(evidence.result_id),
                evidence_type=evidence.evidence_type,
                source_url=str(evidence.source_url) if evidence.source_url else None,
                captured_at=evidence.captured_at,
                integrity_hash=evidence.integrity_hash,
                notes=evidence.notes,
            )
            session.add(row)
            investigation.updated_at = evidence.captured_at
            session.add(
                AuditLogRow(
                    investigation_id=str(evidence.investigation_id),
                    action="evidence.saved",
                    metadata_json={"result_id": str(evidence.result_id)},
                )
            )
            session.commit()
            return evidence


def _investigation_model(row: InvestigationRow) -> Investigation:
    return Investigation(
        id=UUID(row.id),
        name=row.name,
        description=row.description,
        status=row.status,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _result_dict(row: ResultRow) -> dict[str, Any]:
    return {
        "id": row.id,
        "platform": row.platform,
        "result_type": row.result_type,
        "username": row.username,
        "title": row.title,
        "content": row.content,
        "canonical_url": row.canonical_url,
        "external_id": row.external_id,
        "published_at": row.published_at,
        "collected_at": row.collected_at,
        "match_type": row.match_type,
        "relevance_score": row.relevance_score,
        "evidence_explanation": row.evidence_explanation,
        "provider": row.provider,
        "provider_metadata": row.provider_metadata,
        "source_status": row.source_status,
    }
