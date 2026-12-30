"""Offline and simulated terminal journeys."""

import json
from datetime import date
from io import StringIO
from unittest.mock import Mock, patch

import pytest
from rich.console import Console
from typer.testing import CliRunner

from choo.app import app
from choo.watch import follow
from traintimes.models import LocationEvent, ServiceResponse
from traintimes.ng import ResponseError, TemporaryError
from traintimes.sdk import Service


DAY = date(2026, 12, 30)
CMD = ["watch", "q43707", "--on", str(DAY)]


def call(code, **fields):
    return LocationEvent.model_validate(
        {
            "tiploc": code,
            "crs": code,
            "description": code,
            "displayAs": "CALL",
            "gbttBookedArrival": "2100",
            **fields,
        }
    )


def train(*stops, **fields):
    return ServiceResponse.model_validate(
        {
            "serviceUid": "Q43707",
            "runDate": DAY,
            "serviceType": "train",
            "atocCode": "SW",
            "atocName": "South Western",
            "isPassenger": True,
            "origin": [],
            "destination": [],
            "locations": list(stops),
            "performanceMonitored": None,
            **fields,
        }
    )


def test_progress_direction():
    actual = call("WAT", realtimeDepartureActual=True, realtimeDeparture="2032")
    last = call("VXH", realtimeArrivalActual=True, realtimeArrival="2036")
    target = call("SUR", departureCancelled=True)
    s = train(
        actual,
        last,
        call("AAA", displayAs="PASS"),
        call("BBB", callType="OPERATIONAL_ONLY"),
        call("CCC", callType="ADVERTISED_PICK_UP"),
        call("DDD", arrivalCancelled=True),
        call("EEE", gbttBookedArrival=None),
        call("CLJ"),
        target,
        call("GLD"),
    )
    p = s.progress("sur")
    assert p.last_report == last
    assert [x.crs for x in p.upcoming] == ["CLJ"]
    assert p.destination == target and not p.finished
    assert s.progress().destination.crs == "GLD"
    assert s.progress("VXH").finished


def test_no_guess():
    with pytest.raises(ValueError, match="Repeated"):
        train(call("ABC"), call("ABC")).progress("ABC")
    with pytest.raises(ValueError, match="No passenger"):
        train().progress()
    with pytest.raises(ValueError, match="No advertised"):
        train(call("PAD")).progress("GLD")


@pytest.fixture
def cli(monkeypatch):
    monkeypatch.setenv("CHOO_AUTH", "test")
    with patch.object(Service, "get") as get:
        yield get


def test_redirected_snapshot(cli):
    cli.return_value = train(
        call("WAT", realtimeDepartureActual=True, realtimeDeparture="2032"),
        call("VXH", isRequestStop=True),
        call("CLJ"),
        call("EAD"),
        call("WIM"),
        call("SUR", realtimeArrival="2103", realtimeGbttArrivalLateness=3),
        call("GLD"),
    )
    result = CliRunner().invoke(app, [*CMD, "SUR"])
    assert result.exit_code == 0, result.output
    assert cli.call_count == 1
    assert "Departed WAT" in result.output and "Next listed: VXH" in result.output
    assert "Request stop" in result.output and "1 more" in result.output
    assert "Destination: SUR" in result.output and "+3 min" in result.output
    assert "GLD" not in result.output
    assert "Refresh: choo watch Q43707 SUR --on 2026-12-30" in result.output


def test_no_live(cli):
    cli.return_value = train(
        call("SUR", arrivalCancelled=True),
        call("GLD"),
        systemStatus={"rttCore": "DEGRADED"},
    )
    result = CliRunner().invoke(app, CMD)
    assert result.exit_code == 0
    assert "No recorded" in result.output and "Scheduled" in result.output
    assert "limited" in result.output and "Stop cancelled: SUR" in result.output


@pytest.mark.parametrize("code", ["X", None])
def test_cancelled(cli, code):
    cli.return_value = train(
        call("GLD", arrivalCancelled=True, arrivalCancelReasonCode=code),
        reasons=[{"type": "CANCEL", "code": "X", "shortText": "Flooding"}],
    )
    result = CliRunner().invoke(app, CMD)
    assert result.exit_code == 0 and "Stop cancelled: GLD" in result.output
    assert "Service reasons: cancellation (Flooding)" in result.output
    assert ("(Flooding)" in result.output.splitlines()[0]) == bool(code)


def test_wrong_date_and_station(cli):
    cli.return_value = train(call("GLD"), runDate="2026-12-31")
    r = CliRunner().invoke(app, CMD)
    assert r.exit_code == 1 and "different train" in r.output
    cli.return_value = train(call("GLD"))
    r = CliRunner().invoke(app, [*CMD, "WAT"])
    assert r.exit_code == 1 and "No advertised" in r.output


def test_passed_missing_report(cli):
    cli.return_value = train(
        call("CLJ"), call("WIM", realtimeArrivalActual=True, realtimeArrival="2101")
    )
    r = CliRunner().invoke(app, [*CMD, "CLJ"])
    assert "Already passed" in r.output and "Arrival recorded" not in r.output


@pytest.fixture
def terminal(monkeypatch):
    monkeypatch.setenv("TERM", "xterm")
    stream = StringIO()
    monkeypatch.setattr(stream, "isatty", lambda: True)
    console = Console(
        file=stream, force_terminal=True, force_interactive=True, width=140
    )
    request = Service("Q43707", DAY)
    request.get = Mock()
    wait = Mock()
    monkeypatch.setattr("choo.watch.sleep", wait)
    return request, wait, console


def test_refresh_then_finish(terminal):
    req, wait, console = terminal
    req.get.side_effect = [
        train(call("GLD")),
        TemporaryError("no network"),
        train(call("GLD", realtimeArrival="2105", realtimeArrivalActual=True)),
    ]
    follow(req, None, console)
    text = console.file.getvalue()
    assert "Update unavailable" in text and "Arrival recorded" in text
    assert wait.call_count == 2 and req.get.call_count == 3
    wait.assert_called_with(90)


def test_stop_after_failures(terminal):
    req, wait, console = terminal
    req.get.side_effect = TemporaryError("offline")
    with pytest.raises(TemporaryError):
        follow(req, None, console)
    assert req.get.call_count == 3 and wait.call_count == 2


def test_no_retry_for_denial(terminal):
    req, wait, console = terminal
    req.get.side_effect = ResponseError("rate limit")
    with pytest.raises(ResponseError):
        follow(req, None, console)
    wait.assert_not_called()


def test_session_bound(terminal, monkeypatch):
    req, wait, console = terminal
    monkeypatch.setattr("choo.watch.MAX_CHECKS", 2)
    req.get.return_value = train(call("GLD"))
    follow(req, None, console)
    assert "limit reached" in console.file.getvalue()
    wait.assert_called_once_with(90)


def test_interrupt(terminal):
    req, wait, console = terminal
    req.get.return_value = train(call("GLD"))
    wait.side_effect = KeyboardInterrupt
    follow(req, None, console)
    assert "Watch stopped" in console.file.getvalue()


def test_watch_snapshot_one_call(cli):
    cli.return_value = train(
        call("WAT", realtimeDeparture="2032", realtimeDepartureActual=True),
        call("CLJ", arrivalCancelled=True),
        call("WIM", realtimeArrival="2103", realtimeGbttArrivalLateness=3),
        call(
            "SUR",
            realtimeArrival="2109",
            realtimeGbttArrivalLateness=9,
            platform="D",
            platformConfirmed=False,
        ),
        call("GLD"),
    )
    result = CliRunner().invoke(app, [*CMD, "SUR", "--json"])
    assert result.exit_code == 0 and cli.call_count == 1
    snap = json.loads(result.stdout)
    assert snap["destination"]["name"] == "SUR"
    assert snap["destination"]["delay"] == 9
    assert snap["destination"]["platform"] == "D (unconfirmed)"
    assert snap["lastReport"]["event"] == "departure"
    assert snap["upcoming"][0]["time"] == "21:03"
    assert snap["cancelled"] == ["CLJ"]
    assert snap["refresh"] == "choo watch Q43707 SUR --on 2026-12-30"
    assert snap["refresh"] in snap["text"]


def test_cancelled_snapshot(cli):
    cli.return_value = train(call("SUR", arrivalCancelled=True))
    snap = json.loads(CliRunner().invoke(app, [*CMD, "--json"]).stdout)
    assert snap["finished"] and snap["refresh"] is None
    assert snap["lastReport"] is None and snap["destination"]["status"] == "Cancelled"
    assert "Refresh" not in snap["text"]


@pytest.mark.parametrize("cancelled", [True, False])
def test_rich_watch_snapshot(cli, cancelled):
    import re
    from html import unescape

    from freezegun import freeze_time

    cli.return_value = train(
        call(
            "WAE",
            description="London Waterloo East",
            arrivalCancelled=cancelled,
            realtimeArrival="2109",
            realtimeGbttArrivalLateness=9,
            platform="D",
            platformConfirmed=False,
        )
    )
    env = {"COLUMNS": "36"}
    with freeze_time("2026-12-30 20:30:00"):
        page = CliRunner().invoke(app, [*CMD, "WAE", "--html"], env=env)
        assert page.exit_code == 0 and cli.call_count == 1
        plain = CliRunner().invoke(app, [*CMD, "WAE"], env=env)
    code = page.stdout.split("<code>")[1].split("</code>")[0]
    assert unescape(re.sub(r"<[^>]+>", "", code)) == plain.output
    assert max(map(len, plain.output.splitlines())) <= 36
    if cancelled:
        assert "data-choo-refresh" not in code and "Stop cancelled" in code
    else:
        assert 'data-choo-refresh="Q43707 WAE --on 2026-12-30"' in code
        assert plain.output.startswith("Destination: London Waterloo East")
        assert "D (unconfirmed)" in plain.output and "+9 min" in plain.output
