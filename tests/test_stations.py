"""Tests for stations loading, fetching, and CLI commands."""

from unittest.mock import patch

import pytest
from typer.testing import CliRunner

from choo.app import app
from choo.stations import fetch_stations, load_stations


runner = CliRunner()

GITHUB_CSV = (
    "stationName,lat,long,crsCode,iataAirportCode,constituentCountry\n"
    "London Paddington,51.5154,-0.1755,PAD,,England\n"
    "Birmingham New Street,52.4778,-1.8985,BHM,,England\n"
)


@pytest.fixture(autouse=True)
def _clear_cache():
    """Keep disk reads independent across tests."""
    load_stations.cache_clear()
    yield
    load_stations.cache_clear()


@pytest.fixture
def small_bundle(monkeypatch):
    monkeypatch.setattr(
        "choo.stations._bundled",
        lambda: {"PAD": "London Paddington", "BHM": "Birmingham New Street"},
    )


def test_load_stations_uses_cached_file(tmp_path, small_bundle):
    cached = tmp_path / "stations.csv"
    cached.write_text("CRS,Name\nPAD,Paddington\nBHM,Birmingham\n")

    with patch("choo.stations.cached_stations_path", return_value=cached):
        result = load_stations()

    assert result == {"PAD": "Paddington", "BHM": "Birmingham"}


def test_load_stations_falls_back_to_bundled(tmp_path):
    cached = tmp_path / "nonexistent" / "stations.csv"

    with patch("choo.stations.cached_stations_path", return_value=cached):
        result = load_stations()

    assert result["CMS"] == "Cambridge South"
    assert len(result) > 100
    assert "PAD" in result


def test_fetch_stations_with_mocked_http(tmp_path, small_bundle):
    cached = tmp_path / "stations.csv"

    class FakeResponse:
        content = GITHUB_CSV.encode()

        def raise_for_status(self):
            pass

    with (
        patch("choo.stations.cached_stations_path", return_value=cached),
        patch("choo.stations.httpx.get", return_value=FakeResponse()),
    ):
        count = fetch_stations()

    assert count == 2
    assert cached.exists()
    content = cached.read_text()
    assert "PAD" in content
    assert "BHM" in content
    assert content.count("\n") == 3  # header + 2 data rows


def test_cli_stations_update(tmp_path, small_bundle):
    cached = tmp_path / "stations.csv"

    class FakeResponse:
        content = GITHUB_CSV.encode()

        def raise_for_status(self):
            pass

    with (
        patch("choo.stations.cached_stations_path", return_value=cached),
        patch("choo.stations.httpx.get", return_value=FakeResponse()),
    ):
        result = runner.invoke(app, ["stations", "update"])

    assert result.exit_code == 0
    assert "Updated 2 stations" in result.output


def test_cli_stations_list(tmp_path, small_bundle):
    cached = tmp_path / "stations.csv"
    cached.write_text("CRS,Name\nPAD,Alpha\nBHM,Beta\nKGX,Third\n")

    with patch("choo.stations.cached_stations_path", return_value=cached):
        result = runner.invoke(app, ["stations", "list"])

    assert result.exit_code == 0
    assert "3 stations loaded" in result.output


@pytest.mark.parametrize(
    "bad",
    [
        b"",
        b"wrong,headers\nfoo,bar\n",
        b"stationName,crsCode\nOnly,PAD\n",
        b"stationName,crsCode\nAlpha,PAD\nAgain,PAD\n",
        b"stationName,crsCode\nAlpha,PAD\n,BHM\n",
        b"stationName,crsCode\nAlpha,PAD\nBeta,??!\n",
        b"stationName,crsCode\nAlpha,PAD\nBeta,BHM,extra\n",
        b"stationName,crsCode\nAlpha,PAD\nBad\x1b,BHM\n",
        b"stationName,crsCode\nAlpha,PAD\nBeta,\xff\n",
    ],
)
def test_bad_update_keeps_cache(tmp_path, monkeypatch, bad, small_bundle):
    cache = tmp_path / "stations.csv"
    cache.write_bytes(b"CRS,Name\nPAD,Old\nBHM,Previous\n")
    before = cache.read_bytes()
    monkeypatch.setattr("choo.stations.cached_stations_path", lambda: cache)
    with patch("choo.stations.httpx.get") as get:
        get.return_value.content = bad
        result = runner.invoke(app, ["stations", "update"])
    assert result.exit_code == 1 and "unchanged" in result.output
    assert cache.read_bytes() == before
    assert load_stations()["PAD"] == "Old"


def test_cache_recovery_and_atomic_failure(tmp_path, monkeypatch, small_bundle):
    cache = tmp_path / "stations.csv"
    cache.write_text("CRS,Name\n")
    monkeypatch.setattr("choo.stations.cached_stations_path", lambda: cache)
    assert load_stations()["PAD"] == "London Paddington"
    with patch("choo.stations.httpx.get") as get:
        get.return_value.content = b"\xef\xbb\xbf" + GITHUB_CSV.encode()
        with patch("choo.stations.Path.replace", side_effect=OSError("read-only")):
            with pytest.raises(OSError):
                fetch_stations()
        assert list(tmp_path.iterdir()) == [cache]
        assert cache.read_text() == "CRS,Name\n"
        assert fetch_stations() == 2
    assert load_stations()["BHM"] == "Birmingham New Street"
