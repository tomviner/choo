"""Choo — UK train times CLI."""

from __future__ import annotations

import datetime as _dt
import json as _json
import logging
import re
import sys
import warnings
import webbrowser
from getpass import GetPassWarning
from io import StringIO
from typing import Optional

import typer
from pydantic import ValidationError
from rich.console import Console
from rich.text import Text

from choo import __version__
from choo.config import (
    config_get,
    config_list,
    config_set,
    config_unset,
    format_ignored_auth,
    get_aliases,
    get_default_count,
    resolve_auth,
    save_token,
)
from choo.demo import WARNING, sample_journey
from choo.output import (
    format_board,
    format_next,
    format_notices,
    format_service,
    html_document,
    stderr_console,
)
from choo.resolve import AmbiguousStation, StationNotFound, resolve_station
from choo.stations import load_stations
from choo.watch import follow, watch_snapshot
from traintimes.models import GB_TIME, LocationResponse, journey_time
from traintimes.ng import exchange
from traintimes.sdk import Location, ResponseError, Service, station_url


class _DefaultGroup(typer.core.TyperGroup):
    """Click Group subclass that routes unknown commands to 'next'."""

    def resolve_command(self, ctx, args):
        name, command, rest = self._route(ctx, args)
        # The group consumes options before the first station or command.
        # Let the actual command parse them too, so unsupported flags fail
        # normally and a later explicit value still takes precedence.
        options = [
            f"--{key}={ctx.params[key]}"
            for key in ("at", "on", "count")
            if ctx.params.get(key) is not None
        ]
        options.extend(
            f"--{key}" for key in ("arrivals", "json", "html") if ctx.params.get(key)
        )
        return name, command, [*options, *rest]

    def _route(self, ctx, args):
        try:
            return super().resolve_command(ctx, args)
        except Exception:
            # "choo choo [subcmd]" → reverse home/work route (come home!)
            if args and args[0] == "choo":
                rest = args[1:]
                # "choo choo board" → board for work station going home
                if rest and rest[0] == "board":
                    return super().resolve_command(
                        ctx, ["board", "work", "home", *rest[1:]]
                    )
                return super().resolve_command(ctx, ["choo-choo", *rest])
            # Unknown subcommand — treat all args as 'next' arguments
            return super().resolve_command(ctx, ["next", *args])


app = typer.Typer(
    name="choo",
    # Typer elides long option names in narrow Rich tables.
    context_settings={"terminal_width": Console().width},
    rich_markup_mode=None if Console().width < 64 else "rich",
    pretty_exceptions_show_locals=False,
    help=(
        "UK train times. Try choo paddington reading for the next trains, "
        "or choo demo for an offline preview with fake data."
    ),
    no_args_is_help=False,
    invoke_without_command=True,
    cls=_DefaultGroup,
)


@app.command()
def demo(
    json: bool = typer.Option(False, "--json", help="Output labelled sample JSON"),
    html: bool = typer.Option(False, "--html", help="Output a labelled demo page"),
):
    """Try Choo offline with fake data. Not for travel."""
    web = _web_console(json, html)
    sample = sample_journey()
    if json:
        typer.echo(
            _json.dumps(
                {
                    "demo": True,
                    "live": False,
                    "warning": WARNING,
                    "sample": sample.model_dump(
                        mode="json", by_alias=True, exclude_none=True
                    ),
                }
            )
        )
        return

    console = web or Console()
    banner = Text(f"DEMO · {WARNING}", style="bold black on bright_yellow")
    console.print(banner)
    console.print(Text("Clockwork Quay → Moonbeam Bay", style="bold"))
    format_next(console, sample, row_label="FAKE ")
    console.print(banner)
    console.print("Live trains: choo board PAD")
    if web:
        typer.echo(html_document(web, demo=True))


@app.command("help")
def journey_help():
    """Show common journeys and how to read disruption information."""
    console = Console()
    examples = """Which train can I catch?
  choo demo                     Fake data only, no account needed
  choo paddington reading       Next direct trains
  choo board PAD                Departures from London Paddington
  choo board PAD --arrivals     Arrivals at London Paddington

Planning ahead (UK local time)
  choo HHY MOG --on tomorrow --at 08:00
    Leave Highbury & Islington around 08:00.
  choo HHY MOG --on tomorrow --at 08:00 --arrivals
    Arrive at Moorgate around 08:00, not necessarily by 08:00.

On the train
  choo watch G54821             Follow a UID from choo board
  choo watch G54821 MOG         Follow to your stop, e.g. Moorgate

Where does it stop?
  choo service G54821           Use a UID from the board
  choo service G54821 --on 2026-12-29
    Use the train's start date, even if you board after midnight.

Regular commute
  choo config alias.home HHY
  choo config alias.work MOG
  choo                          Go to work
  choo choo                     Come home

Delays and cancellations appear automatically when reported.
Scheduled means timetable only. Station-wide alerts aren't included.
Open a station name in a supporting terminal to check National Rail.
Or replace PAD with your station code: https://www.nationalrail.co.uk/stations/PAD/
Wider disruption: https://www.nationalrail.co.uk/disruptions/

Your first live journey guides you through setup. Run choo auth to switch tokens.
Save a board: choo board PAD --html > board.html
For all options, run choo --help."""
    if console.width < 70:
        examples = re.sub(r"(?m)^  (choo.*?) {2,}", r"\1\n  ", examples)
    console.print(Text(examples))


_DAY_NAMES = {
    "monday": 0,
    "tuesday": 1,
    "wednesday": 2,
    "thursday": 3,
    "friday": 4,
    "saturday": 5,
    "sunday": 6,
}


def version_callback(value: bool):
    if value:
        typer.echo(f"choo {__version__}")
        raise typer.Exit()


PORTAL = "https://api-portal.rtt.io/"


def _interactive() -> bool:
    return all(stream.isatty() for stream in (sys.stdin, sys.stdout, sys.stderr))


def _check_auth(*, export: bool) -> None:
    resolved = resolve_auth()
    if resolved.token:
        if resolved.ignored:
            stderr_console().print(
                format_ignored_auth(resolved.ignored, source=resolved.source)
            )
        return
    if resolved.ignored:
        stderr_console().print(format_ignored_auth(resolved.ignored))
        raise typer.Exit(1)
    if not export and _interactive():
        _setup_token(interactive=True)
        return
    stderr_console().print(
        f"Live times need a Realtime Trains token. Open {PORTAL}\n"
        "Copy it from Token Details and run [bold]choo auth[/] in a terminal.\n"
        "Run choo help for examples without signing in."
    )
    raise typer.Exit(1)


def _resolve_or_exit(station: str) -> str:
    try:
        return resolve_station(station)
    except StationNotFound as exc:
        con = stderr_console()
        con.print(f"Station not found: {exc.query!r}")
        if exc.suggestions:
            con.print("Did you mean:")
            for name, crs, score in exc.suggestions:
                con.print(f"  {name} ({crs})")
        raise typer.Exit(code=1)
    except AmbiguousStation as exc:
        con = stderr_console()
        con.print(f"Ambiguous station: {exc.query!r}")
        con.print("Did you mean:")
        for name, crs, score in exc.matches:
            con.print(f"  {name} ({crs})")
        raise typer.Exit(code=1)


def _parse_time(at):
    if at is None:
        return None
    try:
        return _dt.datetime.strptime(at, "%H:%M").time()
    except ValueError:
        raise typer.BadParameter("Invalid time. Use HH:MM.") from None


def _build_when(at: str | None, on: str | None) -> _dt.date | _dt.datetime | None:
    today = _dt.datetime.now(GB_TIME).date()
    date_part: _dt.date | None = None

    if on is not None:
        lower = on.lower()
        if lower == "today":
            date_part = today
        elif lower == "tomorrow":
            date_part = today + _dt.timedelta(days=1)
        elif lower in _DAY_NAMES:
            target = _DAY_NAMES[lower]
            days_ahead = (target - today.weekday()) % 7
            if days_ahead == 0:
                days_ahead = 7
            date_part = today + _dt.timedelta(days=days_ahead)
        else:
            try:
                date_part = _dt.date.fromisoformat(on)
            except ValueError:
                raise typer.BadParameter(
                    f"Invalid date: '{on}'. Use YYYY-MM-DD, 'tomorrow', or a day name."
                )

    time_part = _parse_time(at)

    if time_part is None:
        return date_part
    try:
        return journey_time(_dt.datetime.combine(date_part or today, time_part))
    except ValueError as exc:
        raise typer.BadParameter(str(exc), param_hint="--at") from None


def _station_label(crs: str) -> Text:
    """Format as 'Station Name (CRS)'."""
    stations = load_stations()
    crs_upper = crs.upper()
    name = stations.get(crs_upper)
    label = Text(f"{name} ({crs_upper})" if name else crs)
    if url := station_url(crs):
        label.stylize(f"link {url}")
    return label


def _web_console(json, html):
    if json and html:
        raise typer.BadParameter("Choose either --json or --html.")
    if html:
        return Console(
            file=StringIO(), record=True, width=Console().width, markup=False
        )
    return None


def _print_interpretation(
    con: Console,
    from_name: str,
    to_name: str | None = None,
    when: _dt.date | _dt.datetime | None = None,
    arrivals: bool = False,
) -> None:
    parts = Text("Arrivals:  " if arrivals else "  ")
    parts.append_text(_station_label(from_name))
    if to_name:
        parts.append(" → ").append_text(_station_label(to_name))
    if isinstance(when, _dt.datetime):
        parts.append(f", {when:%A} at {when:%H:%M}")
    elif isinstance(when, _dt.date):
        parts.append(f", {when:%A %d %b}")
    else:
        now = _dt.datetime.now(GB_TIME)
        parts.append(f", {now:%A} at {now:%H:%M}")
    con.print(parts)


def _lookup(
    err: Console,
    from_crs: str,
    to_crs: str | None,
    at: str | None,
    on: str | None,
    arrivals: bool,
    *,
    export: bool,
) -> LocationResponse:
    when = _build_when(at, on)
    _check_auth(export=export)
    _print_interpretation(err, from_crs, to_crs, when, arrivals)

    try:
        response = Location(from_crs, to_crs, when=when, arrivals=arrivals).get()
    except ResponseError as exc:
        stderr_console().print(Text(f"API error: {exc.message}"))
        raise typer.Exit(code=1)

    if response.services or on is not None:
        return response

    tomorrow = _dt.datetime.now(GB_TIME).date() + _dt.timedelta(days=1)
    try:
        following = Location(from_crs, to_crs, when=tomorrow, arrivals=arrivals).get()
    except ResponseError as exc:
        err.print(Text(f"Could not check tomorrow: {exc.message}"))
        return response

    # Keep the original window (including its JSON metadata) unless we
    # actually have an alternative. Never attach today's reasons to tomorrow.
    if not following.services:
        err.print("No trains found for tomorrow either.")
        format_notices(err, following)
        return response
    format_notices(err, response)
    err.print("No trains in that window. Showing tomorrow.")
    _print_interpretation(err, from_crs, to_crs, tomorrow, arrivals)
    return following


def _reached(web, from_crs, to_crs, response):
    """Arrivals at the destination. The departures still stand without them."""
    try:
        return Location(from_crs, to_crs).arrivals_for(response)
    except ResponseError:
        (web or stderr_console()).print("Arrival times unavailable.")
        return []


def _run_next(
    from_station: str,
    to_station: str,
    at: str | None = None,
    on: str | None = None,
    count: int | None = None,
    arrivals: bool = False,
    json: bool = False,
    html: bool = False,
) -> None:
    if count is None:
        count = get_default_count()
    from_crs = _resolve_or_exit(from_station)
    to_crs = _resolve_or_exit(to_station)
    web = _web_console(json, html)
    response = _lookup(
        web or stderr_console(), from_crs, to_crs, at, on, arrivals, export=json or html
    )
    services = response.services
    if not arrivals and at is None and on is None:
        # Keep the original reports if that is all RTT returned.
        services = response.unrecorded_departures() or services
    response.services = services[:count]

    if json:
        typer.echo(_json.dumps(response.model_dump(by_alias=True), default=str))
    else:
        reached = [] if arrivals else _reached(web, from_crs, to_crs, response)
        format_next(
            web or Console(),
            response,
            to_station=to_crs,
            arrivals=arrivals,
            reached=reached,
        )
        if web:
            typer.echo(html_document(web))


@app.callback(invoke_without_command=True)
def main(
    ctx: typer.Context,
    at: Optional[str] = typer.Option(None, "--at", "-t", help="Time HH:MM"),
    on: Optional[str] = typer.Option(None, "--on", "-d", help="Date"),
    count: Optional[int] = typer.Option(
        None, "--count", "-n", min=1, help="Number of results"
    ),
    arrivals: bool = typer.Option(
        False,
        "--arrivals",
        help="Show arrivals at TO, or at the board station if no TO.",
    ),
    json: bool = typer.Option(False, "--json", help="Output JSON"),
    html: bool = typer.Option(False, "--html", help="Output a standalone HTML page"),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Show debug logging"),
    version: bool = typer.Option(
        False,
        "--version",
        callback=version_callback,
        is_eager=True,
        help="Show version and exit.",
    ),
):
    """UK train times from your terminal."""
    if verbose:
        logging.getLogger().setLevel(logging.DEBUG)
    if ctx.invoked_subcommand is not None:
        return
    aliases = get_aliases()
    if "home" in aliases and "work" in aliases:
        _run_next(
            "home",
            "work",
            at=at,
            on=on,
            count=count,
            arrivals=arrivals,
            json=json,
            html=html,
        )
    else:
        stderr_console().print(
            "Try choo demo for fake data or choo help for examples.\n"
            "For live trains, try choo paddington reading.\n"
            "Optional: save 'home' and 'work' for a regular commute:\n"
            "  choo config alias.home HHY\n"
            "  choo config alias.work MOG"
        )
        raise typer.Exit(code=1)


@app.command("choo-choo", hidden=True)
def choo_choo_cmd(
    at: Optional[str] = typer.Option(None, "--at", "-t", help="Time HH:MM"),
    on: Optional[str] = typer.Option(None, "--on", "-d", help="Date"),
    count: Optional[int] = typer.Option(
        None, "--count", "-n", min=1, help="Number of results"
    ),
    arrivals: bool = typer.Option(
        False,
        "--arrivals",
        help="Show arrivals at TO, or at the board station if no TO.",
    ),
    json: bool = typer.Option(False, "--json", help="Output JSON"),
    html: bool = typer.Option(False, "--html", help="Output a standalone HTML page"),
):
    """Reverse commute — next trains from work to home."""
    aliases = get_aliases()
    if "home" in aliases and "work" in aliases:
        _run_next(
            "work",
            "home",
            at=at,
            on=on,
            count=count,
            arrivals=arrivals,
            json=json,
            html=html,
        )
    else:
        stderr_console().print(
            "Set up 'home' and 'work' aliases:\n"
            "  choo config alias.home HHY\n"
            "  choo config alias.work MOG"
        )
        raise typer.Exit(code=1)


@app.command("next")
def next_cmd(
    from_station: Optional[str] = typer.Argument(None, metavar="FROM"),
    to_station: Optional[str] = typer.Argument(None, metavar="TO"),
    at: Optional[str] = typer.Option(None, "--at", "-t", help="Time HH:MM"),
    on: Optional[str] = typer.Option(
        None, "--on", "-d", help="Date (today/tomorrow/day name/ISO)"
    ),
    count: Optional[int] = typer.Option(
        None, "--count", "-n", min=1, help="Number of results"
    ),
    arrivals: bool = typer.Option(
        False,
        "--arrivals",
        help="Show arrivals at TO, or at the board station if no TO.",
    ),
    json: bool = typer.Option(False, "--json", help="Output JSON"),
    html: bool = typer.Option(False, "--html", help="Output a standalone HTML page"),
):
    """Show next trains between two stations."""
    if from_station is None or to_station is None:
        aliases = get_aliases()
        from_station = from_station or aliases.get("home")
        to_station = to_station or aliases.get("work")
        if not from_station or not to_station:
            stderr_console().print(
                "Missing FROM and/or TO. Set aliases or provide stations:\n"
                "  choo next KGX YRK\n"
                "  choo config alias.home KGX\n"
                "  choo config alias.work YRK"
            )
            raise typer.Exit(code=1)
    _run_next(
        from_station,
        to_station,
        at=at,
        on=on,
        count=count,
        arrivals=arrivals,
        json=json,
        html=html,
    )


@app.command("board")
def board_cmd(
    from_station: Optional[str] = typer.Argument(None, metavar="FROM"),
    to_station: Optional[str] = typer.Argument(None, metavar="TO"),
    at: Optional[str] = typer.Option(None, "--at", "-t", help="Time HH:MM"),
    on: Optional[str] = typer.Option(None, "--on", "-d", help="Date"),
    arrivals: bool = typer.Option(
        False,
        "--arrivals",
        help="Show arrivals at TO, or at the board station if no TO.",
    ),
    json: bool = typer.Option(False, "--json", help="Output JSON"),
    html: bool = typer.Option(False, "--html", help="Output a standalone HTML page"),
):
    """Show departure board for a station."""
    if from_station is None:
        aliases = get_aliases()
        from_station = aliases.get("home")
        if not from_station:
            stderr_console().print(
                "Missing FROM station. Set alias or provide station:\n"
                "  choo board KGX\n"
                "  choo config alias.home KGX"
            )
            raise typer.Exit(code=1)
    from_crs = _resolve_or_exit(from_station)
    to_crs = _resolve_or_exit(to_station) if to_station else None
    web = _web_console(json, html)
    response = _lookup(
        web or stderr_console(), from_crs, to_crs, at, on, arrivals, export=json or html
    )

    if json:
        typer.echo(_json.dumps(response.model_dump(by_alias=True), default=str))
    else:
        format_board(web or Console(), response, arrivals=arrivals)
        if web:
            typer.echo(html_document(web))


def _service_request(uid: str, on: str | None) -> Service:
    date = _build_when(at=None, on=on) or _dt.datetime.now(GB_TIME).date()
    try:
        return Service(uid.upper(), date)
    except ValidationError:
        raise typer.BadParameter(
            "Use a service UID from the board, e.g. G54821.", param_hint="UID"
        ) from None


@app.command()
def watch(
    uid: str = typer.Argument(..., metavar="UID", help="Train UID from choo board"),
    destination: Optional[str] = typer.Argument(None, metavar="DEST"),
    on: Optional[str] = typer.Option(None, "--on", "-d", help="Train start date"),
    use_json: bool = typer.Option(False, "--json", help="One progress snapshot"),
    html: bool = typer.Option(False, "--html", help="Save one progress snapshot"),
):
    """Follow one train to your stop. Refresh every 90s; Ctrl+C to stop."""
    web = _web_console(use_json, html)
    request = _service_request(uid, on)
    target = _resolve_or_exit(destination) if destination else None
    _check_auth(export=use_json or html)
    try:
        if use_json:
            typer.echo(_json.dumps(watch_snapshot(request, target)))
        else:
            follow(request, target, web or Console())
            if web:
                typer.echo(html_document(web))
    except (ResponseError, ValueError) as exc:
        stderr_console().print(Text(f"Watch stopped: {exc}"))
        raise typer.Exit(1) from None


@app.command()
def service(
    uid: str = typer.Argument(..., metavar="UID", help="Service UID (e.g., G54821)"),
    on: Optional[str] = typer.Option(
        None, "--on", "-d", help="Train start date, not boarding date (default: today)"
    ),
    use_json: bool = typer.Option(False, "--json", help="JSON output"),
    html: bool = typer.Option(False, "--html", help="Output a standalone HTML page"),
):
    """Full calling pattern for a service."""
    web = _web_console(use_json, html)
    err = stderr_console()
    request = _service_request(uid, on)
    _check_auth(export=use_json or html)
    try:
        response = request.get()
    except ResponseError as e:
        err.print(Text(f"✗ API error: {e.message}", style="bold red"))
        raise typer.Exit(1)

    (web or err).print(
        Text(f"  {uid} — {response.atoc_name} — {response.run_date:%d %b %Y}")
    )

    if use_json:
        print(_json.dumps(response.model_dump(by_alias=True), default=str, indent=2))
    else:
        format_service(web or Console(), response)
        if web:
            typer.echo(html_document(web))


# ── Config command ─────────────────────────────────────────────────


def _print_config_items(console: Console) -> None:
    """Print all config items, or 'No config set.'"""
    items = config_list()
    if not items:
        console.print("  No config set.")
        return
    for k, v in sorted(items.items()):
        console.print(f"  {k}={v}")


@app.command("config")
def config_cmd(
    key: Optional[str] = typer.Argument(None, help="Config key (e.g., alias.home)"),
    value: Optional[str] = typer.Argument(None, help="Value to set"),
    list_all: bool = typer.Option(False, "--list", "-l", help="List all config"),
    unset: bool = typer.Option(False, "--unset", help="Remove a config key"),
):
    """Get/set configuration (like git config)."""
    console = Console()

    if list_all or key is None:
        _print_config_items(console)
        return

    if unset:
        config_unset(key)
        console.print(f"  Unset {key}")
        return

    if value is None:
        # Get
        result = config_get(key)
        if result is None:
            stderr_console().print(f"  Key not found: {key}")
            raise typer.Exit(1)
        console.print(f"  {result}")
        return

    # Set
    if key == "next.count":
        try:
            if int(value) < 1:
                raise ValueError
        except ValueError:
            raise typer.BadParameter("next.count must be a positive integer.") from None
    err = stderr_console()
    try:
        if key.startswith("alias.") and len(value) != 3:
            value = _resolve_or_exit(value)
        config_set(key, value)
    except ValueError as e:
        err.print(f"[bold red]✗ {e}[/]")
        raise typer.Exit(1)
    console.print(f"  {key}={value}")


# ── Auth command ────────────────────────────────────────────────────


def _prompt_token(label: str) -> str:
    # Do not fall back to echoing secrets if the terminal cannot hide input.
    with warnings.catch_warnings():
        warnings.simplefilter("error", GetPassWarning)
        try:
            return typer.prompt(
                label, hide_input=True, default="", show_default=False, err=True
            ).strip()
        except GetPassWarning:
            stderr_console().print("Cannot hide input. Run choo auth in a terminal.")
            raise typer.Exit(1) from None


def _setup_token(*, interactive: bool) -> None:
    err = stderr_console()
    err.print("Realtime Trains token needed (free for personal, non-commercial use).")
    err.print(f"Sign in at {PORTAL} or register and verify your email.")
    err.print("Request new token if needed. Open active token → Token Details → Copy.")
    err.print(
        "Paste the token to save it locally. Never paste your password or token ID."
    )
    if interactive:
        token = _prompt_token("Paste token (hidden) or press Enter to open RTT")
        if not token:
            try:
                opened = webbrowser.open_new_tab(PORTAL)
            except (OSError, webbrowser.Error):
                opened = False
            if not opened:
                err.print(f"Open this link in your browser: {PORTAL}")
            token = _prompt_token("Paste token (hidden)")
    else:
        token = _prompt_token("RTT token")
    if (
        not token
        or not token.isascii()
        or not token.isprintable()
        or ":" in token
        or " " in token
    ):
        err.print("Paste just the token from Token Details.")
        raise typer.Exit(1)
    try:
        exchange(token)
    except ResponseError as exc:
        err.print(f"Not saved: {exc.message}")
        raise typer.Exit(1)
    try:
        save_token(token)
    except OSError:
        err.print("Could not save token. Check your Choo configuration directory.")
        raise typer.Exit(1) from None
    err.print("Token verified and saved.")


@app.command()
def auth():
    """Verify and save a Realtime Trains refresh token."""
    _setup_token(interactive=_interactive())
    resolved = resolve_auth()
    if resolved.source in ("CHOO_AUTH", "RTT_AUTH"):
        stderr_console().print(f"Note: {resolved.source} overrides your saved token.")
    elif resolved.ignored:
        stderr_console().print(
            format_ignored_auth(resolved.ignored, source=resolved.source)
        )


# ── Stations subcommands ───────────────────────────────────────────

stations_app = typer.Typer(help="Manage station data.")
app.add_typer(stations_app, name="stations")


@stations_app.command("update")
def stations_update():
    """Fetch latest station data from GitHub."""
    import csv

    import httpx

    from choo.stations import fetch_stations

    console = Console()
    try:
        count = fetch_stations()
    except (httpx.HTTPError, OSError, ValueError, csv.Error) as exc:
        stderr_console().print(
            f"Station update failed: {exc}. Existing data unchanged.", markup=False
        )
        raise typer.Exit(1) from None
    console.print(f"  Updated {count} stations.")


@stations_app.command("list")
def stations_list():
    """Show total number of loaded stations."""
    from choo.stations import load_stations

    console = Console()
    stations = load_stations()
    console.print(f"  {len(stations)} stations loaded.")
