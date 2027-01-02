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


def _save_dummy_token(tmp_path, token="saved-dummy-token"):
    folder = tmp_path / "choo"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "auth").write_text(token)


@pytest.mark.parametrize(
    "env",
    [
        {"CHOO_AUTH": "", "RTT_AUTH": "dummyuser:dummypass"},
        {"CHOO_AUTH": "bad token"},
        {"CHOO_AUTH": "", "RTT_AUTH": ""},
    ],
)
def test_sdk_ignores_unusable_env_and_uses_saved_token(
    monkeypatch, tmp_path, requests_mock, env
):
    _save_dummy_token(tmp_path)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    requests_mock.get(
        "https://data.rtt.io/api/get_access_token", json={"token": "short"}
    )
    requests_mock.get(
        "https://data.rtt.io/gb-nr/location",
        json={"query": {"location": {"description": "Paddington"}}, "services": []},
    )
    loc = Location("PAD")
    assert loc.auth == "saved-dummy-token"
    assert loc.get().services == []
    assert (
        requests_mock.request_history[0].headers["Authorization"]
        == "Bearer saved-dummy-token"
    )


def test_sdk_malformed_choo_auth_falls_back_to_valid_rtt_auth(
    monkeypatch, tmp_path, requests_mock
):
    _save_dummy_token(tmp_path)
    monkeypatch.setenv("CHOO_AUTH", "bad token")
    monkeypatch.setenv("RTT_AUTH", "valid-rtt-token")
    assert Location("PAD").auth == "valid-rtt-token"
    assert not requests_mock.called


@pytest.mark.parametrize(
    "var,value,expected",
    [
        ("RTT_AUTH", "dummyuser:dummypass", "old username:password format"),
        ("CHOO_AUTH", "dummyuser:dummypass", "old username:password format"),
        ("RTT_AUTH", "bad token", "invalid token format"),
    ],
)
def test_sdk_unusable_env_without_saved_token_errors_clearly(
    monkeypatch, requests_mock, var, value, expected
):
    monkeypatch.setenv(var, value)
    with pytest.raises(ResponseError) as exc:
        Location("PAD").get()
    msg = exc.value.message
    assert var in msg
    assert expected in msg
    assert f"env -u {var} choo ..." in msg
    assert "choo auth" in msg
    assert value not in msg
    assert not requests_mock.called


@pytest.mark.parametrize("var", ["CHOO_AUTH", "RTT_AUTH"])
@pytest.mark.parametrize("status", [401, 403])
def test_sdk_remotely_rejected_env_token_does_not_fall_back(
    monkeypatch, tmp_path, requests_mock, var, status
):
    _save_dummy_token(tmp_path, "good-saved-token")
    monkeypatch.setenv(var, "revoked-well-formed-token")
    requests_mock.get("https://data.rtt.io/api/get_access_token", status_code=status)
    with pytest.raises(ResponseError) as exc:
        Location("PAD").get()
    msg = exc.value.message
    assert "RTT denied access" in msg
    assert var in msg
    assert f"env -u {var} choo ..." in msg
    assert "revoked-well-formed-token" not in msg
    # Must NOT fall back to the saved token.
    assert requests_mock.call_count == 1
    assert (
        requests_mock.last_request.headers["Authorization"]
        == "Bearer revoked-well-formed-token"
    )


def test_sdk_remotely_rejected_saved_token(tmp_path, requests_mock):
    _save_dummy_token(tmp_path, "expired-saved-token")
    requests_mock.get("https://data.rtt.io/api/get_access_token", status_code=401)
    with pytest.raises(ResponseError) as exc:
        Service("A12345", date(2026, 12, 30)).get()
    assert "saved token" in exc.value.message
    assert "choo auth" in exc.value.message
    assert "expired-saved-token" not in exc.value.message
