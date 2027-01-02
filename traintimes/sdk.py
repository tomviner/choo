"""Look up UK train boards and calling patterns with a Realtime Trains token."""

import re
from urllib.parse import urlencode

from dotenv import load_dotenv

from choo.config import format_ignored_auth, resolve_auth

from . import ng
from .models import LocationRequest, LocationResponse, ServiceRequest, ServiceResponse
from .ng import ResponseError


load_dotenv()


def station_url(crs: str | None) -> str | None:
    """National Rail station page for a CRS code, not a live alert feed."""
    if crs and re.fullmatch("[A-Za-z]{3}", crs):
        return f"https://www.nationalrail.co.uk/stations/{crs.upper()}/"
    return None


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
