"""BranchDesk FastAPI backend.

Endpoints:
  GET  /health    backend availability and configuration status
  GET  /projects  Neon projects accessible with the server-side API key (for the project selector)
  POST /chat      send a message to the LangGraph agent for the selected project
"""
from __future__ import annotations

import asyncio
import logging
import time
import uuid
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator

from agent import AgentError, AgentRuntime
from config import configure_logging, get_settings
from neon_api import NeonAPIError, list_projects

configure_logging()
logger = logging.getLogger("branchdesk")
settings = get_settings()

_NEON_STATUS = {
    "auth_error": 401,
    "org_required": 400,
    "invalid_input": 422,
    "not_found": 404,
    "rate_limited": 429,
    "timeout": 504,
    "connection_error": 502,
}


class ProjectsCache:
    """Short-lived cache so every chat message does not re-list projects."""

    def __init__(self, ttl_seconds: float = 30.0):
        self._ttl = ttl_seconds
        self._data: list[dict[str, Any]] | None = None
        self._at = 0.0
        self._lock = asyncio.Lock()

    async def get(self, force: bool = False) -> list[dict[str, Any]]:
        async with self._lock:
            if force or self._data is None or time.monotonic() - self._at > self._ttl:
                self._data = await list_projects()
                self._at = time.monotonic()
            return self._data


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.agent = AgentRuntime(settings)
    app.state.projects = ProjectsCache()
    logger.info("BranchDesk API started")
    yield
    await app.state.agent.aclose()
    logger.info("BranchDesk API stopped")


app = FastAPI(title="BranchDesk API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type"],
)


# --------------------------------------------------------------------------- #
# Error handling
# --------------------------------------------------------------------------- #


def _error(status: int, kind: str, message: str, hint: str | None = None) -> JSONResponse:
    detail: dict[str, Any] = {"error_type": kind, "message": message}
    if hint:
        detail["hint"] = hint
    return JSONResponse(status_code=status, content={"detail": detail})


@app.exception_handler(NeonAPIError)
async def neon_error_handler(_: Request, exc: NeonAPIError):
    return _error(_NEON_STATUS.get(exc.kind, 502), exc.kind, exc.message, exc.hint)


@app.exception_handler(AgentError)
async def agent_error_handler(_: Request, exc: AgentError):
    return _error(exc.status, exc.kind, exc.message, exc.hint)


@app.exception_handler(RequestValidationError)
async def validation_error_handler(_: Request, exc: RequestValidationError):
    fields = ", ".join(".".join(str(p) for p in e["loc"][1:]) or "body" for e in exc.errors())
    return _error(422, "validation_error", f"Invalid request: check {fields}.")


@app.exception_handler(Exception)
async def unhandled_error_handler(_: Request, exc: Exception):
    logger.exception("Unhandled error: %s", type(exc).__name__)
    return _error(500, "internal_error", "Unexpected server error.")


# --------------------------------------------------------------------------- #
# Models
# --------------------------------------------------------------------------- #


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    project_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{1,63}$")
    project_name: str = Field(min_length=1, max_length=200)
    conversation_id: str = Field(pattern=r"^[A-Za-z0-9_-]{8,64}$")

    @field_validator("message")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("message must not be blank")
        return v


class ToolCallInfo(BaseModel):
    id: str
    name: str
    server: str
    args: dict[str, Any]
    status: str
    duration_ms: int | None = None
    result_preview: str = ""
    error: str | None = None


class ChatResponse(BaseModel):
    response: str
    conversation_id: str
    project_id: str
    project_name: str
    tool_calls: list[ToolCallInfo]
    warnings: list[str] = []


# --------------------------------------------------------------------------- #
# Routes
# --------------------------------------------------------------------------- #


@app.get("/health")
async def health(request: Request) -> dict[str, Any]:
    return {
        "status": "ok",
        "service": "branchdesk-api",
        "neon_configured": bool(settings.neon_api_key),
        "gemini_configured": bool(settings.gemini_api_key),
        "gemini_model": settings.gemini_model,
        "agent": request.app.state.agent.status(),
    }


@app.get("/projects")
async def get_projects(request: Request) -> dict[str, Any]:
    projects = await request.app.state.projects.get(force=True)
    return {"projects": projects, "count": len(projects)}


@app.post("/chat", response_model=ChatResponse)
async def chat(body: ChatRequest, request: Request) -> ChatResponse:
    request_id = uuid.uuid4().hex[:8]
    started = time.perf_counter()
    cache: ProjectsCache = request.app.state.projects

    # Validate the selected project against what this API key can actually access.
    projects = await cache.get()
    project = next((p for p in projects if p["id"] == body.project_id), None)
    if project is None:
        projects = await cache.get(force=True)
        project = next((p for p in projects if p["id"] == body.project_id), None)
    if project is None:
        return _error(  # type: ignore[return-value]
            404, "project_not_found", "That project was not found or is not accessible with the configured Neon API key."
        )
    project_name = project.get("name") or body.project_name  # trust Neon, not the client

    logger.info("[%s] chat project=%s conv=%s msg_len=%d", request_id, body.project_id, body.conversation_id[:8], len(body.message))
    result = await request.app.state.agent.chat(
        project_id=body.project_id,
        project_name=project_name,
        message=body.message,
        conversation_id=body.conversation_id,
    )
    logger.info(
        "[%s] done in %.1fs tools=%s",
        request_id,
        time.perf_counter() - started,
        [t["name"] for t in result["tool_calls"]],
    )
    return ChatResponse(project_name=project_name, **result)
