"""CSV, JSON and PDF export generation."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from console_finder.database import (
    AuditLogRow,
    EvidenceRow,
    InvestigationRow,
    ProviderRow,
    ResultRow,
    SearchJobRow,
)

_RESULT_FIELDS = [
    "id",
    "platform",
    "result_type",
    "username",
    "title",
    "content",
    "canonical_url",
    "external_id",
    "published_at",
    "collected_at",
    "match_type",
    "relevance_score",
    "evidence_explanation",
    "provider",
    "source_status",
    "provider_metadata",
]
_FIELDS = [
    "record_type",
    "search_job_id",
    *_RESULT_FIELDS,
    "provider_status",
    "provider_message",
]


def safe_csv_cell(value: Any) -> str:
    text = (
        ""
        if value is None
        else json.dumps(value, ensure_ascii=False)
        if isinstance(value, (dict, list))
        else str(value)
    )
    if text.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + text
    return text


class ExportService:
    def __init__(self, session_factory: sessionmaker[Session], default_dir: Path) -> None:
        self.session_factory = session_factory
        self.default_dir = default_dir

    def export(
        self,
        fmt: str,
        investigation_id: UUID | None = None,
        search_job_id: UUID | None = None,
        output_path: str | None = None,
    ) -> dict[str, Any]:
        if (investigation_id is None) == (search_job_id is None):
            raise ValueError("specify exactly one investigation_id or search_job_id")
        with self.session_factory() as session:
            investigation = (
                session.get(InvestigationRow, str(investigation_id)) if investigation_id else None
            )
            job = session.get(SearchJobRow, str(search_job_id)) if search_job_id else None
            if investigation_id and investigation is None:
                raise ValueError("investigation does not exist")
            if search_job_id and job is None:
                raise ValueError("search job does not exist")
            if investigation:
                jobs = list(
                    session.scalars(
                        select(SearchJobRow).where(
                            SearchJobRow.investigation_id == investigation.id
                        )
                    )
                )
                job_ids = [item.id for item in jobs]
                rows = (
                    list(
                        session.scalars(
                            select(ResultRow)
                            .where(ResultRow.search_job_id.in_(job_ids))
                            .order_by(ResultRow.collected_at)
                        )
                    )
                    if job_ids
                    else []
                )
                evidence = list(
                    session.scalars(
                        select(EvidenceRow).where(EvidenceRow.investigation_id == investigation.id)
                    )
                )
                title = investigation.name
            else:
                assert job is not None
                jobs = [job]
                rows = list(
                    session.scalars(
                        select(ResultRow)
                        .where(ResultRow.search_job_id == job.id)
                        .order_by(ResultRow.collected_at)
                    )
                )
                evidence = []
                title = f"Search {job.query}"
            providers = list(session.scalars(select(ProviderRow).order_by(ProviderRow.name)))
            payload: dict[str, Any] = {
                "report": {
                    "title": title,
                    "generated_at": datetime.now(UTC).isoformat(),
                    "scope": "investigation" if investigation else "search",
                    "id": str(investigation_id or search_job_id),
                },
                "searches": [
                    {
                        "id": row.id,
                        "query": row.query,
                        "search_type": row.search_type,
                        "status": row.status,
                        "started_at": row.started_at,
                        "finished_at": row.finished_at,
                        "error_summary": row.error_summary,
                        "filters": row.filters,
                        "provider_statuses": row.filters.get("provider_statuses", []),
                    }
                    for row in jobs
                ],
                "provider_coverage": [
                    {
                        "name": row.name,
                        "status": row.status,
                        "capabilities": row.capabilities,
                        "last_health_check": row.last_health_check,
                    }
                    for row in providers
                ]
                or [
                    {
                        "name": "no provider status recorded",
                        "status": "UNAVAILABLE",
                        "capabilities": [],
                        "last_health_check": None,
                    }
                ],
                "results": [_row_dict(row) for row in rows],
                "evidence": [
                    {
                        "id": row.id,
                        "result_id": row.result_id,
                        "evidence_type": row.evidence_type,
                        "source_url": row.source_url,
                        "captured_at": row.captured_at,
                        "integrity_hash": row.integrity_hash,
                        "notes": row.notes,
                    }
                    for row in evidence
                ],
            }
        if fmt not in {"csv", "json", "pdf"}:
            raise ValueError("format must be csv, json or pdf")
        output = (
            Path(output_path).expanduser()
            if output_path
            else self.default_dir / f"console-finder-{_slug(title)}.{fmt}"
        )
        output.parent.mkdir(parents=True, exist_ok=True)
        if fmt == "csv":
            data = _csv_bytes(payload["results"], payload["searches"], payload["provider_coverage"])
        elif fmt == "json":
            data = json.dumps(payload, ensure_ascii=False, indent=2, default=_json_default).encode(
                "utf-8"
            )
        else:
            data = _pdf_bytes(payload)
        output.write_bytes(data)
        digest = hashlib.sha256(data).hexdigest()
        if investigation_id:
            with self.session_factory() as session:
                session.add(
                    AuditLogRow(
                        investigation_id=str(investigation_id),
                        action="export.completed",
                        metadata_json={
                            "format": fmt,
                            "path": str(output.resolve()),
                            "sha256": digest,
                            "result_count": len(payload["results"]),
                        },
                    )
                )
                session.commit()
        return {
            "path": str(output.resolve()),
            "format": fmt,
            "result_count": len(payload["results"]),
            "sha256": digest,
            "provider_coverage": payload["provider_coverage"],
        }


def _row_dict(row: ResultRow) -> dict[str, Any]:
    return {
        "record_type": "result",
        "search_job_id": row.search_job_id,
        **{field: getattr(row, field) for field in _RESULT_FIELDS},
        "provider_status": None,
        "provider_message": None,
    }


def _csv_bytes(
    rows: list[dict[str, Any]],
    searches: list[dict[str, Any]],
    provider_coverage: list[dict[str, Any]],
) -> bytes:
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(
        stream, fieldnames=_FIELDS, extrasaction="ignore", lineterminator="\r\n"
    )
    writer.writeheader()
    for row in rows:
        writer.writerow(
            {
                key: safe_csv_cell("result" if key == "record_type" else row.get(key))
                for key in _FIELDS
            }
        )
    provider_records = [
        (search["id"], status)
        for search in searches
        for status in search.get("provider_statuses", [])
    ]
    if not provider_records:
        provider_records = [("", status) for status in provider_coverage]
    for job_id, item in provider_records:
        writer.writerow(
            {
                "record_type": "provider_status",
                "search_job_id": job_id,
                "provider": item.get("name"),
                "provider_status": item.get("status"),
                "provider_message": item.get("message"),
            }
        )
    return stream.getvalue().encode("utf-8-sig")


def _pdf_bytes(payload: dict[str, Any]) -> bytes:
    stream = io.BytesIO()
    doc = SimpleDocTemplate(stream, pagesize=letter, title=str(payload["report"]["title"]))
    styles = getSampleStyleSheet()
    story: list[Any] = [
        Paragraph(_escape(str(payload["report"]["title"])), styles["Title"]),
        Paragraph(f"Generated {payload['report']['generated_at']}", styles["Normal"]),
        Spacer(1, 14),
    ]
    story.append(Paragraph("Executive summary", styles["Heading2"]))
    story.append(
        Paragraph(
            f"Collected {len(payload['results'])} normalized results across "
            f"{len(payload['searches'])} search job(s). Relevance scores do not "
            "represent identity confidence.",
            styles["BodyText"],
        )
    )
    story.append(Paragraph("Search methodology and limitations", styles["Heading2"]))
    story.append(
        Paragraph(
            "Results came from the providers and queries recorded below. "
            "Unavailable providers are listed explicitly. Public indexing is incomplete, "
            "and no match establishes identity by itself.",
            styles["BodyText"],
        )
    )
    story.append(Paragraph("Provider coverage", styles["Heading2"]))
    provider_data = [["Provider", "Status", "Capabilities"]] + [
        [x["name"], x["status"], ", ".join(x["capabilities"])] for x in payload["provider_coverage"]
    ]
    story.append(_styled_table(provider_data))
    story.append(Paragraph("Search history", styles["Heading2"]))
    for job in payload["searches"]:
        err = f"; provider limitations: {job['error_summary']}" if job["error_summary"] else ""
        story.append(
            Paragraph(_escape(f"{job['query']} — {job['status']}{err}"), styles["BodyText"])
        )
        if job.get("provider_statuses"):
            status_data = [["Provider", "Status", "Message"]] + [
                [item["name"], item["status"], item.get("message") or ""]
                for item in job["provider_statuses"]
            ]
            story.append(_styled_table(status_data, widths=[110, 90, 260]))
    story.append(Paragraph("Findings", styles["Heading2"]))
    result_data = [["Platform / type", "Match", "Score", "Published", "Source / summary"]]
    for result in payload["results"]:
        source = (
            result["canonical_url"]
            or result["title"]
            or result["content"]
            or "(no source URL provided)"
        )
        result_data.append(
            [
                f"{result['platform']} / {result['result_type']}",
                result["match_type"],
                f"{result['relevance_score']:.2f}",
                str(result["published_at"] or "unknown"),
                _short(str(source), 130),
            ]
        )
    story.append(_styled_table(result_data, widths=[105, 80, 42, 90, 190]))
    story.append(Paragraph("Evidence references", styles["Heading2"]))
    for item in payload["evidence"]:
        story.append(
            Paragraph(
                _escape(
                    f"{item['id']} — result {item['result_id']} — "
                    f"{item['source_url'] or 'no source URL'} — "
                    f"{item['integrity_hash'] or 'no integrity hash'}"
                ),
                styles["BodyText"],
            )
        )
    manifest = hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, default=_json_default, sort_keys=True).encode(
            "utf-8"
        )
    ).hexdigest()
    story.extend(
        [
            Paragraph("Integrity manifest", styles["Heading2"]),
            Paragraph(f"SHA-256 of report data: {manifest}", styles["Code"]),
        ]
    )
    doc.build(story)
    return stream.getvalue()


def _styled_table(data: list[list[Any]], widths: list[int] | None = None) -> Table:
    table = Table(data, colWidths=widths, repeatRows=1, hAlign="LEFT")
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#252b3b")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("FONTSIZE", (0, 0), (-1, -1), 7),
                ("WORDWRAP", (0, 0), (-1, -1), True),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    return table


def _json_default(value: Any) -> str:
    return value.isoformat() if hasattr(value, "isoformat") else str(value)


def _escape(value: str) -> str:
    return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _short(value: str, size: int) -> str:
    value = _escape(value)
    return value if len(value) <= size else value[: size - 1] + "…"


def _slug(value: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]+", "-", value).strip("-").lower()[:60] or "export"
