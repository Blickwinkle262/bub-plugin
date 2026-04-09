from __future__ import annotations

from pathlib import Path


async def run_scheduled_job(job_id: str, message: str, session_id: str, workspace: str | None = None) -> str:
    from bub import BubFramework
    from bub.channels.message import ChannelMessage

    framework = BubFramework()
    framework.load_hooks()
    if workspace:
        framework.workspace = Path(workspace).resolve()

    if ":" in session_id:
        channel, chat_id = session_id.split(":", 1)
    else:
        channel = "schedule"
        chat_id = "default"

    payload = ChannelMessage(
        content=message,
        session_id=session_id,
        channel=channel,
        chat_id=chat_id,
        context={"job_id": job_id},
    )
    result = await framework.process_inbound(payload)
    return result.model_output
