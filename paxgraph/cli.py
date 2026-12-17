"""Start or resume a Backlog task in Pax."""

import argparse
import asyncio
import json
import os
import subprocess
import sys
from importlib.util import find_spec
from pathlib import Path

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


def add_task_options(parser, *, require_root=False):
    parser.add_argument("task_id", type=str.upper, help="Existing Backlog ID")
    parser.add_argument(
        "--root",
        type=Path,
        required=require_root,
        default=Path.cwd(),
        help="Backlog project directory",
    )


def add_worker_options(parser, *, require_root=False):
    add_task_options(parser, require_root=require_root)
    parser.add_argument("-m", "--model", help="Pax provider:model")
    parser.add_argument("--prompt", default="", help="Additional instructions")
    parser.add_argument("--request-limit", type=int)
    parser.add_argument(
        "--no-coding", action="store_true", help="Disable code and diff tools"
    )
    parser.add_argument(
        "--output-format",
        choices=("text", "json"),
        help="Run once and print text or JSON",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser(
        "run", help="Start a worker or continue its task.", allow_abbrev=False
    )
    run.add_argument("worker", help="Catalogue worker name or published graph ID")
    resume = commands.add_parser(
        "resume", help="Continue from the latest checkpoint.", allow_abbrev=False
    )
    resume.set_defaults(worker=None)
    for sub in (run, resume):
        add_worker_options(sub)
        sub.add_argument(
            "--headless",
            action="store_true",
            help="Run once (automatic with redirected input or output)",
        )
    inspect = commands.add_parser(
        "status", help="Show the latest checkpoint.", allow_abbrev=False
    )
    add_task_options(inspect)
    inspect.add_argument("--json", action="store_true")
    return dispatch(parser)


def dispatch(parser):
    args = parser.parse_args()
    backlog = Backlog(args.root)
    try:
        if args.command == "status":
            return status(backlog, args.task_id, args.json)
        if args.request_limit is not None and args.request_limit < 1:
            parser.error("--request-limit must be positive")
        if args.command == "resume" and not backlog.latest(backlog.read(args.task_id)):
            parser.error(
                f"{args.task_id} has no checkpoint. Start it with paxgraph run."
            )
        if find_spec("pydantic_ai_pax") is None:
            parser.error(
                "Install Pax with uv sync --extra pax or pip install 'paxgraph[pax]'."
            )

        os.chdir(backlog.root)
        os.environ["BACKLOG_CWD"] = str(backlog.root)
        headless = (
            args.headless
            or args.output_format is not None
            or not (sys.stdin.isatty() and sys.stdout.isatty())
        )
        if headless:
            # Preserve the Pax CLI's project .env lookup for one-shot bots.
            from dotenv import find_dotenv, load_dotenv

            env = Path(find_dotenv(usecwd=True))
            if env.is_file():
                load_dotenv(env)
        from .terminal import run_task

        return asyncio.run(run_task(backlog, args, headless=headless))
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        parser.error(str(exc))
    except KeyboardInterrupt:
        return 130
