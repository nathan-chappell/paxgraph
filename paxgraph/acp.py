"""Serve the Paxgraph planner or a task-bound worker over ACP stdio."""

import argparse
import asyncio
import os
import sys
from contextlib import redirect_stdout
from contextvars import ContextVar
from importlib.metadata import version
from pathlib import Path

import acp
from acp.stdio import stdio_streams
from pydantic_ai.capabilities import Capability
from pydantic_ai.models import Model
from pydantic_ai.usage import UsageLimits
from pydantic_ai_harness.experimental.acp import (
    ACPSession,
    ACPSessionConfig,
    PydanticAIACPAgent,
)

from .app import build, build_worker
from .backlog import Backlog

_KEY = "orca.instructions"
# The ACP SDK unpacks _meta as keyword arguments. Harness only passes ACPSession
# to session_config, so bridge the two within the current session/new request.
_standing = ContextVar[str]("orca_instructions", default="")


class OrcaACPAgent(PydanticAIACPAgent):
    async def initialize(self, protocol_version: int, **kwargs):
        result = await super().initialize(protocol_version=protocol_version, **kwargs)
        caps = result.agent_capabilities
        caps.field_meta = {**(caps.field_meta or {}), _KEY: True}
        return result

    async def new_session(self, cwd: str, **kwargs):
        instructions = kwargs.pop(_KEY, "")
        if not isinstance(instructions, str):
            raise acp.RequestError.invalid_params(
                {"reason": f"{_KEY} must be a string"}
            )
        token = _standing.set(instructions)
        try:
            return await super().new_session(cwd=cwd, **kwargs)
        finally:
            _standing.reset(token)


async def resolve_model(model: str | Model) -> str | Model:
    """Let Pax manage subscription credentials. Keep all other models unchanged."""
    if isinstance(model, str) and model.startswith("openai-codex:"):
        from pydantic_ai_pax.models.resolver import ModelResolver
        from rich.console import Console

        # No settings store: use Pax's default account and native provider endpoint.
        return await ModelResolver(console=Console(stderr=True)).resolve(model)
    return model


async def serve(
    model: str | Model,
    *,
    root: Path,
    task: str | None = None,
    worker: str | None = None,
    coding: bool = False,
    request_limit: int = 50,
) -> None:
    root = root.resolve(strict=True)
    if not root.is_dir():
        raise ValueError(f"Not a workspace directory: {root}")

    def configure(session: ACPSession) -> ACPSessionConfig[None]:
        # A session request must never retarget the tools to a different project.
        path = Path(session.cwd)
        if not path.is_absolute() or path.resolve() != root:
            raise acp.RequestError.invalid_params(
                {"reason": "Expected the configured project root"}
            )
        if session.mcp_servers:
            raise acp.RequestError.invalid_params(
                {"reason": "Client supplied MCP servers are unsupported"}
            )
        if text := _standing.get():
            return ACPSessionConfig(
                deps=None,
                capabilities=[Capability(id="orca_instructions", instructions=text)],
            )
        return ACPSessionConfig(deps=None)

    if task is None and worker is None:
        agent, _ = build(root, coding=coding)
    else:
        store = Backlog(root)
        agent = build_worker(store, coding=coding, task_id=task, worker=worker)

    agent.model = await resolve_model(model)
    handler = OrcaACPAgent(
        agent,
        name="paxgraph",
        session_config=configure,
        usage_limits=UsageLimits(request_limit=request_limit),
    )
    # Reserve stdout for protocol frames. Ordinary prints go to stderr.
    reader, writer = await stdio_streams(limit=8 * 1024 * 1024)
    with redirect_stdout(sys.stderr):
        async with agent:
            await acp.run_agent(handler, input_stream=writer, output_stream=reader)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "--version",
        action="version",
        version=f"paxgraph on pydantic-ai-pax {version('pydantic-ai-pax')}",
    )
    parser.add_argument(
        "command", nargs="?", choices=["acp"], help="Optional ACP launcher suffix"
    )
    parser.add_argument(
        "-m",
        "--model",
        default=os.environ.get("PAXGRAPH_MODEL"),
        help="Pydantic AI provider:model (default: PAXGRAPH_MODEL)",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path.cwd(),
        help="Fixed project root (default: current directory)",
    )
    parser.add_argument("--worker", help="Catalogue worker name or published graph ID")
    parser.add_argument(
        "--task", help="Serve a worker bound to this task instead of the planner"
    )
    parser.add_argument(
        "--coding",
        action="store_true",
        help="Allow local Coder tools in a trusted, isolated checkout",
    )
    parser.add_argument("--request-limit", type=int, default=50)
    args = parser.parse_args()
    if not args.model:
        parser.error("Pass --model or set PAXGRAPH_MODEL to a provider:model")
    if args.request_limit < 1:
        parser.error("--request-limit must be positive")
    del args.command
    asyncio.run(serve(**vars(args)))


if __name__ == "__main__":
    main()
