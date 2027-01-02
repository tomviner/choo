"""The sample is explicit, offline, and cannot be mistaken for live output."""

import json
import re
from pathlib import Path

import pytest
from typer.testing import CliRunner

from choo.app import app


runner = CliRunner()
WARNING = "FAKE DATA — NOT FOR TRAVEL"


@pytest.fixture
def offline(monkeypatch, tmp_path, requests_mock):
    def unexpected():
        pytest.fail("The demo must not look for credentials")

    monkeypatch.setattr("choo.config.get_auth", unexpected)
    monkeypatch.setattr("choo.config.resolve_auth", unexpected)
    monkeypatch.setattr("choo.app.resolve_auth", unexpected)
    monkeypatch.setattr("traintimes.sdk.resolve_auth", unexpected)
    yield
    assert not requests_mock.called
    assert not (tmp_path / "choo").exists()


@pytest.mark.parametrize("width", ["40", "116"])
def test_every_train_labelled_without_colour(offline, width):
    result = runner.invoke(app, ["demo"], env={"COLUMNS": width, "NO_COLOR": "1"})
    assert result.exit_code == 0
    assert not result.stderr
    lines = result.stdout.splitlines()
    assert lines[0] == f"DEMO · {WARNING}"
    assert lines[-2] == lines[0]
    assert sum(line.startswith("FAKE ") for line in lines) == 3
    for time in ["08:10", "08:27", "08:35"]:
        assert any(line.startswith("FAKE ") and time in line for line in lines)
    assert "Clockwork Quay → Moonbeam Bay" in result.stdout
    assert "Cancelled" in result.stdout
    assert "(changed)" in result.stdout
    assert "+7 min" in result.stdout
    assert "choo board PAD" in result.stdout


def test_demo_json_not_a_live_board(offline, monkeypatch):
    monkeypatch.setenv("CHOO_AUTH", "unused")
    result = runner.invoke(app, ["--json", "demo"])
    assert result.exit_code == 0
    assert not result.stderr
    data = json.loads(result.stdout)
    assert data["demo"] is True and data["live"] is False
    assert data["warning"] == WARNING
    assert "services" not in data
    services = data["sample"]["services"]
    assert len(services) == 3
    assert all(s["serviceUid"].startswith("FAKE-") for s in services)


def test_demo_html_matches_public_preview(offline):
    result = runner.invoke(app, ["demo", "--html"])
    assert result.exit_code == 0
    assert not result.stderr
    assert f"<title>Choo demo · {WARNING}</title>" in result.stdout
    assert result.stdout.count(WARNING) == 3
    assert result.stdout.count("FAKE </span>") == 3
    assert "href=" not in result.stdout
    assert "<script" not in result.stdout
    preview = Path(__file__).parents[1] / "docs" / "demo.html"
    # The website supplies the shell prompt; the CLI must not echo itself.
    before, prompt, output = preview.read_text(encoding="utf-8").partition(
        "<pre><code>"
    )
    command, newline, rest = output.partition("\n")
    assert prompt and newline
    assert re.sub(r"<[^>]+>", "", command) == "$ uvx choo demo"
    assert before + prompt + rest == result.stdout


@pytest.mark.parametrize("args", [["demo", "PAD"], ["demo", "--html", "--json"]])
def test_demo_rejects_real_stations_and_mixed_exports(offline, args):
    result = runner.invoke(app, args)
    assert result.exit_code != 0
    assert "Moonbeam" not in result.output


def test_failure_never_serves_sample(monkeypatch, requests_mock):
    monkeypatch.setenv("CHOO_AUTH", "invalid")
    requests_mock.get("https://data.rtt.io/api/get_access_token", status_code=401)
    result = runner.invoke(app, ["board", "PAD", "--json"])
    assert result.exit_code == 1
    assert result.stdout == ""
    assert "denied" in result.stderr
    assert "FAKE" not in result.output
