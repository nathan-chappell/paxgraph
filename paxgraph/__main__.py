"""List workers, inspect a graph or print a Mermaid diagram. No model needed."""

import argparse
from pathlib import Path

from .catalogue import CATALOGUE
from .library import Library


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "worker", nargs="?", help="Worker name or published workflow ID"
    )
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--mermaid", action="store_true")
    args = parser.parse_args()
    library = Library(args.root)
    if not args.worker:
        for name, profile in CATALOGUE.items():
            print(f"{name:15} {profile.capability:12} {profile.description}")
        for key in library.names():
            print(key)
        return
    try:
        graph = (
            CATALOGUE[args.worker].graph
            if args.worker in CATALOGUE
            else library.load(args.worker)
        )
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    if args.mermaid:
        print("stateDiagram-v2")
        print(f"    [*] --> s_{graph.initial}")
        for key, stage in graph.stages.items():
            print(f'    state "{key}" as s_{key}')
            for dest in stage.transitions:
                print(f"    s_{key} --> s_{dest}")
            if not stage.transitions:
                print(f"    s_{key} --> [*]")
    else:
        print(graph.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
