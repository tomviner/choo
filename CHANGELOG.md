# Changelog

Passenger and Python API changes, newest first. [Open issues](https://github.com/tomviner/choo/issues) track work still under discussion.

## Unreleased

- See the reported coach count beside a confirmed departure platform when available. The SDK and JSON include passenger vehicle counts per stop.

## 0.2.7 — 2026-12-30

- Boards show which start date to use with `choo service` for overnight trains and journeys on other days.
- Spot times that cross midnight, including delays. The SDK and JSON now include UK dates alongside scheduled and live call times.
- Tell board-wide delay and cancellation reasons apart from the status of your train.

## 0.2.6 — 2026-12-30

- Start with offline examples, then follow the setup steps for a live board or a direct journey. The CLI explains where to get a token when none is configured.

## 0.2.5 — 2026-12-30

- See whether you're boarding a train, a replacement bus or a scheduled bus. Boards mark non-passenger services and show advertised destinations (origins for arrivals).
- Check for request stops, boarding restrictions and advertised splits or joins in `choo service`. These notices don't identify individual coaches.
- Recognise valid empty boards even when RTT omits the services list. A failed lookup is still an error, not “no trains”.
- The SDK and JSON now expose transport mode, request stops, call restrictions and public joins or splits. Legacy lookup failures raise `ResponseError`.

## 0.2.4 — 2026-12-30

- Distinguish changed and unconfirmed platforms. Keep disruption warnings when switching to tomorrow's trains. Station names link to National Rail notices in supported terminals.
- Use British local time across clock changes. Handle lowercase station codes and journey options before the route.

## 0.2.3 — 2026-12-30

- Run `choo help` for offline journey examples. Invalid train counts and service IDs are caught before a lookup.
- Importing the Python library no longer configures your application's logging.

## 0.2.2 — 2026-12-30

- Distinguish scheduled, forecast, actual and missing times. Show partial cancellations, disruption reasons and limited live data. Treat empty RTT windows as empty boards.
- Source releases use POSIX pax archives.

## 0.2.1 — 2026-12-30

- Refresh the offline list to 2,610 stations. A bad download no longer replaces a working list.

## 0.2.0.post1 — 2026-12-29

- Publish both wheel and source archive. Same code and station data as 0.2.0.

## 0.2.0 — 2026-12-29

- Switch to Realtime Trains portal tokens. The CLI and SDK share the saved token.
- Search arrivals at the destination rather than the origin. Fix station name and commute alias handling.

## 0.1.4 — 2026-04-01

- Clarify the commute shortcuts and use full station names in examples.

## 0.1.3 — 2026-03-31

- Add `choo choo board`, full station names and platform labels.

## 0.1.2 — 2026-03-31

- Explain invalid `--on` dates instead of showing a traceback.

## 0.1.1 — 2026-03-30

- Include the `traintimes` library in the wheel so the installed CLI can import it.

## 0.1.0 — 2026-03-30

- First Choo release on PyPI: direct trains, departure boards, calling patterns and saved commutes. Use `choo` to go to work and `choo choo` to come home.
