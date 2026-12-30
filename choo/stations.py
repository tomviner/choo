"""Bundled station list with fuzzy matching."""

import csv
import io
import re
from functools import lru_cache
from importlib import resources
from pathlib import Path
from tempfile import NamedTemporaryFile

import httpx
from platformdirs import user_cache_dir
from rapidfuzz import fuzz, process


STATIONS_URL = (
    "https://raw.githubusercontent.com/davwheat/uk-railway-stations/main/stations.csv"
)


def cached_stations_path() -> Path:
    """Return XDG cache path for stations CSV."""
    return Path(user_cache_dir("choo")) / "stations.csv"


def _parse(file, code_key, name_key):
    stations = {}
    for row in csv.DictReader(file, strict=True):
        code = (row.get(code_key) or "").strip()
        name = (row.get(name_key) or "").strip()
        if (
            not re.fullmatch("[A-Z]{3}", code)
            or not name
            or not name.isprintable()
            or code in stations
            or None in row
        ):
            raise ValueError("Invalid or duplicate station record.")
        stations[code] = name
    return stations


@lru_cache
def _bundled() -> dict[str, str]:
    data = resources.files("choo._data").joinpath("stations.csv")
    with data.open("r", encoding="utf-8-sig", newline="") as f:
        return _parse(f, "CRS", "Name")


def _validate(stations):
    # A truncated CSV can still end on a valid row. Compare against the
    # shipped snapshot rather than trusting Content-Length or a fixed count.
    if len(stations.keys() & _bundled().keys()) < 0.95 * len(_bundled()):
        raise ValueError("Station list is incomplete.")
    return stations


@lru_cache
def load_stations() -> dict[str, str]:
    """Fall back to the bundled snapshot for an absent or corrupt cache."""
    try:
        with cached_stations_path().open("r", encoding="utf-8-sig", newline="") as f:
            return _validate(_parse(f, "CRS", "Name"))
    except (OSError, ValueError, csv.Error):
        return _bundled().copy()


def fetch_stations() -> int:
    """Validate before atomically replacing the cache on the same filesystem."""
    response = httpx.get(STATIONS_URL, timeout=20)
    response.raise_for_status()
    text = response.content.decode("utf-8-sig")
    stations = _validate(_parse(io.StringIO(text), "crsCode", "stationName"))
    path = cached_stations_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = NamedTemporaryFile(
        mode="w", dir=path.parent, encoding="utf-8", newline="", delete=False
    )
    try:
        with tmp:
            writer = csv.writer(tmp)
            writer.writerow(["CRS", "Name"])
            writer.writerows(sorted(stations.items()))
        Path(tmp.name).replace(path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)
    load_stations.cache_clear()
    return len(stations)


def fuzzy_search(query: str, limit: int = 5) -> list[tuple[str, str, float]]:
    """Return [(name, crs, score), ...] sorted by match quality."""
    stations = load_stations()
    name_to_crs = {name: crs for crs, name in stations.items()}
    results = process.extract(
        query,
        name_to_crs.keys(),
        scorer=fuzz.WRatio,
        processor=str.casefold,
        limit=limit,
    )
    return [(name, name_to_crs[name], score) for name, score, _ in results]
