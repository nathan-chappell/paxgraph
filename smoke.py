"""Offline smoke test for the Pax custom-agent entry point."""

from pydantic_ai.models.function import FunctionModel

from paxgraph.app import planner


async def stream(messages, info):
    tools = {t.name for t in info.function_tools}
    assert {"create_task", "inspect_task", "delegate_task"} <= tools
    yield "Planner tools loaded."


planner.model = FunctionModel(stream_function=stream)
