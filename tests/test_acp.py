"""Exercise the actual newline-delimited ACP transport using an offline model."""

import asyncio
import json
import sys
from pathlib import Path

_SCRIPT = """
from paxgraph.acp import serve
import asyncio
from pathlib import Path
from pydantic_ai.models.function import FunctionModel

async def respond(messages, info):
    tools = {t.name for t in info.function_tools}
    assert {"create_task", "inspect_task", "delegate_task"} <= tools
    policy = "STANDING_MARKER" in (info.instructions or "")
    yield "With instructions." if policy else "Planner online."

asyncio.run(serve(FunctionModel(stream_function=respond), root=Path.cwd()))
"""


async def exchange(tmp_path):
    proc = await asyncio.create_subprocess_exec(
        sys.executable,
        "-c",
        _SCRIPT,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        cwd=Path(__file__).resolve().parents[1],
    )

    async def rpc(req_id, method, params):
        message = {"jsonrpc": "2.0", "id": req_id, "method": method, "params": params}
        proc.stdin.write(json.dumps(message).encode() + b"\n")
        await proc.stdin.drain()
        updates = []
        while line := await proc.stdout.readline():
            reply = json.loads(line)
            if reply.get("id") == req_id:
                return reply, updates
            updates.append(reply)
        raise AssertionError("ACP server exited before replying")

    try:
        async with asyncio.timeout(30):
            init, _ = await rpc(
                1, "initialize", {"protocolVersion": 1, "clientCapabilities": {}}
            )
            assert init["result"]["agentInfo"]["name"] == "paxgraph"
            caps = init["result"]["agentCapabilities"]
            assert caps["_meta"]["orca.instructions"] is True
            assert not caps.get("loadSession")
            wrong, _ = await rpc(
                2, "session/new", {"cwd": str(tmp_path), "mcpServers": []}
            )
            assert wrong["error"]["code"] == -32602
            root = Path(__file__).resolve().parents[1]
            params = {"cwd": str(root), "mcpServers": []}
            with_policy, _ = await rpc(
                5,
                "session/new",
                {**params, "_meta": {"orca.instructions": "STANDING_MARKER"}},
            )
            new, _ = await rpc(3, "session/new", params)
            reply, updates = await rpc(
                4,
                "session/prompt",
                {
                    "sessionId": new["result"]["sessionId"],
                    "prompt": [{"type": "text", "text": "Are you online?"}],
                },
            )
            assert reply["result"]["stopReason"] == "end_turn", reply
            assert any(
                item["method"] == "session/update"
                and item["params"]["update"].get("content", {}).get("text")
                == "Planner online."
                for item in updates
            ), updates
            for n in (6, 7):
                reply, updates = await rpc(
                    n,
                    "session/prompt",
                    {
                        "sessionId": with_policy["result"]["sessionId"],
                        "prompt": [{"type": "text", "text": "Check policy"}],
                    },
                )
                assert reply["result"]["stopReason"] == "end_turn", reply
                assert any(
                    item["params"]["update"].get("content", {}).get("text")
                    == "With instructions."
                    for item in updates
                ), updates
            proc.stdin.close()
            assert await proc.wait() == 0
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()


def test_acp_stdio(tmp_path):
    asyncio.run(exchange(tmp_path))


def test_pax_login_missing(monkeypatch):
    import httpx2
    import pytest
    from pydantic_ai.exceptions import UserError
    from pydantic_ai.providers import _oauth_provider
    from pydantic_ai_pax import auth

    from paxgraph.acp import resolve_model

    def unexpected_request(request):
        pytest.fail("No network request expected when login is missing")

    def client():
        return httpx2.AsyncClient(transport=httpx2.MockTransport(unexpected_request))

    monkeypatch.setattr(_oauth_provider, "create_async_httpx2_client", client)
    monkeypatch.setattr(auth, "load_codex_credentials", lambda *, account: None)

    async def check():
        assert await resolve_model("openai-chat:qwen4") == "openai-chat:qwen4"
        model = await resolve_model("openai-codex:test-model")
        assert model.model_name == "test-model"
        with pytest.raises(UserError, match="login openai-codex"):
            await model.provider._load_if_needed()

    asyncio.run(check())
