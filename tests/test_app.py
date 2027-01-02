"""CLI integration tests for choo commands."""

import datetime as dt
import json
from unittest.mock import patch

import pytest
import requests_mock as rm
import typer
from freezegun import freeze_time
from typer.testing import CliRunner

from choo.app import _build_when, app
from traintimes.sdk import ResponseError


runner = CliRunner()

TOKEN_URL = "https://data.rtt.io/api/get_access_token"
LOCATION_URL = "https://data.rtt.io/gb-nr/location"
SERVICE_URL = "https://data.rtt.io/gb-nr/service"
START = {"description": "High Barnet", "shortCodes": ["HIT"]}
END = {"description": "Moorgate", "shortCodes": ["MOG"]}
META = {
    "identity": "W12345",
    "departureDate": "2026-03-14",
    "modeType": "TRAIN",
    "operator": {"code": "NT", "name": "Northern"},
    "inPassengerService": True,
}
DEP = {"scheduleAdvertised": "2026-03-14T14:30:00"}
ARR = {"scheduleAdvertised": "2026-03-14T14:49:00"}
ITEM = {
    "scheduleMetadata": META,
    "temporalData": {"departure": DEP, "arrival": ARR, "displayAs": "CALL"},
    "origin": [{"location": START, "temporalData": DEP}],
    "destination": [{"location": END, "temporalData": ARR}],
}
SAMPLE_LOCATION_JSON = {"query": {"location": START}, "services": [ITEM]}


@pytest.fixture
def mock_location(monkeypatch):
    monkeypatch.setenv("CHOO_AUTH", "token")
    with rm.Mocker() as m:
        m.get(TOKEN_URL, json={"token": "access"})
        m.get(LOCATION_URL, json=SAMPLE_LOCATION_JSON)
        yield m


def test_next_explicit(mock_location):
    result = runner.invoke(app, ["next", "HIB", "MOG"])
    assert result.exit_code == 0
    assert "14:3" in result.output


def test_next_with_explicit_count(mock_location):
    result = runner.invoke(app, ["next", "HIB", "MOG", "--count", "1"])
    assert result.exit_code == 0


def test_next_defaults_to_aliases(mock_location, monkeypatch):
    """next without FROM/TO uses home/work aliases."""
    monkeypatch.setenv("CHOO_ALIAS_HOME", "HIB")
    monkeypatch.setenv("CHOO_ALIAS_WORK", "MOG")
    result = runner.invoke(app, ["next", "--on", "today"])
    assert result.exit_code == 0


def test_next_no_args_no_aliases(monkeypatch, tmp_path):
    """next without args or aliases gives helpful error."""
    monkeypatch.setenv("CHOO_AUTH", "token")
    monkeypatch.setattr("choo.config._config_dir", lambda: tmp_path / "choo")
    result = runner.invoke(app, ["next"])
    assert result.exit_code == 1
    assert "alias" in result.output.lower()


def test_next_json(mock_location):
    result = runner.invoke(app, ["next", "HIB", "MOG", "--json"])
    assert result.exit_code == 0
    # Find the JSON line (stderr interpretation line may be mixed in)
    json_line = [ln for ln in result.output.splitlines() if ln.startswith("{")][0]
    data = json.loads(json_line)
    assert "services" in data


def test_no_auth(monkeypatch, tmp_path):
    monkeypatch.delenv("CHOO_AUTH", raising=False)
    monkeypatch.delenv("RTT_AUTH", raising=False)
    monkeypatch.setattr("choo.config._config_dir", lambda: tmp_path / "choo")
    result = runner.invoke(app, ["next", "HIB", "MOG"])
    assert result.exit_code == 1
    assert "choo auth" in result.output.lower()
    assert "Token Details" in result.output
    assert "choo help" in result.output
    assert "api-portal.rtt.io" in result.output


def test_board(mock_location):
    result = runner.invoke(app, ["board", "HIB"])
    assert result.exit_code == 0
    assert "W12345" in result.output


def test_board_json(mock_location):
    result = runner.invoke(app, ["board", "HIB", "--json"])
    assert result.exit_code == 0
    json_line = [ln for ln in result.output.splitlines() if ln.startswith("{")][0]
    data = json.loads(json_line)
    assert "services" in data


def test_version():
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert "choo" in result.output


def test_verbose_flag(mock_location):
    """--verbose enables debug logging."""
    result = runner.invoke(app, ["--verbose", "next", "HIB", "MOG"])
    assert result.exit_code == 0


def sample_service(day):
    return {
        "service": dict(
            ITEM,
            scheduleMetadata=dict(META, identity="A12345", departureDate=day),
            locations=[dict(ITEM, location=START), dict(ITEM, location=END)],
        )
    }


@pytest.fixture
def mock_service(monkeypatch):
    monkeypatch.setenv("CHOO_AUTH", "token")
    with freeze_time("2026-03-14"), rm.Mocker() as m:
        m.get(TOKEN_URL, json={"token": "access"})
        m.get(
            SERVICE_URL + "?identity=A12345&departureDate=2026-03-14",
            json=sample_service("2026-03-14"),
        )
        yield m


class TestServiceCommand:
    def test_service(self, mock_service):
        result = runner.invoke(app, ["service", "A12345"])
        assert result.exit_code == 0, result.output
        assert "High Barnet" in result.output or "Moorgate" in result.output

    def test_service_json(self, mock_service):
        result = runner.invoke(app, ["service", "A12345", "--json"])
        assert result.exit_code == 0, result.output
        # Extract JSON from output (stderr interpretation line may be mixed in)
        json_start = result.output.index("{")
        data = json.loads(result.output[json_start:])
        assert data["serviceUid"] == "A12345"


class TestConfigCommand:
    def test_config_set_and_get(self, monkeypatch, tmp_path):
        monkeypatch.setattr("choo.config._config_dir", lambda: tmp_path / "choo")
        result = runner.invoke(app, ["config", "alias.home", "HIB"])
        assert result.exit_code == 0
        assert "alias.home=HIB" in result.output

        result = runner.invoke(app, ["config", "alias.home"])
        assert result.exit_code == 0
        assert "HIB" in result.output

    def test_config_list(self, monkeypatch, tmp_path):
        monkeypatch.setattr("choo.config._config_dir", lambda: tmp_path / "choo")
        runner.invoke(app, ["config", "alias.home", "HIB"])
        runner.invoke(app, ["config", "next.count", "5"])
        result = runner.invoke(app, ["config", "--list"])
        assert result.exit_code == 0
        assert "alias.home=HIB" in result.output
        assert "next.count=5" in result.output

    def test_config_bare_lists(self, monkeypatch, tmp_path):
        monkeypatch.setattr("choo.config._config_dir", lambda: tmp_path / "choo")
        runner.invoke(app, ["config", "alias.home", "HIB"])
        result = runner.invoke(app, ["config"])
        assert result.exit_code == 0
        assert "alias.home=HIB" in result.output

    def test_config_unset(self, monkeypatch, tmp_path):
        monkeypatch.setattr("choo.config._config_dir", lambda: tmp_path / "choo")
        runner.invoke(app, ["config", "alias.home", "HIB"])
        result = runner.invoke(app, ["config", "--unset", "alias.home"])
        assert result.exit_code == 0
        assert "Unset" in result.output

    def test_config_get_missing(self, monkeypatch, tmp_path):
        monkeypatch.setattr("choo.config._config_dir", lambda: tmp_path / "choo")
        result = runner.invoke(app, ["config", "nonexistent.key"])
        assert result.exit_code == 1

    def test_config_reserved_alias(self, monkeypatch, tmp_path):
        monkeypatch.setattr("choo.config._config_dir", lambda: tmp_path / "choo")
        result = runner.invoke(app, ["config", "alias.config", "HIB"])
        assert result.exit_code != 0
        assert "reserved" in result.output.lower()

    def test_config_empty_list(self, monkeypatch, tmp_path):
        monkeypatch.setattr("choo.config._config_dir", lambda: tmp_path / "choo")
        result = runner.invoke(app, ["config"])
        assert result.exit_code == 0
        assert "No config" in result.output

    def test_config_empty_list_flag(self, monkeypatch, tmp_path):
        monkeypatch.setattr("choo.config._config_dir", lambda: tmp_path / "choo")
        result = runner.invoke(app, ["config", "--list"])
        assert result.exit_code == 0
        assert "No config" in result.output


class TestResolveOrExit:
    """Tests for _resolve_or_exit (station not found / ambiguous)."""

    def test_station_not_found(self, monkeypatch):
        monkeypatch.setenv("CHOO_AUTH", "token")
        result = runner.invoke(app, ["next", "xyzzyspoon", "MOG"])
        assert result.exit_code == 1
        assert "not found" in result.output.lower()

    def test_station_not_found_no_suggestions(self, monkeypatch):
        """Line 60->64: station not found with empty suggestions."""
        from choo.resolve import StationNotFound

        monkeypatch.setenv("CHOO_AUTH", "token")
        monkeypatch.setattr(
            "choo.app.resolve_station",
            lambda s: (_ for _ in ()).throw(StationNotFound(s, [])),
        )
        result = runner.invoke(app, ["next", "zzz123", "MOG"])
        assert result.exit_code == 1
        assert "not found" in result.output.lower()
        assert "Did you mean" not in result.output

    def test_station_not_found_with_suggestions(self, monkeypatch):
        """Lines 60-63: station not found but with suggestions shown."""
        from choo.resolve import StationNotFound

        monkeypatch.setenv("CHOO_AUTH", "token")
        monkeypatch.setattr(
            "choo.app.resolve_station",
            lambda s: (_ for _ in ()).throw(
                StationNotFound(s, [("London Paddington", "PAD", 50.0)])
            ),
        )
        result = runner.invoke(app, ["next", "paddingtun", "MOG"])
        assert result.exit_code == 1
        assert "Did you mean" in result.output
        assert "PAD" in result.output

    def test_ambiguous_station(self, monkeypatch):
        monkeypatch.setenv("CHOO_AUTH", "token")
        result = runner.invoke(app, ["next", "Birmingham", "MOG"])
        assert result.exit_code == 1
        assert "ambiguous" in result.output.lower() or "Did you mean" in result.output


class TestBuildWhen:
    @freeze_time("2026-03-14")  # a Saturday
    def test_today(self):
        result = _build_when(None, "today")
        assert result == dt.date(2026, 3, 14)

    @freeze_time("2026-03-14")
    def test_tomorrow(self):
        result = _build_when(None, "tomorrow")
        assert result == dt.date(2026, 3, 15)

    @freeze_time("2026-03-14")  # Saturday
    def test_day_name(self):
        result = _build_when(None, "monday")
        assert result == dt.date(2026, 3, 16)

    @freeze_time("2026-03-14")  # Saturday
    def test_day_name_same_day_goes_next_week(self):
        """Line 91: days_ahead == 0 means next week."""
        result = _build_when(None, "saturday")
        assert result == dt.date(2026, 3, 21)

    def test_iso_date(self):
        result = _build_when(None, "2026-04-01")
        assert result == dt.date(2026, 4, 1)

    def test_invalid_date(self):
        with pytest.raises(typer.BadParameter, match="Invalid date"):
            _build_when(None, "notadate")

    @freeze_time("2026-03-14")
    def test_at_only(self):
        result = _build_when("14:30", None)
        assert result == dt.datetime(2026, 3, 14, 14, 30)

    @freeze_time("2026-03-14")
    def test_at_and_on(self):
        result = _build_when("09:15", "tomorrow")
        assert result == dt.datetime(2026, 3, 15, 9, 15)

    @freeze_time("2026-03-14")
    def test_date_only_returns_date(self):
        result = _build_when(None, "2026-05-01")
        assert isinstance(result, dt.date) and not isinstance(result, dt.datetime)

    def test_none_none(self):
        assert _build_when(None, None) is None


class TestPrintInterpretation:
    """Test _print_interpretation via next command (covers lines 119, 121)."""

    @freeze_time("2026-03-14")
    def test_with_datetime(self, mock_location):
        result = runner.invoke(app, ["next", "HIB", "MOG", "--at", "14:30"])
        assert result.exit_code == 0

    @freeze_time("2026-03-14")
    def test_with_date_only(self, mock_location):
        result = runner.invoke(app, ["next", "HIB", "MOG", "--on", "tomorrow"])
        assert result.exit_code == 0


class TestNextApiError:
    def test_api_error_next(self, monkeypatch):
        monkeypatch.setenv("CHOO_AUTH", "token")
        with patch("choo.app.Location") as mock_loc:
            mock_loc.return_value.get.side_effect = ResponseError("server error")
            result = runner.invoke(app, ["next", "HIB", "MOG"])
        assert result.exit_code == 1
        assert "API error" in result.output

    def test_api_error_board(self, monkeypatch):
        monkeypatch.setenv("CHOO_AUTH", "token")
        with patch("choo.app.Location") as mock_loc:
            mock_loc.return_value.get.side_effect = ResponseError("server error")
            result = runner.invoke(app, ["board", "HIB"])
        assert result.exit_code == 1
        assert "API error" in result.output

    def test_board_no_args_with_alias(self, monkeypatch):
        monkeypatch.setenv("CHOO_AUTH", "token")
        monkeypatch.setenv("CHOO_ALIAS_HOME", "HIB")
        with rm.Mocker() as m:
            m.get(TOKEN_URL, json={"token": "access"})
            m.get(LOCATION_URL, json=SAMPLE_LOCATION_JSON)
            result = runner.invoke(app, ["board"])
        assert result.exit_code == 0

    def test_board_no_args_no_alias(self, monkeypatch, tmp_path):
        monkeypatch.setenv("CHOO_AUTH", "token")
        monkeypatch.setattr("choo.config._config_dir", lambda: tmp_path / "choo")
        result = runner.invoke(app, ["board"])
        assert result.exit_code == 1
        assert "alias" in result.output.lower()


class TestArrivals:
    def test_next_arrivals(self, mock_location):
        result = runner.invoke(app, ["next", "HIB", "MOG", "--arrivals"])
        assert result.exit_code == 0


class TestBoardTomorrowFallback:
    def test_board_shows_tomorrow(self, monkeypatch):
        monkeypatch.setenv("CHOO_AUTH", "token")
        call_count = {"n": 0}

        def route_response(request, context):
            call_count["n"] += 1
            if call_count["n"] == 1:
                return EMPTY_LOCATION_JSON
            return SAMPLE_LOCATION_JSON

        with rm.Mocker() as m:
            m.get(TOKEN_URL, json={"token": "access"})
            m.get(LOCATION_URL, json=route_response)
            result = runner.invoke(app, ["board", "HIB"])
        assert result.exit_code == 0
        assert "No trains in that window" in result.output

    def test_board_tomorrow_api_error(self, monkeypatch):
        monkeypatch.setenv("CHOO_AUTH", "token")
        call_count = {"n": 0}

        def route_response(request, context):
            call_count["n"] += 1
            if call_count["n"] == 1:
                return EMPTY_LOCATION_JSON
            context.status_code = 500
            context.reason = "Server Error"
            return {"error": "fail"}

        with rm.Mocker() as m:
            m.get(TOKEN_URL, json={"token": "access"})
            m.get(LOCATION_URL, json=route_response)
            result = runner.invoke(app, ["board", "HIB"])
        assert result.exit_code == 0


class TestChooChoo:
    def test_choo_choo_reverses_route(self, monkeypatch):
        """choo choo = next work home (reverse commute)."""
        monkeypatch.setenv("CHOO_AUTH", "token")
        monkeypatch.setenv("CHOO_ALIAS_HOME", "HIB")
        monkeypatch.setenv("CHOO_ALIAS_WORK", "MOG")
        with rm.Mocker() as m:
            m.get(TOKEN_URL, json={"token": "access"})
            m.get(LOCATION_URL, json=SAMPLE_LOCATION_JSON)
            result = runner.invoke(app, ["choo"])
        assert result.exit_code == 0
        # Should resolve work→home (MOG→HIB)
        assert "MOG" in result.output or "14:3" in result.output

    def test_choo_choo_board(self, monkeypatch):
        """choo choo board = board for work station going home."""
        monkeypatch.setenv("CHOO_AUTH", "token")
        monkeypatch.setenv("CHOO_ALIAS_HOME", "HIB")
        monkeypatch.setenv("CHOO_ALIAS_WORK", "MOG")
        with rm.Mocker() as m:
            m.get(TOKEN_URL, json={"token": "access"})
            m.get(LOCATION_URL, json=SAMPLE_LOCATION_JSON)
            result = runner.invoke(app, ["choo", "board"])
        assert result.exit_code == 0

    def test_choo_choo_no_aliases(self, monkeypatch, tmp_path):
        monkeypatch.setenv("CHOO_AUTH", "token")
        monkeypatch.setattr("choo.config._config_dir", lambda: tmp_path / "choo")
        result = runner.invoke(app, ["choo"])
        assert result.exit_code == 1
        assert "alias" in result.output.lower()


class TestDefaultCommand:
    def test_default_with_aliases(self, monkeypatch, tmp_path):
        monkeypatch.setenv("CHOO_AUTH", "token")
        monkeypatch.setenv("CHOO_ALIAS_HOME", "HIB")
        monkeypatch.setenv("CHOO_ALIAS_WORK", "MOG")
        with rm.Mocker() as m:
            m.get(TOKEN_URL, json={"token": "access"})
            m.get(LOCATION_URL, json=SAMPLE_LOCATION_JSON)
            result = runner.invoke(app, [])
        assert result.exit_code == 0

    def test_default_without_aliases(self, monkeypatch, tmp_path):
        monkeypatch.setenv("CHOO_AUTH", "token")
        monkeypatch.setattr("choo.config._config_dir", lambda: tmp_path / "choo")
        result = runner.invoke(app, [])
        assert result.exit_code == 1
        assert "home" in result.output.lower() and "work" in result.output.lower()

    def test_unknown_subcommand_routes_to_next(self, monkeypatch):
        """choo home work routes to choo next home work."""
        monkeypatch.setenv("CHOO_AUTH", "token")
        monkeypatch.setenv("CHOO_ALIAS_HOME", "HIB")
        monkeypatch.setenv("CHOO_ALIAS_WORK", "MOG")
        with rm.Mocker() as m:
            m.get(TOKEN_URL, json={"token": "access"})
            m.get(LOCATION_URL, json=SAMPLE_LOCATION_JSON)
            result = runner.invoke(app, ["home", "work"])
        assert result.exit_code == 0

    def test_default_no_auth(self, monkeypatch, tmp_path):
        monkeypatch.delenv("CHOO_AUTH", raising=False)
        monkeypatch.delenv("RTT_AUTH", raising=False)
        monkeypatch.setattr("choo.config._config_dir", lambda: tmp_path / "choo")
        result = runner.invoke(app, [])
        assert result.exit_code == 1


EMPTY_LOCATION_JSON = {"query": {"location": START}, "services": []}


class TestTomorrowFallback:
    def test_shows_tomorrow_trains(self, monkeypatch):
        """No trains today → shows tomorrow's trains."""
        monkeypatch.setenv("CHOO_AUTH", "token")
        call_count = {"n": 0}

        def route_response(request, context):
            call_count["n"] += 1
            if call_count["n"] == 1:
                return EMPTY_LOCATION_JSON
            return SAMPLE_LOCATION_JSON

        with rm.Mocker() as m:
            m.get(TOKEN_URL, json={"token": "access"})
            m.get(LOCATION_URL, json=route_response)
            result = runner.invoke(app, ["next", "HIB", "MOG"])
        assert result.exit_code == 0
        assert "No trains in that window" in result.output
        assert "14:3" in result.output  # tomorrow's train time

    def test_tomorrow_api_error(self, monkeypatch):
        """No trains today, tomorrow API fails → just 'No trains found'."""
        monkeypatch.setenv("CHOO_AUTH", "token")
        call_count = {"n": 0}

        def route_response(request, context):
            call_count["n"] += 1
            if call_count["n"] == 1:
                return EMPTY_LOCATION_JSON
            context.status_code = 500
            context.reason = "Server Error"
            return {"error": "fail"}

        with rm.Mocker() as m:
            m.get(TOKEN_URL, json={"token": "access"})
            m.get(LOCATION_URL, json=route_response)
            result = runner.invoke(app, ["next", "HIB", "MOG"])
        assert result.exit_code == 0
        assert "No trains found" in result.output

    def test_tomorrow_also_empty(self, monkeypatch):
        """No trains today or tomorrow → just 'No trains found'."""
        monkeypatch.setenv("CHOO_AUTH", "token")
        with rm.Mocker() as m:
            m.get(TOKEN_URL, json={"token": "access"})
            m.get(LOCATION_URL, json=EMPTY_LOCATION_JSON)
            result = runner.invoke(app, ["next", "HIB", "MOG"])
        assert result.exit_code == 0
        assert "No trains found" in result.output

    def test_no_fallback_when_date_specified(self, monkeypatch):
        """With --on, don't try tomorrow."""
        monkeypatch.setenv("CHOO_AUTH", "token")
        with rm.Mocker() as m:
            m.get(TOKEN_URL, json={"token": "access"})
            m.get(LOCATION_URL, json=EMPTY_LOCATION_JSON)
            result = runner.invoke(app, ["next", "HIB", "MOG", "--on", "today"])
        assert result.exit_code == 0
        assert "No trains found" in result.output
        assert "tomorrow" not in result.output.lower()


class TestServiceCommandExtended:
    def test_service_with_on_date(self, monkeypatch):
        monkeypatch.setenv("CHOO_AUTH", "token")
        with freeze_time("2026-03-14"), rm.Mocker() as m:
            m.get(TOKEN_URL, json={"token": "access"})
            m.get(
                SERVICE_URL + "?identity=A12345&departureDate=2026-03-15",
                json=sample_service("2026-03-15"),
            )
            result = runner.invoke(app, ["service", "A12345", "--on", "2026-03-15"])
        assert result.exit_code == 0, result.output

    @freeze_time("2026-03-14")
    def test_service_with_on_datetime(self, monkeypatch):
        """Lines 237-238: service --on where _build_when returns datetime."""
        import choo.app as app_module

        monkeypatch.setenv("CHOO_AUTH", "token")
        monkeypatch.setattr(
            app_module,
            "_build_when",
            lambda at, on: dt.datetime(2026, 3, 15, 10, 0),
        )
        with rm.Mocker() as m:
            m.get(TOKEN_URL, json={"token": "access"})
            m.get(
                SERVICE_URL + "?identity=A12345&departureDate=2026-03-15",
                json=sample_service("2026-03-15"),
            )
            result = runner.invoke(app, ["service", "A12345", "--on", "ignored"])
        assert result.exit_code == 0, result.output

    def test_service_api_error(self, monkeypatch):
        monkeypatch.setenv("CHOO_AUTH", "token")
        with freeze_time("2026-03-14"), patch("choo.app.Service") as mock_svc:
            mock_svc.return_value.get.side_effect = ResponseError("not found")
            result = runner.invoke(app, ["service", "A12345"])
        assert result.exit_code == 1
        assert "API error" in result.output


class TestAuthCommand:
    def test_auth_fresh_process(self, tmp_path, requests_mock):
        requests_mock.get(
            "https://data.rtt.io/api/get_access_token", json={"token": "short-lived"}
        )
        result = runner.invoke(app, ["auth"], input="private-token\n")
        assert result.exit_code == 0
        assert "verified" in result.output.lower()
        assert "api-portal.rtt.io" in result.output
        assert "non-commercial" in result.output
        assert "private-token" not in result.output
        auth_file = tmp_path / "choo" / "auth"
        assert auth_file.read_text() == "private-token"
        assert auth_file.stat().st_mode & 0o077 == 0

    def test_auth_rejects_invalid(self, tmp_path, requests_mock):
        requests_mock.get(rm.ANY, status_code=401)
        auth_file = tmp_path / "choo" / "auth"
        auth_file.parent.mkdir()
        auth_file.write_text("original")
        result = runner.invoke(app, ["auth"], input="invalid-secret\n")
        assert result.exit_code == 1
        assert "Not saved" in result.output
        assert "invalid-secret" not in result.output
        assert auth_file.read_text() == "original"

    def test_warns_on_env_override(self, monkeypatch, requests_mock):
        monkeypatch.setenv("CHOO_AUTH", "override")
        requests_mock.get(rm.ANY, json={"token": "access"})
        result = runner.invoke(app, ["auth"], input="private-token\n")
        assert result.exit_code == 0
        assert "overrides" in result.output
        assert requests_mock.last_request.headers["Authorization"] == (
            "Bearer private-token"
        )

    def test_rejects_password(self, requests_mock):
        result = runner.invoke(app, ["auth"], input="username:password\n")
        assert result.exit_code == 1
        assert not requests_mock.called

    def test_auth_warns_legacy_env_ignored_not_overriding(
        self, monkeypatch, requests_mock
    ):
        monkeypatch.setenv("RTT_AUTH", "dummyuser:dummypass")
        requests_mock.get(rm.ANY, json={"token": "access"})
        result = runner.invoke(app, ["auth"], input="private-token\n")
        assert result.exit_code == 0
        assert "overrides" not in result.output
        assert "RTT_AUTH" in result.stderr
        assert "old username:password format" in result.stderr
        assert "dummyuser" not in result.output and "dummypass" not in result.output


def test_invalid_time(mock_location):
    result = runner.invoke(app, ["next", "PAD", "RDG", "--at", "25:70"])
    assert result.exit_code == 2
    assert "HH:MM" in result.output


def test_named_commute(mock_location):
    for key, name in (("home", "Highbury & Islington"), ("work", "Moorgate")):
        assert runner.invoke(app, ["config", "alias." + key, name]).exit_code == 0
    for args, start, end in (([], "hhy", "mog"), (["choo"], "mog", "hhy")):
        assert runner.invoke(app, args).exit_code == 0
        board, reached = [
            r.qs for r in mock_location.request_history[-4:] if "code" in r.qs
        ]
        assert board == {"code": [start], "filterto": [end]}
        assert reached["code"] == [end] and reached["filterfrom"] == [start]


def test_journey_help_works_offline_without_credentials(requests_mock):
    result = runner.invoke(app, ["help"])
    assert result.exit_code == 0
    assert "choo paddington reading" in result.output
    assert "choo choo" in result.output
    assert "not necessarily by" in result.output
    assert "cancellations" in result.output
    assert not requests_mock.called


def test_first_run_points_to_examples(requests_mock):
    result = runner.invoke(app, [])
    assert result.exit_code == 1
    assert "choo help" in result.output
    assert not requests_mock.called


def test_sdk_import_does_not_configure_application_logging():
    import subprocess
    import sys

    subprocess.run(
        [
            sys.executable,
            "-c",
            "import logging; before = logging.root.handlers.copy(); "
            "from traintimes.sdk import Location, Service; "
            "assert logging.root.handlers == before",
        ],
        check=True,
    )


def test_station_links_on_arrival_heading(mock_location, monkeypatch):
    from io import StringIO

    from rich.console import Console

    monkeypatch.setenv("TERM", "xterm-256color")
    out = StringIO()
    con = Console(file=out, force_terminal=True, width=120)
    monkeypatch.setattr("choo.app.stderr_console", lambda: con)
    result = runner.invoke(app, ["board", "PAD", "RDG", "--arrivals", "--json"])
    assert result.exit_code == 0
    assert len(mock_location.request_history) == 2
    assert "https://www.nationalrail.co.uk/stations/PAD/" in out.getvalue()
    assert "https://www.nationalrail.co.uk/stations/RDG/" in out.getvalue()
    assert "nationalrail" not in result.stdout
    assert json.loads(result.stdout)["services"]


def test_plain_station_heading(mock_location):
    result = runner.invoke(app, ["next", "PAD", "RDG"])
    assert result.exit_code == 0
    assert "London Paddington (PAD) → Reading (RDG)" in result.output
    assert "nationalrail" not in result.output
    assert "no disruption" not in result.output.lower()


def test_station_link_help():
    result = runner.invoke(app, ["help"])
    assert "https://www.nationalrail.co.uk/stations/PAD/" in result.output
    assert "https://www.nationalrail.co.uk/disruptions/" in result.output


def test_non_crs_label_has_no_link():
    from choo.app import _station_label

    label = _station_label("UNKNOWN")
    assert label.plain == "UNKNOWN"
    assert not label.spans


def test_options_before_service(mock_service):
    result = runner.invoke(app, ["--json", "--on", "2026-03-14", "service", "A12345"])
    assert result.exit_code == 0
    assert json.loads(result.stdout)["serviceUid"] == "A12345"


@pytest.mark.parametrize("route", [["board", "PAD"], ["service", "A12345"]])
def test_outage_has_no_traceback(route, monkeypatch, requests_mock):
    monkeypatch.setenv("CHOO_AUTH", "token")
    requests_mock.get(rm.ANY, text="<html>private upstream detail</html>")
    result = runner.invoke(app, route)
    assert result.exit_code == 1
    assert "Invalid JSON from RTT" in result.stderr
    assert "private upstream detail" not in result.output
    assert "Traceback" not in result.output


@pytest.mark.parametrize("command", ["board", "next"])
def test_filtered_arrivals(mock_location, command):
    result = runner.invoke(app, [command, "HIB", "WAE", "--arrivals", "--json"])
    assert result.exit_code == 0
    assert mock_location.last_request.qs == {"code": ["wae"], "filterfrom": ["hib"]}


@pytest.fixture
def first_trip(monkeypatch, requests_mock):
    monkeypatch.setattr("choo.app._interactive", lambda: True)
    requests_mock.get(TOKEN_URL, json={"token": "short-lived"})
    requests_mock.get(LOCATION_URL, json=SAMPLE_LOCATION_JSON)
    with patch("choo.app.webbrowser.open_new_tab", return_value=True) as browser:
        yield browser


def test_paste_on_first_trip(first_trip, requests_mock, tmp_path):
    result = runner.invoke(app, ["HIB", "MOG"], input="test-secret\n")
    assert result.exit_code == 0, result.output
    assert "14:30" in result.output
    assert "test-secret" not in result.output
    assert (tmp_path / "choo" / "auth").read_text() == "test-secret"
    assert requests_mock.last_request.qs["code"] == ["mog"]
    again = runner.invoke(app, ["board", "HIB"])
    assert again.exit_code == 0
    assert "Token Details" not in again.output
    first_trip.assert_not_called()


@pytest.mark.parametrize("browser", [True, False, OSError("headless")])
def test_open_portal_on_enter(first_trip, browser):
    first_trip.side_effect = [browser]
    result = runner.invoke(app, ["board", "HIB"], input="\ntest-secret\n")
    assert result.exit_code == 0, result.output
    assert "test-secret" not in result.output
    assert "W12345" in result.output
    first_trip.assert_called_once_with("https://api-portal.rtt.io/")
    assert ("Open this link" in result.output) == (browser is not True)


@pytest.mark.parametrize(
    "args",
    [
        ["board", "HIB", "--json"],
        ["HIB", "MOG", "--html"],
        ["service", "G54821", "--json"],
        ["board", "HIB", "--at", "99:70"],
        ["service", "bad!"],
        ["board", "nonesuchstation"],
        [],
        ["choo"],
    ],
)
def test_no_prompt_for_exports_or_invalid_commands(first_trip, requests_mock, args):
    result = runner.invoke(app, args, input="\ntest-secret\n")
    assert result.exit_code != 0
    assert "Paste token" not in result.output
    assert not requests_mock.called
    first_trip.assert_not_called()


def test_invalid_environment_no_setup(first_trip, monkeypatch, requests_mock):
    monkeypatch.setenv("RTT_AUTH", "bad token")
    result = runner.invoke(app, ["board", "PAD"])
    assert result.exit_code == 1
    assert "RTT_AUTH" in result.output
    assert not requests_mock.called
    first_trip.assert_not_called()


def test_cancel_first_trip(first_trip, tmp_path, requests_mock):
    result = runner.invoke(app, ["board", "PAD"], input="\n")
    assert result.exit_code == 1
    assert not requests_mock.called
    assert not (tmp_path / "choo" / "auth").exists()


def test_setup_cannot_hide_input(first_trip, requests_mock):
    from getpass import GetPassWarning

    with patch("choo.app.typer.prompt", side_effect=GetPassWarning):
        result = runner.invoke(app, ["board", "PAD"])
    assert result.exit_code == 1
    assert "Cannot hide input" in result.output
    assert not requests_mock.called


def test_first_run_write_failure(first_trip):
    with patch("choo.app.save_token", side_effect=OSError):
        result = runner.invoke(app, ["service", "G54821"], input="test-secret\n")
    assert result.exit_code == 1
    assert "Could not save" in result.output
    assert "test-secret" not in result.output


@pytest.mark.parametrize("extra", [[], ["--arrivals"]])
def test_watch_each_compact_journey(mock_location, extra):
    # Same time and terminus, different run and origin date.
    other = dict(
        ITEM, scheduleMetadata=dict(META, identity="Q56789", departureDate="2026-03-13")
    )
    mock_location.get(
        LOCATION_URL, json=dict(SAMPLE_LOCATION_JSON, services=[ITEM, other])
    )
    result = runner.invoke(app, ["HIB", "WAE", "--html", *extra])
    assert result.exit_code == 0
    # Each lookup signs in, then asks once. --arrivals needs no second lookup.
    assert len(mock_location.request_history) == (2 if extra else 4)
    assert 'data-choo-watch="W12345 WAE --on 2026-03-14">❶' in result.stdout
    assert 'data-choo-watch="Q56789 WAE --on 2026-03-13">❷' in result.stdout
    assert result.stdout.count("data-choo-watch") == 2


def test_invalid_train_id_never_becomes_a_watch_action(mock_location):
    bad = dict(ITEM, scheduleMetadata=dict(META, identity='X" onclick="oops'))
    mock_location.get(LOCATION_URL, json=dict(SAMPLE_LOCATION_JSON, services=[bad]))
    result = runner.invoke(app, ["HIB", "WAE", "--html"])
    assert result.exit_code == 0
    assert "data-choo-watch" not in result.stdout and "onclick" not in result.stdout


@pytest.mark.parametrize("columns", [36, 80, 116])
@pytest.mark.parametrize("route", [["board", "HIB"], ["HIB", "MOG"]])
@freeze_time("2026-03-14 12:00:00")
def test_html_is_the_same_rich_output(mock_location, columns, route):
    import re
    from html import unescape

    env = {"COLUMNS": str(columns)}
    plain = runner.invoke(app, route, env=env)
    page = runner.invoke(app, [*route, "--html"], env=env)
    assert plain.exit_code == page.exit_code == 0
    code = page.stdout.split("<code>")[1].split("</code>")[0]
    text = unescape(re.sub(r"<[^>]+>", "", code))
    assert text == plain.output
    assert max(map(len, text.splitlines())) <= columns
    assert code.count("data-choo-watch") == 1
    if route[0] == "board":
        assert 'data-choo-watch="W12345 --on 2026-03-14"' in code
        assert ("┏" in text) == (columns >= 76)
        assert "W12345" in text and "Northern" in text


def test_narrow_help():
    import os
    import subprocess
    import sys

    flags = subprocess.check_output(
        [sys.executable, "-c", "from choo.app import app; app()", "board", "--help"],
        env={**os.environ, "COLUMNS": "36"},
        text=True,
    )
    assert "--arrivals" in flags
    assert max(map(len, flags.splitlines())) <= 36
    examples = runner.invoke(app, ["help"], env={"COLUMNS": "36"})
    assert "choo board PAD --arrivals\n" in examples.output
    assert max(map(len, examples.output.splitlines())) <= 36


class TestAuthPrecedenceAndRecovery:
    def _save_token(self, tmp_path, token="saved-dummy-token"):
        folder = tmp_path / "choo"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "auth").write_text(token)

    def test_legacy_rtt_auth_warns_and_uses_saved_token(
        self, monkeypatch, tmp_path, requests_mock
    ):
        self._save_token(tmp_path)
        monkeypatch.setenv("CHOO_AUTH", "")
        monkeypatch.setenv("RTT_AUTH", "dummyuser:dummypass")
        requests_mock.get(TOKEN_URL, json={"token": "access"})
        requests_mock.get(LOCATION_URL, json=SAMPLE_LOCATION_JSON)
        result = runner.invoke(app, ["board", "HIB"])
        assert result.exit_code == 0, result.output
        assert "W12345" in result.stdout
        assert "RTT_AUTH" in result.stderr
        assert "old username:password format" in result.stderr
        assert "saved token" in result.stderr
        assert "dummyuser" not in result.output and "dummypass" not in result.output
        assert (
            requests_mock.request_history[0].headers["Authorization"]
            == "Bearer saved-dummy-token"
        )

    def test_legacy_rtt_auth_warning_does_not_corrupt_json_stdout(
        self, monkeypatch, tmp_path, requests_mock
    ):
        self._save_token(tmp_path)
        monkeypatch.setenv("CHOO_AUTH", "")
        monkeypatch.setenv("RTT_AUTH", "dummyuser:dummypass")
        requests_mock.get(TOKEN_URL, json={"token": "access"})
        requests_mock.get(LOCATION_URL, json=SAMPLE_LOCATION_JSON)
        result = runner.invoke(app, ["board", "HIB", "--json"])
        assert result.exit_code == 0, result.output
        data = json.loads(result.stdout)
        assert data["services"][0]["serviceUid"] == "W12345"
        assert "RTT_AUTH" in result.stderr
        assert "RTT_AUTH" not in result.stdout
        assert "dummyuser" not in result.output and "dummypass" not in result.output

    def test_malformed_choo_auth_warns_and_uses_saved_token(
        self, monkeypatch, tmp_path, requests_mock
    ):
        self._save_token(tmp_path)
        monkeypatch.setenv("CHOO_AUTH", "bad token value")
        requests_mock.get(TOKEN_URL, json={"token": "access"})
        requests_mock.get(LOCATION_URL, json=SAMPLE_LOCATION_JSON)
        result = runner.invoke(app, ["HIB", "MOG", "--html"])
        assert result.exit_code == 0, result.output
        assert result.stdout.startswith("<!doctype html>")
        assert "CHOO_AUTH" in result.stderr
        assert "invalid token format" in result.stderr
        assert "bad token value" not in result.output

    def test_empty_env_uses_saved_token_without_warning(
        self, monkeypatch, tmp_path, requests_mock
    ):
        self._save_token(tmp_path)
        monkeypatch.setenv("CHOO_AUTH", "")
        monkeypatch.setenv("RTT_AUTH", "")
        requests_mock.get(TOKEN_URL, json={"token": "access"})
        requests_mock.get(LOCATION_URL, json=SAMPLE_LOCATION_JSON)
        result = runner.invoke(app, ["board", "HIB", "--json"])
        assert result.exit_code == 0
        assert json.loads(result.stdout)["services"]
        assert "Warning" not in result.stderr

    def test_legacy_rtt_auth_without_saved_token_gives_bypass_command(
        self, monkeypatch, requests_mock
    ):
        monkeypatch.setenv("CHOO_AUTH", "")
        monkeypatch.setenv("RTT_AUTH", "dummyuser:dummypass")
        result = runner.invoke(app, ["board", "PAD"])
        assert result.exit_code == 1
        assert "RTT_AUTH" in result.stderr
        assert "old username:password format" in result.stderr
        assert "env -u RTT_AUTH choo ..." in result.stderr
        assert "choo auth" in result.stderr
        assert "dummyuser" not in result.output and "dummypass" not in result.output
        assert not requests_mock.called

    @pytest.mark.parametrize("var", ["CHOO_AUTH", "RTT_AUTH"])
    def test_remotely_rejected_env_token_never_switches_to_saved(
        self, monkeypatch, tmp_path, requests_mock, var
    ):
        self._save_token(tmp_path, "good-saved-token")
        monkeypatch.setenv(var, "revoked-env-token")
        requests_mock.get(TOKEN_URL, status_code=401)
        result = runner.invoke(app, ["board", "PAD", "--json"])
        assert result.exit_code == 1
        assert result.stdout == ""
        assert "RTT denied access" in result.stderr
        assert var in result.stderr
        assert f"env -u {var} choo ..." in result.stderr
        assert "revoked-env-token" not in result.output
        assert "old username:password" not in result.stderr
        assert requests_mock.call_count == 1
        assert (
            requests_mock.last_request.headers["Authorization"]
            == "Bearer revoked-env-token"
        )

    def test_remotely_rejected_saved_token(self, tmp_path, requests_mock):
        self._save_token(tmp_path, "expired-saved-token")
        requests_mock.get(TOKEN_URL, status_code=403)
        result = runner.invoke(app, ["board", "PAD"])
        assert result.exit_code == 1
        assert "saved token" in result.stderr
        assert "choo auth" in result.stderr
        assert "expired-saved-token" not in result.output


class TestNextArrivalsAndServiceCommands:
    def _vic_hib_payload(self, services):
        return {
            "query": {
                "location": {
                    "description": "London Victoria",
                    "shortCodes": ["VIC"],
                    "longCodes": ["TIPLOC:VICTRIC"],
                },
                "filterTo": {
                    "description": "High Brooms",
                    "shortCodes": ["HIB"],
                    "longCodes": ["TIPLOC:HIBROMS"],
                },
            },
            "services": services,
        }

    def _service(
        self,
        uid,
        dep,
        dest_name,
        dest_crs,
        dest_arr,
        *,
        run_date="2027-01-03",
        cancelled=False,
        dest_tiploc="TIPLOC:HSTNGS",
    ):
        return {
            "scheduleMetadata": {
                "identity": uid,
                "departureDate": run_date,
                "operator": {"code": "SE", "name": "Southeastern"},
                "modeType": "TRAIN",
                "inPassengerService": True,
            },
            "origin": [
                {
                    "location": {
                        "description": "London Victoria",
                        "shortCodes": ["VIC"],
                    },
                    "temporalData": {"scheduleAdvertised": dep},
                }
            ],
            "destination": [
                {
                    "location": {
                        "description": dest_name,
                        "shortCodes": [dest_crs] if dest_crs else [],
                        "longCodes": [dest_tiploc] if dest_tiploc else [],
                    },
                    "temporalData": {"scheduleAdvertised": dest_arr},
                }
            ],
            "temporalData": {
                "displayAs": "CANCELLED" if cancelled else "CALL",
                "departure": {"scheduleAdvertised": dep, "isCancelled": cancelled},
            },
        }

    @freeze_time("2027-01-02 08:15:00")
    def test_intermediate_vs_terminus_and_no_extra_requests(
        self, monkeypatch, requests_mock
    ):
        monkeypatch.setenv("CHOO_AUTH", "token")
        requests_mock.get(TOKEN_URL, json={"token": "access"})
        payload = self._vic_hib_payload(
            [
                self._service(
                    "W12345",
                    "2027-01-03T09:05:00",
                    "Hastings",
                    "HGS",
                    "2027-01-03T10:45:00",
                ),
                self._service(
                    "Q56789",
                    "2027-01-03T09:20:00",
                    "High Brooms",
                    "HIB",
                    "2027-01-03T10:08:00",
                    dest_tiploc="TIPLOC:HIBROMS",
                ),
            ]
        )
        requests_mock.get(LOCATION_URL, json=payload)
        result = runner.invoke(
            app,
            ["VIC", "HIB", "--on", "tomorrow", "--at", "09:00"],
            env={"COLUMNS": "80"},
        )
        assert result.exit_code == 0, result.output
        # One departures lookup and one arrivals lookup, however many trains.
        assert requests_mock.call_count == 4
        assert "10:45" not in result.stdout  # never show Hastings arrival as HIB
        assert "to Hastings · W12345\n" in result.stdout
        assert "to High Brooms · Q56789\n" in result.stdout
        # One command for the whole list, never repeated per train.
        assert result.stdout.count("choo service") == 1
        hint = "Stops and times: choo service UID --on 2027-01-03\n"
        assert result.stdout.endswith(hint)

    @freeze_time("2027-01-02 08:15:00")
    def test_narrow_width_and_html_match(self, monkeypatch, requests_mock):
        import re
        from html import unescape

        monkeypatch.setenv("CHOO_AUTH", "token")
        requests_mock.get(TOKEN_URL, json={"token": "access"})
        payload = self._vic_hib_payload(
            [
                self._service(
                    "W12345",
                    "2027-01-03T09:05:00",
                    "Hastings",
                    "HGS",
                    "2027-01-03T10:45:00",
                ),
            ]
        )
        requests_mock.get(LOCATION_URL, json=payload)
        env = {"COLUMNS": "36"}
        args = ["VIC", "HIB", "--on", "tomorrow", "--at", "09:00"]
        plain = runner.invoke(app, args, env=env)
        page = runner.invoke(app, [*args, "--html"], env=env)
        assert plain.exit_code == page.exit_code == 0
        # Command fits unbroken on a single 36-column line.
        assert "\nchoo service UID --on 2027-01-03\n" in plain.stdout
        assert max(map(len, plain.stdout.splitlines())) <= 36
        code = page.stdout.split("<code>")[1].split("</code>")[0]
        text = unescape(re.sub(r"<[^>]+>", "", code))
        assert text == plain.output
        assert max(map(len, text.splitlines())) <= 36
        assert code.count("data-choo-watch") == 1

    @freeze_time("2027-01-02 23:40:00")
    def test_overnight_trains_use_start_date_and_arrival_date(
        self, monkeypatch, requests_mock
    ):
        monkeypatch.setenv("CHOO_AUTH", "token")
        requests_mock.get(TOKEN_URL, json={"token": "access"})
        payload = self._vic_hib_payload(
            [
                # Started on 2027-01-02, boards after midnight, continues to Hastings
                self._service(
                    "W76945",
                    "2027-01-03T00:15:00",
                    "Hastings",
                    "HGS",
                    "2027-01-03T01:55:00",
                    run_date="2027-01-02",
                ),
                # Departs 23:50 on 2027-01-02, terminates at HIB after midnight
                self._service(
                    "Q56789",
                    "2027-01-02T23:50:00",
                    "High Brooms",
                    "HIB",
                    "2027-01-03T00:38:00",
                    run_date="2027-01-02",
                    dest_tiploc="TIPLOC:HIBROMS",
                ),
            ]
        )
        requests_mock.get(LOCATION_URL, json=payload)
        result = runner.invoke(
            app,
            ["VIC", "HIB", "--on", "2027-01-02", "--at", "23:45"],
            env={"COLUMNS": "100"},
        )
        assert result.exit_code == 0, result.output
        assert "· W76945\n" in result.stdout
        # Both started today, so the UID is enough.
        assert result.stdout.endswith("Stops and times: choo service UID\n")

    @freeze_time("2027-01-02 23:40:00")
    def test_trains_with_different_start_dates_each_show_theirs(
        self, monkeypatch, requests_mock
    ):
        monkeypatch.setenv("CHOO_AUTH", "token")
        requests_mock.get(TOKEN_URL, json={"token": "access"})
        rows = [("W76945", "2027-01-02"), ("A11111", "2027-01-03")]
        payload = self._vic_hib_payload(
            [
                self._service(
                    uid,
                    "2027-01-03T00:15:00",
                    "Hastings",
                    "HGS",
                    "2027-01-03T01:55:00",
                    run_date=run_date,
                )
                for uid, run_date in rows
            ]
        )
        requests_mock.get(LOCATION_URL, json=payload)
        result = runner.invoke(
            app, ["VIC", "HIB", "--on", "tomorrow"], env={"COLUMNS": "100"}
        )
        assert result.exit_code == 0, result.output
        for uid, run_date in rows:
            assert f"· {uid} --on {run_date}\n" in result.stdout
        assert result.stdout.endswith("choo service UID --on DATE\n")

    @freeze_time("2027-01-02 08:15:00")
    def test_two_trains_at_same_time_and_cancelled_train(
        self, monkeypatch, requests_mock
    ):
        monkeypatch.setenv("CHOO_AUTH", "token")
        requests_mock.get(TOKEN_URL, json={"token": "access"})
        payload = self._vic_hib_payload(
            [
                self._service(
                    "A11111",
                    "2027-01-03T09:05:00",
                    "Hastings",
                    "HGS",
                    "2027-01-03T10:45:00",
                ),
                self._service(
                    "B22222",
                    "2027-01-03T09:05:00",
                    "Tunbridge Wells",
                    "TBW",
                    "2027-01-03T10:02:00",
                ),
                # Cancelled train terminating at HIB must NOT show scheduled arrival
                self._service(
                    "C33333",
                    "2027-01-03T09:20:00",
                    "High Brooms",
                    "HIB",
                    "2027-01-03T10:08:00",
                    cancelled=True,
                    dest_tiploc="TIPLOC:HIBROMS",
                ),
            ]
        )
        requests_mock.get(LOCATION_URL, json=payload)
        args = ["VIC", "HIB", "--on", "tomorrow", "--at", "09:00"]
        result = runner.invoke(app, args, env={"COLUMNS": "100"})
        assert result.exit_code == 0, result.output
        assert result.stdout.count("choo service UID --on 2027-01-03") == 1
        assert "10:08" not in result.stdout
        assert result.stdout.index("A11111") < result.stdout.index("B22222")
        assert result.stdout.index("B22222") < result.stdout.index("C33333")
        # --json stays clean machine-readable JSON with crs and publicDate
        raw = runner.invoke(app, [*args, "--json"])
        assert raw.exit_code == 0
        data = json.loads(raw.stdout)
        assert len(data["services"]) == 3
        assert data["services"][2]["destination"][0]["crs"] == "HIB"
        assert data["services"][2]["destination"][0]["publicDate"] == "2027-01-03"


class TestDestinationArrivals:
    """One arrivals lookup gives each listed train's time at the destination."""

    _vic_hib_payload = TestNextArrivalsAndServiceCommands._vic_hib_payload
    _service = TestNextArrivalsAndServiceCommands._service
    ARGS = ["VIC", "HIB", "--on", "tomorrow", "--at", "09:00"]

    def _call(self, uid, clock, run_date="2027-01-03", day="2027-01-03", **timing):
        item = self._service(uid, "", "Hastings", "HGS", "", run_date=run_date)
        booked = {"scheduleAdvertised": f"{day}T{clock}:00", "isCancelled": False}
        item["temporalData"] = {"displayAs": "CALL", "arrival": booked | timing}
        return item

    def _run(self, monkeypatch, requests_mock, trains, calls, args=None, **kw):
        monkeypatch.setenv("CHOO_AUTH", "token")
        requests_mock.get(TOKEN_URL, json={"token": "access"})
        board = self._vic_hib_payload(trains)
        requests_mock.get(LOCATION_URL + "?filterTo=HIB", json=board)
        reply = kw or {"json": self._vic_hib_payload(calls)}
        self.lookup = requests_mock.get(LOCATION_URL + "?filterFrom=VIC", **reply)
        env = {"COLUMNS": "100"}
        result = runner.invoke(app, args or self.ARGS, env=env)
        assert result.exit_code == 0, result.output
        return result

    def _train(self, uid="W12345", dep="2027-01-03T09:16:00", **kw):
        end = "2027-01-03T10:45:00"
        return self._service(uid, dep, "Hastings", "HGS", end, **kw)

    @freeze_time("2027-01-02 08:15:00")
    def test_matches_each_train_by_uid_and_start_date(self, monkeypatch, requests_mock):
        result = self._run(
            monkeypatch,
            requests_mock,
            [self._train(), self._train("A11111"), self._train("B22222")],
            [
                self._call("A11111", "10:09"),
                self._call("W12345", "10:04"),
                # Same UID on another day is a different train.
                self._call("B22222", "10:20", run_date="2027-01-02"),
            ],
        )
        assert "❶ 09:16 (HIB 10:04) Scheduled" in result.stdout
        assert "❷ 09:16 (HIB 10:09) Scheduled" in result.stdout
        assert "❸ 09:16 Scheduled" in result.stdout
        assert self.lookup.call_count == 1
        # From the first departure to the end of the last journey, plus an hour.
        assert self.lookup.last_request.qs == {
            "code": ["hib"],
            "filterfrom": ["vic"],
            "timefrom": ["2027-01-03t09:16:00"],
            "timewindow": ["149"],
        }

    @freeze_time("2027-01-02 08:15:00")
    def test_loop_train_uses_the_first_call_after_boarding(
        self, monkeypatch, requests_mock
    ):
        # RTT lists the departure once per call at the destination.
        result = self._run(
            monkeypatch,
            requests_mock,
            [self._train(), self._train()],
            [self._call("W12345", t) for t in ("10:30", "09:05", "09:25")],
        )
        assert "❶ 09:16 (HIB 09:25) Scheduled" in result.stdout
        assert "❷" not in result.stdout

    @freeze_time("2027-01-02 08:15:00")
    def test_cancelled_stop_is_not_given_a_time(self, monkeypatch, requests_mock):
        result = self._run(
            monkeypatch,
            requests_mock,
            [self._train()],
            [self._call("W12345", "10:04", isCancelled=True)],
        )
        assert "❶ 09:16 (HIB cancelled) Scheduled" in result.stdout
        assert "10:04" not in result.stdout

    @freeze_time("2027-01-03 09:10:00")
    @pytest.mark.parametrize(
        "leaves, reaches, shown",
        [
            (True, True, "09:18 (HIB 10:07)"),
            (True, False, "09:18 (HIB 10:04 scheduled)"),
            (False, True, "09:16 (HIB 10:07 expected)"),
        ],
    )
    def test_forecast_and_timetable_are_not_confused(
        self, monkeypatch, requests_mock, leaves, reaches, shown
    ):
        train = self._train()
        if leaves:
            late = {"realtimeForecast": "2027-01-03T09:18:00"}
            train["temporalData"]["departure"] |= late
        late = {"realtimeForecast": "2027-01-03T10:07:00"} if reaches else {}
        calls = [self._call("W12345", "10:04", **late)]
        args = ["VIC", "HIB"]
        result = self._run(monkeypatch, requests_mock, [train], calls, args)
        assert "❶ " + shown in result.stdout

    @freeze_time("2027-01-02 23:40:00")
    def test_arrival_after_midnight_shows_its_date(self, monkeypatch, requests_mock):
        train = self._train(dep="2027-01-02T23:50:00", run_date="2027-01-02")
        calls = [self._call("W12345", "00:38", run_date="2027-01-02")]
        args = ["VIC", "HIB", "--on", "2027-01-02", "--at", "23:45"]
        result = self._run(monkeypatch, requests_mock, [train], calls, args)
        assert "❶ 23:50 (HIB 03 Jan 00:38) Scheduled" in result.stdout

    @freeze_time("2027-01-02 08:15:00")
    @pytest.mark.parametrize("html", [False, True])
    def test_departures_survive_a_failed_arrivals_lookup(
        self, monkeypatch, requests_mock, html
    ):
        args = [*self.ARGS, *(["--html"] if html else [])]
        result = self._run(
            monkeypatch, requests_mock, [self._train()], [], args, status_code=429
        )
        shown = result.stdout if html else result.stderr
        assert "Arrival times unavailable." in shown
        assert "09:16" in result.stdout and "(HIB" not in result.stdout.split("❶")[1]

    @freeze_time("2027-01-02 08:15:00")
    def test_json_makes_no_extra_request(self, monkeypatch, requests_mock):
        args = [*self.ARGS, "--json"]
        self._run(monkeypatch, requests_mock, [self._train()], [], args)
        assert not self.lookup.called

    @freeze_time("2027-01-02 08:15:00")
    def test_placeholder_is_styled_like_the_uids(self, monkeypatch, requests_mock):
        args = [*self.ARGS, "--html"]
        page = self._run(monkeypatch, requests_mock, [self._train()], [], args).stdout
        styles = [
            page.split(f">{uid}</span>")[0].rsplit("<span ", 1)[1]
            for uid in ("W12345", "UID")
        ]
        assert styles[0] == styles[1] and "color" in styles[0]
        assert "</span>choo service <span" in page  # the rest stays plain


def test_arrivals_lookup_needs_a_destination_and_a_time(mock_location):
    from traintimes.sdk import Location

    board = Location("HIB", "WAE").get()
    assert Location("HIB").arrivals_for(board) == [None]
    board.services[0].location_detail.gbtt_booked_departure = None
    asked = mock_location.call_count
    assert Location("HIB", "WAE").arrivals_for(board) == [None]
    assert mock_location.call_count == asked
