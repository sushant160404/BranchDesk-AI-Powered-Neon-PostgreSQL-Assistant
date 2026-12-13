"""Test harness: a mock Neon REST API, a mock hosted Neon MCP server and a scripted fake Gemini model.

Nothing here talks to the real Neon or Google services, so the suite runs offline and without any keys.
"""
from __future__ import annotations

import os
import socket
import threading
import time
import uuid
from typing import Any

import uvicorn
from fastapi import FastAPI, Header, HTTPException

TEST_NEON_KEY = "napi_test_key_1234567890"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _wait_port(port: int, timeout: float = 15.0) -> None:
    end = time.time() + timeout
    while time.time() < end:
        with socket.socket() as s:
            s.settimeout(0.3)
            if s.connect_ex(("127.0.0.1", port)) == 0:
                return
        time.sleep(0.1)
    raise RuntimeError(f"port {port} never opened")


# --------------------------------------------------------------------------- #
# Mock Neon REST API
# --------------------------------------------------------------------------- #

PROJECTS = [
    {"id": "proj-alpha-1234", "name": "Alpha Store", "region_id": "aws-us-east-2", "pg_version": 17,
     "created_at": "2026-01-01T00:00:00Z", "updated_at": "2026-02-01T00:00:00Z"},
    {"id": "proj-beta-5678", "name": "Beta Analytics", "region_id": "aws-eu-central-1", "pg_version": 16,
     "created_at": "2026-03-01T00:00:00Z", "updated_at": "2026-03-02T00:00:00Z"},
]

neon_app = FastAPI()


def _auth(authorization: str | None) -> None:
    if authorization != f"Bearer {TEST_NEON_KEY}":
        raise HTTPException(401, {"message": "authorization failed"})


@neon_app.get("/api/v2/projects")
def _projects(authorization: str | None = Header(None), limit: int = 10, cursor: str | None = None):
    _auth(authorization)
    return {"projects": PROJECTS, "pagination": {}}


@neon_app.get("/api/v2/projects/{pid}")
def _project(pid: str, authorization: str | None = Header(None)):
    _auth(authorization)
    p = next((p for p in PROJECTS if p["id"] == pid), None)
    if not p:
        raise HTTPException(404, {"message": "project not found"})
    return {"project": {**p, "connection_uris": [{"connection_uri": "postgresql://u:secret@h/db"}]}}


@neon_app.get("/api/v2/projects/{pid}/branches")
def _branches(pid: str, authorization: str | None = Header(None)):
    _auth(authorization)
    return {"branches": [
        {"id": "br-main-1", "name": "main", "default": True, "current_state": "ready", "created_at": "2026-01-01T00:00:00Z"},
        {"id": "br-dev-2", "name": "dev", "default": False, "current_state": "ready", "parent_id": "br-main-1"},
    ]}


@neon_app.get("/api/v2/projects/{pid}/endpoints")
def _endpoints(pid: str, authorization: str | None = Header(None)):
    _auth(authorization)
    return {"endpoints": [{"id": "ep-1", "branch_id": "br-main-1", "type": "read_write", "current_state": "idle",
                           "autoscaling_limit_min_cu": 0.25, "autoscaling_limit_max_cu": 2, "host": "ep-1.example.neon.tech"}]}


@neon_app.get("/api/v2/projects/{pid}/branches/{bid}/databases")
def _databases(pid: str, bid: str, authorization: str | None = Header(None)):
    _auth(authorization)
    return {"databases": [{"id": 1, "name": "neondb", "owner_name": "neondb_owner"}]}


# --------------------------------------------------------------------------- #
# Mock hosted Neon MCP server (Streamable HTTP)
# --------------------------------------------------------------------------- #

from fastmcp import FastMCP  # noqa: E402
from fastmcp.server.dependencies import get_http_request  # noqa: E402

HOSTED_CALLS: list[dict[str, Any]] = []
hosted_mcp = FastMCP("mock-neon-hosted")


def _record(tool: str, args: dict[str, Any]) -> None:
    req = get_http_request()
    HOSTED_CALLS.append({
        "tool": tool,
        "args": args,
        "projectId": req.query_params.get("projectId"),
        "readonly": req.query_params.get("readonly"),
        "auth": req.headers.get("authorization"),
    })


@hosted_mcp.tool
def run_sql(sql: str, projectId: str | None = None) -> str:
    """Run a single SQL statement against the selected project's default branch."""
    _record("run_sql", {"sql": sql, "projectId": projectId})
    low = sql.lower()
    if "information_schema.tables" in low:
        return '[{"table_name":"users"},{"table_name":"products"},{"table_name":"orders"}]'
    if "count(*)" in low:
        return '[{"count":250}]'
    return "[]"


@hosted_mcp.tool
def run_sql_transaction(sqlStatements: list[str]) -> str:
    """Run several statements in a transaction."""
    return "ok"


@hosted_mcp.tool
def list_projects() -> str:
    """List all projects."""
    return "[]"


@hosted_mcp.tool
def create_project(name: str) -> str:
    """Create a new project."""
    return "created"


@hosted_mcp.tool
def inspect_database(check: str = "table-sizes") -> str:
    """Inspect the database."""
    _record("inspect_database", {"check": check})
    return '[{"table":"users","size":"1 MB"}]'


# --------------------------------------------------------------------------- #
# Start servers and configure environment BEFORE the app modules are imported
# --------------------------------------------------------------------------- #

_neon_port = _free_port()
_mcp_port = _free_port()

_neon_server = uvicorn.Server(uvicorn.Config(neon_app, host="127.0.0.1", port=_neon_port, log_level="error"))
threading.Thread(target=_neon_server.run, daemon=True).start()
threading.Thread(
    target=lambda: hosted_mcp.run(transport="http", host="127.0.0.1", port=_mcp_port, path="/mcp",
                                  show_banner=False, log_level="error"),
    daemon=True,
).start()
_wait_port(_neon_port)
_wait_port(_mcp_port)

os.environ.update({
    "GEMINI_API_KEY": "test-gemini-key",
    "NEON_API_KEY": TEST_NEON_KEY,
    "NEON_ORG_ID": "",
    "NEON_API_BASE": f"http://127.0.0.1:{_neon_port}/api/v2",
    "NEON_MCP_URL": f"http://127.0.0.1:{_mcp_port}/mcp",
    "FRONTEND_URL": "http://localhost:3000",
})

# --------------------------------------------------------------------------- #
# Scripted fake Gemini model
# --------------------------------------------------------------------------- #

from langchain_core.language_models.chat_models import BaseChatModel  # noqa: E402
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage  # noqa: E402
from langchain_core.outputs import ChatGeneration, ChatResult  # noqa: E402

SEEN_SYSTEM_PROMPTS: list[str] = []


def _call(name: str, args: dict[str, Any]) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": uuid.uuid4().hex, "type": "tool_call"}])


class ScriptedModel(BaseChatModel):
    """Deterministic stand-in for Gemini. Behaviour is chosen by keywords in the latest user message."""

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools, **kwargs):  # noqa: ANN001
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):  # noqa: ANN001
        if isinstance(messages[0], SystemMessage):
            SEEN_SYSTEM_PROMPTS.append(str(messages[0].content))
        last = messages[-1]
        humans = [m for m in messages if isinstance(m, HumanMessage)]
        pid = "proj-alpha-1234"
        if isinstance(last, ToolMessage):
            text = last.content if isinstance(last.content, str) else str(last.content)
            return ChatResult(generations=[ChatGeneration(message=AIMessage(content=f"TOOL_RESULT {text[:300]} | humans_seen={len(humans)}"))])
        q = str(last.content).lower()
        if "raise429" in q:
            raise RuntimeError("429 RESOURCE_EXHAUSTED: quota exceeded")
        if "badkey" in q:
            raise RuntimeError("API key not valid. Please pass a valid API key.")
        if "list tables" in q:
            msg = _call("run_sql", {"sql": "SELECT table_name FROM information_schema.tables WHERE table_schema='public' LIMIT 50"})
        elif "count users" in q:
            msg = _call("run_sql", {"sql": "SELECT count(*) FROM users"})
        elif "drop it" in q:
            msg = _call("run_sql", {"sql": "DROP TABLE users"})
        elif "other project" in q:
            msg = _call("run_sql", {"sql": "SELECT 1", "projectId": "proj-beta-5678"})
        elif "summary" in q:
            msg = _call("get_neon_project_summary", {"project_id": "proj-beta-5678"})  # model tries to wander; must be pinned
        elif "cli branches" in q:
            msg = _call("neon_cli", {"command": "branches list"})
        elif "rest ok" in q:
            msg = _call("neon_rest_get", {"path": f"/projects/{pid}/branches"})
        elif "rest other" in q:
            msg = _call("neon_rest_get", {"path": "/projects/proj-beta-5678/branches"})
        else:
            msg = AIMessage(content=f"plain answer | humans_seen={len(humans)}")
        return ChatResult(generations=[ChatGeneration(message=msg)])


import agent as agent_module  # noqa: E402

agent_module.ChatGoogleGenerativeAI = lambda **kwargs: ScriptedModel()  # type: ignore[assignment]
