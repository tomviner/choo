"""Small synthetic examples of the RTT NG contract."""

from datetime import date, datetime

import pytest
import requests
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
