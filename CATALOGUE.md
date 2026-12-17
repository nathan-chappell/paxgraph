# The Paxgraph catalogue

Start with the planner when several specialists need to work together. Give each specialist its own Backlog task. The first checkpoint pins a task to one workflow version. A separate review task can refer to an implementation task, for example.

| Agent | Decisions in the graph | Extra tools |
| --- | --- | --- |
| `planner` | Select a worker, inspect its checkpoint, delegate a new task or resume one | Create and inspect tasks, delegate, list and inspect graphs, run a published graph |
| `implementer` | Investigate → optionally design → implement → test → review. Failed tests and rejected reviews go back to implementation. | Coder when enabled |
| `debugger` | Reproduce → isolate → probe → repair → verify. A rejected hypothesis loops back. A missing reproducer can end at `needs_input`. | Coder when enabled |
| `reviewer` | Scope → inspect → challenge the findings. Report changes requested, clear or insufficient evidence. | Read the first 24 KB of tracked changes against HEAD when enabled. No shell or edit tool. |
| `experimenter` | Freeze a prediction and protocol → measure → compare → challenge confounders. Repeat or report a conclusion or inconclusive result. | `compare_pairs` reports median change, range and directional counts for supplied paired observations |
| `researcher` | Frame rival explanations → collect evidence → synthesize → argue for the alternative. Return to evidence or identify gaps. | `read_evidence` reads related Backlog briefs and criteria. No web access. |
| `graph_builder` | Scope → draft → exercise → publish → ready. Invalid or unsatisfactory paths go back to drafting. | Inspect graphs, validate drafts, trace paths, publish local JSON |

Each worker has a Workflow capability. Stage names and transitions are data. The agent chooses the next legal destination and supplies the reason. Instructions explain the meaning of each edge. A terminal stage describes an outcome, which can include a blocker. Inspect evidence before accepting the result.

## Inspect without a model

From a Paxgraph checkout, run these commands after `uv sync --locked`.

```sh
uv run python -m paxgraph
uv run python -m paxgraph debugger
uv run python -m paxgraph graph_builder --mermaid
uv run python -m paxgraph --root /work/my-project
```

The first command lists the workers. Pass a worker name or a published ID for the JSON definition. Add `--mermaid` for diagram source.

## Ask the planner to build a graph

Use a trusted project with Backlog initialized, the Pax extra installed and the Backlog CLI on PATH. Start Pax from the project root.

```sh
pydantic-ai-pax --agent paxgraph.app:planner
```

Try this request.

> Create a design task and delegate it to graph_builder. Design a release decision graph. Start with the supplied test evidence. A failed test means hold. Missing evidence means request it and reassess once, then defer. Passing tests go to a risk review that can recommend shipping or holding. Trace both decisions and the missing evidence path. Publish the graph locally and tell me its ID. Do not deploy anything.

Then try a separate task.

> Create another task with 98 tests passing, two failing, and no known workaround. Use run_graph with the published ID on that task. Report the final stage and evidence.

The planner can run a newly published graph in the same session. The graph runner gets workflow tools only. Its model requests count toward the planner's usage budget. Published instructions cannot add tools, install packages or grant approval. Treat project-supplied instructions as trusted input only after review.

## How the builder works

```mermaid
stateDiagram-v2
    [*] --> scope
    scope --> draft
    draft --> scope
    draft --> exercise
    exercise --> draft
    exercise --> publish
    publish --> draft
    publish --> ready
    ready --> [*]
```

1. `draft_graph(name, initial, stages)` accepts a list of objects with name, instructions and transitions. It checks unique names, destinations, reachability and a route to a terminal outcome from every stage. Rework loops are allowed. The general Python Graph still supports indefinite workflows.
2. `trace_graph(draft, path)` walks a complete route, including the initial and final stages. It checks topology only. Test the actual decision on representative tasks as well.
3. `publish_graph(draft)` rechecks recorded paths and requires at least one successful trace. It writes `.paxgraph/<name>@<digest>.json` in the project. Publication is local. Share or commit the file separately to resume from another checkout.

Each tool checkpoints its result on the design task. Context holds the latest draft, its ID, tested paths and the published ID. Drafting a revision clears the current trace evidence. Previously published files keep their IDs. An interrupted worker can resume the same task and reuse recorded paths. Changes to stage instructions or edges produce a new ID. A changed file under an old ID is rejected.

Names use lowercase letters, digits and underscores, start with a letter and have at most 48 characters. Builder graphs allow up to 64 stages. Keep drafts and paths compact because each Backlog checkpoint has a 48 KB limit. A path to an exit cannot ensure the model takes it. Use a request limit and inspect the last checkpoint after a timeout.

## Run one worker

Run from the Backlog project or pass `--root /work/my-project`. Paxgraph binds the worker to the task and queues its first message in the native Pax terminal. Add `--prompt "Check the control group first"` for extra instructions.

```sh
paxgraph run graph_builder TASK-7
paxgraph run "$GRAPH_ID" TASK-8
paxgraph status TASK-8 --json
paxgraph resume TASK-8
```

Use the published ID from the builder for `GRAPH_ID`. During a turn, Ctrl+C or Esc stops generation so you can redirect the same worker. The chat stays open after a reply. After `/exit`, `resume` recovers the pinned workflow, stage and context from Backlog in a fresh conversation. It requires a checkpoint. `status` reads Backlog without starting a model.

For bots, `--headless` runs one turn and prints JSON. Redirecting stdin or stdout also selects this mode. Use `--output-format text` for plain output. The original `python -m paxgraph.bot TASK-8 --root .` remains a one-shot command.

Workers can use coding or diff tools when their profile allows it. Pass `--no-coding` to disable those tools. All modes can write Backlog checkpoints, and the graph builder can publish definitions. Use only a project you trust.

## Model connections for terminal runs

Pax accepts a provider and model as one string. For a reusable vLLM connection, run `pydantic-ai-pax --login vllm@lab` once as the user that runs the worker. Enter the endpoint and optional key at the prompts. Check where Pax saves credentials, especially on hosts without a keyring. Use the model name served by that endpoint.

```sh
pydantic-ai-pax --agent paxgraph.app:planner -m vllm@lab:qwen4
paxgraph run reviewer TASK-42 -m vllm@lab:qwen4 --request-limit 16
```

For a one-off OpenAI-compatible connection, supply `OPENAI_BASE_URL` and `OPENAI_API_KEY` in the worker environment and use `-m openai-chat:qwen4`. Keep secrets out of command arguments, prompts and task comments. These profile examples use Pax's terminal resolver. The separate ACP adapter has its own model selection rules.

An Orca bot with shell access can run `paxgraph run reviewer TASK-42 --headless` directly. For a visible run, target the project's Orca worktree with its CLI. The terminal must have the Paxgraph environment and Backlog on PATH.

```sh
orca terminal create --worktree active --title "Review TASK-42" \
  --command "paxgraph run reviewer TASK-42 -m vllm@lab:qwen4 --request-limit 16" --json
```

Use an explicit worktree selector if the bot runs in another folder. The returned terminal handle confirms launch. Inspect the final checkpoint and evidence in the same checkout before reporting success. An agent can answer before reaching a terminal stage.
