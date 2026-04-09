from __future__ import annotations

import pytest
from pydantic import ValidationError

from bub_schedule_sqlite.models import ScheduleAddInput


def test_add_input_accepts_after_seconds_mode() -> None:
    payload = ScheduleAddInput(after_seconds=30, message="ping")
    assert payload.after_seconds == 30


def test_add_input_accepts_daily_at_mode() -> None:
    payload = ScheduleAddInput(daily_at="09:30", timezone="Asia/Shanghai", message="daily")
    assert payload.daily_at == "09:30"


def test_add_input_rejects_multiple_modes() -> None:
    with pytest.raises(ValidationError):
        ScheduleAddInput(after_seconds=30, interval_seconds=60, message="bad")


def test_add_input_rejects_invalid_daily_at_format() -> None:
    with pytest.raises(ValidationError):
        ScheduleAddInput(daily_at="9:30", message="bad")


def test_add_input_rejects_invalid_daily_at_value() -> None:
    with pytest.raises(ValidationError):
        ScheduleAddInput(daily_at="24:00", message="bad")

