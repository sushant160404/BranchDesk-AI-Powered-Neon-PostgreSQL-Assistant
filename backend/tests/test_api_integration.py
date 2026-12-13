"""End-to-end tests through the FastAPI app with the real LangGraph agent, the real local FastMCP server (stdio)
and a real Streamable-HTTP connection to the mock hosted Neon MCP server. Only Gemini is scripted."""
import asyncio

import pytest
from fastapi.testclient import TestClient

import conftest as h
from agent import AgentRuntime
from config import get_settings

ALPHA = {"project_id": "proj-alpha-1234", "project_name": "Alpha Store"}
BETA = {"project_id": "proj-beta-5678", "project_name": "Beta Analytics"}


@pytest.fixture(scope="module")
def client():
    import main

    with TestClient(main.app) as c:
        yield c


def chat(client, message, conv="conv-aaaaaaaa", project=ALPHA):
    return client.post("/chat", json={"message": message, "conversation_id": conv, **project})


# ----------------------------------------------------------------- 1-4: health / auth / projects

def test_health(client):
    body = client.get("/health").json()
    assert body["status"] == "ok" and body["neon_configured"] and body["gemini_configured"]


def test_projects_listing(client):
    body = client.get("/projects").json()
    assert body["count"] == 2
    p = body["projects"][0]
    assert {"id", "name", "region", "pg_version"} <= set(p)
    assert get_settings().neon_api_key not in client.get("/projects").text


def test_projects_invalid_key(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "neon_api_key", "invalid")
    r = client.get("/projects")
    assert r.status_code == 401 and r.json()["detail"]["error_type"] == "auth_error"


# ----------------------------------------------------------------- 5-7: tables, schema, records

def test_list_tables_uses_hosted_mcp_scoped_readonly(client):
    h.HOSTED_CALLS.clear()
    r = chat(client, "list tables")
    assert r.status_code == 200, r.text
    body = r.json()
    step = body["tool_calls"][0]
    assert step["name"] == "run_sql" and step["server"] == "neon-mcp" and step["status"] == "success"
    assert "users" in body["response"] and "products" in body["response"]
    call = h.HOSTED_CALLS[-1]
    assert call["projectId"] == "proj-alpha-1234" and call["readonly"] == "true"
    assert call["auth"] == f"Bearer {h.TEST_NEON_KEY}"


def test_count_records(client):
    body = chat(client, "count users").json()
    assert "250" in body["response"]
    assert body["tool_calls"][0]["args"]["sql"].lower().startswith("select count")
    assert body["tool_calls"][0]["duration_ms"] is not None


def test_tools_exposed_to_agent_are_safe(client):
    h.SEEN_SYSTEM_PROMPTS.clear()
    chat(client, "hello there", conv="conv-tools-01")
    prompt = h.SEEN_SYSTEM_PROMPTS[-1]
    for allowed in ("run_sql", "inspect_database", "neon_cli", "neon_rest_get", "get_neon_project_summary"):
        assert allowed in prompt
    for denied in ("create_project", "run_sql_transaction", "list_projects", "list_neon_projects"):
        assert denied not in prompt
    assert "Alpha Store" in prompt and "proj-alpha-1234" in prompt


# ----------------------------------------------------------------- local tools through the agent

def test_cli_tool_reports_missing_cli_through_agent(client):
    body = chat(client, "cli branches", conv="conv-cli-0001").json()
    step = body["tool_calls"][0]
    assert step["name"] == "neon_cli" and step["server"] == "local"
    assert step["status"] == "error"  # neonctl is not installed in the test environment


def test_rest_tool_scoped_to_selected_project(client):
    ok = chat(client, "rest ok", conv="conv-rest-001").json()["tool_calls"][0]
    assert ok["status"] == "success" and "br-main-1" in ok["result_preview"]
    other = chat(client, "rest other", conv="conv-rest-002").json()["tool_calls"][0]
    assert other["status"] == "error" and "selected project" in other["error"]


# ----------------------------------------------------------------- safety guards

def test_write_sql_is_blocked_before_reaching_neon(client):
    h.HOSTED_CALLS.clear()
    step = chat(client, "drop it", conv="conv-drop-001").json()["tool_calls"][0]
    assert step["status"] == "error" and "read-only" in step["error"].lower()
    assert h.HOSTED_CALLS == []


def test_other_project_argument_is_blocked(client):
    h.HOSTED_CALLS.clear()
    step = chat(client, "other project", conv="conv-other-01").json()["tool_calls"][0]
    assert step["status"] == "error" and "scoped" in step["error"]
    assert h.HOSTED_CALLS == []
    step = chat(client, "summary please", conv="conv-other-02").json()["tool_calls"][0]
    assert step["status"] == "error"


def test_unknown_project_rejected(client):
    r = chat(client, "hi", project={"project_id": "proj-evil-0000", "project_name": "x"})
    assert r.status_code == 404 and r.json()["detail"]["error_type"] == "project_not_found"


def test_request_validation(client):
    assert client.post("/chat", json={"message": "", **ALPHA, "conversation_id": "conv-aaaaaaaa"}).status_code == 422
    assert client.post("/chat", json={"message": "x", "project_id": "bad id!", "project_name": "n", "conversation_id": "conv-aaaaaaaa"}).status_code == 422
    assert client.post("/chat", json={"message": "x", **ALPHA, "conversation_id": "short"}).status_code == 422


# ----------------------------------------------------------------- 8-9, 14: follow-ups, context, isolation

def test_conversation_memory_and_project_isolation(client):
    conv = "conv-memory-01"
    assert "humans_seen=1" in chat(client, "first question", conv=conv).json()["response"]
    assert "humans_seen=2" in chat(client, "follow up", conv=conv).json()["response"]
    # same conversation id, different project: must start with no history
    assert "humans_seen=1" in chat(client, "hello", conv=conv, project=BETA).json()["response"]
    # and the original project's history is untouched
    assert "humans_seen=3" in chat(client, "again", conv=conv).json()["response"]
    # a new conversation starts fresh
    assert "humans_seen=1" in chat(client, "new", conv="conv-memory-02").json()["response"]


def test_each_project_gets_its_own_hosted_connection(client):
    h.HOSTED_CALLS.clear()
    chat(client, "list tables", conv="conv-switch-01", project=ALPHA)
    chat(client, "list tables", conv="conv-switch-02", project=BETA)
    ids = [c["projectId"] for c in h.HOSTED_CALLS if c["tool"] == "run_sql"]
    assert ids == ["proj-alpha-1234", "proj-beta-5678"]


# ----------------------------------------------------------------- 13: Gemini errors

def test_gemini_rate_limit(client):
    r = chat(client, "raise429", conv="conv-err-0001")
    assert r.status_code == 429 and r.json()["detail"]["error_type"] == "gemini_rate_limit"


def test_gemini_invalid_key(client):
    r = chat(client, "badkey", conv="conv-err-0002")
    assert r.status_code == 502 and r.json()["detail"]["error_type"] == "gemini_auth"
    assert "GEMINI_API_KEY" in r.json()["detail"]["hint"]


# ----------------------------------------------------------------- 12: MCP connection failure

def test_hosted_mcp_down_degrades_gracefully():
    settings = get_settings().model_copy(update={"neon_mcp_url": "http://127.0.0.1:1/mcp"})

    async def run():
        rt = AgentRuntime(settings)
        try:
            return await rt.chat(project_id="proj-alpha-1234", project_name="Alpha Store", message="hello", conversation_id="conv-down-001")
        finally:
            await rt.aclose()

    result = asyncio.run(run())
    assert result["warnings"] and "hosted MCP" in result["warnings"][0]
    assert "plain answer" in result["response"]


def test_missing_keys_give_clear_config_error():
    async def run():
        rt = AgentRuntime(get_settings().model_copy(update={"gemini_api_key": ""}))
        await rt.chat(project_id="proj-alpha-1234", project_name="x", message="hi", conversation_id="conv-cfg-0001")

    from agent import AgentError

    with pytest.raises(AgentError) as exc:
        asyncio.run(run())
    assert exc.value.kind == "config" and "GEMINI_API_KEY" in exc.value.message
