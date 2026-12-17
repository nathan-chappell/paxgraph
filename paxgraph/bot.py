"""Compatibility entry point for one-shot workers. Prefer paxgraph run --headless."""

import argparse

from .cli import add_worker_options, dispatch


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "--worker", help="Defaults to the checkpoint's worker or implementer"
    )
    add_worker_options(parser, require_root=True)
    parser.set_defaults(command="run", headless=True)
    return dispatch(parser)


if __name__ == "__main__":
    raise SystemExit(main())
