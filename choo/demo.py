"""Synthetic journey for the explicit, offline demo command only."""

from traintimes.models import LocationResponse


WARNING = "FAKE DATA — NOT FOR TRAVEL"


def sample_journey() -> LocationResponse:
    """A fixed example, with no station codes or usable train IDs."""
    departures = [
        {
            "gbttBookedDeparture": "0810",
            "realtimeDeparture": "0810",
            "realtimeGbttDepartureLateness": 0,
            "platform": "2",
            "platformConfirmed": True,
            "numberOfVehicles": 8,
        },
        {
            "gbttBookedDeparture": "0820",
            "realtimeDeparture": "0827",
            "realtimeGbttDepartureLateness": 7,
            "platform": "4",
            "platformConfirmed": True,
            "platformChanged": True,
        },
        {
            "gbttBookedDeparture": "0835",
            "departureCancelled": True,
            "reasons": [{"type": "CANCEL", "shortText": "Sheep on the line"}],
        },
    ]
    return LocationResponse.model_validate(
        {
            "location": {"name": "Clockwork Quay"},
            "filter": {"to": {"name": "Moonbeam Bay"}},
            "services": [
                {
                    "serviceUid": f"FAKE-{i}",
                    "runDate": "2000-01-01",
                    "atocName": "Fictional Rail",
                    "atocCode": "DEMO",
                    "serviceType": "train",
                    "isPassenger": True,
                    "locationDetail": {"tiploc": "DEMO", **departure},
                    "destination": [
                        {"tiploc": "DEMOEND", "description": "Moonbeam Bay"}
                    ],
                }
                for i, departure in enumerate(departures, 1)
            ],
        }
    )
