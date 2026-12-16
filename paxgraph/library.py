"""Portable, content-addressed workflow definitions. Loading never imports project code."""

import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path
from tempfile import NamedTemporaryFile

from .graph import Graph

SLUG = r"[a-z][a-z0-9_]{0,47}"
IDENTIFIER = re.compile(rf"{SLUG}@[0-9a-f]{{16}}")
LIMIT = 48_000


def validate_graph(graph: Graph) -> None:
    """Extra checks for finite tasks. The general Graph also supports endless services."""
    if len(graph.stages) > 64:
        raise ValueError("Use at most 64 stages")
    reverse = defaultdict(list)
    terminals = []
    for name, node in graph.stages.items():
        if not re.fullmatch(SLUG, name) or not node.instructions.strip():
            raise ValueError(
                f"Use a lowercase identifier and nonempty instructions at {name!r}"
            )
        if not node.transitions:
            terminals.append(name)
        for dest in node.transitions:
            reverse[dest].append(name)

    def visit(todo, neighbors):
        seen = set()
        while todo:
            name = todo.pop()
            if name not in seen:
                seen.add(name)
                todo.extend(neighbors(name))
        return seen

    missing = graph.stages.keys() - visit(
        [graph.initial], lambda n: graph.stages[n].transitions
    )
    if missing:
        raise ValueError(f"Unreachable stages: {sorted(missing)}")
    trapped = graph.stages.keys() - visit(terminals, lambda n: reverse[n])
    if trapped:
        raise ValueError(f"No path to a terminal stage from {sorted(trapped)}")


def identify(name: str, graph: Graph) -> str:
    if not re.fullmatch(SLUG, name):
        raise ValueError(
            "Use a lowercase name, digits and underscores, starting with a letter (max 48)"
        )
    validate_graph(graph)
    data = json.dumps(
        graph.model_dump(mode="json"), sort_keys=True, ensure_ascii=False
    ).encode()
    if len(graph.model_dump_json(indent=2).encode()) > LIMIT:
        raise ValueError("The graph exceeds 48 KB")
    return f"{name}@{hashlib.sha256(data).hexdigest()[:16]}"


def trace(graph: Graph, path: list[str]) -> str:
    if not path or path[0] != graph.initial:
        raise ValueError(f"The path must start with {graph.initial}")
    state = graph.start()
    for dest in path[1:]:
        state = graph.advance(state, dest)
    if graph.stages[state.stage].transitions:
        raise ValueError(f"Path stops before a terminal outcome at {state.stage}")
    return state.stage


class Library:
    def __init__(self, root: Path):
        self.directory = root.resolve() / ".paxgraph"

    def _check(self):
        if self.directory.is_symlink():
            raise ValueError("Refusing a symlinked graph directory")

    def names(self) -> list[str]:
        self._check()
        return sorted(
            p.stem
            for p in self.directory.glob("*.json")
            if IDENTIFIER.fullmatch(p.stem)
        )

    def load(self, workflow: str) -> Graph[str]:
        self._check()
        if not IDENTIFIER.fullmatch(workflow):
            raise ValueError("Expected name@digest from publish_graph")
        path = self.directory / f"{workflow}.json"
        if path.is_symlink() or not path.is_file() or path.stat().st_size > LIMIT:
            raise ValueError(f"Missing or invalid workflow {workflow}")
        graph = Graph[str].model_validate_json(path.read_bytes())
        if identify(workflow.split("@")[0], graph) != workflow:
            raise ValueError(f"Workflow changed on disk: {workflow}")
        return graph

    def publish(self, name: str, graph: Graph[str]) -> str:
        # Revalidate nested mutable mappings even for callers passing model instances.
        graph = Graph[str].model_validate(graph.model_dump())
        workflow = identify(name, graph)
        self._check()
        self.directory.mkdir(exist_ok=True)
        path = self.directory / f"{workflow}.json"
        with NamedTemporaryFile(dir=self.directory) as tmp:
            tmp.write(graph.model_dump_json(indent=2).encode())
            tmp.flush()
            try:
                path.hardlink_to(tmp.name)
            except FileExistsError:
                self.load(workflow)
        return workflow
