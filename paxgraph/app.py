import asyncio
from pathlib import Path
from typing import Literal

from pydantic_ai import Agent
from pydantic_ai_harness import Coder, SubAgent, SubAgents
from pydantic_ai_harness.sub_agents import TaskControl

from .backlog import Backlog
from .graph import Graph, Stage
from .worker import Workflow

Name = Literal["investigate", "design", "implement", "test", "review", "complete"]
Node = Stage[Name]
implementation = Graph[Name](
    initial="investigate",
    stages={
        "investigate": Node(
            instructions="Inspect the task and code. Skip design for trivial changes.",
            transitions=("design", "implement"),
        ),
        "design": Node(
            instructions="Record the plan in context. Revisit unknowns as needed.",
            transitions=("investigate", "implement"),
        ),
        "implement": Node(
            instructions="Make the changes and checkpoint relevant paths.",
            transitions=("design", "test"),
        ),
        "test": Node(
            instructions="Run checks and save evidence. Return to implementation on failure.",
            transitions=("implement", "review"),
        ),
        "review": Node(
            instructions="Review the diff and acceptance criteria. Fix defects or complete.",
            transitions=("implement", "complete"),
        ),
        "complete": Node(
            instructions="Report the changes, tests and remaining limitations."
        ),
    },
)


def build_worker(store: Backlog, coding=True, *, task_id: str | None = None):
    caps = [Workflow(implementation, store, "implementation/v1", task_id=task_id)]
    if coding:
        caps.append(Coder(working_dir=store.root, sub_agents=False))
    return Agent(
        name="implementer",
        capabilities=caps,
        instructions="Work on the assigned task only. Checkpoint progress for a fresh worker. "
        "If blocked, save the blocker and tell the planner. Never invent test results.",
    )


def build(root: Path, coding=True):
    store = Backlog(root)
    worker = build_worker(store, coding)
    delegates = SubAgents(
        agents=[SubAgent(worker, description="Implement one Backlog task by ID.")],
        task_control=TaskControl(forward_events=True),
    )
    planner = Agent(
        name="planner",
        capabilities=[delegates],
        instructions=(
            "Plan work in Backlog.md. Create tasks as requested. To start or resume, call "
            "delegate_task with implementer and the exact task ID in the prompt. "
            "Use one worker per task. Inspect checkpoints before reporting completion."
        ),
    )

    @planner.tool_plain(sequential=True)
    async def create_task(title: str, description: str) -> str:
        """Create a Backlog task and return its ID and details."""
        if title.startswith("-") or not title.strip():
            raise ValueError("Invalid title")
        return await asyncio.to_thread(
            store.cli, "create", title, "-d", description, "--plain"
        )

    @planner.tool_plain
    async def inspect_task(task_id: str) -> dict:
        """Get the task and its last durable workflow checkpoint."""
        info = await asyncio.to_thread(store.read, task_id.upper())
        last = store.latest(info)
        return {
            "title": info["title"],
            "status": info["status"],
            "checkpoint": last.model_dump() if last else None,
        }

    return planner, worker


planner, worker = build(Path.cwd())
