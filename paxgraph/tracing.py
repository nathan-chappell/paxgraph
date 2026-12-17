"""Opt-in MLflow instrumentation. Configure once, before creating Pydantic AI agents."""

import os
from contextlib import nullcontext
from functools import cache

from .store import Snapshot


@cache
def _setup():
    try:
        import mlflow.pydantic_ai
    except ImportError as exc:
        raise RuntimeError(
            "MLflow tracing requires the mlflow extra. Install paxgraph[mlflow] "
            "or run uv sync --extra mlflow."
        ) from exc

    mlflow.set_tracking_uri(os.getenv("MLFLOW_TRACKING_URI") or "http://localhost:5000")
    mlflow.set_experiment(os.getenv("MLFLOW_EXPERIMENT_NAME") or "paxgraph")
    mlflow.pydantic_ai.autolog()
    return mlflow


def configure_tracing() -> bool:
    if os.getenv("PAXGRAPH_MLFLOW", "").strip().lower() in {"1", "true", "yes", "on"}:
        _setup()
        return True
    return False


def checkpoint_span(
    enabled: bool,
    entry: Snapshot,
    previous: Snapshot | None = None,
    *,
    resume: bool = False,
):
    if not enabled:
        return nullcontext()
    attributes = {
        "paxgraph.task": entry.task,
        "paxgraph.workflow": entry.workflow,
        "paxgraph.stage": entry.state.stage,
        "paxgraph.revision": entry.state.revision,
    }
    if previous:
        attributes["paxgraph.previous_stage"] = previous.state.stage
    action = "resume" if resume else entry.action
    return _setup().start_span(
        name=f"paxgraph.{action}", span_type="CHAIN", attributes=attributes
    )
