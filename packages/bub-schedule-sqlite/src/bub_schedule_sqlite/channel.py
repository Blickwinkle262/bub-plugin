from __future__ import annotations

import asyncio

from bub.channels import Channel

from bub_schedule_sqlite.scheduler import ScheduleRuntime


class ScheduleSQLiteChannel(Channel):
    name = "schedule"

    def __init__(self, runtime: ScheduleRuntime) -> None:
        self.runtime = runtime

    async def start(self, stop_event: asyncio.Event) -> None:
        self.runtime.start()

    async def stop(self) -> None:
        self.runtime.shutdown()
