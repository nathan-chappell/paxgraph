# Paxgraph over Agent Client Protocol

Use this entry point for a client that starts an ACP server over stdin and stdout. Pax 0.81.0 rejects `pax acp --agent ...`. This adapter serves the same Paxgraph agents directly through the [Pydantic AI Harness ACP adapter](https://pydantic.dev/docs/ai/harness/acp/), which is experimental. It opens no listener.

## Launch

Run `uv sync --locked` in the unpacked Paxgraph directory. Ensure the Backlog CLI is on PATH for the client process. In a trusted checkout where Paxgraph is importable, configure an ACP client to spawn the following command and connect to its standard streams.

```sh
python -m paxgraph.acp --model openai:gpt-4.1-mini
```

With a separate project and a local OpenAI-compatible provider, configure the environment for Pydantic AI, including `OPENAI_BASE_URL` and `OPENAI_API_KEY`. Use the model name your gateway advertises. For example, from the project directory on Linux or macOS:

```sh
export PYTHONPATH=/absolute/path/to/unpacked/paxgraph
export PATH="$PYTHONPATH/.venv/bin:$PYTHONPATH/.tools/node_modules/.bin:$PATH"
python -P -m paxgraph.acp --model openai-chat:qwen4 --root "$PWD"
```

Use the planner by default. Add `--task TASK-42` to recover a pinned workflow. Start a new design task with `--worker graph_builder --task TASK-42`. Use a [catalogue worker](CATALOGUE.md) or an exact published graph ID. The builder can write local graph definitions even with Coder off. The default request cap is 50 per run. Set `--request-limit N` to change it.

## Use an existing Pax login

For the default Pax ChatGPT account, run the launcher under the same OS user and Pax configuration home as your signed-in terminal. Use a model enabled for that account.

```sh
python -P -m paxgraph.acp --model openai-codex:gpt-6-luna
```

With this provider prefix the adapter delegates authentication and refresh to Pax's native ModelResolver. Credential access is deferred until the first request. If the account is missing, use `pydantic-ai-pax --login openai-codex` separately in a terminal on that host. Never put tokens in the command, task description or ACP metadata. This uses the default Pax account and native provider endpoint. It does not import profiles, account pools or endpoint overrides. A remote host or isolated bot may have a separate account store.

## Orca command override

Set the executable to the absolute path of this project's virtual environment Python. Set the argument prefix to `-P -m paxgraph.acp --model openai-chat:qwen4`. Export PYTHONPATH as above if launching from another checkout. The adapter accepts Orca's appended `acp` argument and reports the installed pydantic-ai-pax version on `--version`. Keep the working directory equal to the project root.

The adapter advertises `agentCapabilities._meta["orca.instructions"] = true`. A trusted Orca client can supply a string at `session/new` → `_meta["orca.instructions"]`. The string becomes model instructions for each turn of that specific ACP session. It cannot change the configured tools, project root or approval policy. A delegated child receives its own task from the planner. Open the worker directly with `--task` if it needs the rules in its own instructions.

This adapter advertises `loadSession: false`. Use a new session and the same Backlog ID after restarting. The model comes from the launcher and cannot be switched via ACP.

## Scope and trust

- One process serves one checkout. The client's absolute `session/new` working directory must resolve to the root. Client-provided MCP servers are rejected. The adapter accepts text prompts.
- By default workers can manage workflow checkpoints. The planner can create and inspect tasks and delegate work. These are real Backlog writes.
- Add `--coding` only for a trusted client in an isolated checkout where you intend to allow local file and shell access. The adapter does not provide a sandbox or inherit the interactive Pax permission UI.
- ACP conversations live in memory. A new process can recover a task through its Backlog checkpoints, without recovering its chat transcript. The adapter does not share Pax's session database or plugin configuration. Only the openai-codex provider uses the default Pax login.
- For a one-shot bot rather than an ACP client, use `python -m paxgraph.bot`.

## Verify offline

```sh
uv run --locked pytest -q tests/test_acp.py
```

The test launches a separate Python process with a scripted Pydantic AI model, sends ACP initialization and session requests, checks rejection of a different working directory, and verifies streamed text, standing instructions across two turns and isolation from a second session. A second test exercises the real Pax resolver against a mock credential store with no login and checks the resulting authentication error. No credentials or external model are used.
