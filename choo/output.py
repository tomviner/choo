"""Rich-formatted display functions for CLI views."""

from __future__ import annotations

import re
from datetime import datetime

from rich.console import Console
from rich.style import Style
from rich.table import Table
from rich.text import Text

from choo.demo import WARNING
from traintimes.models import (
    GB_TIME,
    LocationEvent,
    LocationResponse,
    LocationService,
    ServiceLocationState,
    ServiceResponse,
)
from traintimes.sdk import station_url


_MARKERS = "\u2776\u2777\u2778\u2779\u277a\u277b\u277c\u277d\u277e\u277f"
_SERVICE_UID_RE = re.compile(r"^[A-Z][0-9]{5}$")


def stderr_console() -> Console:
    """Return a Console writing to stderr in dim style."""
    return Console(stderr=True, style="dim")


def _status_text(lateness: int | None, cancelled: bool) -> Text:
    """Return colored Text for delay status."""
    if cancelled:
        return Text("Cancelled", style="red")
    if lateness is None:
        return Text("")
    if lateness == 0:
        return Text("On time", style="green")
    if lateness < 0:
        return Text(f"{abs(lateness)} min early", style="green")
    if lateness <= 5:
        return Text(f"+{lateness} min", style="yellow")
    return Text(f"+{lateness} min", style="red")


def _clock(raw, day, reference):
    clock = f"{raw[:2]}:{raw[2:4]}" if raw and len(raw) >= 4 else raw or ""
    return f"{day:%d %b} {clock}" if clock and day and day != reference else clock


def _call(event: LocationEvent, arrivals: bool, reference, planned=False):
    if arrivals:
        booked = _clock(
            event.gbtt_booked_arrival, event.gbtt_booked_arrival_date, reference
        )
        expected = _clock(
            event.realtime_arrival, event.realtime_arrival_date, reference
        )
        actual = event.realtime_arrival_actual
        missing = event.realtime_arrival_no_report
        delay = event.realtime_gbtt_arrival_lateness
        cancelled = event.arrival_cancelled
    else:
        booked = _clock(
            event.gbtt_booked_departure, event.gbtt_booked_departure_date, reference
        )
        expected = _clock(
            event.realtime_departure, event.realtime_departure_date, reference
        )
        actual = event.realtime_departure_actual
        missing = event.realtime_departure_no_report
        delay = event.realtime_gbtt_departure_lateness
        cancelled = event.departure_cancelled
    # A whole-call cancellation must not override direction-specific flags.
    if not (event.arrival_cancelled or event.departure_cancelled):
        cancelled = event.display_as in ("CANCELLED_CALL", "CANCELLED_PASS")
    if cancelled or planned:
        return booked, _status_text(None, True), False
    if missing or not expected:
        return (
            booked,
            Text("No report" if missing else "Scheduled", "dim"),
            False,
        )
    status = Text("Actual" if actual else "Expected")
    if delay is not None:
        status.append(" ")
        status.append_text(_status_text(delay, False))
    return expected, status, True


def _mode(service: LocationService | ServiceResponse) -> str:
    label = {
        "REPLACEMENT_BUS": "Replacement bus",
        "SCHEDULED_BUS": "Scheduled bus",
    }.get(
        service.mode_type, {"bus": "Bus", "ship": "Ship"}.get(service.service_type, "")
    )
    if not service.is_passenger:
        return f"{label} — Not for passengers" if label else "Not for passengers"
    return label


def _request_stop(event, passenger):
    return (
        passenger
        and event.is_request_stop
        and event.display_as == "CALL"
        and not event.arrival_cancelled
        and not event.departure_cancelled
    )


def _platform(event: LocationEvent, timed: bool, health) -> str:
    if not timed or not event.platform or (health and health.degraded):
        return ""
    if not event.platform_confirmed:
        return f"{event.platform} (unconfirmed)"
    if event.platform_changed:
        return f"{event.platform} (changed)"
    return event.platform


def _boarding_platform(service, arrivals, timed, health, separator=" · "):
    event = service.location_detail
    platform = _platform(event, timed, health)
    count = event.number_of_vehicles
    if (
        platform
        and event.platform_confirmed
        and count
        and not arrivals
        and not event.realtime_departure_actual
        and event.service_location != ServiceLocationState.DEPARTING
        and not event.public_associations
        and service.service_type == "train"
    ):
        coaches = "1 coach" if count == 1 else f"{count} coaches"
        return f"{platform}{separator}{coaches}"
    return platform


def _reasons(reasons):
    labels = {"CANCEL": "cancellation", "DELAY": "delay"}
    entries = []
    for reason in reasons:
        detail = reason.short_text or reason.long_text or reason.code
        if detail:
            kind = labels.get(reason.type)
            entries.append(f"{kind} ({detail})" if kind else detail)
    return "; ".join(dict.fromkeys(entries))


def format_notices(console, response):
    health = response.system_status
    if health and health.degraded:
        console.print(Text("RTT data limited: forecasts unavailable.", style="yellow"))
    if reasons := _reasons(response.reasons):
        scope = "Board" if isinstance(response, LocationResponse) else "Service"
        console.print(Text(f"{scope} reasons: {reasons}"))


def _names(stops) -> str:
    return " / ".join(dict.fromkeys(stop.description for stop in stops))


def _endpoints(service: LocationService, arrivals: bool) -> str:
    if arrivals:
        return _names(service.origin or service.location_detail.origin)
    return _names(service.destination or service.location_detail.destination)


def _marker(i: int) -> str:
    return _MARKERS[i] if i < len(_MARKERS) else f"({i + 1})"


def watch_action(console, label, args, *, action="watch"):
    """Carry a dated action on the Rich segment, not on a matching text string."""
    text = Text(label)
    if console.record and re.fullmatch(
        r"[A-Z][0-9]{5}(?: [A-Z]{3})? --on [0-9]{4}-[0-9]{2}-[0-9]{2}", args
    ):
        text.stylize(Style(link=f"#choo-{action}:{args}"))
    return text


def _reaches(event, crs, reference, timed) -> Text:
    """Arrival at the destination, labelled if its basis differs from the row's."""
    clock, status, live = _call(event, True, reference)
    if status.plain == "Cancelled":
        return Text.assemble("(", f"{crs} ", ("cancelled", "red"), ") ")
    basis = "" if live == timed else " expected" if live else " scheduled"
    return Text(f"({crs} {clock}{basis}) ")


def _append_next_details(line, svc, evt, arrivals, mixed) -> None:
    if names := _endpoints(svc, arrivals):
        line.append(" · from " if arrivals else " · to ").append(names)
    if _SERVICE_UID_RE.fullmatch(svc.service_uid):
        line.append(" · ").append(svc.service_uid, style="cyan")
        if mixed:
            line.append(f" --on {svc.run_date}", style="cyan")
    if _request_stop(evt, svc.is_passenger):
        line.append(" — Request stop", style="bold")
    if reasons := _reasons(evt.reasons):
        line.append(" — " + reasons)


def _next_row(
    console: Console,
    svc: LocationService,
    marker: str,
    to_station: str | None,
    arrivals: bool,
    reference,
    response: LocationResponse,
    row_label: str,
    mixed: bool,
    reached: LocationEvent | None,
) -> Text:
    evt = svc.location_detail
    dep, status, timed = _call(evt, arrivals, reference, svc.planned_cancel)
    cancelled = status.plain == "Cancelled"
    timed = timed and svc.is_passenger
    plat = _boarding_platform(svc, arrivals, timed, response.system_status)
    countdown = (
        f"{svc.countdown_minutes}m"
        if timed and svc.countdown_minutes is not None
        else ""
    )

    line = Text()
    line.append(row_label, style="bold yellow")
    args = f"{svc.service_uid} {to_station} --on {svc.run_date}"
    line.append_text(watch_action(console, marker, args))
    line.append(" ")
    line.append(f"{dep} ")
    if reached and svc.is_passenger and not cancelled:
        line.append_text(_reaches(reached, to_station, reference, timed))
    if mode := _mode(svc):
        line.append(f"{mode} ", style="bold")
    if plat:
        line.append(f"Plat {plat} ")
    line.append_text(status)
    if timed and (progress := _train_progress(svc, evt, arrivals)):
        line.append(f" · {progress}", style="bold")
    if countdown:
        line.append(f" ({countdown})")
    _append_next_details(line, svc, evt, arrivals, mixed)
    return line


def _service_hint(console: Console, services: list[LocationService]) -> None:
    """Show how to look up a listed train once, not on every row."""
    dates = {
        svc.run_date for svc in services if _SERVICE_UID_RE.fullmatch(svc.service_uid)
    }
    if not dates:
        return
    # Style the placeholders like the UIDs they stand for.
    command = Text.assemble("choo service ", ("UID", "cyan"))
    # A UID alone selects today's run.
    if len(dates) > 1:
        command.append(" --on ").append("DATE", style="cyan")
    elif dates != {datetime.now(GB_TIME).date()}:
        command.append(f" --on {min(dates)}")
    label = "Stops and times:"
    gap = " " if len(label) + 1 + len(command) <= console.width else "\n"
    console.print(Text.assemble((label + gap, "dim"), command))


def format_next(
    console: Console,
    response: LocationResponse,
    to_station: str | None = None,
    arrivals: bool = False,
    *,
    row_label: str = "",
    reached: list[LocationEvent | None] | None = None,
) -> None:
    """Compact 'next train' display."""
    format_notices(console, response)
    services = response.services
    if not services:
        console.print("No trains found.")
        return

    reference = response.query_date or datetime.now(GB_TIME).date()
    mixed = len({svc.run_date for svc in services}) > 1
    for i, svc in enumerate(services):
        console.print(
            _next_row(
                console,
                svc,
                _marker(i),
                to_station,
                arrivals,
                reference,
                response,
                row_label,
                mixed,
                reached[i] if reached else None,
            )
        )
    _service_hint(console, services)


def _board_status(svc, evt, status, timed, arrivals):
    if mode := _mode(svc):
        status = Text(mode + "\n", style="bold") + status
    if timed and (progress := _train_progress(svc, evt, arrivals)):
        status.append("\n" + progress, style="bold")
    if _request_stop(evt, svc.is_passenger):
        status.append("\nRequest stop", style="bold")
    if reasons := _reasons(evt.reasons):
        status.append("\n" + reasons)

    return status


def format_board(console: Console, response: LocationResponse, arrivals=False) -> None:
    """Departure board table."""
    format_notices(console, response)
    if not response.services:
        console.print("No trains found.")
        return
    narrow = console.width < 76
    table = Table()
    table.add_column("TIME", min_width=6)
    table.add_column("FROM" if arrivals else "DEST")
    table.add_column("PLATFORM", min_width=10)
    table.add_column("STATUS", min_width=10)
    table.add_column("OPERATOR")
    today = datetime.now(GB_TIME).date()
    reference = response.query_date or today
    mixed = len({svc.run_date for svc in response.services}) > 1
    table.add_column(
        "UID / --on" if mixed else "UID", style="cyan", min_width=10 if mixed else 6
    )

    for svc in response.services:
        evt = svc.location_detail
        dep, status, timed = _call(evt, arrivals, reference, svc.planned_cancel)
        dest = _endpoints(svc, arrivals)
        timed = timed and svc.is_passenger
        plat = _boarding_platform(svc, arrivals, timed, response.system_status, "\n")
        status = _board_status(svc, evt, status, timed, arrivals)
        uid = watch_action(
            console, svc.service_uid, f"{svc.service_uid} --on {svc.run_date}"
        )
        if narrow:
            row = Text(f"{dep}  {dest}\n")
            row.stylize("bold")
            if plat:
                row.append("Plat " + plat.replace("\n", " · ") + "\n")
            row.append_text(status)
            row.append("\n")
            uid.stylize("cyan")
            row.append_text(uid)
            if mixed:
                row.append(f"\n{svc.run_date}")
            row.append(f"  {svc.atoc_name}", style="dim")
            console.print(row)
            console.print()
            continue
        if mixed:
            uid.append(f"\n{svc.run_date}")
        table.add_row(
            dep,
            Text(dest),
            Text(plat),
            status,
            Text(svc.atoc_name),
            uid,
        )

    if not narrow:
        console.print(table)
    # A UID alone selects today's run, even on a board for a different day.
    example = next((s for s in response.services if s.run_date != today), None)
    if example:
        label = (
            "Use the date under each UID" if mixed else "All trains start on this date"
        )
        console.print(
            Text(
                f"{label}, e.g. choo service {example.service_uid} "
                f"--on {example.run_date}"
            )
        )


def _stop_notice(loc: LocationEvent) -> str:
    if loc.display_as != "CALL" or loc.arrival_cancelled or loc.departure_cancelled:
        return ""
    labels = []
    if loc.call_type == "ADVERTISED_SET_DOWN":
        labels.append("Set down only")
    if loc.call_type == "ADVERTISED_PICK_UP":
        labels.append("Pick up only")
    if loc.is_request_stop:
        labels.append("Request stop")
    if any(kind.startswith("DIVIDE_") for kind in loc.public_associations):
        labels.append("Splits here — check your coach")
    if any(kind.startswith("JOIN_") for kind in loc.public_associations):
        labels.append("Joins here")
    return "; ".join(labels)


def _service_time(line, loc, arrivals, response):
    clock, status, timed = _call(loc, arrivals, response.run_date)
    booked = _clock(
        loc.gbtt_booked_arrival if arrivals else loc.gbtt_booked_departure,
        loc.gbtt_booked_arrival_date if arrivals else loc.gbtt_booked_departure_date,
        response.run_date,
    )
    if booked and booked != clock:
        line.append(f"{booked} → ")
    line.append(f"{clock} ")
    timed = timed and response.is_passenger
    if plat := _platform(loc, timed, response.system_status):
        line.append(f"Plat {plat} ")
    line.append_text(status)
    if reason := response.cancellation_reason(loc, arrivals=arrivals):
        line.append(f" ({reason})")
    if timed:
        if _recorded(loc, arrivals):
            line.append(" ✓")
        elif progress := _train_progress(response, loc, arrivals):
            line.append(f" ◀ {progress}", style="bold")


def format_service(console: Console, response: ServiceResponse) -> None:
    """Full calling pattern display."""
    origin = _names(response.origin) or "?"
    dest = _names(response.destination) or "?"
    console.print(Text(f"{origin} \u2192 {dest}", style="bold"))

    if mode := _mode(response):
        console.print(Text(mode, style="bold"))
    format_notices(console, response)
    for loc in response.locations:
        name = loc.description or loc.tiploc
        name = name + "\n " if console.width < 64 else name.ljust(20)
        departure = loc.gbtt_booked_departure or loc.realtime_departure
        arrival = loc.gbtt_booked_arrival or loc.realtime_arrival
        split = (
            arrival
            and departure
            and (
                loc.arrival_cancelled != loc.departure_cancelled
                or (
                    loc.arrival_cancelled
                    and loc.arrival_cancel_reason_code
                    != loc.departure_cancel_reason_code
                )
            )
        )
        line = Text(f"{name} ")
        if url := station_url(loc.crs):
            line.stylize(f"link {url}", 0, len(name.rstrip()))
        if loc.display_as == "PASS" or (
            loc.call_type == "OPERATIONAL_ONLY"
            and loc.display_as == "CALL"
            and not (loc.arrival_cancelled or loc.departure_cancelled)
        ):
            line.append("Not a passenger stop", style="dim")
            console.print(line)
            continue
        if not (arrival or departure) and loc.display_as not in (
            "CANCELLED_CALL",
            "CANCELLED_PASS",
        ):
            line.append("No advertised time", style="dim")
            console.print(line)
            continue
        use_arrival = not departure or (
            bool(arrival) and loc.call_type == "ADVERTISED_SET_DOWN"
        )
        for arrivals in [True, False] if split else [use_arrival]:
            if split:
                line.append("Arr " if arrivals else "  Dep ")
            _service_time(line, loc, arrivals, response)
        if response.is_passenger and (notice := _stop_notice(loc)):
            line.append(" — " + notice, style="bold")
        console.print(line)


def _recorded(loc, arrivals):
    return loc.realtime_arrival_actual if arrivals else loc.realtime_departure_actual


def _train_progress(service, loc, arrivals):
    if _recorded(loc, arrivals) or service.service_type != "train":
        return ""
    return {
        ServiceLocationState.APPROACHING_STATION: "APPROACHING",
        ServiceLocationState.APPROACHING_PLATFORM: "APPROACHING PLATFORM",
        ServiceLocationState.AT_PLATFORM: "AT PLATFORM",
        ServiceLocationState.DEPARTURE_PREPARING: "PREPARING TO DEPART",
        ServiceLocationState.DEPARTURE_READY: "READY TO DEPART",
        ServiceLocationState.DEPARTING: "DEPARTING",
    }.get(loc.service_location, "")


def html_document(console: Console, *, demo: bool = False) -> str:
    """A self-contained, script-free rendering of the same Rich output."""
    from rich.terminal_theme import MONOKAI

    title = f"Choo demo · {WARNING}" if demo else "Choo · Train times"
    preview = (
        "pre {{white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.9;"
        "max-width:82ch;margin:2rem auto}}"
        if demo
        else ""
    )
    page = console.export_html(
        theme=MONOKAI,
        inline_styles=True,
        code_format="""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="referrer" content="no-referrer">
<title>__TITLE__</title>
<style>
body {{background:#091f22;color:#f1f7ed;margin:1rem}}
pre {{font:1rem/1.45 ui-monospace,monospace;overflow:auto;padding:.5rem}}
__PREVIEW__
a {{color:#8aebdc;text-underline-offset:.2em}}
</style></head><body><pre><code>{code}</code></pre></body></html>""".replace(
            "__TITLE__", title
        ).replace("__PREVIEW__", preview),
    )

    # Preserve the data-choo-watch contract without turning controls into URLs.
    return re.sub(
        r'<a href="#choo-(watch|refresh):([^"]+)">([^<]+)</a>',
        r'<span data-choo-\1="\2">\3</span>',
        page,
    )
