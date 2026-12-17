"""Pax owns the terminal, the conversation and turn cancellation."""

import os
from collections.abc import Iterator
from contextvars import ContextVar

from pydantic_ai.usage import UsageLimits
from pydantic_ai_pax import chat
from pydantic_ai_pax.config import PluginSettings, resolve_settings
from pydantic_ai_pax.config.project_settings import load_project_settings
from pydantic_ai_pax.config.settings_store import SettingsStore
from pydantic_ai_pax.plugins import NoSettings, Plugin, SessionStart

from .app import build_worker
from .backlog import Backlog

# Copies of the launch context share a single consumable message, even on /reload.
_first: ContextVar[Iterator[str]] = ContextVar("paxgraph_first")


class StartTask(Plugin[NoSettings, None]):
    async def on_session_start(self, event: SessionStart) -> None:
        if prompt := next(_first.get(iter(())), None):
            self.host.send_input(prompt)


async def run_task(backlog: Backlog, args, *, headless: bool) -> int:
    agent = build_worker(
        backlog, coding=not args.no_coding, worker=args.worker, task_id=args.task_id
    )
    prompt = f"Work on the assigned Backlog task {args.task_id}. Continue from its checkpoint. {args.prompt}".rstrip()
    store = SettingsStore()
    project = load_project_settings(backlog.root, store=store)

    def settings_for(project):
        overrides = store.overrides() | project.overrides
        if model := args.model or os.getenv("PAX_MODEL") or os.getenv("CLAI_MODEL"):
            overrides["model"] = model
        if args.request_limit is not None:
            overrides["run.request_limit"] = args.request_limit
        overrides.update({"run.code_mode": False, "run.speculative_code_mode": False})
        return resolve_settings(overrides, stored=True)

    settings = settings_for(project)
    if headless:
        from pydantic_ai_pax.cli.headless import run_headless

        return await run_headless(
            agent=agent,
            text=prompt,
            output_format=args.output_format or "json",
            settings=settings,
            store=store,
            project=project,
            agent_folder=backlog.root,
        )

    startup = PluginSettings(id="paxgraph_start", factory="paxgraph.terminal:StartTask")
    token = _first.set(iter([prompt]))
    try:
        await chat(
            agent,
            deps=None,
            settings=settings,
            settings_for=settings_for,
            store=store,
            project=project,
            agent_folder=backlog.root,
            usage_limits=UsageLimits(request_limit=settings.request_limit),
            builtin_plugins=(startup,),
            only_plugins=frozenset({startup.id}),
            launch_plugins=(startup.id,),
        )
    finally:
        _first.reset(token)
    return 0
