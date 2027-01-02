"""Validated board and service data for Choo and the Python SDK."""

import datetime as _dt
import re
from dataclasses import dataclass
from enum import Enum
from typing import Annotated
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, field_validator


_SERVICE_UID_RE = re.compile(r"^[A-Z][0-9]{5}$")


GB_TIME = ZoneInfo("Europe/London")


def clock_change_hour(when: _dt.datetime) -> bool:
    """Is this UK wall time skipped in spring or repeated in autumn?"""
    local = when.replace(tzinfo=GB_TIME)
    return local.replace(fold=0).utcoffset() != local.replace(fold=1).utcoffset()


def journey_time(when: _dt.datetime) -> _dt.datetime:
    """Interpret naive times in Britain, preserving explicit instants."""
    if when.utcoffset() is not None:
        return when.astimezone(_dt.timezone.utc).astimezone(GB_TIME)
    if clock_change_hour(when):
        raise ValueError(
            "UK clocks change that day: this time is skipped or repeated. "
            "Choose a time outside 01:00–01:59 or search the date without a time."
        )
    return when


class ServiceType(str, Enum):
    """Types of services reported by the API."""

    TRAIN = "train"
    BUS = "bus"
    SHIP = "ship"


class DisplayAs(str, Enum):
    """Possible presentation states for a location event."""

    CALL = "CALL"
    PASS = "PASS"
    ORIGIN = "ORIGIN"
    DESTINATION = "DESTINATION"
    STARTS = "STARTS"
    TERMINATES = "TERMINATES"
    CANCELLED_CALL = "CANCELLED_CALL"
    CANCELLED_PASS = "CANCELLED_PASS"


class ServiceLocationState(str, Enum):
    """Known realtime service location indicators."""

    APPROACHING_STATION = "APPR_STAT"
    APPROACHING_PLATFORM = "APPR_PLAT"
    AT_PLATFORM = "AT_PLAT"
    DEPARTURE_PREPARING = "DEP_PREP"
    DEPARTURE_READY = "DEP_READY"
    DEPARTING = "DEPARTING"


class StationSummary(BaseModel):
    """Minimal station information returned by the API."""

    model_config = ConfigDict(extra="ignore")

    name: str
    crs: str | None = None
    tiploc: str | list[str] | None = None


class StationFilter(BaseModel):
    """Filter block accompanying a location line-up response."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    from_: StationSummary | None = Field(default=None, alias="from")
    to: StationSummary | None = None


class Pair(BaseModel):
    """Origin/destination pairs used throughout the API."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    tiploc: str
    description: str
    crs: str | None = None
    working_time: str | None = Field(default=None, alias="workingTime")
    public_time: str | None = Field(default=None, alias="publicTime")
    public_date: _dt.date | None = Field(default=None, alias="publicDate")


class SystemStatus(BaseModel):
    """RTT NG feed health. Unspecified indicators default to OK per the API."""

    network: str = Field(default="OK", alias="realtimeNetworkRail")
    core: str = Field(default="OK", alias="rttCore")

    @property
    def degraded(self) -> bool:
        return self.network != "OK" or self.core != "OK"


class Reason(BaseModel):
    type: str
    code: str | None = None
    short_text: str | None = Field(default=None, alias="shortText")
    long_text: str | None = Field(default=None, alias="longText")


class LocationEvent(BaseModel):
    """Detailed information about a service at a specific location."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    call_type: str | None = Field(default=None, alias="callType")
    is_request_stop: bool | None = Field(default=None, alias="isRequestStop")
    public_associations: list[str] = Field(
        default_factory=list, alias="publicAssociations"
    )
    arrival_cancelled: bool = Field(default=False, alias="arrivalCancelled")
    departure_cancelled: bool = Field(default=False, alias="departureCancelled")
    reasons: list[Reason] = Field(default_factory=list)
    realtime_activated: bool = Field(default=False, alias="realtimeActivated")
    tiploc: str
    crs: str | None = None
    description: str | None = None
    wtt_booked_arrival: str | None = Field(default=None, alias="wttBookedArrival")
    wtt_booked_departure: str | None = Field(default=None, alias="wttBookedDeparture")
    wtt_booked_pass: str | None = Field(default=None, alias="wttBookedPass")
    gbtt_booked_arrival: str | None = Field(default=None, alias="gbttBookedArrival")
    gbtt_booked_arrival_date: _dt.date | None = Field(
        default=None, alias="gbttBookedArrivalDate"
    )
    gbtt_booked_departure: str | None = Field(default=None, alias="gbttBookedDeparture")
    gbtt_booked_departure_date: _dt.date | None = Field(
        default=None, alias="gbttBookedDepartureDate"
    )
    origin: list[Pair] = Field(default_factory=list)
    destination: list[Pair] = Field(default_factory=list)
    is_call: bool | None = Field(default=None, alias="isCall")
    is_public_call: bool | None = Field(default=None, alias="isPublicCall")
    realtime_arrival: str | None = Field(default=None, alias="realtimeArrival")
    realtime_arrival_date: _dt.date | None = Field(
        default=None, alias="realtimeArrivalDate"
    )
    realtime_arrival_actual: bool | None = Field(
        default=None, alias="realtimeArrivalActual"
    )
    realtime_arrival_no_report: bool | None = Field(
        default=None, alias="realtimeArrivalNoReport"
    )
    realtime_wtt_arrival_lateness: int | None = Field(
        default=None, alias="realtimeWttArrivalLateness"
    )
    realtime_gbtt_arrival_lateness: int | None = Field(
        default=None, alias="realtimeGbttArrivalLateness"
    )
    realtime_departure: str | None = Field(default=None, alias="realtimeDeparture")
    realtime_departure_date: _dt.date | None = Field(
        default=None, alias="realtimeDepartureDate"
    )
    realtime_departure_actual: bool | None = Field(
        default=None, alias="realtimeDepartureActual"
    )
    realtime_departure_no_report: bool | None = Field(
        default=None, alias="realtimeDepartureNoReport"
    )
    realtime_wtt_departure_lateness: int | None = Field(
        default=None, alias="realtimeWttDepartureLateness"
    )
    realtime_gbtt_departure_lateness: int | None = Field(
        default=None, alias="realtimeGbttDepartureLateness"
    )
    realtime_pass: str | None = Field(default=None, alias="realtimePass")
    realtime_pass_actual: bool | None = Field(default=None, alias="realtimePassActual")
    realtime_pass_no_report: bool | None = Field(
        default=None, alias="realtimePassNoReport"
    )
    number_of_vehicles: int | None = Field(default=None, alias="numberOfVehicles")
    platform: str | None = None
    platform_confirmed: bool | None = Field(default=None, alias="platformConfirmed")
    platform_changed: bool | None = Field(default=None, alias="platformChanged")
    line: str | None = None
    line_confirmed: bool | None = Field(default=None, alias="lineConfirmed")
    path: str | None = None
    path_confirmed: bool | None = Field(default=None, alias="pathConfirmed")
    arrival_cancel_reason_code: str | None = Field(
        default=None, alias="arrivalCancelReasonCode"
    )
    departure_cancel_reason_code: str | None = Field(
        default=None, alias="departureCancelReasonCode"
    )
    cancel_reason_code: str | None = Field(default=None, alias="cancelReasonCode")
    cancel_reason_short_text: str | None = Field(
        default=None, alias="cancelReasonShortText"
    )
    cancel_reason_long_text: str | None = Field(
        default=None, alias="cancelReasonLongText"
    )
    display_as: DisplayAs | None = Field(default=None, alias="displayAs")
    service_location: ServiceLocationState | None = Field(
        default=None, alias="serviceLocation"
    )


class LocationService(BaseModel):
    """A service entry returned by the location line-up endpoint."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    location_detail: LocationEvent = Field(alias="locationDetail")
    service_uid: Annotated[str, Field(alias="serviceUid")]
    run_date: _dt.date = Field(alias="runDate")
    train_identity: str | None = Field(default=None, alias="trainIdentity")
    running_identity: str | None = Field(default=None, alias="runningIdentity")
    atoc_code: str = Field(alias="atocCode")
    atoc_name: str = Field(alias="atocName")
    service_type: ServiceType = Field(alias="serviceType")
    mode_type: str | None = Field(default=None, alias="modeType")
    is_passenger: bool = Field(alias="isPassenger")
    planned_cancel: bool | None = Field(default=None, alias="plannedCancel")
    origin: list[Pair] | None = Field(default=None, alias="origin")
    destination: list[Pair] | None = Field(default=None, alias="destination")
    countdown_minutes: int | None = Field(default=None, alias="countdownMinutes")


def _tiploc_codes(value: str | list[str] | None) -> set[str]:
    if not value:
        return set()
    codes = [value] if isinstance(value, str) else value
    return {code.split(":")[-1].upper() for code in codes if code}


def _matches_target(dest: Pair, crs: str, tiplocs: set[str]) -> bool:
    if not dest.public_time:
        return False
    if crs and dest.crs and dest.crs.upper() == crs:
        return True
    return bool(dest.tiploc and dest.tiploc.split(":")[-1].upper() in tiplocs)


class LocationResponse(BaseModel):
    """Full response payload for the location line-up endpoint."""

    model_config = ConfigDict(extra="ignore")

    system_status: SystemStatus | None = Field(default=None, alias="systemStatus")
    reasons: list[Reason] = Field(default_factory=list)

    query_date: _dt.date | None = Field(default=None, alias="queryDate")
    location: StationSummary
    filter: StationFilter | None = None
    services: list[LocationService] = Field(default_factory=list)

    def unrecorded_departures(self) -> list[LocationService]:
        """Board rows without a recorded departure, including cancellations."""
        return [
            service
            for service in self.services
            if not service.location_detail.realtime_departure_actual
        ]

    def arrival_at(
        self, service: LocationService, to_station: str | None = None
    ) -> Pair | None:
        """Return the terminus arrival when this board already includes it."""
        target = self.filter.to if self.filter else None
        crs = (to_station or (target.crs if target else None) or "").upper()
        tiplocs = _tiploc_codes(target.tiploc if target else None)
        if not crs and not tiplocs:
            return None
        destinations = service.destination or service.location_detail.destination
        matches = [d for d in destinations if _matches_target(d, crs, tiplocs)]
        if len({(m.public_date, m.public_time) for m in matches}) != 1:
            return None
        match = matches[0]
        evt = service.location_detail
        if (
            match.public_date
            and evt.gbtt_booked_departure_date
            and evt.gbtt_booked_departure
            and (match.public_date, match.public_time)
            < (evt.gbtt_booked_departure_date, evt.gbtt_booked_departure)
        ):
            return None
        return match

    @field_validator("services", mode="before")
    @classmethod
    def _coerce_null_services(
        cls, value: list[LocationService] | None
    ) -> list[LocationService]:
        """The API can return ``null`` for the services array when empty."""
        if value is None:
            return []
        return value


@dataclass(frozen=True)
class JourneyProgress:
    """A snapshot based on recorded events, not the timetable or device GPS."""

    last_report: LocationEvent | None
    upcoming: tuple[LocationEvent, ...]
    cancelled: tuple[LocationEvent, ...]
    destination: LocationEvent
    finished: bool


def _arrival_call(stop: LocationEvent) -> bool:
    return (
        stop.display_as not in ("PASS", "CANCELLED_PASS")
        and stop.call_type not in ("OPERATIONAL_ONLY", "ADVERTISED_PICK_UP")
        and bool(stop.gbtt_booked_arrival or stop.realtime_arrival)
    )


class ServiceResponse(BaseModel):
    """Full response payload for the service information endpoint."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    system_status: SystemStatus | None = Field(default=None, alias="systemStatus")
    reasons: list[Reason] = Field(default_factory=list)

    service_uid: Annotated[str, Field(alias="serviceUid")]
    run_date: _dt.date = Field(alias="runDate")
    service_type: ServiceType = Field(alias="serviceType")
    mode_type: str | None = Field(default=None, alias="modeType")
    is_passenger: bool = Field(alias="isPassenger")
    train_identity: str | None = Field(default=None, alias="trainIdentity")
    power_type: str | None = Field(default=None, alias="powerType")
    train_class: str | None = Field(default=None, alias="trainClass")
    sleeper: str | None = None
    atoc_code: str = Field(alias="atocCode")
    atoc_name: str = Field(alias="atocName")
    performance_monitored: bool | None = Field(alias="performanceMonitored")
    origin: list[Pair]
    destination: list[Pair]
    locations: list[LocationEvent]
    realtime_activated: bool = Field(default=False, alias="realtimeActivated")
    running_identity: str | None = Field(default=None, alias="runningIdentity")

    def progress(self, destination: str | None = None) -> JourneyProgress:
        """Follow to a unique destination CRS, or the final advertised arrival."""
        calls = [i for i, stop in enumerate(self.locations) if _arrival_call(stop)]
        if not self.is_passenger or not calls:
            raise ValueError("No passenger arrivals to follow on this service.")
        if destination is not None:
            calls = [i for i in calls if self.locations[i].crs == destination.upper()]
            if not calls:
                raise ValueError("No advertised arrival at that station on this train.")
            if len(calls) > 1:
                raise ValueError("Repeated stop. Watch without a destination instead.")
        end = calls[-1]
        target = self.locations[end]
        latest = max(
            (
                i
                for i, stop in enumerate(self.locations)
                if stop.realtime_arrival_actual or stop.realtime_departure_actual
            ),
            default=-1,
        )
        ahead = tuple(
            stop for stop in self.locations[latest + 1 : end] if _arrival_call(stop)
        )
        return JourneyProgress(
            self.locations[latest] if latest >= 0 else None,
            tuple(stop for stop in ahead if not stop.arrival_cancelled),
            tuple(stop for stop in ahead if stop.arrival_cancelled),
            target,
            latest >= end or target.arrival_cancelled,
        )

    def cancellation_reason(self, stop: LocationEvent, *, arrivals: bool) -> str | None:
        """Return unambiguous service text for this cancelled arrival or departure."""
        if arrivals:
            code = stop.arrival_cancel_reason_code if stop.arrival_cancelled else None
        else:
            code = (
                stop.departure_cancel_reason_code if stop.departure_cancelled else None
            )
        if not code:
            return None
        matches = {
            reason.short_text or reason.long_text
            for reason in self.reasons
            if reason.type == "CANCEL" and reason.code == code
        }
        return matches.pop() if len(matches) == 1 else None


class LocationRequest(BaseModel):
    """Validated request payload for a location line-up query."""

    model_config = ConfigDict(populate_by_name=True)

    station: str
    to_station: str | None = Field(default=None, alias="toStation")
    date: _dt.date | None = None
    time: _dt.time | None = None
    arrivals: bool = False

    @field_validator("station", "to_station")
    @classmethod
    def _strip_whitespace(cls, value: str | None) -> str | None:
        if value is None:
            return value
        return value.strip()

    @classmethod
    def from_inputs(
        cls,
        station: str,
        to_station: str | None = None,
        when: _dt.date | _dt.datetime | None = None,
        arrivals: bool = False,
    ) -> "LocationRequest":
        date: _dt.date | None = None
        time: _dt.time | None = None
        if isinstance(when, _dt.datetime):
            when = journey_time(when)
            date = when.date()
            time = when.timetz().replace(second=0, microsecond=0)
        elif isinstance(when, _dt.date):
            date = when
        elif when is not None:
            raise TypeError("when must be a date, datetime or None")
        return cls(
            station=station,
            to_station=to_station,
            date=date,
            time=time,
            arrivals=arrivals,
        )


class ServiceRequest(BaseModel):
    """Validated request payload for a service information query."""

    model_config = ConfigDict(populate_by_name=True)

    service_uid: Annotated[
        str, Field(alias="serviceUid", pattern=_SERVICE_UID_RE.pattern)
    ]
    date: _dt.date

    @classmethod
    def from_inputs(
        cls, service_uid: str, date: _dt.date | _dt.datetime
    ) -> "ServiceRequest":
        if isinstance(date, _dt.datetime):
            # Only the British calendar date matters, not the wall-clock hour.
            if date.utcoffset() is not None:
                date = date.astimezone(GB_TIME)
            parsed_date = date.date()
        elif isinstance(date, _dt.date):
            parsed_date = date
        else:
            raise TypeError("date must be a date or datetime instance")
        return cls(service_uid=service_uid, date=parsed_date)
