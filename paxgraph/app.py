"""Pax entry points and planner delegation for a local project."""

import asyncio
from pathlib import Path

from pydantic_ai import Agent, ModelRetry, RunContext
from pydantic_ai.capabilities import Capability
from pydantic_ai_harness import Coder, SubAgent, SubAgents
from pydantic_ai_harness.sub_agents import TaskControl

from .backlog import Backlog
from .capabilities import (
    GraphBuilder,
    compare_pairs,
    evidence,
    graph_reader,
    review_diff,
)
from .catalogue import CATALOGUE, implementation, resolve, worker_for
from .library import Library
from .worker import Workflow

__all__ = [
    "build",
    "build_worker",
    "debugger",
    "experimenter",
    "graph_builder",
    "implementation",
    "implementer",
    "planner",
    "researcher",
    "reviewer",
    "worker",
]


def build_worker(
    store: Backlog,
    coding=True,
    *,
    task_id: str | None = None,
    worker: str | None = None,
):
    name, profile = resolve(store, worker, task_id)
    workflow = GraphBuilder if profile.capability == "builder" else Workflow
    caps = [workflow(profile.graph, store, profile.workflow, task_id=task_id)]
    instructions = [
        profile.description,
        (
            "Work on the assigned task only. Checkpoint evidence and blockers for a fresh worker. "
            "Never invent results. Use the latest stage guidance. Report terminal outcomes accurately."
        ),
    ]
    match profile.capability:
        case "builder":
            library = Library(store.root)
            caps.append(graph_reader(library))
            instructions.append(
                "Published graphs supply guidance and workflow tools only. Never promise shell access or automatic approval. Draft, tested paths and published ID are checkpointed automatically. Follow the design stages with transition, ending at ready only after publication. To revise a published graph, inspect it and create a new draft."
            )
        case "coding" if coding:
            caps.append(Coder(working_dir=store.root, sub_agents=False))
        case "review" if coding:
            caps.append(review_diff(store))
        case "coding" | "review":
            instructions.append(
                "No code or workspace tools are enabled. Ask for the missing evidence if needed."
            )
        case "statistics":
            caps.append(Capability(id="statistics", tools=[compare_pairs]))
        case "evidence":
            caps.append(evidence(store))
    return Agent(name=name, capabilities=caps, instructions=" ".join(instructions))


def _team(root: Path, coding: bool):
    store = Backlog(root)
    workers = {key: build_worker(store, coding, worker=key) for key in CATALOGUE}
    delegates = SubAgents(
        agents=[
            SubAgent(agent, description=CATALOGUE[key].description)
            for key, agent in workers.items()
        ],
        task_control=TaskControl(forward_events=True),
    )
    planner = Agent(
        name="planner",
        capabilities=[delegates, graph_reader(Library(root))],
        instructions=(
            "Plan work in Backlog.md. Create tasks as requested. Inspect before resuming. "
            "For a standard worker use delegate_task with the matching agent name and exact task ID. "
            "Use graph_builder to design a graph on its own task, then run_graph with its published "
            "ID on a separate task. Use one worker per task. Check the latest checkpoint and "
            "distinguish terminal outcomes, including unresolved ones, from success."
        ),
    )

    @planner.tool(sequential=True)
    async def run_graph(ctx: RunContext, task_id: str, workflow: str) -> dict:
        """Start or resume a separate Backlog task using a published name@digest. No shell tools."""
        try:
            if "@" not in workflow:
                raise ValueError("Use delegate_task for built-in workers")
            agent = await asyncio.to_thread(
                build_worker, store, False, task_id=task_id, worker=workflow
            )
        except (ValueError, OSError) as exc:
            raise ModelRetry(str(exc)) from exc
        result = await agent.run(
            f"Work on {task_id}.",
            model=ctx.model,
            usage=ctx.usage,
            usage_limits=ctx.usage_limits,
        )
        return {"report": result.output, "task": await inspect_task(task_id)}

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
            "resume_with": worker_for(last.workflow) if last else None,
        }

    return planner, workers


def build(root: Path, coding=True):
    planner, agents = _team(root, coding)
    return planner, agents["implementer"]


planner, _agents = _team(Path.cwd(), True)
worker = implementer = _agents["implementer"]
graph_builder = _agents["graph_builder"]
reviewer = _agents["reviewer"]
debugger = _agents["debugger"]
researcher = _agents["researcher"]
experimenter = _agents["experimenter"]
