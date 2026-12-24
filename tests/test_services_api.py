import asyncio
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select

from console_finder.api import create_app
from console_finder.config import Settings
from console_finder.database import SearchJobRow, initialize_database, make_session_factory
from console_finder.providers import DemoProvider
from console_finder.schemas import (
    ProviderSearchResponse,
    ProviderStatus,
    SearchPlan,
    SearchRequest,
    SearchResult,
)
from console_finder.services import InvestigationService, SearchService


def make_settings(tmp_path: Path) -> Settings:
    return Settings(
        data_dir=tmp_path,
        database_url=f"sqlite:///{(tmp_path / 'api.sqlite3').as_posix()}",
        api_token="integration-token",
        brave_api_key=None,
        x_bearer_token=None,
    )


class BrokenProvider:
    name = "broken"
    capabilities = ("posts",)
    platforms = ("x",)

    async def health_check(self):
        return ProviderStatus(name=self.name, status="READY", capabilities=list(self.capabilities))

    async def search(self, request, plan):
        raise RuntimeError("private provider exception detail")

    async def close(self):
        return None


class GoodProvider(BrokenProvider):
    name = "good"

    async def search(self, request: SearchRequest, plan: SearchPlan) -> ProviderSearchResponse:
        item = SearchResult(
            platform="x",
            result_type="post",
            content="football public post",
            canonical_url="https://x.com/status/1",
            external_id="1",
            match_type="exact_text",
            relevance_score=0.9,
            evidence_explanation="public text",
            provider=self.name,
        )
        return ProviderSearchResponse(provider=self.name, status="OK", results=[item])


class SlowProvider(GoodProvider):
    name = "slow"

    def __init__(self, started: asyncio.Event) -> None:
        self.started = started

    async def search(self, request: SearchRequest, plan: SearchPlan) -> ProviderSearchResponse:
        self.started.set()
        await asyncio.Event().wait()
        return await super().search(request, plan)


def test_provider_failure_isolated_and_search_persists(tmp_path) -> None:
    url = f"sqlite:///{(tmp_path / 'service.sqlite3').as_posix()}"
    initialize_database(url)
    service = SearchService(make_session_factory(url), [BrokenProvider(), GoodProvider()])
    outcome = asyncio.run(service.search(SearchRequest(query="football", platforms=["x"])))
    assert outcome.job.status == "completed"
    assert outcome.job.result_count == 1
    assert outcome.job.started_at.tzinfo is not None
    assert outcome.job.finished_at.tzinfo is not None
    assert {x.status for x in outcome.job.provider_statuses} == {"READY", "ERROR"}
    assert service.get_job(outcome.job.id).result_count == 1
    assert service.get_results(outcome.job.id)[0]["provider"] == "good"


def test_cancelled_search_marks_job_and_cancels_provider(tmp_path) -> None:
    url = f"sqlite:///{(tmp_path / 'cancelled-search.sqlite3').as_posix()}"
    initialize_database(url)
    sessions = make_session_factory(url)

    async def cancel_search() -> None:
        started = asyncio.Event()
        service = SearchService(sessions, [SlowProvider(started)])
        task = asyncio.create_task(service.search(SearchRequest(query="football", platforms=["x"])))
        await started.wait()
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        else:
            raise AssertionError("cancelled search returned a result")

    asyncio.run(cancel_search())
    with sessions() as session:
        job = session.scalar(select(SearchJobRow))
        assert job is not None
        assert job.status == "cancelled"
        assert job.finished_at is not None
        assert job.error_summary == "Search cancelled by investigator."


def test_sql_like_search_text_is_stored_as_plain_data(tmp_path) -> None:
    url = f"sqlite:///{(tmp_path / 'safe-query.sqlite3').as_posix()}"
    initialize_database(url)
    sessions = make_session_factory(url)
    service = SearchService(sessions, [DemoProvider()])
    investigations = InvestigationService(sessions)
    case = investigations.create("Safe query test")
    query = "x'); DROP TABLE investigations; --"
    outcome = asyncio.run(service.search(SearchRequest(query=query, platforms=["all"]), demo=True))
    assert service.get_job(outcome.job.id).query == query
    assert investigations.get(case.id) is not None


def test_api_auth_investigation_demo_evidence_and_exports(tmp_path) -> None:
    cfg = make_settings(tmp_path)
    app = create_app(cfg, providers=[DemoProvider(), GoodProvider()])
    with TestClient(app) as client:
        assert client.get("/api/v1/health").status_code == 401
        preflight = client.options(
            "/api/v1/searches",
            headers={
                "Origin": "http://127.0.0.1:5173",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "authorization,content-type",
            },
        )
        assert preflight.status_code == 200
        assert preflight.headers["access-control-allow-origin"] == "http://127.0.0.1:5173"
        headers = {"Authorization": "Bearer integration-token"}
        created = client.post(
            "/api/v1/investigations", json={"name": "Football review"}, headers=headers
        )
        assert created.status_code == 200
        case_id = created.json()["id"]
        search = client.post(
            "/api/v1/searches?demo=true",
            json={
                "query": "#football",
                "search_type": "hashtag",
                "platforms": ["all"],
                "investigation_id": case_id,
            },
            headers=headers,
        )
        assert search.status_code == 200, search.text
        payload = search.json()
        assert payload["results"][0]["source_status"] == "DEMO"
        job_id = payload["job"]["id"]
        result_id = payload["results"][0]["id"]
        evidence = client.post(
            f"/api/v1/investigations/{case_id}/evidence",
            json={"investigation_id": case_id, "result_id": result_id, "notes": "Review sample"},
            headers=headers,
        )
        assert evidence.status_code == 400

        live_search = client.post(
            "/api/v1/searches",
            json={
                "query": "football",
                "search_type": "post",
                "platforms": ["x"],
                "investigation_id": case_id,
            },
            headers=headers,
        )
        assert live_search.status_code == 200, live_search.text
        live_result_id = live_search.json()["results"][0]["id"]
        evidence = client.post(
            f"/api/v1/investigations/{case_id}/evidence",
            json={
                "investigation_id": case_id,
                "result_id": live_result_id,
                "notes": "Review provider result",
            },
            headers=headers,
        )
        assert evidence.status_code == 200, evidence.text
        assert client.get(f"/api/v1/searches/{job_id}/results", headers=headers).json()["results"]
        overview = client.get("/api/v1/overview", headers=headers)
        assert overview.status_code == 200
        assert overview.json()["counts"]["investigations"] == 1
        details = client.get(f"/api/v1/investigations/{case_id}/details", headers=headers)
        assert details.status_code == 200
        assert len(details.json()["evidence"]) == 1
        for fmt, signature in (("json", b"{"), ("csv", b"\xef\xbb\xbf"), ("pdf", b"%PDF")):
            exported = client.post(
                "/api/v1/exports",
                json={"investigation_id": case_id, "format": fmt},
                headers=headers,
            )
            assert exported.status_code == 200, exported.text
            file_path = Path(exported.json()["path"])
            assert file_path.read_bytes().startswith(signature)
            if fmt == "csv":
                csv_text = file_path.read_text(encoding="utf-8-sig")
                assert "provider_status" in csv_text
                assert "demo_synthetic" in csv_text
        details_after_export = client.get(
            f"/api/v1/investigations/{case_id}/details", headers=headers
        )
        assert any(
            row["action"] == "export.completed"
            for row in details_after_export.json()["audit_history"]
        )
        deleted = client.delete(f"/api/v1/investigations/{case_id}", headers=headers)
        assert deleted.status_code == 204
        assert client.get(f"/api/v1/investigations/{case_id}", headers=headers).status_code == 404


def test_missing_result_and_bad_token_are_rejected(tmp_path) -> None:
    app = create_app(make_settings(tmp_path), providers=[DemoProvider()])
    with TestClient(app) as client:
        assert (
            client.get(
                "/api/v1/investigations", headers={"Authorization": "Bearer wrong"}
            ).status_code
            == 403
        )
        assert client.get("/api/v1/searches/not-a-uuid").status_code == 401
