"""Start or resume a Backlog task in Pax."""

import argparse
import json
import subprocess
import sys
from importlib.util import find_spec
from pathlib import Path

from . import bot
from .backlog import Backlog
from .catalogue import worker_for


def status(store: Backlog, task: str, as_json: bool):
    info = store.read(task)
    last = store.latest(info)
    if as_json:
        print(
            json.dumps(
                {
                    "task": task,
                    "title": info["title"],
                    "status": info["status"],
                    "checkpoint": last.model_dump(mode="json") if last else None,
                }
            )
        )
        return
    print(f"{task}  {info['title']}  [{info['status']}]")
    if last:
        print(
            f"{worker_for(last.workflow)}  {last.state.stage}  revision {last.state.revision}"
        )
        print(last.reason)
    else:
        print("No checkpoint yet.")


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)
    for command, help_text in [
        ("run", "Start a worker or continue its task."),
        ("resume", "Recover the worker and stage from the latest checkpoint."),
        ("status", "Read the latest checkpoint without starting an agent."),
    ]:
        sub = commands.add_parser(command, help=help_text, allow_abbrev=False)
        if command == "run":
            sub.add_argument(
                "worker", help="Catalogue worker name or published graph ID"
            )
        sub.add_argument("task_id", type=str.upper, help="Existing Backlog ID")
        sub.add_argument(
            "--root",
            type=Path,
            default=Path.cwd(),
            help="Backlog project (default: current directory)",
        )
        if command == "status":
            sub.add_argument("--json", action="store_true")
        else:
            if command == "resume":
                sub.set_defaults(worker=None)
            bot.add_options(sub)
            sub.add_argument(
                "--headless",
                action="store_true",
                help="Run once without a TUI (automatic with redirected input or output)",
            )
    args = parser.parse_args()
    try:
        if args.command == "status":
            return status(Backlog(args.root), args.task_id, args.json)
        if find_spec("pydantic_ai_pax") is None:
            parser.error(
                "Install the Pax extra with uv sync --extra pax or pip install 'paxgraph[pax]'."
            )
        interactive = (
            not args.headless
            and args.output_format is None
            and sys.stdin.isatty()
            and sys.stdout.isatty()
        )
        bot.launch(
            parser, args, interactive=interactive, resume=args.command == "resume"
        )
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        parser.error(str(exc))
