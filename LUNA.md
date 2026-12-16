# Test Luna on the host that runs Orca

Use Linux or macOS with Git, uv and npm. Run these commands from the unpacked Paxgraph directory. Sign in only on the execution host. A browser login on a different host cannot send its localhost callback here. If Pax offers manual completion, finish in its own terminal. On a headless host without a usable keyring Pax may fall back to a private plaintext file.

```sh
uv sync --locked
npm install --prefix .tools backlog.md@1.57.4
chmod +x orca-pax
./orca-pax --login openai-codex
./orca-pax -m openai-codex:gpt-6-luna --request-limit 2 -p 'Respond with only READY. Do not use any tools.'
```

This last command uses the selected account's model quota. Access depends on your account. The model name was verified against the installed Pax catalog. No live subscription request was run in the build environment.

## Try a real workflow in a temporary Git repository

The one-shot runner has file and shell tools. Use an isolated environment. This example creates a temporary repository and a task, runs a worker and shows its saved state. Do not use an existing BACKLOG_CWD override.

```sh
export PATH="$PWD/.tools/node_modules/.bin:$PATH"
project=$(mktemp -d)
unset BACKLOG_CWD
git init -q "$project"
(
  cd "$project" || exit 1
  backlog init demo --defaults --agent-instructions none --include-remote false
  backlog task create "Add a Python add(a, b) function with a unittest" --plain
)
uv run --locked python -m paxgraph.bot TASK-1 --root "$project" \
  --model openai-codex:gpt-6-luna --request-limit 24
(cd "$project" && backlog task view TASK-1 --plain)
```

## Use the patched Orca

In Orca's Pax command override, enter the absolute path printed by `realpath ./orca-pax`. Run the wrapper from the execution host. It routes the acp subcommand to Paxgraph and everything else to the Pydantic Pax CLI. The example uses the default Pax subscription login. An explicit model passed by Orca overrides PAXGRAPH_MODEL, which defaults to openai-codex:gpt-6-luna.

Choose a new Pax bot in an initialized Backlog folder. Set a harmless rule such as “Prefix your answer with ORCA_CHECK” and ask it to describe the available tools. Verify the marker and then try creating a test task. Use a fresh chat after restarting and supply the task ID for recovery. See ACP.md for limitations.

The adapter can write Backlog tasks. Its Coder shell and filesystem tools are off by default. Keep them off on shared or untrusted hosts. A custom ACP server does not automatically inherit Pax's approvals. Stock Pax 0.81.0 by itself supports plain ACP chats but cannot consume the bot rules. No provider keys belong in the repository.
