# Workflows in Python

## Add a workflow to an agent

```python
from typing import Literal
from pydantic_ai import Agent
from paxgraph import Graph, MemoryStore, Stage, Workflow

Name = Literal["inspect", "revise", "done"]
Node = Stage[Name]
review = Graph[Name](
    initial="inspect",
    stages={
        "inspect": Node(
            instructions="Record findings in context. Revise if needed.",
            transitions=("revise", "done"),
        ),
        "revise": Node(
            instructions="Address the findings and return for inspection.",
            transitions=("inspect",),
        ),
        "done": Node(instructions="Report what changed and any limitations."),
    },
)

store = MemoryStore()
agent = Agent(capabilities=[Workflow(review, store, "review/v1", task_id="REVIEW-1")])
```

Pass a model when running the agent. Providing a task ID binds the workflow before inference. Omit it to give the agent an `open_task` tool. Task IDs are normalized to uppercase. A shared MemoryStore keeps state for the lifetime of the Python process. To save checkpoints in a Backlog.md project, substitute `Backlog(Path.cwd())` and an existing task ID. The Backlog adapter uses POSIX file locking.

The transition tool exposes only the current destinations to the model. The graph also validates the chosen edge in Python. A stage with no destinations hides the tool. A worker can still return early, so use the stored stage as the completion signal.

## Operating assumptions

A new run loads the last consistent snapshot. It does not replay the transcript or undo file edits. Check external effects before retrying interrupted work. Store paths to large artifacts and keep secrets out of comments. The checkpoint limit is 48 KB. Use a new workflow version for incompatible graph changes. Existing tasks then require migration.

Use one active worker per task. A brief directory lock and revision check protect local cooperating writers in the same checkout. They do not coordinate separate clones or external editors. Comment authors are labels, not authentication. A conflict stops the write. Inspect the history and restart from the task ID.

Workflow stage is independent of board status. A terminal node hides transition and asks for a final report. Other tools remain available. Stage instructions guide the worker and do not enforce approvals or guarantee completion. Background tasks rely on the running harness. There is no separate scheduler.
