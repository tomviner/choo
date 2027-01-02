"""Small synthetic examples of the RTT NG contract."""

import json
from datetime import date, datetime

import pytest
import requests
from freezegun import freeze_time
from typer.testing import CliRunner

from choo.app import app
from choo.resolve import resolve_station
from traintimes.ng import BASE
from traintimes.sdk import Location, ResponseError, Service


STOP = {"description": "Moorgate", "shortCodes": ["MOG"], "longCodes": ["MRGT"]}
START = {"description": "Highbury & Islington", "shortCodes": ["HHY"]}
META = {
    "identity": "A11111",
    "departureDate": "2026-12-30",
    "operator": {"name": "Great Northern", "code": "GN"},
    "modeType": "TRAIN",
    "inPassengerService": True,
}
ARR = {
    "scheduleAdvertised": "2026-12-30T08:04:00",
    "realtimeActual": "2026-12-30T08:07:00",
}
DEP = {"scheduleAdvertised": "2026-12-30T07:56:00"}
ITEM = {
    "scheduleMetadata": META,
    "origin": [{"location": START, "temporalData": DEP}],
    "destination": [{"location": STOP, "temporalData": ARR}],
    "locationMetadata": {"platform": {"actual": "0"}},
    "temporalData": {"arrival": ARR, "displayAs": "CALL"},
}
BOARD = {"query": {"location": STOP, "filterFrom": START}, "services": [ITEM]}


@pytest.fixture
def api(requests_mock, tmp_path):
    folder = tmp_path / "choo"
    folder.mkdir()
    (folder / "auth").write_text("refresh")
    requests_mock.get(BASE + "api/get_access_token", json={"token": "short"})
    requests_mock.get(BASE + "gb-nr/location", json=BOARD)
    return requests_mock


def test_arrival_board(api):
    result = CliRunner().invoke(
        app,
        ["board", "HHY", "MOG", "--arrivals", "--at", "08:00", "--on", "2026-12-30"],
    )
    assert result.exit_code == 0
    assert "08:07" in result.output and "+3 min" in result.output
    assert "FROM" in result.output and "Highbury" in result.output
    exchange, query = api.request_history
    assert exchange.headers["Authorization"] == "Bearer refresh"
    assert query.headers["Authorization"] == "Bearer short"
    assert query.qs == {
        "code": ["mog"],
        "filterfrom": ["hhy"],
        "timefrom": ["2026-12-30t08:00:00"],
    }
    assert "short" not in query.url and "refresh" not in query.url


def test_arrival_next(api):
    result = CliRunner().invoke(app, ["next", "HHY", "MOG", "--arrivals"])
    assert result.exit_code == 0
    assert "08:07" in result.output
    assert (
        Location("MOG", arrivals=True).get().services[0].location_detail.platform == "0"
    )
    assert api.last_request.qs == {"code": ["mog"]}


def test_filtered_departures(api):
    api.get(
        BASE + "gb-nr/location",
        json={
            "query": {"location": START, "filterTo": STOP},
            "services": [
                ITEM,
                dict(
                    ITEM,
                    temporalData={
                        "departure": DEP,
                        "displayAs": "CALL",
                        "scheduledCallType": "ADVERTISED_SET_DOWN",
                    },
                ),
                dict(ITEM, temporalData={"departure": DEP, "displayAs": "CANCELLED"}),
            ],
        },
    )
    board = Location("HHY", "MOG", date(2026, 12, 30)).get()
    assert api.last_request.qs == {
        "code": ["hhy"],
        "filterto": ["mog"],
        "timefrom": ["2026-12-30t00:00:00"],
        "timewindow": ["1439"],
    }
    assert len(board.services) == 1
    assert board.services[0].location_detail.display_as == "CANCELLED_CALL"
    assert board.filter.to.crs == "MOG"


def test_service(api):
    api.get(
        BASE + "gb-nr/service",
        json={
            "service": dict(
                ITEM,
                locations=[
                    {
                        "location": START,
                        "temporalData": {"departure": DEP, "displayAs": "CALL"},
                    },
                    dict(ITEM, location=STOP),
                ],
            )
        },
    )
    service = Service("A11111", datetime(2026, 12, 30)).get()
    assert api.last_request.qs == {
        "identity": ["a11111"],
        "departuredate": ["2026-12-30"],
    }
    assert service.locations[1].realtime_arrival_actual
    assert service.locations[0].gbtt_booked_departure == "0756"
    assert service.destination[0].description == "Moorgate"


@pytest.mark.parametrize(
    "response,message",
    [
        ({"status_code": 429, "headers": {"Retry-After": "30"}}, "30s"),
        ({"status_code": 429}, "Try later"),
        ({"status_code": 500}, "HTTP 500"),
        ({"status_code": 403}, "denied"),
        ({"exc": requests.Timeout}, "reach"),
        ({"text": "not-json"}, "Invalid JSON"),
        ({"json": {}}, "did not issue"),
    ],
)
def test_failed_exchange(api, response, message):
    api.get(BASE + "api/get_access_token", **response)
    with pytest.raises(ResponseError, match=message):
        Location("PAD").get()
    assert api.call_count == 1


def test_bad_payloads(api):
    api.get(BASE + "gb-nr/service", json={})
    api.get(BASE + "gb-nr/location", json={})
    with pytest.raises(ResponseError, match="station response"):
        Location("PAD").get()
    with pytest.raises(ResponseError, match="service response"):
        Service("A11111", date.today()).get()


def test_documented_route():
    assert resolve_station("kings cross") == "KGX"
    assert resolve_station("york") == "YRK"
    assert resolve_station("London Paddngton") == "PAD"


def run_cli(*args):
    result = CliRunner().invoke(app, list(args), env={"COLUMNS": "140"})
    assert result.exit_code == 0, result.output
    return result.stdout


@pytest.mark.parametrize(
    "health,extra,label",
    [
        ({"rttCore": "SCHEDULE_ONLY"}, {}, "Scheduled"),
        ({"rttCore": "REALTIME_DEGRADED"}, {}, "Scheduled"),
        ({"realtimeNetworkRail": "REALTIME_DATA_NONE"}, {}, "Scheduled"),
        ({"realtimeNetworkRail": "REALTIME_DATA_LIMITED"}, {}, "Scheduled"),
        ({}, {"realtimeNoReport": True}, "No report"),
        ({}, {"realtimeForecast": None}, "Scheduled"),
        ({}, {"realtimeForecast": "2026-12-30T07:50:00"}, "Scheduled"),
    ],
)
@freeze_time("2026-12-30 07:51")
def test_unreliable_predictions(api, health, extra, label):
    dep = dict(
        DEP, realtimeForecast="2026-12-30T07:56:00", realtimeAdvertisedLateness=0
    )
    dep.update(extra)
    event = dict(displayAs="CALL", departure=dep, status="AT_PLATFORM")
    service = dict(ITEM, temporalData=event)
    api.get(
        BASE + "gb-nr/location",
        json=dict(BOARD, systemStatus=health, services=[service]),
    )
    api.get(
        BASE + "gb-nr/service",
        json=dict(
            systemStatus=health,
            service=dict(ITEM, locations=[dict(service, location=START)]),
        ),
    )
    for args in [("next", "HHY", "MOG"), ("board", "HHY"), ("service", "A11111")]:
        text = run_cli(*args)
        assert label in text and "07:56" in text
        assert ("RTT data limited" in text) == bool(health)
        assert "On time" not in text and "AT PLATFORM" not in text
        result = json.loads(run_cli(*args, "--json"))
        assert result["systemStatus"].items() >= health.items()
        detail = (
            result["locations"][0]
            if "locations" in result
            else result["services"][0]["locationDetail"]
        )
        assert detail["realtimeDeparture"] is None
        assert detail["realtimeGbttDepartureLateness"] is None
        assert detail["realtimeDepartureNoReport"] == extra.get("realtimeNoReport")
        assert not detail["realtimeActivated"] and not detail["platformConfirmed"]
        assert detail["serviceLocation"] is None


@pytest.mark.parametrize(
    "display", ["CALL", "TERMINATES", "STARTS", "DIVERTED", "CANCELLED"]
)
def test_partial_cancellation(api, display):
    dep = dict(
        DEP,
        isCancelled=display == "CALL",
        cancellationReasonCode="TB",
        realtimeForecast="2026-12-30T07:56:00",
    )
    arr = dict(ARR, realtimeAdvertisedLateness=3)
    event = dict(displayAs=display, departure=dep, arrival=arr)
    reason = {"type": "CANCEL", "code": "TB", "shortText": "[signal]", "longText": None}
    item = dict(ITEM, temporalData=event, reasons=[reason])
    api.get(BASE + "gb-nr/location", json=dict(BOARD, services=[item]))
    api.get(
        BASE + "gb-nr/service",
        json=dict(
            service=dict(ITEM, reasons=[reason], locations=[dict(item, location=STOP)])
        ),
    )
    for cmd in ("next", "board"):
        args = (cmd, "HHY", "MOG")
        text = run_cli(*args)
        assert "[signal]" in text
        assert ("Cancelled" in text) == (display != "STARTS")
        assert ("Cancelled" in run_cli(*args, "--arrivals")) == (
            display not in ("CALL", "TERMINATES")
        )
    result = run_cli("service", "A11111")
    assert "Cancelled" in result and "[signal]" in result
    assert ("Actual +3 min" in result) == (display in ("CALL", "TERMINATES"))
    detail = json.loads(run_cli("service", "A11111", "--json"))["locations"][0]
    assert detail["departureCancelled"] == (display != "STARTS")
    assert detail["arrivalCancelled"] == (display not in ("CALL", "TERMINATES"))
    assert detail["cancelReasonCode"] == "TB"


@freeze_time("2026-07-14 22:59")
def test_overnight_prediction_and_reported_time(api):
    dep = dict(
        scheduleAdvertised="2026-07-14T23:58:00+01:00",
        realtimeForecast="2026-07-14T23:02:00Z",
    )
    item = dict(ITEM, temporalData=dict(departure=dep, displayAs="CALL"))
    api.get(BASE + "gb-nr/location", json=dict(BOARD, services=[item]))
    assert "00:02 Plat 0 Expected +4 min" in run_cli("next", "HHY", "MOG")
    dep["realtimeActual"] = dep["scheduleAdvertised"]
    api.get(BASE + "gb-nr/location", json=dict(BOARD, services=[item]))
    assert "23:58 Plat 0 Actual On time" in run_cli("next", "HHY", "MOG")


@pytest.mark.parametrize(
    "arrivals,station,key", [(True, "MOG", "from"), (False, "HHY", "to")]
)
def test_empty_window_respects_station_and_explicit_date(api, arrivals, station, key):
    api.get(BASE + "gb-nr/location", status_code=204)
    args = ["board", "HHY", "MOG", "--on", "2026-12-30"]
    if arrivals:
        args.append("--arrivals")
    data = json.loads(run_cli(*args, "--json"))
    assert data["services"] == []
    assert data["location"]["crs"] == station
    assert data["filter"][key]["crs"] == ("HHY" if arrivals else "MOG")
    assert api.call_count == 2
    assert "No trains found" in run_cli(*args)


def test_empty_window_falls_back_but_invalid_payload_does_not(api):
    api.get(
        BASE + "gb-nr/location",
        [{"status_code": 204}, {"json": BOARD}, {"text": "null"}],
    )
    assert "08:07" in run_cli("next", "HHY", "MOG", "--arrivals")
    with pytest.raises(ResponseError, match="station response"):
        Location("HHY").get()
    api.get(BASE + "gb-nr/service", status_code=204)
    with pytest.raises(ResponseError, match="HTTP 204"):
        Service("A11111", date.today()).get()


def test_bad_uid_is_usage_error_without_exchange(api):
    result = CliRunner().invoke(app, ["service", "123", "--json"])
    assert result.exit_code == 2
    assert "G54821" in result.stderr
    assert not result.stdout and not api.called


def test_lowercase_service_uid(api):
    api.get(BASE + "gb-nr/service", json={"service": dict(ITEM, locations=[])})
    assert json.loads(run_cli("service", "a11111", "--json"))["serviceUid"] == "A11111"
    assert "identity=A11111" in api.last_request.url


@pytest.mark.parametrize("args", [[], ["choo"], ["next", "HHY", "MOG"], ["HHY", "MOG"]])
@pytest.mark.parametrize("count", ["0", "-1"])
def test_nonpositive_counts_do_not_query(api, args, count):
    result = CliRunner().invoke(app, [*args, "-n", count])
    assert result.exit_code == 2
    assert not api.called


def test_bad_default_count_does_not_replace_saved_value(api):
    run_cli("config", "next.count", "3")
    result = CliRunner().invoke(app, ["config", "next.count", "0"])
    assert result.exit_code == 2
    assert run_cli("config", "next.count").strip() == "3"


@pytest.mark.parametrize("command", ["board", "next"])
@pytest.mark.parametrize("fallback", ["trains", "empty", "failed"])
def test_tomorrow_does_not_silence_current_disruption(api, command, fallback):
    today = dict(
        BOARD,
        services=[],
        systemStatus={"rttCore": "DEGRADED"},
        reasons=[{"type": "CANCEL", "shortText": "Line blocked"}],
    )
    tomorrow = {
        "trains": {"json": BOARD},
        "empty": {"status_code": 204},
        "failed": {"status_code": 503},
    }[fallback]
    api.get(BASE + "gb-nr/location", [{"json": today}, tomorrow])
    result = CliRunner().invoke(app, [command, "HHY", "MOG", "--arrivals", "--json"])
    assert result.exit_code == 0
    data = json.loads(result.stdout)
    if fallback == "trains":
        assert data["services"] and not data["reasons"]
        assert "Line blocked" in result.stderr and "RTT data limited" in result.stderr
        assert result.stderr.index("Line blocked") < result.stderr.index("Showing")
    else:
        assert not data["services"]
        assert data["reasons"][0]["shortText"] == "Line blocked"
        assert data["systemStatus"]["rttCore"] == "DEGRADED"
        assert ("Could not check tomorrow" in result.stderr) == (fallback == "failed")


def test_tomorrow_warnings_stay_with_their_window(api):
    limited = dict(BOARD, services=[], systemStatus={"rttCore": "DEGRADED"})
    api.get(BASE + "gb-nr/location", [{"status_code": 204}, {"json": limited}])
    result = CliRunner().invoke(app, ["board", "HHY"])
    assert result.exit_code == 0
    assert "tomorrow" in result.stderr and "RTT data limited" in result.stderr
    assert "RTT data limited" not in result.stdout


@freeze_time("2026-07-01 23:30:00")
def test_london_midnight(api):
    api.get(BASE + "gb-nr/location", [{"status_code": 204}, {"json": BOARD}])
    result = CliRunner().invoke(app, ["board", "MOG", "--arrivals"])
    assert result.exit_code == 0
    assert "Thursday at 00:30" in result.stderr
    assert api.last_request.qs["timefrom"] == ["2026-07-03t00:00:00"]
    run_cli("board", "MOG", "--arrivals", "--at", "08:00")
    assert api.last_request.qs["timefrom"] == ["2026-07-02t08:00:00"]


@pytest.mark.parametrize("day", ["2026-03-29", "2026-10-25"])
def test_clock_change_hour_needs_clarification(api, day):
    result = CliRunner().invoke(app, ["board", "PAD", "--on", day, "--at", "01:30"])
    assert result.exit_code == 2 and "clock" in result.stderr.lower()
    with pytest.raises(ValueError, match="clock"):
        Location("PAD", when=datetime.fromisoformat(day + "T01:30"))
    assert not api.called


@pytest.mark.parametrize(
    "instant,expected",
    [
        ("2026-01-01T00:30:00+02:00", "2025-12-31T22:30:00+00:00"),
        ("2026-07-01T23:30:00+00:00", "2026-07-02T00:30:00+01:00"),
        ("2026-10-25T00:30:00+00:00", "2026-10-25T01:30:00+01:00"),
        ("2026-10-25T01:30:00+00:00", "2026-10-25T01:30:00+00:00"),
    ],
)
def test_aware_sdk_time_keeps_instant(api, instant, expected):
    Location("MOG", when=datetime.fromisoformat(instant)).get()
    assert api.last_request.qs["timefrom"] == [expected.lower()]
    service = Service("A11111", datetime.fromisoformat(instant))
    assert service.params["departureDate"] == expected[:10]


def test_naive_service_date_needs_no_clock_disambiguation():
    service = Service("A11111", datetime(2026, 10, 25, 1, 30))
    assert service.params["departureDate"] == "2026-10-25"


@pytest.mark.parametrize(
    "day,minutes", [("2026-03-29", "1379"), ("2026-10-25", "1439")]
)
def test_clock_change_date_window(api, day, minutes):
    Location("PAD", when=date.fromisoformat(day)).get()
    assert api.last_request.qs["timewindow"] == [minutes]


@pytest.mark.parametrize(
    "platform,health,display,number,confirmed,changed,label",
    [
        ({"planned": "1", "actual": "0"}, {}, "CALL", "0", True, True, "0 (changed)"),
        ({"planned": "0", "actual": "0"}, {}, "CALL", "0", True, False, "0"),
        ({"actual": "2"}, {}, "CALL", "2", True, None, "2"),
        ({"planned": "0"}, {}, "CALL", "0", False, None, "0 (unconfirmed)"),
        (
            {"planned": "1", "forecast": "3"},
            {},
            "CALL",
            "3",
            False,
            None,
            "3 (unconfirmed)",
        ),
        ({}, {}, "CALL", None, False, None, ""),
        ({"planned": "1", "actual": "2"}, {}, "CANCELLED", None, False, None, ""),
        (
            {"planned": "1", "actual": "2"},
            {"rttCore": "REALTIME_DEGRADED"},
            "CALL",
            "2",
            False,
            None,
            "",
        ),
    ],
)
def test_platform_advice(
    api, platform, health, display, number, confirmed, changed, label
):
    item = dict(
        ITEM,
        locationMetadata={"platform": platform},
        temporalData={"displayAs": display, "arrival": ARR},
    )
    api.get(
        BASE + "gb-nr/location", json=dict(BOARD, services=[item], systemStatus=health)
    )
    api.get(
        BASE + "gb-nr/service",
        json=dict(
            systemStatus=health,
            service=dict(ITEM, locations=[dict(item, location=STOP)]),
        ),
    )
    args = ("HHY", "MOG", "--arrivals")
    event = Location("MOG", arrivals=True).get().services[0].location_detail
    assert event.platform == number
    assert event.platform_confirmed is confirmed
    assert event.platform_changed is changed
    assert (
        json.loads(run_cli("board", *args, "--json"))["services"][0]["locationDetail"][
            "platformChanged"
        ]
        is changed
    )
    board = run_cli("board", *args)
    row = next(line for line in board.splitlines() if "08:0" in line)
    assert row.split("│")[3].strip() == label
    for text in [run_cli("next", *args), run_cli("service", "A11111")]:
        if label:
            assert f"Plat {label}" in text
        else:
            assert "Plat " not in text
        assert ("(changed)" in text) == (changed is True)
        assert ("(unconfirmed)" in text) == ("unconfirmed" in label)


def test_mixed_case_journey_codes(api):
    run_cli("pad", "rDg", "--on", "today")
    assert api.last_request.qs["code"] == ["pad"]
    assert api.last_request.qs["filterto"] == ["rdg"]


@pytest.mark.parametrize(
    "route",
    [
        ["HHY", "MOG"],
        ["next", "HHY", "MOG"],
        ["board", "HHY", "MOG"],
        ["choo"],
        ["choo", "board"],
    ],
)
def test_options_before_route(api, monkeypatch, route):
    monkeypatch.setenv("CHOO_ALIAS_WORK", "HHY")
    monkeypatch.setenv("CHOO_ALIAS_HOME", "MOG")
    result = run_cli(
        "--on", "2026-12-30", "-t", "08:00", "--arrivals", "--json", *route
    )
    assert api.last_request.qs == {
        "code": ["mog"],
        "filterfrom": ["hhy"],
        "timefrom": ["2026-12-30t08:00:00"],
    }
    assert json.loads(result)["location"]["crs"] == "MOG"


def test_count_before_route_and_explicit_time_override(api):
    api.get(BASE + "gb-nr/location", json=dict(BOARD, services=[ITEM, ITEM]))
    result = run_cli(
        "-n",
        "1",
        "--at",
        "07:30",
        "HHY",
        "MOG",
        "--arrivals",
        "--json",
        "--at",
        "08:00",
    )
    assert api.last_request.qs["timefrom"][0].endswith("t08:00:00")
    assert len(json.loads(result)["services"]) == 1


def test_unsupported_leading_option_does_not_send_request(api):
    result = CliRunner().invoke(app, ["--arrivals", "service", "A11111"])
    assert result.exit_code == 2
    assert not api.called


@pytest.mark.parametrize(
    "mode,kind,passenger,label",
    [
        ("REPLACEMENT_BUS", "bus", True, "Replacement bus"),
        ("SCHEDULED_BUS", "bus", True, "Scheduled bus"),
        ("BUS", "bus", True, "Bus"),
        ("SHIP", "ship", True, "Ship"),
        ("TRAIN", "train", False, "Not for passengers"),
        ("TRAIN", "train", True, ""),
    ],
)
def test_passenger_mode(api, mode, kind, passenger, label):
    meta = dict(META, modeType=mode, inPassengerService=passenger)
    item = dict(ITEM, scheduleMetadata=meta)
    api.get(BASE + "gb-nr/location", json=dict(BOARD, services=[item]))
    api.get(
        BASE + "gb-nr/service",
        json={"service": dict(item, locations=[dict(item, location=STOP)])},
    )
    board = Location("MOG", arrivals=True).get()
    details = Service("A11111", date(2026, 12, 30)).get()
    for service in [board.services[0], details]:
        assert service.service_type == kind
        assert service.is_passenger is passenger
        assert service.mode_type == mode
        assert service.model_dump(by_alias=True)["modeType"] == mode
    for args in [
        ("next", "HHY", "MOG", "--arrivals"),
        ("board", "MOG", "--arrivals"),
        ("service", "A11111"),
    ]:
        text = run_cli(*args)
        assert label in text and "+3 min" in text
        assert ("Not for passengers" in text) != passenger
        if not passenger:
            assert "Plat 0" not in text
    if mode == "REPLACEMENT_BUS":
        item["temporalData"] = dict(ITEM["temporalData"], displayAs="CANCELLED")
        api.get(BASE + "gb-nr/location", json=dict(BOARD, services=[item]))
        text = run_cli("next", "HHY", "MOG", "--arrivals")
        assert label in text and "Cancelled" in text


def test_train_with_multiple_advertised_endpoints(api):
    def pair(name):
        return {"location": {"description": name}, "temporalData": {}}

    item = dict(
        ITEM,
        origin=[pair("Ely"), pair("Kings Lynn")],
        destination=[pair("Brighton"), pair("Hove"), pair("Hove")],
        temporalData=dict(displayAs="CALL", departure=DEP, arrival=ARR),
    )
    api.get(BASE + "gb-nr/location", json=dict(BOARD, services=[item]))
    api.get(BASE + "gb-nr/service", json={"service": dict(item, locations=[])})
    for cmd in ("next", "board"):
        dep = run_cli(cmd, "HHY", "MOG")
        arr = run_cli(cmd, "HHY", "MOG", "--arrivals")
        assert "Brighton / Hove" in dep and dep.count("Hove") == 1
        assert "Ely / Kings Lynn" in arr
    assert "Ely / Kings Lynn → Brighton / Hove" in run_cli("service", "A11111")


def association(kind, public=True):
    return {"associationData": {"associationType": kind, "isPublic": public}}


@pytest.mark.parametrize(
    "kind,label",
    [
        ("DIVIDE_INTO", "Splits here"),
        ("DIVIDE_FROM", "Splits here"),
        ("JOIN_INTO", "Joins here"),
        ("JOIN_FROM", "Joins here"),
    ],
)
def test_advertised_association(api, kind, label):
    stop = dict(
        ITEM,
        location=STOP,
        associatedServices=[
            association(kind),
            association(kind),
            association("FORM_FROM"),
            association("JOIN_INTO", False),
            association("DIVIDE_INTO", "false"),
            association("DIVIDE_FROM", None),
            {},
            {"associationData": None},
        ],
    )
    api.get(BASE + "gb-nr/service", json={"service": dict(ITEM, locations=[stop])})
    result = run_cli("service", "A11111")
    assert result.count(label) == 1
    assert ("check your coach" in result) == kind.startswith("DIVIDE")
    detail = json.loads(run_cli("service", "A11111", "--json"))["locations"][0]
    assert detail["publicAssociations"] == [kind]


@pytest.mark.parametrize(
    "display", ["CANCELLED", "DIVERTED", "TERMINATES", "STARTS", "PASS"]
)
def test_no_split_advice_for_altered_or_passing_calls(api, display):
    stop = dict(
        ITEM,
        location=STOP,
        associatedServices=[association("DIVIDE_INTO")],
        temporalData=dict(ITEM["temporalData"], displayAs=display),
    )
    api.get(BASE + "gb-nr/service", json={"service": dict(ITEM, locations=[stop])})
    assert "Splits" not in run_cli("service", "A11111")


@pytest.mark.parametrize("flag", [True, False, None])
def test_request_stop(api, flag):
    item = dict(ITEM, location=STOP, locationMetadata={"isRequestStop": flag})
    api.get(BASE + "gb-nr/location", json=dict(BOARD, services=[item]))
    api.get(BASE + "gb-nr/service", json={"service": dict(ITEM, locations=[item])})
    for args in [
        ("next", "HHY", "MOG", "--arrivals"),
        ("board", "MOG", "--arrivals"),
        ("service", "A11111"),
    ]:
        assert ("Request stop" in run_cli(*args)) == bool(flag)
    event = Location("MOG", arrivals=True).get().services[0].location_detail
    assert event.is_request_stop is flag
    assert (
        json.loads(run_cli("service", "A11111", "--json"))["locations"][0][
            "isRequestStop"
        ]
        is flag
    )


@pytest.mark.parametrize(
    "restriction,arrivals,departures,label,clock",
    [
        ("ADVERTISED_SET_DOWN", True, False, "Set down only", "08:07"),
        ("ADVERTISED_PICK_UP", False, True, "Pick up only", "08:10"),
        ("OPERATIONAL_ONLY", False, False, "Not a passenger stop", None),
    ],
)
def test_restricted_calls(api, restriction, arrivals, departures, label, clock):
    temporal = dict(
        ITEM["temporalData"],
        departure={"scheduleAdvertised": "2026-12-30T08:10:00"},
        scheduledCallType="ADVERTISED_OPEN",
        realtimeCallType=restriction,
    )
    item = dict(ITEM, location=STOP, temporalData=temporal)
    api.get(BASE + "gb-nr/location", json=dict(BOARD, services=[item]))
    api.get(BASE + "gb-nr/service", json={"service": dict(ITEM, locations=[item])})
    assert bool(Location("MOG", arrivals=True).get().services) == arrivals
    assert bool(Location("MOG").get().services) == departures
    text = run_cli("service", "A11111")
    assert label in text
    if clock:
        assert clock in text
    else:
        assert "Plat " not in text
    assert Service("A11111", date.today()).get().locations[0].call_type == restriction


def test_cancelled_request_stop_keeps_cancellation(api):
    item = dict(
        ITEM,
        location=STOP,
        locationMetadata={"isRequestStop": True},
        temporalData=dict(
            ITEM["temporalData"],
            displayAs="CANCELLED",
            scheduledCallType="ADVERTISED_OPEN",
            realtimeCallType="OPERATIONAL_ONLY",
        ),
    )
    api.get(BASE + "gb-nr/location", json=dict(BOARD, services=[item]))
    api.get(BASE + "gb-nr/service", json={"service": dict(ITEM, locations=[item])})
    for args in [("board", "MOG", "--arrivals"), ("service", "A11111")]:
        text = run_cli(*args)
        assert "Cancelled" in text and "Request stop" not in text


def test_call_without_public_times(api):
    stop = dict(ITEM, location=STOP, temporalData={"displayAs": "CALL"})
    api.get(BASE + "gb-nr/service", json={"service": dict(ITEM, locations=[stop])})
    text = run_cli("service", "A11111")
    assert "Moorgate" in text and "No advertised time" in text
    assert "Plat " not in text


def test_empty_200_window_preserves_query_and_notices(api):
    # A live VIC-BOG query returned 200 with a window and no services key.
    query = dict(
        location=START,
        filterTo=STOP,
        timeFrom="2026-12-30T10:00:00+00:00",
        timeTo="2026-12-30T11:00:00+00:00",
    )
    api.get(
        BASE + "gb-nr/location",
        json={
            "query": query,
            "systemStatus": {"rttCore": "SCHEDULE_ONLY"},
            "reasons": [{"type": "CANCEL", "shortText": "Line blocked"}],
        },
    )
    args = ["board", "HHY", "MOG", "--on", "2026-12-30", "--at", "10:00"]
    result = run_cli(*args)
    assert "No trains found" in result and "Line blocked" in result
    assert "RTT data limited" in result
    assert api.call_count == 2
    data = json.loads(run_cli(*args, "--json"))
    assert data["services"] == [] and data["filter"]["to"]["crs"] == "MOG"


@pytest.mark.parametrize(
    "extra", [{}, {"services": {}}, {"services": False}, {"services": ""}]
)
def test_incomplete_board_is_not_an_empty_window(api, extra):
    api.get(BASE + "gb-nr/location", json=dict(query={"location": START}, **extra))
    with pytest.raises(ResponseError, match="station response"):
        Location("HHY").get()
    assert api.call_count == 2


@freeze_time("2026-12-30 00:05")
def test_mixed_origin_dates(api):
    night = dict(
        ITEM,
        scheduleMetadata=dict(META, identity="W76945", departureDate="2026-12-29"),
        temporalData=dict(
            displayAs="CALL", departure={"scheduleAdvertised": "2026-12-30T00:26:00"}
        ),
    )
    day = dict(ITEM, temporalData=dict(displayAs="CALL", departure=DEP))
    api.get(BASE + "gb-nr/location", json=dict(BOARD, services=[night, day]))
    api.get(BASE + "gb-nr/service", json={"service": dict(night, locations=[])})
    args = ["board", "RDG", "--at", "00:05"]
    output = run_cli(*args)
    assert "W76945" in output and "--on" in output
    assert output.index("2026-12-29") < output.index("A11111")
    assert output.index("A11111") < output.index("2026-12-30")
    assert "choo service W76945 --on 2026-12-29" in output
    first = json.loads(run_cli(*args, "--json"))["services"][0]
    assert first["runDate"] == "2026-12-29"
    run_cli("service", first["serviceUid"], "--on", first["runDate"])
    assert api.last_request.qs == {
        "identity": ["w76945"],
        "departuredate": ["2026-12-29"],
    }
    train = Location("RDG").get().services[0]
    assert Service(train.service_uid, train.run_date).get().run_date == date(
        2026, 12, 29
    )
    assert api.last_request.qs["departuredate"] == ["2026-12-29"]


@freeze_time("2026-12-30")
def test_today_needs_no_origin_hint(api):
    assert "--on" not in run_cli("board", "MOG", "--arrivals")
    assert "choo service" in run_cli("help")
    assert api.call_count == 2


@freeze_time("2026-12-29")
def test_one_origin_date_per_board(api):
    board = run_cli("board", "MOG", "--arrivals", "--on", "tomorrow")
    assert "choo service A11111 --on 2026-12-30" in board


@freeze_time("2026-07-14 23:03")
def test_board_and_service_distinguish_midnight_in_british_summer_time(api):
    # The UTC day does not change. The UK calendar day does.
    timing = dict(
        scheduleAdvertised="2026-07-14T22:58:00Z",
        realtimeActual="2026-07-14T23:02:00Z",
    )
    item = dict(
        ITEM,
        scheduleMetadata=dict(META, departureDate="2026-07-14"),
        temporalData=dict(arrival=timing, displayAs="CALL"),
    )
    api.get(BASE + "gb-nr/location", json=dict(BOARD, services=[item]))
    api.get(
        BASE + "gb-nr/service",
        json={"service": dict(item, locations=[dict(item, location=STOP)])},
    )
    assert "15 Jul 00:02" in run_cli("HHY", "MOG", "--arrivals", "--on", "2026-07-14")
    assert "15 Jul" in run_cli("board", "MOG", "--arrivals", "--on", "2026-07-14")
    assert "23:58 → 15 Jul 00:02" in run_cli("service", "A11111")
    call = Service("A11111", date(2026, 7, 14)).get().locations[0]
    assert call.gbtt_booked_arrival_date == date(2026, 7, 14)
    assert call.realtime_arrival_date == date(2026, 7, 15)
    assert call.realtime_arrival == "0002"


@freeze_time("2026-12-30")
@pytest.mark.parametrize("cancelled", [False, True])
def test_next_day_departure_with_unusable_prediction(api, cancelled):
    timing = dict(
        scheduleAdvertised="2027-01-01T00:05:00",
        realtimeForecast="2027-01-02T00:05:00",
        realtimeNoReport=True,
        isCancelled=cancelled,
    )
    item = dict(
        ITEM,
        scheduleMetadata=dict(META, departureDate="2026-12-31"),
        temporalData=dict(departure=timing, displayAs="CALL"),
    )
    api.get(BASE + "gb-nr/location", json=dict(BOARD, services=[item]))
    args = ["HHY", "MOG", "--on", "tomorrow", "--at", "23:55"]
    output = run_cli(*args)
    assert "01 Jan 00:05" in output and "02 Jan" not in output
    assert ("Cancelled" if cancelled else "No report") in output
    detail = json.loads(run_cli(*args, "--json"))["services"][0]["locationDetail"]
    assert detail["gbttBookedDepartureDate"] == "2027-01-01"
    assert detail["realtimeDepartureDate"] is None
    assert "01 Jan" not in run_cli("HHY", "MOG", "--on", "2027-01-01")


@pytest.mark.parametrize("command", ["board", "next"])
def test_board_reasons_are_not_a_train_cancellation(api, command):
    unknown = {"type": "CANCEL", "code": "ZW", "shortText": "unknown reason"}
    reasons = [unknown, unknown, {"type": "DELAY", "longText": "Signal fault"}]
    api.get(BASE + "gb-nr/location", json=dict(BOARD, reasons=reasons))
    args = [command, "HHY", "MOG", "--arrivals"]
    output = run_cli(*args)
    assert (
        "Board reasons: cancellation (unknown reason); delay (Signal fault)" in output
    )
    assert output.count("unknown reason") == 1
    assert "Cancelled" not in output and "Actual" in output
    data = json.loads(run_cli(*args, "--json"))
    assert data["reasons"][0]["code"] == "ZW"
    assert not data["services"][0]["locationDetail"]["arrivalCancelled"]


def test_reason_is_scoped_to_service_not_board(api):
    service = dict(
        ITEM, locations=[], reasons=[{"type": "DELAY", "code": "AB"}, {"type": "OTHER"}]
    )
    api.get(BASE + "gb-nr/service", json={"service": service})
    output = run_cli("service", "A11111")
    assert "Service reasons: delay (AB)" in output
    assert "Board reasons" not in output and "None" not in output


@pytest.mark.parametrize(
    "count, valid",
    [
        (1, 1),
        (10, 10),
        (None, None),
        (0, None),
        (-1, None),
        (True, None),
        ("10", None),
        (2.5, None),
    ],
)
@freeze_time("2026-12-30 07:50")
def test_reported_coaches_per_stop(api, count, valid):
    meta = dict(ITEM["locationMetadata"], numberOfVehicles=count)
    dep = dict(DEP, realtimeForecast=DEP["scheduleAdvertised"])
    item = dict(
        ITEM, locationMetadata=meta, temporalData=dict(departure=dep, displayAs="CALL")
    )
    api.get(BASE + "gb-nr/location", json=dict(BOARD, services=[item]))
    api.get(
        BASE + "gb-nr/service",
        json={
            "service": dict(
                ITEM, locations=[dict(item, location=START), dict(ITEM, location=STOP)]
            )
        },
    )
    calls = Service("A11111", date(2026, 12, 30)).get().locations
    assert [call.number_of_vehicles for call in calls] == [valid, None]
    data = json.loads(run_cli("board", "HHY", "--json"))["services"][0]
    assert data["locationDetail"]["numberOfVehicles"] == valid
    for command in ["board", "next"]:
        text = run_cli(command, "HHY", "MOG")
        if valid:
            assert ("1 coach" if valid == 1 else "10 coaches") in text
            assert "1 coaches" not in text
            assert ("0 · " in text) == (command == "next")
        else:
            assert "coach" not in text


@pytest.mark.parametrize(
    "case",
    [
        "cancelled",
        "arrived",
        "departed",
        "degraded",
        "planned",
        "bus",
        "staff",
        "unconfirmed",
        "split",
    ],
)
@freeze_time("2026-12-30 07:56")
def test_no_boarding_length_when_unreliable_or_irrelevant(api, case):
    meta = dict(
        META,
        inPassengerService=case != "staff",
        modeType="REPLACEMENT_BUS" if case == "bus" else "TRAIN",
    )
    dep = dict(DEP, isCancelled=case == "cancelled")
    if case != "planned":
        dep["realtimeForecast"] = DEP["scheduleAdvertised"]
    if case == "departed":
        dep["realtimeActual"] = DEP["scheduleAdvertised"]
    platform = {"planned": "1"} if case == "unconfirmed" else {"actual": "1"}
    item = dict(
        ITEM,
        scheduleMetadata=meta,
        locationMetadata=dict(platform=platform, numberOfVehicles=10),
        temporalData=dict(departure=dep, arrival=ARR, displayAs="CALL"),
    )
    if case == "split":
        item["associatedServices"] = [
            {"associationData": {"associationType": "DIVIDE_INTO", "isPublic": True}}
        ]
    health = {"rttCore": "SCHEDULE_ONLY"} if case == "degraded" else {}
    api.get(
        BASE + "gb-nr/location", json=dict(BOARD, services=[item], systemStatus=health)
    )
    options = ["--arrivals"] if case == "arrived" else []
    assert "10 coaches" not in run_cli("HHY", "MOG", *options)
    assert "10 coaches" not in run_cli("board", "HHY", "MOG", *options)


@pytest.mark.parametrize(
    "route",
    [
        ["board", "HHY", "MOG", "--arrivals", "--html"],
        ["--html", "HHY", "MOG", "--arrivals"],
        ["next", "HHY", "MOG", "--html", "--arrivals"],
    ],
)
def test_web_journeys(api, route):
    api.get(
        BASE + "gb-nr/location",
        json=dict(
            BOARD,
            reasons=[
                {"type": "DELAY", "shortText": "<script>alert(1)</script> & more"}
            ],
        ),
    )
    result = CliRunner().invoke(app, route, env={"COLUMNS": "120"})
    assert result.exit_code == 0, result.output
    assert not result.stderr
    assert result.stdout.startswith("<!doctype html>")
    assert 'href="https://www.nationalrail.co.uk/stations/HHY/"' in result.stdout
    assert 'href="https://www.nationalrail.co.uk/stations/MOG/"' in result.stdout
    assert "+3 min" in result.stdout and "color:" in result.stdout
    assert "&lt;script&gt;" in result.stdout and "<script>" not in result.stdout
    assert "refresh" not in result.stdout and "\x1b" not in result.stdout


def test_html_service(api):
    meta = dict(META, operator={"code": "GN", "name": "[link=bad]<b>test</b>[/link]"})
    api.get(
        BASE + "gb-nr/service",
        json={
            "service": dict(
                ITEM, scheduleMetadata=meta, locations=[dict(ITEM, location=STOP)]
            )
        },
    )
    result = CliRunner().invoke(app, ["service", "A11111", "--html"])
    assert result.exit_code == 0
    assert 'href="https://www.nationalrail.co.uk/stations/MOG/"' in result.stdout
    assert 'href="bad"' not in result.stdout and '&lt;b&gt;' in result.stdout
    assert "Moorgate" in result.stdout and "08:07" in result.stdout


def test_html_errors(api):
    result = CliRunner().invoke(app, ["--json", "board", "PAD", "--html"])
    assert result.exit_code == 2 and not api.called
    api.get(BASE + "gb-nr/location", status_code=503)
    result = CliRunner().invoke(app, ["board", "PAD", "--html"])
    assert result.exit_code == 1 and not result.stdout and "503" in result.stderr


@pytest.mark.parametrize("display", [None, "PASS"])
def test_passing_train_is_not_a_passenger_stop(api, display):
    temporal = dict(ITEM["temporalData"], displayAs=display, status="AT_PLATFORM")
    stop = dict(ITEM, location=STOP, temporalData=temporal)
    api.get(BASE + "gb-nr/location", json=dict(BOARD, services=[stop]))
    api.get(BASE + "gb-nr/service", json={"service": dict(ITEM, locations=[stop])})
    assert not Location("MOG", arrivals=True).get().services
    text = run_cli("service", "A11111")
    assert "Not a passenger stop" in text and "Plat 0" not in text
    detail = json.loads(run_cli("service", "A11111", "--json"))["locations"][0]
    assert detail["displayAs"] == "PASS"
    assert not detail["platformConfirmed"] and detail["serviceLocation"] is None


@pytest.mark.parametrize(
    "status,code,label",
    [
        ("APPROACHING", "APPR_STAT", "APPROACHING"),
        ("ARRIVING", "APPR_PLAT", "APPROACHING PLATFORM"),
        ("AT_PLATFORM", "AT_PLAT", "AT PLATFORM"),
        ("DEPART_PREPARING", "DEP_PREP", "PREPARING TO DEPART"),
        ("DEPART_READY", "DEP_READY", "READY TO DEPART"),
        ("DEPARTING", "DEPARTING", "DEPARTING"),
    ],
)
@freeze_time("2026-12-30 07:50")
def test_live_progress(api, status, code, label):
    dep = dict(DEP, realtimeForecast=DEP["scheduleAdvertised"])
    stop = dict(
        ITEM,
        location=START,
        temporalData=dict(displayAs="CALL", departure=dep, status=status),
        locationMetadata=dict(platform={"actual": "1"}, numberOfVehicles=8),
    )
    api.get(BASE + "gb-nr/location", json=dict(BOARD, services=[stop]))
    api.get(BASE + "gb-nr/service", json={"service": dict(stop, locations=[stop])})
    event = Location("HHY").get().services[0].location_detail
    assert event.service_location == code
    for args in [("next", "HHY", "MOG"), ("board", "HHY"), ("service", "A11111")]:
        text = run_cli(*args)
        assert label in text and "Expected" in text and "On time" in text
        if status == "DEPARTING":
            assert "coaches" not in text
        assert label in run_cli(*args, "--html")


@pytest.mark.parametrize("case", ["actual", "cancelled", "staff", "bus", "unknown"])
@freeze_time("2026-12-30 07:56")
def test_no_misleading_train_progress(api, case):
    dep = dict(
        DEP, realtimeForecast=DEP["scheduleAdvertised"], isCancelled=case == "cancelled"
    )
    if case == "actual":
        dep["realtimeActual"] = DEP["scheduleAdvertised"]
    stop = dict(
        ITEM,
        location=START,
        temporalData=dict(
            displayAs="CALL",
            departure=dep,
            status="UNKNOWN" if case == "unknown" else "AT_PLATFORM",
        ),
        scheduleMetadata=dict(
            META,
            inPassengerService=case != "staff",
            modeType="SCHEDULED_BUS" if case == "bus" else "TRAIN",
        ),
    )
    api.get(BASE + "gb-nr/location", json=dict(BOARD, services=[stop]))
    api.get(BASE + "gb-nr/service", json={"service": dict(stop, locations=[stop])})
    for args in [("next", "HHY", "MOG"), ("board", "HHY"), ("service", "A11111")]:
        text = run_cli(*args)
        assert "AT PLATFORM" not in text and "UNKNOWN" not in text


@freeze_time("2026-12-30 07:56")
def test_next_count_skips_recorded_departures_not_cancellations(api):
    def train(uid, departure):
        return dict(
            ITEM,
            scheduleMetadata=dict(META, identity=uid),
            temporalData=dict(displayAs="CALL", departure=departure),
        )

    services = [
        train("A11111", dict(DEP, realtimeActual=DEP["scheduleAdvertised"])),
        train("A22222", dict(scheduleAdvertised="2026-12-30T08:10:00")),
        train(
            "A33333", dict(scheduleAdvertised="2026-12-30T08:20:00", isCancelled=True)
        ),
    ]
    api.get(BASE + "gb-nr/location", json=dict(BOARD, services=services))
    args = ["HHY", "MOG", "--count", "1"]
    assert "08:10" in run_cli(*args)
    assert "08:10" in run_cli(*args, "--html")
    assert "Cancelled" in run_cli("HHY", "MOG", "--count", "2")
    assert "07:56" in run_cli(*args, "--at", "07:55")
    assert "07:56" in run_cli(*args, "--on", "today")
    assert "07:56" in run_cli("board", "HHY", "MOG")
    data = json.loads(run_cli(*args, "--json"))
    assert [row["serviceUid"] for row in data["services"]] == ["A22222"]
    board = Location("HHY", "MOG").get()
    assert [s.service_uid for s in board.unrecorded_departures()] == [
        "A22222",
        "A33333",
    ]
    assert len(board.services) == 3


@pytest.mark.parametrize("cancel", ["arrival", "departure", "both"])
@freeze_time("2026-12-30 07:50")
def test_service_cancellation_causes_by_direction(api, cancel):
    arrival = dict(ARR)
    departure = dict(scheduleAdvertised="2026-12-30T08:10:00")
    if cancel != "departure":
        arrival.update(isCancelled=True, cancellationReasonCode="AB")
    if cancel != "arrival":
        departure.update(isCancelled=True, cancellationReasonCode="CD")
    stop = dict(
        location=STOP,
        temporalData=dict(displayAs="CALL", arrival=arrival, departure=departure),
    )
    reasons = [
        dict(type="CANCEL", code="AB", shortText="Flooding"),
        dict(type="DELAY", code="AB", shortText="Other"),
        dict(type="CANCEL", code="CD", longText="Signal fault"),
    ]
    api.get(
        BASE + "gb-nr/service",
        json={"service": dict(ITEM, locations=[stop], reasons=reasons)},
    )
    detail = json.loads(run_cli("service", "A11111", "--json"))["locations"][0]
    assert detail["arrivalCancelReasonCode"] == arrival.get("cancellationReasonCode")
    assert detail["departureCancelReasonCode"] == departure.get(
        "cancellationReasonCode"
    )
    for flags in [[], ["--html"]]:
        row = run_cli("service", "A11111", *flags).split("Moorgate")[-1]
        assert ("Flooding" in row) == (cancel != "departure")
        assert ("Signal fault" in row) == (cancel != "arrival")
        assert "Other" not in row
        assert "Arr" in row and "Dep" in row


def test_service_unmatched_or_conflicting_cancellation_causes(api):
    stop = dict(
        location=STOP,
        temporalData=dict(
            displayAs="CANCELLED",
            arrival=dict(ARR, cancellationReasonCode="AB"),
            departure=dict(DEP, cancellationReasonCode="XY"),
        ),
    )
    reasons = [dict(type="CANCEL", code="AB", shortText=t) for t in ("Fog", "Snow")]
    api.get(
        BASE + "gb-nr/service",
        json={"service": dict(ITEM, locations=[stop], reasons=reasons)},
    )
    row = run_cli("service", "A11111").split("Moorgate")[-1]
    assert "Fog" not in row and "Snow" not in row
    assert row.count("Cancelled") == 2


@pytest.mark.parametrize("forecast", [None, "2026-12-30T21:36:00Z"])
@freeze_time("2026-12-30 21:30:09")
def test_future_actual_cannot_finish_a_watch(api, forecast):
    timing = dict(
        scheduleAdvertised="2026-12-30T21:23:00Z",
        realtimeActual="2026-12-30T21:34:00Z",
        realtimeForecast=forecast,
    )
    stop = dict(
        ITEM, location=STOP, temporalData={"arrival": timing, "displayAs": "CALL"}
    )
    api.get(BASE + "gb-nr/service", json={"service": dict(ITEM, locations=[stop])})
    progress = Service("A11111", date(2026, 12, 30)).get().progress("MOG")
    assert not progress.finished and progress.last_report is None
    assert progress.destination.realtime_arrival == ("2136" if forecast else None)
    assert not progress.destination.realtime_arrival_actual


def _planned(call, **extra):
    times = {"scheduleAdvertised": "2026-12-30T10:04:00", "isCancelled": False}
    return dict(ITEM, location=STOP, temporalData=dict(arrival=times, **call, **extra))


def _service_stop(api, stop):
    api.get(BASE + "gb-nr/service", json={"service": dict(ITEM, locations=[stop])})
    text = run_cli("service", "A11111")
    detail = json.loads(run_cli("service", "A11111", "--json"))["locations"][0]
    return text, detail


@pytest.mark.parametrize(
    "kind", ["ADVERTISED_OPEN", "ADVERTISED_SET_DOWN", "ADVERTISED_PICK_UP"]
)
def test_future_train_shows_booked_stops_before_rtt_sets_a_display_type(api, kind):
    text, detail = _service_stop(api, _planned({"scheduledCallType": kind}))
    assert "10:04" in text and "Not a passenger stop" not in text
    assert detail["displayAs"] == "CALL" and not detail["platformConfirmed"]


@pytest.mark.parametrize(
    "call",
    [
        {"scheduledCallType": "OPERATIONAL_ONLY"},
        {"scheduledCallType": "ADVERTISED_OPEN", "displayAs": None},
        {"scheduledCallType": "ADVERTISED_OPEN", "displayAs": "PASS"},
        {
            "scheduledCallType": "ADVERTISED_OPEN",
            "realtimeCallType": "OPERATIONAL_ONLY",
        },
        {},
    ],
)
def test_future_train_never_invents_a_passenger_stop(api, call):
    text, detail = _service_stop(api, _planned(call))
    assert "Not a passenger stop" in text and "10:04" not in text
    assert detail["displayAs"] == "PASS"
