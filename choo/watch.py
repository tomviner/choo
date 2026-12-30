"""Foreground-only service monitoring. Redirected output is a single snapshot."""

from datetime import datetime
from time import sleep

from rich.console import Console
from rich.live import Live
from rich.text import Text

from choo.output import _names, _reasons, _service_time, _stop_notice
from traintimes.models import GB_TIME, JourneyProgress, ServiceResponse
from traintimes.ng import TemporaryError
from traintimes.sdk import ResponseError, Service


INTERVAL = 90
MAX_CHECKS = 160


def _snapshot(service: ServiceResponse, progress: JourneyProgress) -> Text:
    line = Text(f"{service.service_uid} · {service.run_date} · {service.atoc_name}\n")
    line.append(f"{_names(service.origin)} → {_names(service.destination)}\n")
    line.append(
        f"Checked {datetime.now(GB_TIME):%H:%M:%S} UK · RTT reports, not GPS\n",
        style="dim",
    )
    if service.system_status and service.system_status.degraded:
        line.append("RTT data limited: forecasts unavailable.\n", style="yellow")
    if reasons := _reasons(service.reasons):
        line.append(f"{reasons}\n", style="yellow")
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
        for i, stop in enumerate(progress.upcoming[:3]):
            _arrival(line, "Next listed" if not i else "Then", stop, service)
            line.append("\n")
        if len(progress.upcoming) > 3:
            line.append(f"… {len(progress.upcoming) - 3} more before your stop\n")
        _arrival(line, "Destination", target, service)
    return line


def _arrival(line, label, stop, service):
    line.append(f"{label}: {stop.description or stop.tiploc} · ", style="bold")
    _service_time(line, stop, True, service)
    if notice := _stop_notice(stop):
        line.append(f" — {notice}", style="bold")


def _read(request: Service, destination: str | None):
    service = request.get()
    if (service.service_uid, service.run_date) != (
        request.request.service_uid,
        request.request.date,
    ):
        raise ResponseError("RTT returned a different train or date.")
    progress = service.progress(destination)
    return _snapshot(service, progress), progress.finished


def follow(request: Service, destination: str | None, console: Console) -> None:
    if not console.is_interactive or not console.file.isatty():
        view, finished = _read(request, destination)
        console.print(view)
        if not finished:
            uid = request.request.service_uid
            target = f" {destination}" if destination else ""
            console.print(
                Text(f"Refresh: choo watch {uid}{target} --on {request.request.date}")
            )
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
            view, finished = _read(request, destination)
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
