import shutil
import subprocess
from typing import Literal

import pytest
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import FunctionModel

from paxgraph.app import build, implementation
from paxgraph.backlog import Backlog, Conflict
from paxgraph.graph import Graph, Stage


def test_graph():
    T = Literal["a", "b"]
    with pytest.raises(ValueError):
        Stage[T](instructions="x", transitions=("c",))
    with pytest.raises(ValueError):
        Graph[T](
            initial="a", stages={"a": Stage[T](instructions="x", transitions=("b",))}
        )
    first = implementation.start()
    with pytest.raises(ValueError):
        implementation.advance(first, "complete")
    next_state = implementation.update(first, {"x": None, "y": [1, 2]})
    assert not first.context
    assert implementation.update(next_state, {}, ("y",)).context == {"x": None}


@pytest.fixture
def repo(tmp_path, monkeypatch):
    if not shutil.which("backlog"):
        pytest.skip("Install backlog.md to run integration tests")
    monkeypatch.delenv("BACKLOG_CWD", raising=False)
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(
        [
            "backlog",
            "init",
            "demo",
            "--defaults",
            "--agent-instructions",
            "none",
            "--include-remote",
            "false",
            "--check-branches",
            "false",
        ],
        cwd=tmp_path,
        check=True,
        capture_output=True,
    )
    store = Backlog(tmp_path)
    store.cli("create", "Demo", "--plain")
    return store


def call(name, **args):
    return ModelResponse(parts=[ToolCallPart(name, args)])


def done():
    return ModelResponse(parts=[TextPart("done")])


def test_resume(repo):
    _, worker = build(repo.root, coding=False)
    steps = iter(
        [
            ("open_task", {"task_id": "TASK-1"}),
            ("update_context", {"updates": {"plan": "α\n---\nβ"}}),
            ("transition", {"stage": "implement", "reason": "simple"}),
            None,
        ]
    )

    def model(messages, info):
        tools = {t.name: t for t in info.function_tools}
        step = next(steps)
        if step is None:
            assert tools["transition"].parameters_json_schema["properties"]["stage"][
                "enum"
            ] == ["design", "test"]
            assert "Make the changes" in str(messages)
            return done()
        assert step[0] in tools, tools.keys()
        return call(step[0], **step[1])

    worker.run_sync("TASK-1", model=FunctionModel(model))
    repo.cli("edit", "TASK-1", "--comment", "unrelated note")
    latest = repo.latest(repo.read("TASK-1"))
    assert latest.state.revision == 2 and latest.state.context["plan"] == "α\n---\nβ"
    with pytest.raises(Conflict):
        repo.save(None, latest)
    _, fresh = build(repo.root, coding=False)
    stages = iter(["test", "review", "complete", None])

    def resume(messages, info):
        tools = {t.name for t in info.function_tools}
        if "open_task" in tools:
            return call("open_task", task_id="TASK-1")
        stage = next(stages)
        if stage:
            return call("transition", stage=stage, reason="verified")
        assert "transition" not in tools
        return done()

    fresh.run_sync("TASK-1", model=FunctionModel(resume))
    assert repo.latest(repo.read("TASK-1")).state.revision == 5


def test_delegate(repo):
    planner, _ = build(repo.root, coding=True)

    def model(messages, info):
        tools = {t.name: t for t in info.function_tools}
        if "open_task" in tools:
            return call("open_task", task_id="TASK-1")
        if "delegate_task" in tools and len(messages) == 1:
            return call("delegate_task", agent_name="implementer", task="TASK-1")
        return done()

    async def stream(messages, info):
        from pydantic_ai.models.function import DeltaToolCall

        if any(t.name == "open_task" for t in info.function_tools):
            yield {0: DeltaToolCall(name="open_task", json_args='{"task_id":"TASK-1"}')}
        else:
            yield "done"

    result = planner.run_sync(
        "Start TASK-1", model=FunctionModel(model, stream_function=stream)
    )
    assert "(failed)" not in str(result.all_messages()), [
        str(p)[:600] for m in result.all_messages() for p in m.parts
    ]
    assert repo.latest(repo.read("TASK-1")).state.stage == "investigate"


def test_independent_runs(repo):
    import asyncio

    repo.cli("create", "Second", "--plain")
    _, worker = build(repo.root, coding=False)

    async def run(task_id, destination):
        seen = False

        async def model(messages, info):
            nonlocal seen
            if any(t.name == "open_task" for t in info.function_tools):
                return call("open_task", task_id=task_id)
            if not seen:
                seen = True
                return call("transition", stage=destination, reason="per task")
            return done()

        await worker.run(task_id, model=FunctionModel(model))

    async def both():
        await asyncio.gather(run("TASK-1", "design"), run("TASK-2", "implement"))

    asyncio.run(both())
    assert repo.latest(repo.read("TASK-1")).state.stage == "design"
    assert repo.latest(repo.read("TASK-2")).state.stage == "implement"


def test_planner_tools(repo):
    planner, _ = build(repo.root, coding=False)
    steps = iter(
        [
            call("create_task", title="Another", description="Example"),
            call("inspect_task", task_id="TASK-2"),
            done(),
        ]
    )

    def model(messages, info):
        return next(steps)

    result = planner.run_sync("Create and inspect", model=FunctionModel(model))
    assert repo.read("TASK-2")["title"] == "Another"
    assert any(
        isinstance(getattr(p, "content", None), dict)
        and p.content.get("title") == "Another"
        for m in result.all_messages()
        for p in m.parts
    )


def test_bound_worker(repo):
    from paxgraph.app import build_worker

    repo.cli("create", "Wrong task", "--plain")
    worker = build_worker(repo, coding=False, task_id="TASK-1")

    def model(messages, info):
        tools = {t.name for t in info.function_tools}
        assert "open_task" not in tools
        assert "transition" in tools
        assert "TASK-1: Demo" in str(messages)
        if len(messages) == 1:
            return call("open_task", task_id="TASK-2")
        return done()

    worker.run_sync("Open TASK-2 instead", model=FunctionModel(model))
    assert repo.latest(repo.read("TASK-1")).state.stage == "investigate"
    assert repo.latest(repo.read("TASK-2")) is None


def test_bot_cli(repo, tmp_path):
    """Run the actual Pax entry point against a loopback Chat Completions server."""
    import json
    import os
    import sys
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    requests = []

    class Stub(BaseHTTPRequestHandler):
        def do_POST(self):
            requests.append(
                json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            )
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            chunk = {
                "id": "chatcmpl-demo",
                "object": "chat.completion.chunk",
                "created": 1,
                "model": "mock",
                "choices": [
                    {
                        "index": 0,
                        "delta": {"role": "assistant", "content": "done"},
                        "finish_reason": "stop",
                    }
                ],
            }
            self.wfile.write(f"data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n".encode())

    with ThreadingHTTPServer(("127.0.0.1", 0), Stub) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        env = {
            "PATH": os.environ["PATH"],
            "HOME": str(tmp_path),
            "XDG_CONFIG_HOME": str(tmp_path),
            "OPENAI_BASE_URL": f"http://127.0.0.1:{server.server_port}/v1",
            "OPENAI_API_KEY": "local",
            "BACKLOG_CWD": str(tmp_path / "wrong-checkout"),
        }
        try:
            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "paxgraph.bot",
                    "task-1",
                    "--root",
                    str(repo.root),
                    "--model",
                    "openai-chat:mock",
                    "--request-limit",
                    "2",
                    "--prompt",
                    "Check $HOME; echo ignored",
                ],
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
                check=True,
            )
        finally:
            server.shutdown()
            thread.join()
    assert json.loads(result.stdout) == {"output": "done"}
    assert len(requests) == 1
    assert "TASK-1: Demo" in str(requests[0]["messages"])
    assert "Check $HOME; echo ignored" in str(requests[0]["messages"])
    tools = {t["function"]["name"] for t in requests[0]["tools"]}
    assert "open_task" not in tools
    assert "transition" in tools
    assert repo.latest(repo.read("TASK-1")).state.revision == 0
