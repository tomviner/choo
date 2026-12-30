"""Foreground-only service monitoring. Redirected output is a single snapshot."""

from datetime import datetime
from time import sleep

from rich.console import Console
from rich.live import Live
from rich.text import Text

from choo.output import (
    _call,
    _clock,
    _names,
    _platform,
    _reasons,
    _service_time,
    _stop_notice,
    _train_progress,
    watch_action,
)
from traintimes.models import GB_TIME, JourneyProgress, ServiceResponse
from traintimes.ng import TemporaryError
from traintimes.sdk import ResponseError, Service


INTERVAL = 90
MAX_CHECKS = 160


def _headline(service: ServiceResponse, progress: JourneyProgress) -> Text:
    line = Text()
    target = progress.destination
    if target.arrival_cancelled:
        line.append(
            f"Stop cancelled: {target.description or target.tiploc}", style="bold red"
        )
        if reason := service.cancellation_reason(target, arrivals=True):
            line.append(f" ({reason})")
    elif progress.finished:
        status = (
            "Arrival recorded" if target.realtime_arrival_actual else "Already passed"
        )
        line.append(f"{status}: {target.description or target.tiploc}", style="bold")
    else:
        _arrival(line, "Destination", target, service)
    return line


def _snapshot(service: ServiceResponse, progress: JourneyProgress) -> Text:
    line = _headline(service, progress)
    line.append("\n\n")
    if service.system_status and service.system_status.degraded:
        line.append("RTT data limited: forecasts unavailable.\n", style="yellow")
    if reasons := _reasons(service.reasons):
        line.append(f"Service reasons: {reasons}\n", style="yellow")
    last = progress.last_report
    if last is None:
        line.append("No recorded arrival or departure yet.\n")
    else:
        departed = bool(last.realtime_departure_actual)
        action = "Departed" if departed else "Arrived at"
        line.append(f"Last report: {action} {last.description or last.tiploc} · ")
        _service_time(line, last, not departed, service)
        line.append("\n")
    for skipped in progress.cancelled:
        line.append(
            f"Stop cancelled: {skipped.description or skipped.tiploc}\n", style="red"
        )
    if not progress.finished:
        for i, stop in enumerate(progress.upcoming[:3]):
            _arrival(line, "Next listed" if not i else "Then", stop, service)
            line.append("\n")
        if len(progress.upcoming) > 3:
            line.append(f"… {len(progress.upcoming) - 3} more before your stop\n")
    line.append("\n")
    line.append(f"{service.service_uid} · {service.run_date} · {service.atoc_name}\n")
    line.append(f"{_names(service.origin)} → {_names(service.destination)}\n")
    line.append(
        f"Checked {datetime.now(GB_TIME):%H:%M:%S} UK · RTT reports, not GPS",
        style="dim",
    )
    return line


def _arrival(line, label, stop, service):
    separator = "\n" if label == "Destination" else " · "
    line.append(f"{label}: {stop.description or stop.tiploc}{separator}", style="bold")
    _service_time(line, stop, True, service)
    if notice := _stop_notice(stop):
        line.append(f" — {notice}", style="bold")


def _report(request: Service, destination: str | None):
    service = request.get()
    if (service.service_uid, service.run_date) != (
        request.request.service_uid,
        request.request.date,
    ):
        raise ResponseError("RTT returned a different train or date.")
    return service, service.progress(destination)


def _stop_data(service, stop, departure=False):
    clock, status, timed = _call(stop, not departure, service.run_date)
    booked = _clock(
        stop.gbtt_booked_departure if departure else stop.gbtt_booked_arrival,
        stop.gbtt_booked_departure_date if departure else stop.gbtt_booked_arrival_date,
        service.run_date,
    )
    return {
        "name": stop.description or stop.tiploc,
        "time": clock,
        "scheduled": booked,
        "status": status.plain.split()[0] if timed else status.plain,
        "delay": stop.realtime_gbtt_departure_lateness
        if departure
        else stop.realtime_gbtt_arrival_lateness,
        "platform": _platform(stop, timed, service.system_status),
        "notice": _stop_notice(stop),
        "progress": _train_progress(service, stop, not departure) if timed else "",
        "event": "departure" if departure else "arrival",
    }


def _refresh(request, destination):
    target = f" {destination}" if destination else ""
    return (
        f"choo watch {request.request.service_uid}{target} --on {request.request.date}"
    )


def watch_snapshot(request: Service, destination: str | None) -> dict:
    """One read for both a structured display and its plain-text equivalent."""
    service, progress = _report(request, destination)
    last = progress.last_report
    refresh = None if progress.finished else _refresh(request, destination)
    text = _snapshot(service, progress).plain + "\n"
    if refresh:
        text += f"Refresh: {refresh}\n"
    return {
        "serviceUid": service.service_uid,
        "runDate": service.run_date.isoformat(),
        "operator": service.atoc_name,
        "origin": _names(service.origin),
        "terminus": _names(service.destination),
        "limited": bool(service.system_status and service.system_status.degraded),
        "reasons": _reasons(service.reasons),
        "lastReport": _stop_data(service, last, bool(last.realtime_departure_actual))
        if last
        else None,
        "upcoming": [_stop_data(service, s) for s in progress.upcoming],
        "cancelled": [s.description or s.tiploc for s in progress.cancelled],
        "destination": _stop_data(service, progress.destination),
        "finished": progress.finished,
        "refresh": refresh,
        "text": text,
    }


def follow(request: Service, destination: str | None, console: Console) -> None:
    if not console.is_interactive or not console.file.isatty():
        service, progress = _report(request, destination)
        console.print(_snapshot(service, progress))
        if not progress.finished:
            command = _refresh(request, destination)
            label = watch_action(
                console,
                "Refresh:",
                command.removeprefix("choo watch "),
                action="refresh",
            )
            console.print(label.append(" " + command))
        return
    try:
        with Live(console=console, auto_refresh=False) as display:
            _monitor(request, destination, display)
    except KeyboardInterrupt:
        console.print("Watch stopped.")


def _monitor(request, destination, display):
    failures = 0
    checks = 0
    while True:
        checks += 1
        try:
            service, progress = _report(request, destination)
            view, finished = _snapshot(service, progress), progress.finished
            failures = 0
        except TemporaryError as exc:
            failures += 1
            if failures >= 3:
                raise
            view = Text(f"Update unavailable: {exc}", style="yellow")
            finished = False
        if finished or checks >= MAX_CHECKS:
            if not finished:
                view.append("\nWatch limit reached. Run again to continue.")
            display.update(view, refresh=True)
            return
        view.append(f"\nRefresh every {INTERVAL}s · Ctrl+C to stop", style="dim")
        display.update(view, refresh=True)
        sleep(INTERVAL)
