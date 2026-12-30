import datetime
import os

import pytest

from choo.config import get_auth
from traintimes.sdk import Location, Service


@pytest.mark.skipif(
    os.getenv("CHOO_LIVE") != "1" or not isinstance(get_auth(), str),
    reason="Set CHOO_LIVE=1 with a portal token for two live lookups",
)
def test_live_board_and_calling_pattern():
    when = datetime.datetime.combine(
        datetime.date.today() + datetime.timedelta(days=1), datetime.time(9)
    )
    board = Location("PAD", when=when).get()
    assert board.location.crs == "PAD"
    assert board.services
    train = board.services[0]
    details = Service(train.service_uid, train.run_date).get()
    assert details.service_uid == train.service_uid
    assert any(stop.crs == "PAD" for stop in details.locations)
