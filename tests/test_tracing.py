import os
import subprocess
import sys
from unittest.mock import MagicMock

import pytest
from pydantic_ai import Agent
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import FunctionModel

from paxgraph import MemoryStore, Workflow, tracing
from paxgraph.catalogue import review


@pytest.fixture
def mlflow(monkeypatch):
    client = MagicMock()
    monkeypatch.setitem(sys.modules, "mlflow", client)
    monkeypatch.setitem(sys.modules, "mlflow.pydantic_ai", client.pydantic_ai)
    monkeypatch.setenv("PAXGRAPH_MLFLOW", "1")
    monkeypatch.delenv("MLFLOW_TRACKING_URI", raising=False)
    monkeypatch.delenv("MLFLOW_EXPERIMENT_NAME", raising=False)
    tracing._setup.cache_clear()
    yield client
    tracing._setup.cache_clear()


def test_disabled_never_imports_mlflow():
    code = "import sys; import paxgraph.app; assert 'mlflow' not in sys.modules"
    subprocess.run(
        [sys.executable, "-c", code],
        check=True,
        env={
            **os.environ,
            "PAXGRAPH_MLFLOW": "0",
            "MLFLOW_TRACKING_URI": "http://localhost:5000",
        },
    )


def test_checkpoint_spans_and_resume(mlflow):
    store = MemoryStore()
    steps = iter(
        [
            ToolCallPart("update_context", {"updates": {"note": "draft"}}),
            ToolCallPart("transition", {"stage": "inspect", "reason": "scoped"}),
            TextPart("done"),
            TextPart("resumed"),
        ]
    )
    for _ in range(2):
        cap = Workflow(review, store, "review/v1", task_id="TASK-1")
        Agent(capabilities=[cap]).run_sync(
            "Review",
            model=FunctionModel(lambda *args: ModelResponse(parts=[next(steps)])),
        )

    mlflow.set_tracking_uri.assert_called_once_with("http://localhost:5000")
    mlflow.set_experiment.assert_called_once_with("paxgraph")
    mlflow.pydantic_ai.autolog.assert_called_once_with()
    spans = [c.kwargs for c in mlflow.start_span.call_args_list]
    assert [s["name"] for s in spans] == [
        "paxgraph.start",
        "paxgraph.update",
        "paxgraph.transition",
        "paxgraph.resume",
    ]
    assert spans[2]["attributes"] == {
        "paxgraph.task": "TASK-1",
        "paxgraph.workflow": "review/v1",
        "paxgraph.previous_stage": "scope",
        "paxgraph.stage": "inspect",
        "paxgraph.revision": 2,
    }
    assert spans[3]["attributes"]["paxgraph.revision"] == 2


def test_overrides(mlflow, monkeypatch):
    monkeypatch.setenv("MLFLOW_TRACKING_URI", "http://localhost:8123")
    monkeypatch.setenv("MLFLOW_EXPERIMENT_NAME", "custom")
    tracing.configure_tracing()
    mlflow.set_tracking_uri.assert_called_once_with("http://localhost:8123")
    mlflow.set_experiment.assert_called_once_with("custom")


def test_missing_extra(mlflow, monkeypatch):
    monkeypatch.setitem(sys.modules, "mlflow", None)
    monkeypatch.delitem(sys.modules, "mlflow.pydantic_ai")
    with pytest.raises(RuntimeError, match="paxgraph\\[mlflow\\]"):
        tracing.configure_tracing()
