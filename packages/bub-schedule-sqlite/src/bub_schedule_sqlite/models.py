from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

TriggerType = Literal["date", "interval", "cron"]
JobStatus = Literal["active", "paused", "completed", "cancelled", "error"]
RunStatus = Literal["success", "failed", "timeout", "cancelled", "missed"]


@dataclass(frozen=True)
class ScheduleJob:
    id: str
    session_id: str
    message: str
    workspace: str | None
    trigger_type: TriggerType
    trigger_payload: dict[str, Any]
    timezone: str
    status: JobStatus
    next_run_time: datetime | None
    coalesce: bool
    max_instances: int
    misfire_grace_seconds: int | None
    created_at: datetime
    updated_at: datetime
    last_run_at: datetime | None
    last_status: RunStatus | None
    last_output: str | None
    last_error: str | None
    run_count: int
    success_count: int
    fail_count: int


@dataclass(frozen=True)
class ScheduleRun:
    run_id: str
    job_id: str
    scheduled_at: datetime | None
    started_at: datetime
    finished_at: datetime | None
    status: RunStatus
    output: str | None
    error: str | None
    duration_ms: int | None
    trace_id: str | None


class ScheduleAddInput(BaseModel):
    after_seconds: int | None = Field(
        None,
        ge=1,
        description="If set, schedule to run once after this many seconds",
    )
    interval_seconds: int | None = Field(
        None,
        ge=1,
        description="If set, run repeatedly at this interval",
    )
    cron: str | None = Field(
        None,
        description="crontab expression: minute hour day month day_of_week",
    )
    daily_at: str | None = Field(
        None,
        description="Daily shortcut in HH:MM format; converted to cron",
    )
    timezone: str | None = Field(
        None,
        description="IANA timezone, for example Asia/Shanghai or UTC",
    )
    message: str = Field(
        ...,
        min_length=1,
        description="Reminder message to send",
    )

    @model_validator(mode="after")
    def validate_mode(self) -> ScheduleAddInput:
        options = [
            self.after_seconds is not None,
            self.interval_seconds is not None,
            self.cron is not None,
            self.daily_at is not None,
        ]
        if sum(options) != 1:
            raise ValueError("exactly one timing mode is required")
        if self.daily_at is not None and not re.fullmatch(r"\d{2}:\d{2}", self.daily_at):
            raise ValueError("daily_at must be HH:MM")
        if self.daily_at is not None:
            hour, minute = self.daily_at.split(":", 1)
            if int(hour) > 23 or int(minute) > 59:
                raise ValueError("daily_at must be a valid time")
        return self


class ScheduleHistoryInput(BaseModel):
    job_id: str = Field(..., min_length=1)
    limit: int = Field(20, ge=1, le=200)

