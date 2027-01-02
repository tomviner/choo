# choo

Check a direct UK train, its platform and any reported delays or cancellations.
Use the terminal or the [Python library](#traintimes-sdk). Both ship in `choo`.

[Changelog](https://github.com/tomviner/choo/blob/main/CHANGELOG.md) · [Issues and upcoming work](https://github.com/tomviner/choo/issues) · [Releases](https://github.com/tomviner/choo/releases)

## Try Choo

[Preview the demo](https://tomviner.github.io/choo/demo.html) or run it without an account:

```bash
uvx choo demo
```

**FAKE DATA — NOT FOR TRAVEL.** The demo runs offline with fictional stations,
trains and disruptions. Only `choo demo` shows sample data. Live lookups never
fall back to it. Try `choo demo --html > demo.html` or `choo demo --json`.

Install with `uv tool install choo` or `pip install choo` (Python 3.10+).
Run `choo help` for journey examples without an account.

## Get your first departure board

Start with the train you want. No separate setup command.

```bash
choo board PAD
```

Or try `uvx choo board PAD` without installing.

On your first trip, paste an existing Realtime Trains token or press **Enter**
to open the [RTT portal](https://api-portal.rtt.io/).

1. Sign in or register and verify your email. Choose **Request new token**
   if you need one. Personal, non-commercial use is free.
2. Open the active token and choose **Copy** under **Token Details**.
3. Paste at the hidden prompt and press **Enter**. Choo verifies and saves
   your token, then shows your trains.

Keep the token private. Don't paste your password or the token ID.
For scripts, JSON, HTML or Python, run `choo auth` once in a terminal first.

## What can I catch?

Use station names or three-letter codes. Put quotes around names with spaces.

```bash
choo paddington reading             # next direct trains
choo "kings cross" york             # London King's Cross to York
choo HIB WAE --on tomorrow --at 08:00  # leave High Brooms around 08:00
```

Choo shows direct services, not connections. Reported delays and cancellations
appear automatically. [Check station notices](#check-station-notices) separately.

## Set up a commute (optional)

Save two stations to use **`choo`** to go to work and **`choo choo`** to come home.

```bash
choo config alias.home "Highbury & Islington"
choo config alias.work Moorgate
choo                            # next trains home → work
choo choo                       # reverse: work → home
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

When you ask for the next departures now, trains already recorded as having
left don't take up `--count` slots unless they're the only results. Cancellations
stay visible. Use `board`, `--at` or `--on` for the original window. Python
departure boards offer `board.unrecorded_departures()` for rows without an
actual departure, including cancellations and missing reports.

Journey options work before or after the route: `choo --at 08:30 pad rdg`
and `choo pad rdg --at 08:30` ask for the same trains.
Each departure is followed by when that train reaches your destination:
`09:16 (HIB 10:04)`. The time is as live as the departure unless it says
`scheduled` or `expected`. Look out for `(HIB cancelled)`: the train runs, but
won't stop there. Each train ends with its UID. For its calling points and
times, put that UID in the `choo service` command shown under the list.

Choo normally searches an hour from now or from the time you give with `--at`.
An arrival window can include trains just before that time; it is not an arrive-by deadline.
Dates and times use British local time, even on a computer abroad. On clock
change days, omit `--at` or choose a time outside the skipped or repeated
01:00–01:59 hour. A date alone starts at midnight and requests up to 23h59;
on the long autumn day use `--at 23:00` for late trains.
In Python, pass a timezone-aware `datetime` to `Location` for an exact instant.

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
- **AT PLATFORM** means RTT reports the train stopped there, not that
  the doors are open. Check station screens before boarding. Progress from
  **APPROACHING** to **DEPARTING** appears only when reported alongside
  a usable forecast. Saved HTML is a snapshot, not a live display.
- **10 coaches** beside a confirmed platform is the reported passenger
  vehicle count at that stop, not a guarantee or a guide to coach positions.
  Choo shows it for forecast train departures unless the train is leaving
  or has an advertised split or join at the stop. The length can change during
  the journey.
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
  to see the affected legs. **Board reasons** describe the search window,
  not necessarily a train shown. Check each row for its own status.
  **Service reasons** refer to the train you opened. A reason beside a
  cancelled arrival or departure means its code matches one unambiguous
  cancellation explanation for that train.
  Service UIDs are case-insensitive (for example, `G54821` or `g54821`).

`--json` includes `systemStatus` and `reasons`. Check
`arrivalCancelled` and `departureCancelled` separately. For example,
`gbttBookedDeparture` is the timetable; `realtimeDeparture` is null without
a usable time, and `realtimeDepartureActual` distinguishes a recorded time
from a forecast. `realtimeDepartureNoReport` preserves RTT's missing report flag.
`serviceType` remains `train`, `bus` or `ship`. `modeType` preserves the portal
API detail (e.g. `REPLACEMENT_BUS`); it can be null when unavailable.
Check `isPassenger` before treating a service as a journey option.
Each stop's `number_of_vehicles` (JSON: `numberOfVehicles`) retains a positive
count if reported, even when it isn't suitable for boarding advice.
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
choo choo --on friday --at 17:00     # Friday evening trains
choo choo board                      # departure board from work
```

### `choo board [FROM] [TO]`

Show all services in the search window as a table. Add a destination to filter the board.

```bash
choo board "kings cross"             # all departures from King's Cross
choo board "kings cross" york        # filtered to York
choo board KGX --arrivals            # arrivals at King's Cross
choo next HHY MOG --arrivals --at 08:00  # arriving at Moorgate around 08:00
choo board --on tomorrow             # defaults to home station
```

### `choo watch UID [DEST]`

Already on board? Find your train’s UID on the departure board. Use the
**train’s start date** if it started before midnight. For example:

```bash
choo board WAT GLD
choo watch Q43707 GLD            # follow to Guildford
choo watch Q43707                # follow to the end of the service
choo watch Q43707 --on 2026-12-30
```

The last report is a recorded arrival or departure, not GPS. Check the next
listed stops, platform changes and your expected arrival. **Scheduled** is
timetable only. Reports may lag. A train can pass a stop without a recorded
arrival; check the announcements on board.

In an interactive terminal Choo checks every 90 seconds, for up to 160 checks.
Press Ctrl+C to stop. A recorded arrival, cancellation of your stop or a later
report beyond it ends the watch. Connection failures get two retries; a rate
limit stops the watch. Redirected output gives one snapshot, not a background job.

Use `choo watch Q43707 GLD --json` for one snapshot with the destination,
last report, upcoming stops, cancellations and a dated refresh command.
Future timestamps never count as proof of arrival or departure.

In Python, call `Service(uid, start_date).get().progress("GLD")` for one
snapshot. It provides `last_report`, `upcoming`, `cancelled`, `destination` and
`finished`. Omit the station code for the final advertised arrival.

### `choo service UID`

To see every stop, copy the train’s UID from the last column of `choo board`.
For example, if the board shows `C41053`, run `choo service C41053`.
If the train started yesterday, use its **start date**, not your boarding date.
For the 00:26 at Reading on 30 December that started on the 29th,
use `choo service W76945 --on 2026-12-29`. When dates vary, the board shows
the date under each UID. Otherwise, one example covers the whole board
unless all trains start today (the default). In JSON, pair `serviceUid` with `runDate`.

A date before a time means a different UK day from your search (or from the
train's start in `choo service`). For example, `23:58 → 15 Jul 00:02` is a
four-minute delay from the evening of 14 July.

Where RTT advertises a split or join, look for **Splits here** or **Joins
here** at the stop. Check the destination on your coach before boarding:
Choo doesn't know which coaches go where. These are advertised arrangements,
not live confirmation. Altered or cancelled calls don't show this advice.
The SDK's `loc.public_associations` (JSON: `publicAssociations`) lists the
advertised RTT join/divide types, even if the call was later cancelled.

The SDK keeps its HHMM strings and adds UK dates when supplied. For example,
pair `loc.gbtt_booked_departure` with `loc.gbtt_booked_departure_date` and
`loc.realtime_arrival` with `loc.realtime_arrival_date` (JSON:
`gbttBookedDepartureDate`, `realtimeArrivalDate`). A missing forecast has no
forecast date. The board's `query_date` (`queryDate`) is the date requested
from the portal, or null for an undated lookup.

### `choo config`

Save a shortcut or change how many trains you see.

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

## Save a result

The default is terminal output. Use `--html` for a standalone page with
colours and clickable station names, or `--json` for scripts. Both work
with journeys, boards, calling patterns and Watch. HTML follows the terminal
width. Try `COLUMNS=40 choo watch Q43707 GLD --html > trip.html` to preview
a narrow terminal.

```bash
choo board PAD --html > departures.html
choo HIB WAE --json > trains.json
```

Saved times are a snapshot, not a live feed.

## Flags

| Flag | Short | Description |
|------|-------|-------------|
| `--at` | `-t` | Time filter (`HH:MM`) |
| `--on` | `-d` | Date filter (`today`, `tomorrow`, day name, or `YYYY-MM-DD`) |
| `--count` | `-n` | Positive number of results (default: 5, configurable via `next.count`) |
| `--arrivals` | | Arrivals at TO if given, otherwise at the board station |
| `--html` | | Save a standalone page with station links |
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
| `RTT_AUTH` | Refresh token used if `CHOO_AUTH` is unset |
| `CHOO_ALIAS_*` | Station aliases (e.g., `CHOO_ALIAS_HOME=HHY`) |

Station aliases are case-insensitive. Blank alias overrides are ignored.
Valid token variables take precedence over the file saved by `choo auth`.
Empty, malformed or legacy (`username:password`) values are ignored with a
warning on stderr so a saved token keeps working. A well-formed token rejected
by RTT does not fall back to another credential.

## Check station notices

A train can be running even when a station entrance is closed. Choo shows
train-level disruption from [Realtime Trains](https://github.com/tomviner/choo/blob/main/RTT.md),
not station-wide alerts.

In terminals that support links, open a station name in the journey or board
heading for National Rail notices and access information. Otherwise replace
`PAD` in [www.nationalrail.co.uk/stations/PAD/](https://www.nationalrail.co.uk/stations/PAD/)
with your station code. Check [wider disruption](https://www.nationalrail.co.uk/disruptions/) too.

In Python, `traintimes.sdk.station_url(board.location.crs)` builds the same
link without a network request, returning `None` without a three-letter code.

## traintimes SDK

Install `choo` into your Python environment and run `choo auth` first.
The SDK translates [Realtime Trains](https://realtimetrains.github.io/api-specification/)
boards and service details into Pydantic models. Use the service’s run date,
especially around midnight. If you supply a timezone-aware `datetime` to
`Service`, use the departure instant at the origin: Choo takes its British
calendar date. A plain `date` or naive `datetime` already specifies that date.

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
failures and unexpected responses. A failed lookup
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

## Release history

### 0.4.6 — 2027-01-02

- Show when each train reaches your destination in `choo`, such as `09:16 (HIB 10:04)`. `Location.arrivals_for()` gives Python users the same.
- List a loop train once, not once for every time it calls at your destination.

### 0.4.5 — 2027-01-02

- List each train’s UID in `choo`, with one `choo service` command below instead of one per train.

### 0.4.4 — 2027-01-02

- Ignore empty, malformed or legacy `CHOO_AUTH`/`RTT_AUTH` overrides so a saved login keeps working, with clear recovery advice when no token is usable or RTT denies access.
- Show scheduled arrival times in `choo` when the board already includes them, and otherwise print each train's dated `choo service` command.
- Show booked stop times in `choo service` for trains that aren't running yet, instead of “Not a passenger stop”.

### 0.4.3 — 2026-12-30

- Narrow terminals get stacked boards. Watch leads with your stop and supports HTML snapshots.

### 0.4.2 — 2026-12-30

- Watch supports JSON snapshots. Future reports no longer count as arrivals or departures.

### 0.4.1 — 2026-12-30

- Compact HTML journeys identify each train and your stop for Watch.

### 0.4.0 — 2026-12-30

- Follow a train with `choo watch`. Mixed-case aliases work and empty overrides no longer hide saved stations.

### 0.3.3 — 2026-12-30

- Try `choo demo` offline with clearly labelled fake trains.

### 0.3.2 — 2026-12-30

- Set up Realtime Trains on your first journey without rerunning the command.

### 0.3.1 — 2026-12-30

- Prioritise upcoming trains, show progress, passes and cancellation causes, and use UK service dates in Python.

### 0.3.0 — 2026-12-30

- Save journeys as HTML with station links. See reported coach counts. RTT requires a token.

### 0.2.7 — 2026-12-30

- Show overnight service dates and distinguish board notices from train cancellations.

### 0.2.6 — 2026-12-30

- Add offline examples and a shorter setup guide.

### 0.2.5 — 2026-12-30

- Identify buses, request stops, boarding restrictions, splits and joins.

### 0.2.4 — 2026-12-30

- Flag platform changes and link to station notices. Use UK local time.

### 0.2.3 — 2026-12-30

- Add `choo help` and keep SDK imports quiet.

### 0.2.2 — 2026-12-30

- Distinguish forecasts, missing reports and partial cancellations.

### 0.2.1 — 2026-12-30

- Refresh stations and protect cached data on failed updates.

### 0.2.0.post1 — 2026-12-29

- Publish the source archive alongside the wheel.

### 0.2.0 — 2026-12-29

- Support RTT tokens and search arrivals at the destination.

### 0.1.4 — 2026-04-01

- Clarify commute examples.

### 0.1.3 — 2026-03-31

- Add `choo choo board` and platform labels.

### 0.1.2 — 2026-03-31

- Explain invalid dates.

### 0.1.1 — 2026-03-30

- Include the Python SDK in the wheel.

### 0.1.0 — 2026-03-30

- Direct trains, boards, calling patterns and saved commutes.
