"""Translate RTT NG's GB rail responses into Choo's public SDK models."""

from datetime import datetime, time, timezone

import requests

from .models import GB_TIME, LocationResponse, ServiceResponse, SystemStatus


BASE = "https://data.rtt.io/"


class ResponseError(Exception):
    def __init__(self, message):
        self.message = message
        super().__init__(message)


class TemporaryError(ResponseError):
    """A connection or server failure, not an auth or quota error."""


def _denied_message(auth_source: str | None) -> str:
    if auth_source in ("CHOO_AUTH", "RTT_AUTH"):
        return (
            f"RTT denied access for {auth_source}. Update it with the copied token "
            f"(not its ID), or bypass it once:\n"
            f"  env -u {auth_source} choo ..."
        )
    if auth_source == "saved":
        return (
            "RTT denied access for your saved token. "
            "Run choo auth with the copied token, not its ID."
        )
    return "RTT denied access. Run choo auth with the copied token, not its ID."


def _get(path, token, *, auth_source=None, **params):
    try:
        r = requests.get(
            BASE + path,
            headers={"Authorization": f"Bearer {token}"},
            params=params,
            timeout=15,
            allow_redirects=False,
        )
    except requests.RequestException:
        raise TemporaryError("Could not reach Realtime Trains. Try again.") from None
    if r.status_code in (401, 403):
        raise ResponseError(_denied_message(auth_source))
    if r.status_code == 429:
        wait = r.headers.get("Retry-After")
        raise ResponseError(
            "RTT rate limit reached. "
            + (f"Retry in {wait}s." if wait else "Try later.")
        )
    if r.status_code == 204 and path == "gb-nr/location":
        # Valid empty window: there is no JSON, not even a query echo.
        query = {
            key: {"description": params[param], "shortCodes": [params[param]]}
            for key, param in (
                ("location", "code"),
                ("filterFrom", "filterFrom"),
                ("filterTo", "filterTo"),
            )
            if param in params
        }
        return {"query": query, "services": []}
    if r.status_code != 200:
        error = TemporaryError if 500 <= r.status_code < 600 else ResponseError
        raise error(f"RTT returned HTTP {r.status_code} for {path}.")
    try:
        return r.json()
    except ValueError:
        raise ResponseError("Invalid JSON from RTT.") from None


def exchange(refresh, *, auth_source=None):
    """Exchange the portal token. Never persist the short-lived result."""
    data = _get("api/get_access_token", refresh, auth_source=auth_source)
    if not isinstance(data, dict) or not data.get("token"):
        raise ResponseError("RTT did not issue an access token.")
    return data["token"]


def _station(loc):
    return dict(
        name=loc["description"],
        crs=(loc.get("shortCodes") or [None])[0],
        tiploc=[c.split(":")[-1] for c in loc.get("longCodes") or []],
    )


def _instant(value):
    # NG accepts offsets and UTC; unqualified GB calls are UK wall times.
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=GB_TIME)
    return dt.astimezone(timezone.utc)


def _local(value):
    if not value:
        return None
    return _instant(value).astimezone(GB_TIME)


def _hhmm(value):
    return value.strftime("%H%M") if value else None


def _pairs(stops):
    pairs = []
    for stop in stops or []:
        scheduled = _local((stop.get("temporalData") or {}).get("scheduleAdvertised"))
        loc = stop["location"]
        pairs.append(
            dict(
                description=loc["description"],
                crs=(loc.get("shortCodes") or [None])[0],
                tiploc=(loc.get("longCodes") or [""])[0],
                publicTime=_hhmm(scheduled),
                publicDate=scheduled.date() if scheduled else None,
            )
        )
    return pairs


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
        modeType=meta["modeType"],
        isPassenger=meta["inPassengerService"],
        origin=_pairs(item.get("origin")),
        destination=_pairs(item.get("destination")),
    )


def _cancelled(data, direction):
    altered = "STARTS" if direction == "arrival" else "TERMINATES"
    return data.get("displayAs") in ("CANCELLED", "DIVERTED", altered) or bool(
        (data.get(direction) or {}).get("isCancelled")
    )


def _timings(data, direction, health):
    part = data.get(direction) or {}
    suffix = direction.title()
    cancelled = _cancelled(data, direction)
    missing = part.get("realtimeNoReport")
    actual = part.get("realtimeActual")
    forecast = part.get("realtimeForecast")
    booked = part.get("scheduleAdvertised")
    now = datetime.now(timezone.utc)
    # An impossible report must not advance a watch or end it early.
    if actual and _instant(actual) > now:
        actual = None
        if not forecast:
            missing = True
    expected = None
    if not cancelled and not missing:
        expected = actual
        if not actual and forecast and not health.degraded:
            if _instant(forecast) >= now.replace(second=0, microsecond=0):
                expected = forecast
    delay = None
    if booked and expected:
        delay = part.get("realtimeAdvertisedLateness") if actual else None
        if delay is None:
            delta = _instant(expected) - _instant(booked)
            delay = int(delta.total_seconds() / 60)
    booked = _local(booked)
    expected = _local(expected)
    return {
        direction + "Cancelled": cancelled,
        direction + "CancelReasonCode": part.get("cancellationReasonCode"),
        "gbttBooked" + suffix + "Date": booked.date() if booked else None,
        "realtime" + suffix + "Date": expected.date() if expected else None,
        "gbttBooked" + suffix: _hhmm(booked),
        "realtime" + suffix: _hhmm(expected),
        "realtime" + suffix + "Actual": bool(expected and actual),
        "realtime" + suffix + "NoReport": missing,
        "realtimeGbtt" + suffix + "Lateness": delay,
    }


def _public_associations(item):
    """Only advertised joins and divides, not stock workings or formations."""
    kinds = []
    for link in item.get("associatedServices") or []:
        data = link.get("associationData") or {}
        kind = data.get("associationType")
        if data.get("isPublic") is True and kind in (
            "DIVIDE_FROM",
            "DIVIDE_INTO",
            "JOIN_FROM",
            "JOIN_INTO",
        ):
            kinds.append(kind)
    return list(dict.fromkeys(kinds))


def _call_type(data, direction):
    # Keep a cancelled public call visible even if it became operational.
    if not _cancelled(data, direction) and data.get("realtimeCallType"):
        return data["realtimeCallType"]
    return data.get("scheduledCallType")


def _display(data, direction):
    """RTT's display type, where null means a pass, not a passenger stop."""
    if display := data.get("displayAs"):
        return display
    # Before a train is running, RTT omits the field and sends only the schedule.
    advertised = any(
        (data.get(way) or {}).get("scheduleAdvertised")
        for way in ("arrival", "departure")
    )
    planned = (_call_type(data, direction) or "").startswith("ADVERTISED_")
    return "CALL" if "displayAs" not in data and advertised and planned else "PASS"


def _event(item, station, direction, health):
    data = item["temporalData"]
    metadata = item.get("locationMetadata") or {}
    vehicles = metadata.get("numberOfVehicles")
    platform = metadata.get("platform") or {}
    actual = platform.get("actual")
    planned = platform.get("planned")
    display = _display(data, direction)
    cancelled = _cancelled(data, direction)
    if cancelled and display not in ("STARTS", "TERMINATES"):
        display = "CANCELLED_CALL"
    arrival = _timings(data, "arrival", health)
    departure = _timings(data, "departure", health)
    selected = arrival if direction == "arrival" else departure
    stale = (
        display == "PASS"
        or health.degraded
        or not selected["realtime" + direction.title()]
    )
    confirmed = bool(actual and not stale)
    return dict(
        realtimeActivated=bool(
            arrival["realtimeArrival"] or departure["realtimeDeparture"]
        ),
        reasons=item.get("reasons") or [],
        isRequestStop=metadata.get("isRequestStop"),
        numberOfVehicles=vehicles if type(vehicles) is int and vehicles > 0 else None,
        callType=_call_type(data, direction),
        publicAssociations=_public_associations(item),
        cancelReasonCode=(data.get(direction) or {}).get("cancellationReasonCode"),
        tiploc=(station["tiploc"] or [""])[0],
        crs=station["crs"],
        description=station["name"],
        displayAs=display,
        platform=None if cancelled else (actual or platform.get("forecast") or planned),
        platformConfirmed=confirmed,
        platformChanged=actual != planned if confirmed and planned else None,
        serviceLocation=None
        if stale
        else {
            "APPROACHING": "APPR_STAT",
            "ARRIVING": "APPR_PLAT",
            "AT_PLATFORM": "AT_PLAT",
            "DEPART_PREPARING": "DEP_PREP",
            "DEPART_READY": "DEP_READY",
            "DEPARTING": "DEPARTING",
        }.get(data.get("status")),
        **arrival,
        **departure,
    )


def location_params(req):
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
            # RTT counts elapsed minutes and caps a query at 23h59. Don't
            # include tomorrow's first hour on the spring clock change.
            midnight = start.replace(tzinfo=GB_TIME)
            end = midnight.replace(hour=23, minute=59)
            elapsed = end.astimezone(timezone.utc) - midnight.astimezone(timezone.utc)
            params["timeWindow"] = min(1439, int(elapsed.total_seconds() / 60))
        if req.window:
            params["timeWindow"] = req.window
    return params


def _board(data, req):
    health = SystemStatus.model_validate(data.get("systemStatus") or {})
    query = data["query"]
    station = _station(query["location"])
    direction = "arrival" if req.arrivals else "departure"
    services = []
    seen = set()
    # RTT also returns 200 with a full window echo but no services key.
    # Don't turn an incomplete response into a false empty board.
    if "services" not in data and not (query.get("timeFrom") and query.get("timeTo")):
        raise ValueError("Missing station window")
    items = data.get("services")
    if items is not None and not isinstance(items, list):
        raise ValueError("Invalid services")
    for item in items or []:
        temporal = item["temporalData"]
        event = temporal.get(direction) or {}
        if not event.get("scheduleAdvertised") or temporal.get("displayAs") in (
            None,
            "PASS",
        ):
            continue
        call = _call_type(temporal, direction)
        if call in (
            "OPERATIONAL_ONLY",
            "ADVERTISED_PICK_UP" if req.arrivals else "ADVERTISED_SET_DOWN",
        ):
            continue
        # A loop train that calls twice at the other station is listed twice.
        meta = item["scheduleMetadata"]
        row = meta["identity"], meta["departureDate"], event["scheduleAdvertised"]
        if row in seen:
            continue
        seen.add(row)
        services.append(
            dict(
                locationDetail=_event(item, station, direction, health),
                **_metadata(item),
            )
        )
    filters = {
        name: _station(query[key])
        for name, key in (("from", "filterFrom"), ("to", "filterTo"))
        if query.get(key)
    }
    return LocationResponse(
        queryDate=req.date,
        systemStatus=health,
        reasons=data.get("reasons") or [],
        location=station,
        filter=filters or None,
        services=services,
    )


def location(req, token, *, auth_source=None):
    data = _get(
        "gb-nr/location",
        exchange(token, auth_source=auth_source),
        auth_source=auth_source,
        **location_params(req),
    )
    try:
        return _board(data, req)
    except (KeyError, TypeError, AttributeError, ValueError):
        raise ResponseError("Unexpected RTT station response.") from None


def _service_direction(data):
    if data.get("arrival") and _call_type(data, "arrival") == "ADVERTISED_SET_DOWN":
        return "arrival"
    return "departure" if data.get("departure") else "arrival"


def service_params(req):
    return {"identity": req.service_uid, "departureDate": req.date.isoformat()}


def service(req, token, *, auth_source=None):
    data = _get(
        "gb-nr/service",
        exchange(token, auth_source=auth_source),
        auth_source=auth_source,
        **service_params(req),
    )
    try:
        item = data["service"]
        health = SystemStatus.model_validate(data.get("systemStatus") or {})
        locations = [
            _event(
                stop,
                _station(stop["location"]),
                _service_direction(stop["temporalData"]),
                health,
            )
            for stop in item["locations"]
        ]
        return ServiceResponse(
            systemStatus=health,
            reasons=item.get("reasons") or [],
            **_metadata(item),
            performanceMonitored=None,
            locations=locations,
            realtimeActivated=any(loc["realtimeActivated"] for loc in locations),
        )
    except (KeyError, TypeError, AttributeError, ValueError):
        raise ResponseError("Unexpected RTT service response.") from None
