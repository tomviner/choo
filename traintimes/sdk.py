"""Look up UK train boards and calling patterns with a Realtime Trains token."""

import re
from datetime import datetime, time, timedelta
from urllib.parse import urlencode

from dotenv import load_dotenv

from choo.config import format_ignored_auth, resolve_auth

from . import ng
from .models import (
    LocationEvent,
    LocationRequest,
    LocationResponse,
    ServiceRequest,
    ServiceResponse,
)
from .ng import ResponseError


load_dotenv()


def station_url(crs: str | None) -> str | None:
    """National Rail station page for a CRS code, not a live alert feed."""
    if crs and re.fullmatch("[A-Za-z]{3}", crs):
        return f"https://www.nationalrail.co.uk/stations/{crs.upper()}/"
    return None


def _clock_time(day, clock):
    if not day or not clock:
        return None
    return datetime.combine(day, time(int(clock[:2]), int(clock[2:4])))


def _booked(event, direction):
    return _clock_time(
        getattr(event, f"gbtt_booked_{direction}_date"),
        getattr(event, f"gbtt_booked_{direction}"),
    )


class RTTBase:
    """A request whose URL is safe to inspect without signing in."""

    def _resolve_auth(self):
        resolved = resolve_auth()
        if not resolved.token:
            if resolved.ignored:
                raise ResponseError(format_ignored_auth(resolved.ignored))
            raise ResponseError("Set a Realtime Trains token with choo auth.")
        return resolved

    @property
    def auth(self):
        return self._resolve_auth().token

    @property
    def uri(self):
        return f"{ng.BASE}{self.path}?{urlencode(self.params)}"

    def __repr__(self):
        return self.uri


class Location(RTTBase):
    """Departures at station, or arrivals at to_station when supplied."""

    path = "gb-nr/location"

    def __init__(self, station, to_station=None, when=None, arrivals=False):
        self.request = LocationRequest.from_inputs(
            station=station, to_station=to_station, when=when, arrivals=arrivals
        )

    @property
    def params(self):
        return ng.location_params(self.request)

    def get(self) -> LocationResponse:
        auth = self._resolve_auth()
        return ng.location(self.request, auth.token, auth_source=auth.source)

    def arrivals_for(self, response: LocationResponse) -> list[LocationEvent | None]:
        """When each departure in response reaches to_station, in the same order.

        One request covers every train. An entry is None if RTT doesn't list it.
        """
        departures = [
            _booked(service.location_detail, "departure")
            for service in response.services
        ]
        known = [when for when in departures if when]
        if not known or not self.request.to_station:
            return [None] * len(departures)
        start = min(known)
        # No train can reach to_station after the end of its own journey.
        # Allow an hour for late running.
        ends = [
            _clock_time(stop.public_date, stop.public_time)
            for service in response.services
            for stop in service.destination or []
        ]
        end = max([when for when in ends if when], default=start + timedelta(hours=8))
        minutes = int((end - start).total_seconds() / 60) + 60
        request = LocationRequest(
            station=self.request.station,
            to_station=self.request.to_station,
            date=start.date(),
            time=start.time(),
            arrivals=True,
            window=max(60, min(1439, minutes)),
        )
        auth = self._resolve_auth()
        board = ng.location(request, auth.token, auth_source=auth.source)
        calls = {}
        for service in board.services:
            event = service.location_detail
            key = service.service_uid, service.run_date
            calls.setdefault(key, []).append((_booked(event, "arrival"), event))
        found = []
        for service, departed in zip(response.services, departures):
            stops = calls.get((service.service_uid, service.run_date), [])
            # A loop train can call twice. Take the first call after boarding.
            after = [stop for stop in stops if departed and stop[0] > departed]
            found.append(min(after, key=lambda s: s[0])[1] if after else None)
        return found


class Service(RTTBase):
    """A train's calling pattern, using its start date at the origin."""

    path = "gb-nr/service"

    def __init__(self, service, date):
        self.request = ServiceRequest.from_inputs(service, date)

    @property
    def params(self):
        return ng.service_params(self.request)

    def get(self) -> ServiceResponse:
        auth = self._resolve_auth()
        return ng.service(self.request, auth.token, auth_source=auth.source)
