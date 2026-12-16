"""Synchronous checkpoint stores. The capability calls them off the event loop."""

from threading import Lock
from typing import Literal, Protocol

from pydantic import Field

from .graph import GraphState, Record


class Snapshot(Record):
    task: str
    workflow: str
    action: Literal["start", "transition", "update"]
    reason: str = Field(min_length=1)
    state: GraphState[str]


class Conflict(ValueError):
    """The worker must reopen the task before writing again."""


class Store(Protocol):
    def load(self, task: str) -> tuple[str, Snapshot | None]:
        """Return the task brief and the latest checkpoint, if any."""
        ...

    def save(self, previous: Snapshot | None, entry: Snapshot) -> None:
        """Atomically compare against previous before writing, or raise Conflict."""
        ...


def check_write(current: Snapshot | None, previous: Snapshot | None, entry: Snapshot):
    if current != previous or entry.state.revision != (
        0 if current is None else current.state.revision + 1
    ):
        raise Conflict("Stale checkpoint. Stop this worker and reopen the task.")
    if current is None:
        if entry.action != "start":
            raise Conflict("First checkpoint must start the task.")
    elif (
        current.workflow != entry.workflow
        or current.task != entry.task
        or entry.action == "start"
    ):
        raise Conflict("Cannot replace the workflow of an existing task.")


class MemoryStore:
    """Process-local storage for demos, tests and short-lived conversations."""

    def __init__(self):
        self._lock = Lock()
        self._entries: dict[str, Snapshot] = {}

    def load(self, task: str) -> tuple[str, Snapshot | None]:
        with self._lock:
            last = self._entries.get(task)
            return task, last.model_copy(deep=True) if last else None

    def save(self, previous: Snapshot | None, entry: Snapshot) -> None:
        with self._lock:
            check_write(self._entries.get(entry.task), previous, entry)
            self._entries[entry.task] = entry.model_copy(deep=True)
