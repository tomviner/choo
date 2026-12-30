# What Choo uses from Realtime Trains

The CLI and Python library use a Realtime Trains portal token for both
boards and service details. Run `choo auth` to verify and save it.
RTT [closed its public v1 API](https://github.com/realtimetrains/api-specification#api-transition).
Choo never falls back to v1 if a live lookup fails.

## What does the board tell me?

- **When will I arrive?** `choo HIB WAE --arrivals --at 11:00` searches
  arrivals at London Waterloo East from High Brooms around 11:00.
  It does not guarantee arrival by 11:00.
- **Can I trust the board?** Both APIs have live times, missing reports,
  platform information and cancellations. NG separates the timetable, forecast
  and recorded event and reports feed health. Choo suppresses unreliable
  predictions during degraded service but retains recorded times. It compares
  a confirmed platform with the plan rather than relying on v1's change flag.
- **Is my part of the journey cancelled?** v1 supplied cancellation text.
  NG has structured reasons for delays as well as cancellations and separate
  arrival and departure cancellation flags. Choo can show that a train
  terminates early without labelling its whole journey cancelled.
- **Can I board?** v1 already distinguished buses and passenger services.
  NG lets Choo distinguish replacement from scheduled buses, respect updated
  boarding restrictions and flag request stops. The service view shows
  advertised joins and splits, not live carriage assignments.

## What's used, and what isn't?

[The adapter](traintimes/ng.py) exchanges a refresh token at
`/api/get_access_token`, then calls `/gb-nr/location` for boards or
`/gb-nr/service` for a train by identity and origin date. It handles
rate limits using `Retry-After`. [The SDK](traintimes/sdk.py) keeps the
same public classes. Its `.uri` property describes v1, not the NG request.

- **Not a field-for-field port.** Don't rely on v1 fields such as
  `countdown_minutes`, `planned_cancel` or `performance_monitored` being
  populated by NG. Use the stop's live times and cancellation flags.
- **Which run?** The board uses the service's origin date (NG `departureDate`,
  Python `run_date`, JSON `runDate`) for its `choo service --on` hint. A stop
  after midnight may belong to a train that started the previous day.
  Choo keeps each scheduled and live UK call date separately from that
  origin date. It doesn't estimate dates from legacy HHMM strings.
- **How long is the train?** NG can report `locationMetadata.numberOfVehicles`
  at a stop. Counts were present for 86 of 102 trains on a sample Clapham
  Junction board. A matching service lookup agreed there, but this is not a
  physical check. Missing counts stay unknown. See [#23](https://github.com/tomviner/choo/issues/23).
- **Not requested:** generic cross-network queries, reference stop lists
  (station matching works offline), detailed mode, allocations and Know Your
  Train facilities. Some require additional entitlements. Choo doesn't
  inspect `/api/info` or cache temporary access tokens between lookups.
- **Not station-wide alerts.** A working train feed doesn't establish that
  a station is open. See [the station notice gap](https://github.com/tomviner/choo/issues/20).

Compared with RTT's archived [v1 boards](https://www.realtimetrains.co.uk/about/developer/pull/docs/locationlist/)
and [v1 services](https://www.realtimetrains.co.uk/about/developer/pull/docs/serviceinfo/),
the [NG specification reviewed](https://github.com/realtimetrains/api-specification/blob/02de97a9235630c9a35cbc36e92caa0acef3434c/specification/main.yml)
and [Choo's response models](traintimes/models.py). This is a comparison of
contracts and code, not a live test of the retired service.
