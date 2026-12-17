# Paxgraph

Give a Pydantic AI agent a graph of stages. The agent chooses a permitted transition, updates JSON context and checkpoints progress in Backlog.md. A fresh worker can resume from the task ID.

## Run the planner

From this checkout, use Python 3.12+, uv, npm and Git on Linux, macOS or WSL. Use a trusted project because coding agents can run shell commands.

```sh
uv sync --locked --extra pax
npm install --prefix .tools backlog.md@1.57.4
export PATH="$PWD/.tools/node_modules/.bin:$PWD/.venv/bin:$PATH"

cd /path/to/your/project
backlog init demo --defaults --agent-instructions none  # skip for an existing Backlog
pydantic-ai-pax --agent paxgraph.app:planner
```

Select a model in Pax or pass `-m provider:model`. Try asking the planner to create a task and delegate it to `graph_builder` to design a review workflow with a revision loop.

## MLflow tracing

Tracing is off by default. From the Paxgraph checkout, install the tracing client and enable it for this shell.

```sh
uv sync --locked --extra pax --extra mlflow
export PAXGRAPH_MLFLOW=1
```

Start the planner or worker with a running MLflow server. Traces go to the `paxgraph` experiment at `http://localhost:5000`. Override with `MLFLOW_TRACKING_URI` and `MLFLOW_EXPERIMENT_NAME`. Traces can include prompts, tool inputs and outputs, and task context.

[Agents and bots](CATALOGUE.md) · [Python workflows](WORKFLOWS.md) · [ACP](ACP.md)
