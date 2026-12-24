import csv
import io
import re

from typer.testing import CliRunner

from console_finder.assistant import plan_instruction
from console_finder.cli import app
from console_finder.exports import safe_csv_cell


def test_csv_formula_injection_is_escaped() -> None:
    assert safe_csv_cell("=1+1") == "'=1+1"
    assert safe_csv_cell("  @SUM(A1)") == "'  @SUM(A1)"
    stream = io.StringIO()
    writer = csv.writer(stream)
    writer.writerow([safe_csv_cell("-cmd")])
    assert "'-cmd" in stream.getvalue()


def test_assistant_removes_platform_and_date_instructions_from_query() -> None:
    request, plan, limitations = plan_instruction(
        "Find public posts mentioning football predictions across all available platforms "
        "during the past seven days",
        ["brave", "x_api_v2"],
    )
    assert request.query == "football predictions"
    assert request.search_type == "mention"
    assert request.published_after is not None
    assert "brave" in plan.providers
    assert limitations


def test_cli_init_and_demo_search(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("CF_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("CF_API_TOKEN", raising=False)
    runner = CliRunner()
    initialized = runner.invoke(app, ["init"])
    assert initialized.exit_code == 0, initialized.output
    assert (tmp_path / "api-token").is_file()
    result = runner.invoke(app, ["search", "football", "--demo"])
    assert result.exit_code == 0, result.output
    assert "DEMO" in result.output or "demo_synthetic" in result.output
    assert "Search ID" in result.output


def test_cli_investigation_search_assistant_and_retention(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("CF_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("CF_API_TOKEN", raising=False)
    runner = CliRunner()
    assert runner.invoke(app, ["init"]).exit_code == 0
    created = runner.invoke(app, ["investigate", "create", "CLI review"])
    assert created.exit_code == 0, created.output
    case_id = re.search(r"\(([0-9a-f-]{36})\)", created.output).group(1)
    assert runner.invoke(app, ["cases", "list"]).exit_code == 0
    assert runner.invoke(app, ["cases", "show", case_id]).exit_code == 0
    searched = runner.invoke(app, ["search", "football", "--demo", "--case", case_id])
    assert searched.exit_code == 0, searched.output
    job_id = re.search(r"Search ID: ([0-9a-f-]{36})", searched.output).group(1)
    assert runner.invoke(app, ["results", job_id]).exit_code == 0
    for fmt in ("csv", "json", "pdf"):
        exported = runner.invoke(app, ["export", "--job", job_id, "--format", fmt])
        assert exported.exit_code == 0, exported.output
    planned = runner.invoke(app, ["assistant", "Find public posts mentioning football"])
    assert planned.exit_code == 0, planned.output
    executed = runner.invoke(
        app, ["assistant", "Find public posts mentioning football", "--execute", "--demo"]
    )
    assert executed.exit_code == 0, executed.output
    assert runner.invoke(app, ["providers"]).exit_code == 0
    assert runner.invoke(app, ["doctor"]).exit_code == 0
    assert runner.invoke(app, ["config"]).exit_code == 0
    purged = runner.invoke(app, ["retention", "purge", "--older-than-days", "3650", "--yes"])
    assert purged.exit_code == 0, purged.output
    assert runner.invoke(app, ["investigate", "delete", case_id, "--yes"]).exit_code == 0
    dashboard = runner.invoke(app, ["dashboard", "--host", "0.0.0.0"])
    assert dashboard.exit_code == 2
