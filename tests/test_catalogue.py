import json
import subprocess

import pytest
from pydantic_ai import ModelRetry
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import FunctionModel

from paxgraph import Graph, Stage
from paxgraph.app import build, build_worker
from paxgraph.capabilities import compare_pairs
from paxgraph.catalogue import CATALOGUE
from paxgraph.library import Library, identify, trace, validate_graph


def graph(edges):
    return Graph[str](
        initial="start",
        stages={
            k: Stage[str](instructions=f"Visit {k}", transitions=v)
            for k, v in edges.items()
        },
    )


def response(tool_name=None, **args):
    return ModelResponse(
        parts=[ToolCallPart(tool_name, args) if tool_name else TextPart("done")]
    )


def test_validation_and_traces():
    for profile in CATALOGUE.values():
        validate_graph(profile.graph)
    with pytest.raises(ValueError, match="Unreachable"):
        validate_graph(graph({"start": (), "stray": ()}))
    with pytest.raises(ValueError, match="No path"):
        validate_graph(graph({"start": ("dead", "end"), "dead": ("dead",), "end": ()}))
    g = graph({"start": ("retry", "end"), "retry": ("start",), "end": ()})
    validate_graph(g)
    assert trace(g, ["start", "retry", "start", "end"]) == "end"
    with pytest.raises(ValueError, match="Invalid transition"):
        trace(g, ["start", "retry", "end"])
    with pytest.raises(ValueError, match="before a terminal"):
        trace(g, ["start"])


def test_library_is_versioned_and_local(tmp_path):
    lib = Library(tmp_path)
    g = graph({"start": ("end",), "end": ()})
    with pytest.raises(ValueError):
        lib.publish("../escape", g)
    with pytest.raises(ValueError):
        lib.load("../escape")
    key = lib.publish("sample", g)
    assert key == lib.publish("sample", g)
    other = lib.publish("sample", graph({"start": ()}))
    assert key != other
    assert lib.load(key) == g
    target = tmp_path / ".paxgraph" / f"{key}.json"
    target.write_text(lib.load(other).model_dump_json())
    with pytest.raises(ValueError, match="changed"):
        lib.load(key)
    target.unlink()
    target.symlink_to(tmp_path / ".paxgraph" / f"{other}.json")
    with pytest.raises(ValueError):
        lib.load(key)


def test_builder_to_planner_and_resume(repo):
    planner, _ = build(repo.root, coding=False)
    builder = build_worker(repo, task_id="TASK-1", worker="graph_builder")
    model_graph = graph({"start": ("check",), "check": ("start", "done"), "done": ()})
    key = identify("sample", model_graph)
    spec = {
        "name": "sample",
        "initial": "start",
        "stages": [
            {"name": name, **stage.model_dump(mode="json")}
            for name, stage in model_graph.stages.items()
        ],
    }
    steps = iter(
        [
            response("transition", stage="draft", reason="scope known"),
            response("draft_graph", **spec),
            response("transition", stage="exercise", reason="draft valid"),
            response(
                "trace_graph",
                draft=key,
                path=["start", "check", "start", "check", "done"],
            ),
            response("transition", stage="publish", reason="path works"),
            response("publish_graph", draft=key),
            response("transition", stage="ready", reason=key),
            response(),
        ]
    )

    def design(messages, info):
        assert {t.name for t in info.function_tools} <= {
            "transition",
            "update_context",
            "list_graphs",
            "inspect_graph",
            "draft_graph",
            "trace_graph",
            "publish_graph",
        }
        return next(steps)

    builder.run_sync("Build", model=FunctionModel(design))
    assert Library(repo.root).load(key) == model_graph
    assert repo.latest(repo.read("TASK-1")).state.stage == "ready"
    repo.cli("create", "Use the graph", "--plain")
    plan = iter([response("run_graph", task_id="TASK-2", workflow=key), response()])
    run = iter([response("transition", stage="check", reason="review"), response()])

    def execute(messages, info):
        tools = {t.name for t in info.function_tools}
        if "run_graph" in tools:
            return next(plan)
        assert tools == {"transition", "update_context"}
        return next(run)

    result = planner.run_sync("Use the new graph", model=FunctionModel(execute))
    assert result.usage.requests == 4
    last = repo.latest(repo.read("TASK-2"))
    assert last.workflow == key and last.state.stage == "check"
    with pytest.raises(ValueError, match="already uses"):
        build_worker(repo, task_id="TASK-2", worker="reviewer")
    fresh = build_worker(repo, task_id="TASK-2")
    resume = iter([response("transition", stage="done", reason="accepted"), response()])
    fresh.run_sync("Resume", model=FunctionModel(lambda messages, info: next(resume)))
    assert repo.latest(repo.read("TASK-2")).state.stage == "done"


def test_reject_untested_draft_and_resume_verified_draft(repo):
    agent = build_worker(repo, task_id="TASK-1", worker="graph_builder")
    draft = identify("sample", graph({"start": ()}))
    commands = iter(
        [
            response(
                "draft_graph",
                name="sample",
                initial="start",
                stages=[{"name": "start", "instructions": "Visit start"}],
            ),
            response("publish_graph", draft=draft),
            response("trace_graph", draft=draft, path=["start"]),
            response(),
        ]
    )
    result = agent.run_sync(
        "test", model=FunctionModel(lambda messages, info: next(commands))
    )
    assert "valid complete path" in str(result.all_messages())
    calls = iter([response("publish_graph", draft=draft), response()])
    result = agent.run_sync(
        "reuse", model=FunctionModel(lambda messages, info: next(calls))
    )
    current = repo.latest(repo.read("TASK-1"))
    assert current.state.context["published"] == draft
    assert current.state.context["draft"]["paths"] == [["start"]]
    assert Library(repo.root).names() == [draft]
    repo.cli("create", "different design", "--plain")
    second = build_worker(repo, task_id="TASK-2", worker="graph_builder")
    calls = iter([response("publish_graph", draft=draft), response()])
    result = second.run_sync(
        "reuse", model=FunctionModel(lambda messages, info: next(calls))
    )
    assert "current draft ID" in str(result.all_messages())


def test_specialized_capabilities(repo):
    assert compare_pairs([9, 3, 5], [2, 4, 5]) == {
        "pairs": 3,
        "median_delta": 0,
        "lower": 1,
        "higher": 1,
        "equal": 1,
        "min_delta": -7,
        "max_delta": 1,
    }
    with pytest.raises(ModelRetry):
        compare_pairs([3], [])
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "--allow-empty",
            "-qm",
            "init",
        ],
        cwd=repo.root,
        check=True,
    )
    (repo.root / "sample").write_text("test change")
    subprocess.run(["git", "add", "sample"], cwd=repo.root, check=True)
    for name, tool, args, expected in [
        ("reviewer", "read_diff", {}, "test change"),
        ("researcher", "read_evidence", {"task_id": "TASK-1"}, "Demo"),
        (
            "experimenter",
            "compare_pairs",
            {"baseline": [4], "candidate": [3]},
            "median_delta",
        ),
    ]:
        agent = build_worker(repo, worker=name)

        def run_model(messages, info, tool=tool, args=args):
            assert {t.name for t in info.function_tools} == {"open_task", tool}
            return response(tool, **args) if len(messages) == 1 else response()

        result = agent.run_sync("inspect", model=FunctionModel(run_model))
        assert any(
            expected in json.dumps(p.content)
            for m in result.all_messages()
            for p in m.parts
            if isinstance(p, ToolReturnPart)
        )
