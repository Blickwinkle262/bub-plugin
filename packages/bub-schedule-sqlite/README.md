# bub-schedule-sqlite

SQLite-backed scheduling plugin for the `bub` ecosystem.

## What It Provides

- Bub plugin entry point: `schedule-sqlite`
- Tools:
  - `schedule.add`
  - `schedule.list`
  - `schedule.remove`
  - `schedule.pause`
  - `schedule.resume`
  - `schedule.last`
  - `schedule.history`
- SQLite as the source of truth for schedules and run history
- APScheduler runtime projection for actual trigger execution

## Installation

```bash
uv pip install "git+https://github.com/Blickwinkle262/bub-plugin.git#subdirectory=packages/bub-schedule-sqlite"
```

For local editable development:

```bash
uv pip install -e /absolute/path/to/bub-plugin/packages/bub-schedule-sqlite
```

## Environment Variables

- `BUB_SCHEDULE_DB_PATH` (optional)
  - default: `<runtime_home>/jobs.sqlite3`
- `BUB_SCHEDULE_TIMEZONE` (optional)
  - default: `UTC`

## Runtime Behavior

- Scheduler starts when the channel starts.
- Active jobs are restored from SQLite on startup.
- Executions are written to `schedule_job_runs` and summarized on `schedule_jobs`.

## `schedule.add` timing modes

Only one timing mode can be provided:

- `after_seconds` (one-shot)
- `interval_seconds` (repeat)
- `cron` (crontab: `minute hour day month day_of_week`)
- `daily_at` (shortcut, `HH:MM`, converted to cron)

Examples:

```bash
,schedule.add after_seconds=30 message="stand up"
,schedule.add interval_seconds=300 message="drink water"
,schedule.add cron="0 9 * * *" timezone="Asia/Shanghai" message="daily standup"
,schedule.add daily_at="09:30" timezone="Asia/Shanghai" message="daily summary"
```
