from __future__ import annotations

import os

from bub import hookimpl
from bub.builtin.settings import AgentSettings
from bub.channels import Channel
from bub.types import Envelope, MessageHandler, State

from bub_schedule_sqlite.channel import ScheduleSQLiteChannel
from bub_schedule_sqlite.scheduler import ScheduleRuntime
from bub_schedule_sqlite.store import ScheduleStore


def _default_db_path() -> str:
    explicit = os.getenv("BUB_SCHEDULE_DB_PATH", "").strip()
    if explicit:
        return explicit
    return str(AgentSettings().home / "jobs.sqlite3")


def _default_timezone() -> str:
    value = os.getenv("BUB_SCHEDULE_TIMEZONE", "").strip()
    if value:
        return value
    return "UTC"


class ScheduleSQLiteImpl:
    def __init__(self) -> None:
        from bub_schedule_sqlite import tools  # noqa: F401

        self.store = ScheduleStore(_default_db_path())
        self.runtime = ScheduleRuntime(self.store, default_timezone=_default_timezone())

    @hookimpl
    def load_state(self, message: Envelope, session_id: str) -> State:
        return {
            "schedule_runtime": self.runtime,
            "schedule_store": self.store,
        }

    @hookimpl
    def provide_channels(self, message_handler: MessageHandler) -> list[Channel]:
        return [ScheduleSQLiteChannel(self.runtime)]


main = ScheduleSQLiteImpl()

