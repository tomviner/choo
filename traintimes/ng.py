"""Translate RTT NG's GB rail responses into Choo's public SDK models."""

from datetime import datetime, time

import requests

from .models import LocationResponse, ServiceResponse


BASE = "https://data.rtt.io/"


class ResponseError(Exception):
    def __init__(self, message):
        self.message = message
        super().__init__(message)


def _get(path, token, **params):
    try:
        r = requests.get(
            BASE + path,
            headers={"Authorization": f"Bearer {token}"},
            params=params,
            timeout=15,
            allow_redirects=False,
        )
    except requests.RequestException:
        raise ResponseError("Could not reach Realtime Trains. Try again.") from None
    if r.status_code in (401, 403):
        raise ResponseError(
            "RTT denied access. Run choo auth with the copied token, not its ID."
        )
    if r.status_code == 429:
        wait = r.headers.get("Retry-After")
        raise ResponseError(
            "RTT rate limit reached. "
            + (f"Retry in {wait}s." if wait else "Try later.")
        )
    if r.status_code != 200:
        raise ResponseError(f"RTT returned HTTP {r.status_code} for {path}.")
    try:
        return r.json()
    except ValueError:
        raise ResponseError("Invalid JSON from RTT.") from None


def exchange(refresh):
    """Exchange the portal token. Never persist the short-lived result."""
    data = _get("api/get_access_token", refresh)
    if not isinstance(data, dict) or not data.get("token"):
        raise ResponseError("RTT did not issue an access token.")
    return data["token"]


def _station(loc):
    return dict(
        name=loc["description"],
        crs=(loc.get("shortCodes") or [None])[0],
        tiploc=[c.split(":")[-1] for c in loc.get("longCodes") or []],
    )


def _hhmm(value):
    # RTT reports UK local wall times for calls, including overnight services.
    return value[11:16].replace(":", "") if value else None


def _pairs(stops):
    return [
        dict(
            description=stop["location"]["description"],
            tiploc=(stop["location"].get("longCodes") or [""])[0],
            publicTime=_hhmm(stop["temporalData"].get("scheduleAdvertised")),
        )
        for stop in stops or []
    ]


def _metadata(item):
    meta = item["scheduleMetadata"]
    operator = meta.get("operator") or {}
    mode = meta["modeType"].lower()
    return dict(
        serviceUid=meta["identity"],
        runDate=meta["departureDate"],
        trainIdentity=meta.get("trainReportingIdentity"),
        atocCode=operator.get("code", ""),
        atocName=operator.get("name", ""),
        serviceType="bus" if mode.endswith("_bus") else mode,
        isPassenger=meta["inPassengerService"],
        origin=_pairs(item.get("origin")),
        destination=_pairs(item.get("destination")),
    )


def _timings(data, direction):
    part = data.get(direction) or {}
    suffix = direction.title()
    actual = part.get("realtimeActual")
    expected = actual or part.get("realtimeForecast")
    booked = part.get("scheduleAdvertised")
    delay = part.get("realtimeAdvertisedLateness")
    if delay is None and booked and expected:
        delta = datetime.fromisoformat(expected) - datetime.fromisoformat(booked)
        delay = int(delta.total_seconds() / 60)
    return {
        "gbttBooked" + suffix: _hhmm(booked),
        "realtime" + suffix: _hhmm(expected),
        "realtime" + suffix + "Actual": bool(actual),
        "realtimeGbtt" + suffix + "Lateness": delay,
    }


def _event(item, station, direction):
    data = item["temporalData"]
    platform = (item.get("locationMetadata") or {}).get("platform") or {}
    actual = platform.get("actual")
    display = data.get("displayAs")
    if display in ("CANCELLED", "DIVERTED") or (data.get(direction) or {}).get(
        "isCancelled"
    ):
        display = "CANCELLED_CALL"
    return dict(
        tiploc=(station["tiploc"] or [""])[0],
        crs=station["crs"],
        description=station["name"],
        displayAs=display,
        platform=actual or platform.get("forecast") or platform.get("planned"),
        platformConfirmed=bool(actual),
        serviceLocation={
            "APPROACHING": "APPR_STAT",
            "ARRIVING": "APPR_PLAT",
            "AT_PLATFORM": "AT_PLAT",
            "DEPART_PREPARING": "DEP_PREP",
            "DEPART_READY": "DEP_READY",
        }.get(data.get("status")),
        **_timings(data, "arrival"),
        **_timings(data, "departure"),
    )


def _params(req):
    params = {"code": req.station}
    if req.to_station:
        if req.arrivals:
            params.update(code=req.to_station, filterFrom=req.station)
        else:
            params["filterTo"] = req.to_station
    if req.date:
        start = datetime.combine(req.date, req.time or time.min)
        params["timeFrom"] = start.isoformat()
        if req.time is None:
            params["timeWindow"] = 1439
    return params


def _board(data, arrivals):
    query = data["query"]
    station = _station(query["location"])
    direction = "arrival" if arrivals else "departure"
    services = []
    for item in data["services"] or []:
        temporal = item["temporalData"]
        event = temporal.get(direction) or {}
        if not event.get("scheduleAdvertised") or temporal.get("displayAs") in (
            None,
            "PASS",
        ):
            continue
        call = temporal.get("scheduledCallType")
        if call in (
            "OPERATIONAL_ONLY",
            "ADVERTISED_PICK_UP" if arrivals else "ADVERTISED_SET_DOWN",
        ):
            continue
        services.append(
            dict(
                locationDetail=_event(item, station, direction),
                **_metadata(item),
            )
        )
    filters = {
        name: _station(query[key])
        for name, key in (("from", "filterFrom"), ("to", "filterTo"))
        if query.get(key)
    }
    return LocationResponse(location=station, filter=filters or None, services=services)


def location(req, token):
    data = _get("gb-nr/location", exchange(token), **_params(req))
    try:
        return _board(data, req.arrivals)
    except (KeyError, TypeError, AttributeError, ValueError):
        raise ResponseError("Unexpected RTT station response.") from None


def service(req, token):
    data = _get(
        "gb-nr/service",
        exchange(token),
        identity=req.service_uid,
        departureDate=req.date.isoformat(),
    )
    try:
        item = data["service"]
        return ServiceResponse(
            **_metadata(item),
            performanceMonitored=None,
            locations=[
                _event(
                    stop,
                    _station(stop["location"]),
                    "departure" if stop["temporalData"].get("departure") else "arrival",
                )
                for stop in item["locations"]
            ],
        )
    except (KeyError, TypeError, AttributeError, ValueError):
        raise ResponseError("Unexpected RTT service response.") from None
