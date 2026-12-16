from typing import Literal

import pytest
from pydantic_ai import Agent
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import FunctionModel

from paxgraph import Conflict, Graph, MemoryStore, Stage, Workflow


def test_installed_capability_without_backlog():
    names = Literal["inspect", "done"]
    graph = Graph[names](
        initial="inspect",
        stages={
            "inspect": Stage[names](instructions="Inspect it.", transitions=("done",)),
            "done": Stage[names](instructions="Report."),
        },
    )
    store = MemoryStore()
    agent = Agent(
        capabilities=[Workflow(graph, store, "example/v1", task_id="example")]
    )

    def respond(messages, info):
        tools = {t.name for t in info.function_tools}
        assert "open_task" not in tools
        if "transition" in tools:
            return ModelResponse(
                parts=[
                    ToolCallPart("transition", {"stage": "done", "reason": "Checked"})
                ]
            )
        return ModelResponse(parts=[TextPart("Complete")])

    agent.run_sync("Inspect", model=FunctionModel(respond))
    _, last = store.load("EXAMPLE")
    assert last.state.stage == "done"
    assert last.state.revision == 1
    last.state.context["mutated"] = True
    assert store.load("EXAMPLE")[1].state.context == {}
    with pytest.raises(Conflict):
        store.save(None, last)
