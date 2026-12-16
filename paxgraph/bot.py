"""Noninteractive worker entry point for Orca and other process supervisors."""

import argparse
import os
import subprocess
import sys
from pathlib import Path

from .backlog import Backlog


def worker():
    """Pax's synchronous --agent factory. Never fall back to an unbound worker."""
    from .app import build_worker

    return build_worker(Backlog(Path.cwd()), task_id=os.environ["PAXGRAPH_TASK_ID"])


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "task_id", type=str.upper, help="Existing Backlog ID, e.g. TASK-42"
    )
    parser.add_argument(
        "--root",
        type=Path,
        required=True,
        help="Project checkout containing Backlog.md",
    )
    parser.add_argument("-m", "--model", help="Pax provider:model")
    parser.add_argument("--request-limit", type=int)
    parser.add_argument("--output-format", choices=("text", "json"), default="json")
    parser.add_argument(
        "--prompt", default="", help="Additional instructions for this run"
    )
    args = parser.parse_args()
    if args.request_limit is not None and args.request_limit < 1:
        parser.error("--request-limit must be positive")

    root = args.root.resolve()
    store = Backlog(root)
    try:
        # Fail before any model request if the task is missing or its history conflicts.
        store.latest(store.read(args.task_id))
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        parser.error(str(exc))

    prompt = f"Work on the assigned Backlog task {args.task_id}. Continue from its checkpoint. {args.prompt}"
    command = [
        sys.executable,
        "-P",
        "-m",
        "pydantic_ai_pax",
        "--agent",
        "paxgraph.bot:worker",
        "--output-format",
        args.output_format,
    ]
    if args.model:
        command.append(f"--model={args.model}")
    if args.request_limit:
        command.append(f"--request-limit={args.request_limit}")
    command.extend(["-p", prompt])
    source = str(Path(__file__).resolve().parents[1])
    env = dict(os.environ, PAXGRAPH_TASK_ID=args.task_id, BACKLOG_CWD=str(root))
    env["PYTHONPATH"] = os.pathsep.join(filter(None, (source, env.get("PYTHONPATH"))))
    os.chdir(root)
    # The supervisor observes the Pax process's real PID, signals and exit status.
    os.execve(sys.executable, command, env)


if __name__ == "__main__":
    main()
