# What Choo uses from Realtime Trains

**Choo 0.2.5 · 30 December 2026.** Both the CLI and Python library use RTT NG
with a portal token. RTT [closed its public v1 API](https://github.com/realtimetrains/api-specification#api-transition).
If you used 0.1, unset old `CHOO_AUTH` and `RTT_AUTH` overrides and run
`choo auth`. A username/password pair still selects the old URL for
compatibility; Choo never falls back to it when NG fails.

## What changed for passengers?

- **Arriving at the right station.** Both APIs support route filters.
  [Choo 0.1.4](https://github.com/tomviner/choo/blob/v0.1.4/traintimes/sdk.py)
  asked for arrivals at the origin. For `choo HIB WAE --arrivals --at 11:00`,
  Choo now queries Waterloo East with High Brooms as the origin filter.
  That's a Choo fix, not a new RTT capability. NG accepts offset-aware
  times and time windows; this search is not an arrive-by guarantee.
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
- **Worth checking next:** the station board already supplies the service's
  origin date to Python. For trains crossing midnight, showing that date with
  the UID when needed could prevent a lookup for the wrong day. NG also
  defines a passenger vehicle count at a stop. Check coverage and reliability
  before promising train length; a count doesn't identify the right coach.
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
