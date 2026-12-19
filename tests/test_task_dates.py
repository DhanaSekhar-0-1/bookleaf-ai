from datetime import datetime
from unittest.mock import patch

import pytest

from workflows.intake_pipeline import _due_date


@pytest.mark.parametrize("instant,today,tomorrow", [
    ("2026-12-17T18:29:59+00:00", "2026-12-17", "2026-12-18"),
    ("2026-12-17T18:30:00+00:00", "2026-12-18", "2026-12-19"),
    ("2026-12-18T01:34:13+05:30", "2026-12-18", "2026-12-19"),
    ("2026-12-31T20:00:00+00:00", "2027-01-01", "2027-01-02"),
    ("2028-02-28T20:00:00+00:00", "2028-02-29", "2028-03-01"),
])
def test_airtable_ist_deadlines(instant, today, tomorrow):
    now = datetime.fromisoformat(instant)
    assert _due_date(0, now=now) == today + "T18:29:00Z"
    assert _due_date(now=now) == tomorrow + "T18:29:00Z"


def test_production_clock_uses_ist():
    with patch("workflows.intake_pipeline.datetime", wraps=datetime) as clock:
        instant = datetime.fromisoformat("2026-12-17T20:04:13+00:00")
        clock.now.side_effect = lambda tz: instant.astimezone(tz)
        assert _due_date(0) == "2026-12-18T18:29:00Z"
