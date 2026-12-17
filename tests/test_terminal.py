"""Drive the installed Pax TUI with a real terminal and a local model stub."""

import json
import os
import select
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

CLI = Path(sys.executable).with_name("paxgraph")


def test_unstarted_task(repo):
    result = subprocess.run(
        [CLI, "resume", "task-1"],
        cwd=repo.root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 2
    assert "no checkpoint" in result.stderr
    info = subprocess.check_output([CLI, "status", "task-1", "--json"], cwd=repo.root)
    assert json.loads(info)["checkpoint"] is None


@pytest.mark.skipif(os.name != "posix", reason="Requires a pseudo-terminal")
@pytest.mark.parametrize("interrupt", [b"\x03", b"\x1b"], ids=["ctrl-c", "esc"])
def test_interrupt_steer_and_resume(repo, interrupt):
    import termios

    requests = []
    release = threading.Event()

    class Model(BaseHTTPRequestHandler):
        def do_POST(self):
            data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()

            def chunk(reason, **delta):
                event = {
                    "id": "chatcmpl-demo",
                    "object": "chat.completion.chunk",
                    "created": 1,
                    "model": "mock",
                    "choices": [
                        {
                            "index": 0,
                            "delta": dict(role="assistant", **delta),
                            "finish_reason": reason,
                        }
                    ],
                }
                self.wfile.write(f"data: {json.dumps(event)}\n\n".encode())
                self.wfile.flush()

            names = {t["function"]["name"] for t in data.get("tools", [])}
            if "final_result" in names:  # Pax also asks for a conversation title.
                chunk("stop", content="Demo")
            else:
                requests.append(data["messages"])
                if len(requests) == 1:
                    args = json.dumps(
                        {"stage": "evidence", "reason": "Defined the question"}
                    )
                    chunk(
                        "tool_calls",
                        tool_calls=[
                            {
                                "index": 0,
                                "id": "step",
                                "type": "function",
                                "function": {"name": "transition", "arguments": args},
                            }
                        ],
                    )
                elif len(requests) == 2:
                    chunk(None, content="Investigating now\n\n")
                    release.wait(45)
                    return
                else:
                    chunk("stop", content="Steered")
            self.wfile.write(b"data: [DONE]\n\n")

    with ThreadingHTTPServer(("127.0.0.1", 0), Model) as server:
        env = {
            "PATH": os.environ["PATH"],
            "HOME": str(repo.root),
            "XDG_CONFIG_HOME": str(repo.root),
            "TERM": "xterm-256color",
            "LANG": "C.UTF-8",
            "PYDANTIC_AI_NO_VERSION_CHECK": "1",
            "OPENAI_BASE_URL": f"http://127.0.0.1:{server.server_port}/v1",
            "OPENAI_API_KEY": "local",
        }
        flags = ["--model", "openai-chat:mock", "--no-coding", "--request-limit", "5"]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        master, slave = os.openpty()
        termios.tcsetwinsize(slave, (34, 105))

        def expect(text):
            output = bytearray()
            deadline = time.monotonic() + 30
            while text not in output:
                remaining = deadline - time.monotonic()
                assert (
                    remaining > 0 and select.select([master], [], [], remaining)[0]
                ), output[-600:]
                output.extend(os.read(master, 65536))

        try:
            with subprocess.Popen(
                [CLI, "run", "researcher", "TASK-1", *flags, "--prompt", "Begin here"],
                cwd=repo.root,
                env=env,
                stdin=slave,
                stdout=slave,
                stderr=slave,
                start_new_session=True,
            ) as child:
                try:
                    expect(b"Investigating")
                    os.write(master, interrupt)
                    expect(b"Interrupted. Type what to do instead.")
                    os.write(master, b"Try the control group\r")
                    expect(b"Steered")
                    os.write(master, b"/exit\r")
                    expect(b"Goodbye")
                    assert child.wait(timeout=10) == 0
                finally:
                    child.kill()

            assert len(requests) == 3
            history = requests[2]
            assert [m["content"] for m in history if m["role"] == "user"] == [
                "Work on the assigned Backlog task TASK-1. Continue from its checkpoint. Begin here",
                "Try the control group",
            ]
            assert "Investigating" in str(history)
            status = subprocess.check_output(
                [CLI, "status", "TASK-1", "--json"], cwd=repo.root
            )
            checkpoint = json.loads(status)["checkpoint"]
            assert checkpoint["state"]["stage"] == "evidence"
            assert checkpoint["state"]["revision"] == 1
            result = subprocess.run(
                [CLI, "resume", "TASK-1", *flags],
                cwd=repo.root,
                env=env,
                capture_output=True,
                timeout=30,
                check=True,
            )
            assert json.loads(result.stdout) == {"output": "Steered"}
            assert len(requests) == 4
            assert "Defined the question" in str(requests[-1])
            assert "Try the control group" not in str(requests[-1])
            assert repo.latest(repo.read("TASK-1")).state.revision == 1
        finally:
            release.set()
            os.close(slave)
            os.close(master)
            server.shutdown()
            thread.join()
