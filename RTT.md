# Realtime Trains

Use a personal [portal token](https://api-portal.rtt.io/) with `choo auth`.
The CLI and Python SDK share the same [client](traintimes/ng.py).

- **Boards** query `/gb-nr/location`. Departures filter by destination;
  arrivals filter by origin. Times are local to Britain. `choo FROM TO`
  makes one more request, for arrivals at the destination, and matches trains
  by UID and start date. RTT's limits are per token, so `--json` skips it.
- **Calling patterns** query `/gb-nr/service` with the UID and start date
  at the origin. A null display type counts as a pass, not a passenger stop.
  RTT omits it before a train is running, so advertised calls come from the schedule.
  Use the date shown on the board for overnight trains.
- **Live data** distinguishes scheduled, forecast and recorded times.
  Missing reports are not on-time predictions. Arrival and departure
  cancellations can differ at the same stop. The SDK preserves both
  `arrival_cancel_reason_code` and `departure_cancel_reason_code`.
  Use `service.cancellation_reason(stop, arrivals=True)` for matching
  arrival text, or `arrivals=False` for departure text. Missing or conflicting
  explanations return `None`.
- **Watch** follows one service UID and origin date. Only recorded events advance
  progress; forecasts and the timetable never prove arrival.
- **Boarding** uses reported platforms, coach counts and call restrictions
  when supplied. Stop progress (`service_location`, JSON `serviceLocation`)
  maps RTT's location status from approaching the station to departing.
  Splits and joins are advertised, not live coach assignments.

See [the API specification](https://realtimetrains.github.io/api-specification/)
and [Choo's Python models](traintimes/models.py).
