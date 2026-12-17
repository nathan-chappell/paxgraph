# Paxgraph

Pax agents follow a graph of stages and checkpoint progress in Backlog.md.

## Quick start

Requires Python 3.12+, uv, npm and Git (Linux, macOS or WSL).

```sh
uv sync --locked --extra pax
npm install --prefix .tools backlog.md@1.57.4
export PATH="$PWD/.venv/bin:$PWD/.tools/node_modules/.bin:$PATH"

cd /path/to/trusted/project
backlog init demo --defaults --agent-instructions none  # new projects only
pydantic-ai-pax --agent paxgraph.app:planner  # ask it to create a task

# Substitute your task ID and Pax model
paxgraph run researcher TASK-42 -m vllm@lab:qwen4
paxgraph status TASK-42
paxgraph resume TASK-42
```

Ctrl+C or Esc interrupts the turn. After `/exit`, `resume` restores the checkpoint in a fresh chat. For one JSON reply, add `--headless`.

## Orca

Put `paxgraph` and `backlog` on Orca's PATH. Launch in the active worktree.

```sh
term=$(orca terminal create --worktree active --focus --json \
  --command 'exec paxgraph run researcher TASK-42 -m vllm@lab:qwen4' \
  | jq -er '.result.terminal.handle')
orca terminal read --terminal "$term" --screen
```

Interrupt a running turn.

```sh
orca terminal send --terminal "$term" --interrupt
orca terminal read --terminal "$term" --screen
```

Wait for Pax's input prompt. Stop at shell or approval prompts.

```sh
orca terminal send --terminal "$term" --text "Check the control group first." --enter
```

## Optional tracing

Add `--extra mlflow` to `uv sync` and set `PAXGRAPH_MLFLOW=1`. Traces may include prompts and task data. The default experiment is `paxgraph` at `http://localhost:5000`.

[Agents](CATALOGUE.md) · [Models](CATALOGUE.md#model-connections-for-terminal-runs) · [Python workflows](WORKFLOWS.md) · [ACP](ACP.md)
