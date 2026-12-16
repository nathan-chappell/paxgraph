# Paxgraph

Give a Pydantic AI agent a graph of stages. Each stage supplies instructions and a tuple of allowed destinations. The agent chooses when to move, updates JSON context and can resume work from the latest checkpoint.

Requires Python 3.12+. Install the capability with `uv add /path/to/paxgraph` in your project. To use the bundled Pax terminal, agent launcher and ACP adapter, install the `pax` extra with `uv add '/path/to/paxgraph[pax]'` or follow the local development setup below.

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

## Agents and graph builder

The [catalogue](CATALOGUE.md) includes a planner, implementer, debugger, reviewer, experimenter, researcher and graph builder. The builder tests paths and publishes versioned JSON definitions. The planner can run a new graph on a separate Backlog task in the same session.

```sh
uv run python -m paxgraph
uv run python -m paxgraph graph_builder --mermaid
uv run pydantic-ai-pax --agent paxgraph.app:graph_builder
```

For optional integrations, see [Agent Client Protocol](ACP.md) and [Luna and the experimental Orca wrapper](LUNA.md). The Orca integration requires a separate patch and is independent of the core library.

## Run locally

Use a trusted checkout. The worker has Coder file and shell tools, and the planner writes Backlog tasks through the local CLI. This example does not provision a sandbox. Use a disposable repository for a first run.

With uv, Git and npm installed, unpack the archive and run from its paxgraph directory.

```sh
uv sync --locked
npm install --prefix .tools backlog.md@1.57.4
export PATH="$PWD/.tools/node_modules/.bin:$PATH"
uv run pytest -q
uv run pax --agent smoke:planner -p "Check tools"
```

The smoke command should print "Planner tools loaded." Tests use scripted models and temporary Git repositories. The integration tests skip if backlog is missing.

To try a live model in this directory, initialize a local project once.

```sh
git init
backlog init demo --defaults --agent-instructions none
uv run pax --agent paxgraph.app:planner
```

Select a configured model in Pax or add `-m provider:model`. For an existing Backlog project, run from that project root with this package on PYTHONPATH and the dependency environment active. Skip git and backlog initialization. The root is captured at import time.

Try asking the planner to create a task to implement and test a small slugify function, then start the task and inspect its checkpoint. To resume, ask it to delegate the same ID to a fresh implementer. To chat directly with the worker, use `uv run pax --agent paxgraph.app:worker` and give it the task ID.

## Where to change things

- `paxgraph/graph.py` defines Stage, Graph and GraphState over the same stage-name type. Invalid initial stages, duplicate edges and missing destinations fail validation. A terminal stage has no edges.
- `paxgraph/app.py` assembles the planner and workers from the profiles in `paxgraph/catalogue.py`. Use delegate_task for built-in workers and run_graph for published graphs. Creating a task alone does not dispatch it.
- `paxgraph/worker.py` creates a capability per run. open_task binds one task, then disappears. transition offers the current destinations as an enum and checks the chosen edge again in Python. update_context merges top-level JSON keys. Nested values are replaced, null is a value, and remove deletes keys. Guidance changes on the next model request.
- `paxgraph/backlog.py` reads task-view JSON and appends a paxgraph/v1 comment by @paxgraph on start, update and transition. Each record includes workflow version, task, action, reason, revision, stage and full context. Inspect with `backlog task view TASK-1 --json`.

## Operating assumptions

A new run loads the last consistent snapshot. It does not replay the transcript or undo file edits. Check external effects before retrying interrupted work. Store paths to large artifacts and keep secrets out of comments. The checkpoint limit is 48 KB. Use a new workflow version for incompatible graph changes. Existing tasks then require migration.

Use one active worker per task. A brief directory lock and revision check protect local cooperating writers in the same checkout. They do not coordinate separate clones or external editors. Comment authors are labels, not authentication. A conflict stops the write. Inspect the history and restart from the task ID.

Workflow stage is independent of board status. A terminal node hides transition and asks for a final report. Other tools remain available. Stage instructions guide the worker and do not enforce approvals or guarantee completion. Background tasks rely on the running harness. There is no separate scheduler.

## Launch a Backlog task from a bot

Use this one-shot command wherever the supervisor can run a process. Install the dependencies on the worker host first. Pass the absolute path of the project checkout as `--root`. The loader starts in the Paxgraph directory and runs Pax inside that checkout.

```sh
export PATH="/opt/paxgraph/.tools/node_modules/.bin:$PATH"
uv run --locked --directory /opt/paxgraph python -m paxgraph.bot TASK-42 \
  --root /work/my-project --model openai-codex:gpt-6-luna \
  --request-limit 40 --prompt "Run the smallest relevant test suite first."
```

Replace the example paths and choose a model available to the worker. For a ChatGPT subscription, run `uv run pax --login openai-codex` once from Paxgraph in an interactive terminal as the same OS user. On hosts without a usable keyring Pax may save login credentials in a private plaintext file. For an OpenAI-compatible endpoint use `--model openai-chat:YOUR_MODEL` with the appropriate `OPENAI_BASE_URL` and `OPENAI_API_KEY` environment variables.

The launcher verifies the ID and checkpoint history and then replaces itself with Pax. The worker opens or resumes the task before the first model call. The model never chooses the task ID in this mode. This binds workflow operations only. Use a trusted workspace because Coder can still access files and run shell commands.

Pax writes a single JSON object with an `output` field to stdout by default. Use `--output-format text` for plain output. A zero exit means the model answered. Check the latest stage, outcome and evidence before accepting completion. Starting the command again restores that task's last checkpoint in a fresh conversation.
