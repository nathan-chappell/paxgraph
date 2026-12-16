import json
import os
import re
import subprocess
from pathlib import Path

from .store import Conflict, Snapshot, check_write

PREFIX = "paxgraph/v1 "
AUTHOR = "@paxgraph"


class Backlog:
    """Cooperative locking across local workers using the same project root."""

    def __init__(self, root: Path):
        self.root = root.resolve()

    def cli(self, *args: str) -> str:
        env = dict(os.environ, BACKLOG_CWD=str(self.root))
        p = subprocess.run(
            ["backlog", "task", *args],
            cwd=self.root,
            check=False,
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
        )
        if p.returncode:
            raise ValueError((p.stderr or p.stdout or "Backlog CLI failed")[:800])
        return p.stdout

    def read(self, task: str) -> dict:
        if not re.fullmatch(r"[A-Z]+-\d+(?:\.\d+)*", task):
            raise ValueError("Expected a task ID such as TASK-42")
        info = json.loads(self.cli("view", task, "--json"))
        if info.get("schemaVersion") != 1 or info["task"]["id"] != task:
            raise ValueError("Unexpected Backlog task or schema")
        return info["task"]

    def latest(self, info: dict) -> Snapshot | None:
        last = None
        for c in info["comments"]:
            if c["author"] != AUTHOR or not c["body"].startswith(PREFIX):
                continue
            entry = Snapshot.model_validate_json(c["body"][len(PREFIX) :])
            expected = 0 if last is None else last.state.revision + 1
            if (
                entry.task != info["id"]
                or entry.state.revision != expected
                or (last and last.workflow != entry.workflow)
            ):
                raise Conflict(
                    "Inconsistent checkpoint history. Inspect task comments."
                )
            last = entry
        return last

    def load(self, task: str) -> tuple[str, Snapshot | None]:
        info = self.read(task)
        brief = f"{task}: {info['title']}\n{info['description'] or ''}\nCriteria: {info['acceptanceCriteria']}"
        return brief, self.latest(info)

    def save(self, previous: Snapshot | None, entry: Snapshot) -> None:
        import fcntl

        body = PREFIX + entry.model_dump_json()
        if len(body.encode()) > 48_000:
            raise ValueError("Checkpoint exceeds 48 KB. Store large artifacts by path.")
        # Directory flock avoids a tracked lock file. Never hold it during inference.
        fd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            current = self.latest(self.read(entry.task))
            check_write(current, previous, entry)
            self.cli("edit", entry.task, "--comment", body, "--comment-author", AUTHOR)
            if self.latest(self.read(entry.task)) != entry:
                raise Conflict("Could not verify the checkpoint. Reopen the task.")
        finally:
            os.close(fd)
