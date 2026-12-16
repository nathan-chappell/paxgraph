import shutil
import subprocess

import pytest

from paxgraph import Backlog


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
