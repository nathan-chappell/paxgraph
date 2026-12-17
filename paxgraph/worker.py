import asyncio
from collections.abc import Awaitable, Callable
from copy import deepcopy

from pydantic import JsonValue
from pydantic_ai import ModelRetry
from pydantic_ai.capabilities import Capability

from .graph import Graph
from .store import Conflict, Snapshot, Store
from .tracing import checkpoint_span, configure_tracing


class Workflow[Name: str](Capability):
    def __init__(
        self,
        graph: Graph[Name],
        store: Store,
        workflow: str,
        *,
        task_id: str | None = None,
    ):
        super().__init__(id="workflow")
        self.tracing = configure_tracing()
        self.graph = graph
        self.store = store
        self.workflow = workflow
        self.task_id = task_id.upper() if task_id is not None else None

    def bind_tools(
        self,
        cap: Capability,
        snapshot: Callable[[], Snapshot | None],
        checkpoint: Callable[[dict[str, JsonValue]], Awaitable[dict]],
    ) -> None:
        """Extend this run with tools that share its checkpoint and revision checks."""

    async def for_run(self, ctx):
        # A separate closure for each run, even when the Agent is shared.
        assigned = self.task_id

        class RunWorkflow(Capability):
            async def before_run(self, ctx):
                if assigned is not None:
                    await open_task(assigned)

        cap = RunWorkflow(id="workflow")
        graph, store = self.graph, self.store
        current: Snapshot | None = None
        brief = ""

        @cap.instructions(name="stage", on_change="append")
        def guidance() -> str:
            if current is None:
                return "Begin by calling open_task with the assigned task ID."
            state = current.state
            node = graph.stages[state.stage]
            return (
                f"{brief}\nCurrent snapshot: {current.model_dump_json()}\n"
                f"{node.instructions}\n"
                + (
                    f"Call transition when ready. Allowed destinations: {node.transitions}."
                    if node.transitions
                    else "Terminal stage. Report the result."
                )
            )

        async def unbound(ctx, definition):
            return definition if assigned is None and current is None else None

        async def bound(ctx, definition):
            return definition if current else None

        async def destinations(ctx, definition):
            if current is None:
                return None
            choices = graph.stages[current.state.stage].transitions
            if not choices:
                return None
            result = deepcopy(definition)
            result.parameters_json_schema["properties"]["stage"]["enum"] = list(choices)
            return result

        async def save(entry: Snapshot):
            nonlocal current
            try:
                with checkpoint_span(self.tracing, entry, current):
                    await asyncio.to_thread(store.save, current, entry)
            except Conflict:
                raise
            except ValueError as exc:
                raise ModelRetry(str(exc)) from exc
            current = entry
            return entry.state.model_dump()

        @cap.tool_plain(prepare=unbound, sequential=True)
        async def open_task(task_id: str) -> dict:
            """Start or recover the assigned task from its latest checkpoint."""
            nonlocal current, brief
            task = task_id.upper()
            if assigned is not None and task != assigned:
                raise ModelRetry(f"Worker is bound to {assigned}")
            if current:
                raise ModelRetry("Already bound to a task")
            brief, old = await asyncio.to_thread(store.load, task)
            if old:
                with checkpoint_span(self.tracing, old, resume=True):
                    if (
                        old.workflow != self.workflow
                        or old.state.stage not in graph.stages
                    ):
                        raise Conflict(
                            "Incompatible checkpoint. Check workflow version."
                        )
                    current = old
                    return old.state.model_dump()
            return await save(
                Snapshot(
                    task=task,
                    workflow=self.workflow,
                    action="start",
                    reason="Worker started",
                    state=graph.start(),
                )
            )

        @cap.tool_plain(prepare=destinations, sequential=True)
        async def transition(stage: str, reason: str) -> dict:
            """Move to a permitted destination and record why."""
            if not current or not reason.strip():
                raise ModelRetry("Open a task and supply a reason")
            try:
                state = graph.advance(current.state, stage)
            except ValueError as exc:
                raise ModelRetry(str(exc)) from exc
            return await save(
                Snapshot(
                    task=current.task,
                    workflow=self.workflow,
                    action="transition",
                    reason=reason,
                    state=state,
                )
            )

        @cap.tool_plain(prepare=bound, sequential=True)
        async def update_context(
            updates: dict[str, JsonValue], remove: list[str] | None = None
        ) -> dict:
            """Merge top-level keys, replacing nested values. Use remove to delete keys."""
            if not current:
                raise ModelRetry("Open a task first")
            try:
                state = graph.update(current.state, updates, tuple(remove or ()))
            except ValueError as exc:
                raise ModelRetry(str(exc)) from exc
            return await save(
                Snapshot(
                    task=current.task,
                    workflow=self.workflow,
                    action="update",
                    reason="Context checkpoint",
                    state=state,
                )
            )

        self.bind_tools(cap, lambda: current, update_context)
        return cap
