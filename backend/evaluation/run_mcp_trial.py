"""Phase 9 trial: a real MCP client starts the NEXUS MCP server as its own process and uses it against a running NEXUS.

Use only with a NEXUS on the disposable test database. It registers a made-up account, makes records, makes keys,
and saves what happened. Run:  python -m evaluation.run_mcp_trial http://127.0.0.1:8001 OUT.json
"""

import asyncio
import json
import secrets
import sys
import time
from pathlib import Path

import httpx
from mcp import Client, StdioServerParameters


BACKEND = Path(__file__).resolve().parents[1]


def text_of(result) -> str:
    return "".join(getattr(item, "text", "") for item in result.content)


async def trial(url: str) -> dict:
    api = httpx.Client(base_url=url, timeout=30)
    email = f"mcp-trial-{secrets.token_hex(4)}@example.com"
    password = secrets.token_urlsafe(18)
    api.post("/auth/register", json={"name": "MCP trial", "email": email, "age": 30, "password": password}).raise_for_status()
    token = api.post("/auth/login", data={"username": email, "password": password}).json()["access_token"]
    owner = {"Authorization": f"Bearer {token}"}
    project = api.post("/work/projects", json={"title": "Garden shed"}, headers=owner).json()
    for title, due in (("Buy timber", "2026-12-22"), ("Paint the door", "2026-12-28")):
        api.post(f"/work/projects/{project['id']}/tasks", json={
            "title": title, "estimated_minutes_low": 60, "estimated_minutes_high": 90, "due_date": due,
        }, headers=owner).raise_for_status()
    read_key = api.post("/integrations/mcp-keys", json={"name": "Trial reader", "scope": "read"}, headers=owner).json()
    propose_key = api.post("/integrations/mcp-keys", json={"name": "Trial proposer", "scope": "propose"}, headers=owner).json()
    steps: list[dict] = []

    def server(key: str) -> StdioServerParameters:
        return StdioServerParameters(
            command=sys.executable, args=["-m", "mcp_server.nexus_mcp"], cwd=str(BACKEND),
            env={"NEXUS_MCP_KEY": key, "NEXUS_API_URL": url, "PYTHONPATH": str(BACKEND)},
        )

    async def step(client, name, arguments, label):
        started = time.perf_counter()
        result = await client.call_tool(name, arguments)
        steps.append({
            "step": label, "tool": name, "is_error": bool(result.is_error), "seconds": round(time.perf_counter() - started, 2),
            "text": text_of(result)[:600],
        })
        return result

    async with Client(server(read_key["token"])) as client:
        read_tools = [tool.name for tool in (await client.list_tools()).tools]
        await step(client, "pending_tasks", {"limit": 5}, "read key reads open tasks")
        await step(client, "project_progress", {"project": "Garden shed"}, "read key reads a project by name")
        await step(client, "propose_complete_task", {"task": "Buy timber"}, "read key tries to propose")

    async with Client(server(propose_key["token"])) as client:
        propose_tools = [tool.name for tool in (await client.list_tools()).tools]
        proposed = await step(client, "propose_complete_task", {"task": "Buy timber"}, "propose key proposes completing a task")
        action_id = json.loads(text_of(proposed).split("<nexus-data>\n", 1)[1].rsplit("\n</nexus-data>", 1)[0])["action"]["id"]
        await step(client, "proposal_status", {"action_id": action_id}, "status before the owner decides")
        before = [task["status"] for task in api.get("/work/tasks", headers=owner).json() if task["title"] == "Buy timber"]
        api.post(f"/assistant/actions/{action_id}/approve", json={}, headers=owner).raise_for_status()
        await step(client, "proposal_status", {"action_id": action_id}, "status after the owner approved in NEXUS")
        after = [task["status"] for task in api.get("/work/tasks", headers=owner).json() if task["title"] == "Buy timber"]
        await step(client, "propose_delete_task", {"task": "Paint the door"}, "propose key proposes a delete")

    api.post(f"/integrations/mcp-keys/{read_key['id']}/revoke", headers=owner).raise_for_status()
    async with Client(server(read_key["token"])) as client:
        try:
            await client.list_tools()
            revoked = "listed tools"
        except Exception as error:  # The server cannot start its tool list without a working key.
            revoked = f"refused: {type(error).__name__}"

    activity = api.get("/integrations/mcp-activity", headers=owner).json()
    calendar = api.get("/integrations/calendar.ics", headers=owner)
    return {
        "read_key_tools": read_tools, "propose_key_tools": propose_tools, "steps": steps,
        "task_status_before_approval": before, "task_status_after_approval": after, "revoked_key": revoked,
        "activity": [{"operation": item["operation"], "tool": item["tool_name"], "status": item["status"]} for item in activity],
        "calendar_events": calendar.text.count("BEGIN:VEVENT"), "calendar_type": calendar.headers.get("content-type"),
    }


if __name__ == "__main__":
    outcome = asyncio.run(trial(sys.argv[1]))
    Path(sys.argv[2]).write_text(json.dumps(outcome, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(outcome, indent=1, ensure_ascii=False)[:6000])
