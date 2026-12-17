"""Noninteractive worker entry point for Orca and other process supervisors."""

import argparse
import os
import subprocess
import sys
from pathlib import Path

from .backlog import Backlog
from .catalogue import resolve


def worker():
    """Pax's synchronous --agent factory. Never fall back to an unbound worker."""
    from .app import build_worker

    return build_worker(
        Backlog(Path.cwd()),
        coding=os.environ.get("PAXGRAPH_NO_CODING") != "1",
        task_id=os.environ["PAXGRAPH_TASK_ID"],
        worker=os.environ.get("PAXGRAPH_WORKER"),
    )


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
    parser.add_argument(
        "--worker",
        help="Catalogue worker or published graph ID. Resume automatically if omitted.",
    )
    add_options(parser)
    args = parser.parse_args()
    launch(parser, args, interactive=False)


def add_options(parser):
    parser.add_argument(
        "--no-coding", action="store_true", help="Disable code and diff tools"
    )
    parser.add_argument("-m", "--model", help="Pax provider:model")
    parser.add_argument("--request-limit", type=int)
    parser.add_argument(
        "--output-format",
        choices=("text", "json"),
        help="Run once and print text or JSON (headless default: JSON)",
    )
    parser.add_argument(
        "--prompt", default="", help="Additional instructions for this run"
    )


def launch(parser, args, *, interactive: bool, resume: bool = False):
    if args.request_limit is not None and args.request_limit < 1:
        parser.error("--request-limit must be positive")

    root = args.root.resolve()
    store = Backlog(root)
    try:
        # Fail before any model request if the task is missing or its history conflicts.
        if resume and store.latest(store.read(args.task_id)) is None:
            parser.error(
                f"{args.task_id} has no checkpoint. Start it with paxgraph run."
            )
        name, profile = resolve(store, args.worker, args.task_id)
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        parser.error(str(exc))

    prompt = f"Work on the assigned Backlog task {args.task_id}. Continue from its checkpoint. {args.prompt}".rstrip()
    selection = profile.workflow if name == "graph_runner" else name
    if interactive:
        import asyncio

        os.chdir(root)
        os.environ["BACKLOG_CWD"] = str(root)
        from .terminal import chat_task

        try:
            asyncio.run(chat_task(store, selection, args, prompt))
        except KeyboardInterrupt:
            raise SystemExit(130) from None
        return

    command = [
        sys.executable,
        "-P",
        "-m",
        "pydantic_ai_pax",
        "--agent",
        "paxgraph.bot:worker",
        "--output-format",
        args.output_format or "json",
    ]
    if args.model:
        command.append(f"--model={args.model}")
    if args.request_limit:
        command.append(f"--request-limit={args.request_limit}")
    command.extend(["-p", prompt])
    source = str(Path(__file__).resolve().parents[1])
    env = dict(os.environ, PAXGRAPH_TASK_ID=args.task_id, BACKLOG_CWD=str(root))
    env["PAXGRAPH_WORKER"] = selection
    env["PAXGRAPH_NO_CODING"] = "1" if args.no_coding else "0"
    env["PYTHONPATH"] = os.pathsep.join(filter(None, (source, env.get("PYTHONPATH"))))
    os.chdir(root)
    # The supervisor observes the Pax process's real PID, signals and exit status.
    os.execve(sys.executable, command, env)


if __name__ == "__main__":
    main()
