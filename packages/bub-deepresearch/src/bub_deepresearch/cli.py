from __future__ import annotations

import asyncio
from pathlib import Path

import typer

from bub_deepresearch.orchestrator import DeepResearchService
from bub_deepresearch.settings import SettingsOverrides


def register_cli_commands(app: typer.Typer) -> None:
    deep_app = typer.Typer(help="Deep research workflow")
    kb_app = typer.Typer(help="Manage workspace knowledge base path")

    @deep_app.command("run")
    def run_command(
        ctx: typer.Context,
        query: str,
        mode: str | None = typer.Option(None, help="auto/local/web/hybrid"),
        depth: int | None = typer.Option(None, min=1),
        breadth: int | None = typer.Option(None, min=1),
        concurrency: int | None = typer.Option(None, min=1),
    ) -> None:
        workspace = _workspace_from_context(ctx)
        service = DeepResearchService(workspace)
        execution = asyncio.run(
            service.run(
                query,
                overrides=SettingsOverrides(
                    mode=mode,
                    depth=depth,
                    breadth=breadth,
                    concurrency=concurrency,
                ),
            )
        )
        typer.echo(execution.report)

    @kb_app.command("set")
    def kb_set_command(ctx: typer.Context, path: str) -> None:
        workspace = _workspace_from_context(ctx)
        service = DeepResearchService(workspace)
        config_path = service.set_kb_path(path)
        typer.echo(f"kb path saved: {path}")
        typer.echo(f"config: {config_path}")

    @kb_app.command("status")
    def kb_status_command(ctx: typer.Context) -> None:
        workspace = _workspace_from_context(ctx)
        service = DeepResearchService(workspace)
        status = service.kb_status()
        lines = [
            f"workspace: {status['workspace']}",
            f"kb_path: {status['kb_path']}",
            f"exists: {status['exists']}",
            f"is_dir: {status['is_dir']}",
            f"non_empty: {status['non_empty']}",
            f"file_count: {status['file_count']}",
            f"supported_file_count: {status['supported_file_count']}",
        ]
        typer.echo("\n".join(lines))

    deep_app.add_typer(kb_app, name="kb")
    app.add_typer(deep_app, name="deepresearch")


def _workspace_from_context(ctx: typer.Context) -> Path:
    framework = ctx.obj
    workspace = getattr(framework, "workspace", None)
    if workspace is None:
        return Path.cwd().resolve()
    return Path(workspace).resolve()
