# Changelog

## Unreleased

## 0.4.6 — 2027-01-02

- Show when each train reaches your destination in `choo`, such as `09:16 (HIB 10:04)`. `Location.arrivals_for()` gives Python users the same.
- List a loop train once, not once for every time it calls at your destination.

## 0.4.5 — 2027-01-02

- List each train’s UID in `choo`, with one `choo service` command below instead of one per train.

## 0.4.4 — 2027-01-02

- Ignore empty, malformed or legacy `CHOO_AUTH`/`RTT_AUTH` overrides so a saved login keeps working, with clear recovery advice when no token is usable or RTT denies access.
- Show scheduled arrival times in `choo` when the board already includes them, and otherwise print each train's dated `choo service` command.
- Show booked stop times in `choo service` for trains that aren't running yet, instead of “Not a passenger stop”.

## 0.4.3 — 2026-12-30

- Narrow terminals get stacked boards. Watch leads with your stop and supports HTML snapshots.

## 0.4.2 — 2026-12-30

- Watch supports JSON snapshots. Future reports no longer count as arrivals or departures.

## 0.4.1 — 2026-12-30

- Compact HTML journeys identify each train and your stop for Watch.

## 0.4.0 — 2026-12-30

- Follow a train with `choo watch`. Mixed-case aliases work and empty overrides no longer hide saved stations.

## 0.3.3 — 2026-12-30

- Try `choo demo` offline with clearly labelled fake trains.

## 0.3.2 — 2026-12-30

- Set up Realtime Trains on your first journey without rerunning the command.

## 0.3.1 — 2026-12-30

- Prioritise upcoming trains, show progress, passes and cancellation causes, and use UK service dates in Python.

## 0.3.0 — 2026-12-30

- Save journeys as HTML with station links. See reported coach counts. RTT requires a token.

## 0.2.7 — 2026-12-30

- Show overnight service dates and distinguish board notices from train cancellations.

## 0.2.6 — 2026-12-30

- Add offline examples and a shorter setup guide.

## 0.2.5 — 2026-12-30

- Identify buses, request stops, boarding restrictions, splits and joins.

## 0.2.4 — 2026-12-30

- Flag platform changes and link to station notices. Use UK local time.

## 0.2.3 — 2026-12-30

- Add `choo help` and keep SDK imports quiet.

## 0.2.2 — 2026-12-30

- Distinguish forecasts, missing reports and partial cancellations.

## 0.2.1 — 2026-12-30

- Refresh stations and protect cached data on failed updates.

## 0.2.0.post1 — 2026-12-29

- Publish the source archive alongside the wheel.

## 0.2.0 — 2026-12-29

- Support RTT tokens and search arrivals at the destination.

## 0.1.4 — 2026-04-01

- Clarify commute examples.

## 0.1.3 — 2026-03-31

- Add `choo choo board` and platform labels.

## 0.1.2 — 2026-03-31

- Explain invalid dates.

## 0.1.1 — 2026-03-30

- Include the Python SDK in the wheel.

## 0.1.0 — 2026-03-30

- Direct trains, boards, calling patterns and saved commutes.
