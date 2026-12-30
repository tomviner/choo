# choo

Check a direct UK train, its platform and any reported delays or cancellations.
Use the terminal or the [Python library](#traintimes-sdk). Both ship in `choo`.

[Issues and upcoming work](https://github.com/tomviner/choo/issues) · [Releases](https://github.com/tomviner/choo/releases)

**`choo`** to go to work. **`choo choo`** to come home.

## What can I catch?

```bash
choo help                 # journey examples, no account needed
choo paddington reading   # next direct trains, including reported disruption
choo board PAD            # departures from London Paddington
```

You don't need a saved commute. Live lookups need a free Realtime Trains
account. Choo shows train-level disruption, not station-wide alerts.

## Get your first departure board

Use Python 3.10+ and install with `uv tool install choo` or `pip install choo`.
Upgrading from 0.1? Use `uv tool upgrade choo` or `pip install -U choo`, then
remove any old `CHOO_AUTH` / `RTT_AUTH` overrides and run setup again.

1. Open the [Realtime Trains API portal](https://api-portal.rtt.io/).
   Choose **Sign in with RTT**. If new, register and enter the code sent by email.
2. Choose **Request new token** and read the terms. The free tier is for
   personal, non-commercial use. No subscription is needed.
3. Click the **active** token on the dashboard. Under **Token Details**, use
   **Copy**. You need the long refresh token, **not** its ID or your password.
4. Run these commands and paste the token at the hidden prompt:

```bash
choo auth
choo board PAD
```

Prefer not to install? Run `uvx choo auth` and `uvx choo board PAD` instead.
Use your own private token. Never share it or bundle it in a distributed app.

## Set up a commute (optional)

Choo shows direct services, not connections. Try this route:

```bash
choo config alias.home "Highbury & Islington"
choo config alias.work Moorgate
choo                            # next trains home → work
choo choo                       # reverse: work → home
choo "kings cross" york         # one-off trip, no aliases needed
```

## Commands

### `choo` / `choo next [FROM] [TO]`

Show next trains between two stations. Defaults to `home` → `work` aliases.

```bash
choo                                 # home → work, now
choo --on tomorrow                   # home → work, tomorrow
choo paddington reading              # fuzzy station names
choo next paddington reading --at 08:30   # departing around 08:30
choo next KGX YRK --on monday        # CRS codes work too
choo next KGX YRK --count 10         # show 10 results
```

Journey options work before or after the route: `choo --at 08:30 pad rdg`
and `choo pad rdg --at 08:30` ask for the same trains.

The portal API normally returns a one-hour window from now or `--at`.
With legacy v1 credentials the board is always anchored at the first station.
Choo warns on filtered legacy arrivals; use `choo board MOG --arrivals` for
all arrivals at Moorgate, or RTT NG to filter them by origin.
An arrival window can include trains just before that time; it is not an arrive-by deadline.
Dates and times use British local time, even on a computer abroad. On clock
change days, omit `--at` or choose a time outside the skipped or repeated
01:00–01:59 hour. A date alone starts at midnight and requests up to 23h59;
on the long autumn day use `--at 23:00` for late trains.
In Python, pass a timezone-aware `datetime` to `Location` for an exact instant.
RTT NG accepts the offset; legacy v1 cannot tell the repeated hours apart.

### Reading a train's status

- **Scheduled** is the timetable, not a prediction. **No report** means RTT
  has not received a report for this arrival or departure.
- **Expected** is a forecast; **Actual** is a recorded time. Delays are
  relative to the advertised time. Times are local to Britain.
- **to** shows the advertised destination, which may be beyond your stop.
  Arrivals show **from** instead. A slash separates multiple destinations
  or origins. Check the carriage indicators before boarding a dividing train.
- **Replacement bus** and **Scheduled bus** are distinct from trains. If
  RTT only says **Bus**, Choo does not guess which. **Not for passengers**
  means you cannot board; no platform or countdown is shown for that service.
- **Request stop** means the service may not stop automatically. Check the
  operator’s instructions before travelling. In `choo service`, **Set down only**
  means you can't board; **Pick up only** means you can't get off.
- **Plat 0 (changed)** means RTT reports platform 0 instead of the planned
  platform. **Unconfirmed** means the number is not verified, even if there
  is a train forecast. Check the station screens. Choo hides platform advice
  for cancelled calls, timetable-only times, missing reports and limited data.
- If RTT reports limited data, Choo ignores forecasts but keeps recorded
  times. Forecasts before the current minute also fall back to the timetable.
  RTT does not give a last-update time for every prediction.
- **Cancelled** refers to this call, not necessarily the whole train. A
  service can arrive but not depart, or start here instead. Use `choo service UID`
  to see the affected legs. Reasons appear when supplied by RTT.
  Service UIDs are case-insensitive (for example, `G54821` or `g54821`).

With the portal API, `--json` includes `systemStatus` and `reasons`. Check
`arrivalCancelled` and `departureCancelled` separately. For example,
`gbttBookedDeparture` is the timetable; `realtimeDeparture` is null without
a usable time, and `realtimeDepartureActual` distinguishes a recorded time
from a forecast. `realtimeDepartureNoReport` preserves RTT's missing report flag.
`serviceType` remains `train`, `bus` or `ship`. `modeType` preserves the portal
API detail (e.g. `REPLACEMENT_BUS`); it can be null for legacy results.
Check `isPassenger` before treating a service as a journey option.
At each stop, `isRequestStop` is null if unknown. `callType` uses RTT's live
restriction when supplied, otherwise the scheduled one. Cancelled calls retain
the scheduled type so you can still see the cancellation.
Check `platformConfirmed` before relying on `platform`. `platformChanged` is
true or false only when Choo can compare a confirmed platform with the plan;
null means unknown. The SDK fields use snake case.
If the window is empty and you didn't specify a date, Choo checks tomorrow.
If tomorrow has trains, Choo prints any warnings for the original window
to stderr before switching. Otherwise it keeps the original board, telling
you if the second lookup failed. JSON always describes just the board shown.
For a later train today, try another `--at` or `--on today`.

### `choo choo`

Reverse commute — next trains from `work` → `home`.

```bash
choo choo                            # heading home
choo choo --on friday                # Friday evening trains
choo choo board                      # departure board from work
```

### `choo board [FROM] [TO]`

Departure board for a station. Same arguments as `next`, but shows all services in a table.

```bash
choo board "kings cross"             # all departures from King's Cross
choo board "kings cross" york        # filtered to York
choo board KGX --arrivals            # arrivals at King's Cross
choo next HHY MOG --arrivals --at 08:00  # arriving at Moorgate around 08:00
choo board --on tomorrow             # defaults to home station
```

### `choo service UID`

Full calling pattern for a service. Get the UID from `board` output.
Where RTT advertises a split or join, look for **Splits here** or **Joins
here** at the stop. Check the destination on your coach before boarding:
Choo doesn't know which coaches go where. These are advertised arrangements,
not live confirmation. Altered or cancelled calls don't show this advice.
The SDK's `loc.public_associations` (JSON: `publicAssociations`) lists the
advertised RTT join/divide types, even if the call was later cancelled.

```bash
choo service C41053
choo service C41053 --on 2026-03-16
```

### `choo config`

Get/set configuration, like `git config`.

```bash
choo config alias.home "Highbury & Islington"   # set station alias
choo config alias.work "Moorgate"
choo config next.count 10                       # default number of results
choo config alias.home                          # get a value
choo config                                     # list all
choo config --unset alias.home                  # remove
```

### `choo auth`

Verifies the portal token before replacing the saved value. The CLI and SDK
read the same private file (on Linux, normally `~/.config/choo/auth`, mode
0600). This is a plain-text secret. Each lookup exchanges it for a temporary
access token. If verification fails, copy the token again, not the dashboard ID.
If a saved token seems ignored, check the environment overrides below.

### `choo stations update`

Refresh the 2,610 bundled stations from GitHub. A failed or incomplete download leaves your previous list intact.

## Flags

| Flag | Short | Description |
|------|-------|-------------|
| `--at` | `-t` | Time filter (`HH:MM`) |
| `--on` | `-d` | Date filter (`today`, `tomorrow`, day name, or `YYYY-MM-DD`) |
| `--count` | `-n` | Positive number of results (default: 5, configurable via `next.count`) |
| `--arrivals` | | Arrivals at TO if given, otherwise at the board station (RTT NG) |
| `--json` | | Output JSON for scripting |
| `--verbose` | `-v` | Enable debug logging |

## Station resolution

Stations can be specified as:

- **CRS codes**: `KGX`, `PAD`, `BRI` (known codes also work in lowercase, e.g. `choo pad rdg`)
- **Aliases**: `home`, `work` (see `choo config`)
- **Fuzzy names**: `"kings cross"`, `paddington` — matched against 2,610 stations with suggestions for ambiguous input

## Configuration

**Config file**: `~/.config/choo/config.json` (XDG via `platformdirs`)

| Key | Example | Description |
|-----|---------|-------------|
| `alias.home` | `HHY` or `"Highbury & Islington"` | Station alias |
| `alias.work` | `MOG` or `"Moorgate"` | Station alias |
| `alias.*` | any CRS | Custom aliases |
| `next.count` | `5` | Default result count (positive integer) |

**Environment variables** (override config):

| Variable | Description |
|----------|-------------|
| `CHOO_AUTH` | RTT portal refresh token (no Bearer prefix) |
| `RTT_AUTH` | Fallback for CHOO_AUTH; legacy user:password selects v1 only |
| `CHOO_ALIAS_*` | Station aliases (e.g., `CHOO_ALIAS_HOME=HHY`) |

## Why just one data source?

[RTT NG](https://realtimetrains.github.io/api-specification/) can supply
delay and cancellation reasons alongside train times. Choo shows those
reasons without another account. It is **not** a station alert service.

[Darwin's public board](https://realtime.nationalrail.co.uk/LDBWS/static/ldbws.json)
also defines station-wide messages (`nrccMessages`) and ad hoc alerts.
For example, a station closure might affect passengers even if a train
is running. In terminals that support links, open either station name in
a journey or board heading to check National Rail for local notices and
access information. Otherwise replace the code in
[www.nationalrail.co.uk/stations/PAD/](https://www.nationalrail.co.uk/stations/PAD/).
Check [wider disruption](https://www.nationalrail.co.uk/disruptions/) too.
Choo neither downloads nor caches these notices. Check the dates on the
page for your journey; a quiet board is not an all-clear.

In Python, `traintimes.sdk.station_url(board.location.crs)` builds the same
link without a network request, returning `None` without a three-letter code.

Adding Darwin would require separate credentials, a Rail Data Marketplace
subscription and [National Rail's terms and attribution](https://www.nationalrail.co.uk/developers/darwin-data-feeds/).
The published free threshold of five million requests per four-week railway
period is stated for SOAP, not a guarantee for JSON. Until JSON limits are
confirmed and station alerts justify extra setup, Choo stays with RTT.

## traintimes SDK

Install `choo` into your Python environment and run `choo auth` first.
The SDK translates [Realtime Trains NG](https://realtimetrains.github.io/api-specification/)
boards and service details into Pydantic models. Some legacy fields are not
provided by NG. Use the service’s run date, especially around midnight.

```python
from traintimes.sdk import Location, Service

# Departures from Highbury & Islington
response = Location("HHY").get()
for svc in response.services:
    print(svc.service_uid, svc.location_detail.gbtt_booked_departure)

# Full calling pattern for a service
if response.services:
    first = response.services[0]
    service = Service(first.service_uid, first.run_date).get()
    for loc in service.locations:
        print(loc.description, loc.gbtt_booked_departure or loc.gbtt_booked_arrival)
```

Catch `traintimes.sdk.ResponseError` around `.get()` to handle network
failures and unexpected responses on both NG and legacy v1. A failed lookup
is different from an empty board: don't tell passengers there are no trains
when the data is unavailable.

## Development

Run `uv run ruff check .`, `uv run ruff format --check .` and
`uv run --group test pytest`. These checks work without API credentials.
After `choo auth`, use `CHOO_LIVE=1 uv run --group test pytest` to include
a live station and service lookup. These count towards your quota.

## Credits

- Train data from the [RealTimeTrains API](https://www.realtimetrains.co.uk/)
- Station data from [davwheat/uk-railway-stations](https://github.com/davwheat/uk-railway-stations), licensed under the [Open Database License (ODbL)](https://opendatacommons.org/licenses/odbl/1-0/)
