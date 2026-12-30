from datetime import date, datetime
from urllib.parse import parse_qs, urlsplit

import pytest

from traintimes.sdk import Location, ResponseError, Service


@pytest.mark.parametrize("token", [None, "username:password", "two words"])
def test_require_token_before_network(monkeypatch, requests_mock, token):
    if token:
        monkeypatch.setenv("CHOO_AUTH", token)
    with pytest.raises(ResponseError, match="choo auth"):
        Location("PAD").get()
    assert not requests_mock.called


@pytest.mark.parametrize(
    "query",
    [
        Location("PAD"),
        Location("PAD", "RDG", date(2026, 12, 30)),
        Location("PAD", "RDG", datetime(2026, 12, 30, 10, 30), arrivals=True),
        Service("A12345", date(2026, 12, 30)),
    ],
)
def test_inspect_request_without_auth(query, requests_mock, monkeypatch):
    url = urlsplit(query.uri)
    assert url.netloc == "data.rtt.io"
    assert repr(query) == query.uri
    monkeypatch.setenv("CHOO_AUTH", "private")
    requests_mock.get(
        "https://data.rtt.io/api/get_access_token", json={"token": "short"}
    )
    requests_mock.get(query.uri, status_code=503)
    with pytest.raises(ResponseError, match="HTTP 503"):
        query.get()
    assert parse_qs(urlsplit(requests_mock.last_request.url).query) == parse_qs(
        url.query
    )


def test_station_url_is_offline(requests_mock):
    from traintimes.sdk import station_url

    assert station_url("pad") == "https://www.nationalrail.co.uk/stations/PAD/"
    for invalid in (None, "", "PAD/../", "PÄD", "PAD\n"):
        assert station_url(invalid) is None
    assert not requests_mock.called


def test_invalid_dates():
    with pytest.raises(TypeError, match="when"):
        Location("PAD", when="yesterday")
    with pytest.raises(TypeError, match="date"):
        Service("A12345", 123)
