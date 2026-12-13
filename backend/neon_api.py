"""Thin async client for the Neon REST API (https://api-docs.neon.tech).

Shared by the FastAPI app (project listing / validation) and the local MCP server
(neon_rest_get, list_neon_projects, get_neon_project_summary). The API key is read
from the environment on the server only and is never returned in any output.
"""
from __future__ import annotations

import re
from typing import Any

import httpx

from config import get_settings

# --------------------------------------------------------------------------- #
# Redaction
# --------------------------------------------------------------------------- #

_SECRET_PATTERNS = [
    re.compile(r"napi_[A-Za-z0-9]{8,}"),
    re.compile(r"postgres(?:ql)?://[^\s\"'<>]+", re.I),
    re.compile(r"AIza[0-9A-Za-z_\-]{20,}"),
    re.compile(r"(?i)bearer\s+[A-Za-z0-9._\-]{12,}"),
]
_SECRET_KEYS = {
    "password",
    "connection_uri",
    "connection_uris",
    "connection_parameters",
    "api_key",
    "apikey",
    "token",
    "secret",
    "authorization",
}


def redact_text(text: str) -> str:
    for pattern in _SECRET_PATTERNS:
        text = pattern.sub("[redacted]", text)
    return text


def redact(obj: Any) -> Any:
    """Recursively redact secrets from JSON-like data."""
    if isinstance(obj, str):
        return redact_text(obj)
    if isinstance(obj, list):
        return [redact(v) for v in obj]
    if isinstance(obj, dict):
        return {
            k: ("[redacted]" if str(k).lower() in _SECRET_KEYS else redact(v))
            for k, v in obj.items()
        }
    return obj


# --------------------------------------------------------------------------- #
# Errors
# --------------------------------------------------------------------------- #

PROJECT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{1,63}$")


class NeonAPIError(Exception):
    """Raised for any failure talking to Neon. `message` is safe to show to users."""

    def __init__(self, message: str, *, kind: str = "api_error", status: int | None = None, hint: str | None = None):
        super().__init__(message)
        self.message = message
        self.kind = kind
        self.status = status
        self.hint = hint

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"ok": False, "error_type": self.kind, "message": self.message}
        if self.status is not None:
            out["status_code"] = self.status
        if self.hint:
            out["hint"] = self.hint
        return out


# --------------------------------------------------------------------------- #
# HTTP
# --------------------------------------------------------------------------- #


async def neon_get(path: str, params: dict[str, Any] | None = None) -> Any:
    """Authenticated GET against the Neon API. Returns parsed JSON."""
    settings = get_settings()
    if not settings.neon_api_key:
        raise NeonAPIError(
            "NEON_API_KEY is not configured on the server.",
            kind="auth_error",
            hint="Create an API key in the Neon Console and set NEON_API_KEY in backend/.env.",
        )
    timeout = httpx.Timeout(settings.http_timeout_seconds, connect=10.0)
    headers = {
        "Authorization": f"Bearer {settings.neon_api_key}",
        "Accept": "application/json",
        "User-Agent": "branchdesk/0.1",
    }
    url = settings.neon_api_base.rstrip("/") + "/" + path.lstrip("/")
    try:
        async with httpx.AsyncClient(timeout=timeout, headers=headers) as client:
            resp = await client.get(url, params=params)
    except httpx.TimeoutException as exc:
        raise NeonAPIError("The request to the Neon API timed out.", kind="timeout") from exc
    except httpx.HTTPError as exc:
        raise NeonAPIError(
            f"Could not reach the Neon API ({type(exc).__name__}).", kind="connection_error"
        ) from exc

    if resp.status_code >= 400:
        raise _error_from_response(resp)
    try:
        return resp.json()
    except ValueError as exc:
        raise NeonAPIError("Neon API returned a non-JSON response.", status=resp.status_code) from exc


def _error_from_response(resp: httpx.Response) -> NeonAPIError:
    detail = ""
    try:
        body = resp.json()
        if isinstance(body, dict):
            detail = str(body.get("message") or body.get("error") or "")
    except ValueError:
        pass
    detail = redact_text(detail)[:300]
    status = resp.status_code
    if status in (401, 403):
        return NeonAPIError(
            "Neon rejected the API key (unauthorized)." + (f" {detail}" if detail else ""),
            kind="auth_error",
            status=status,
            hint="Check that NEON_API_KEY is valid, not revoked, and has access to this organization.",
        )
    if status == 404:
        return NeonAPIError("Resource not found in Neon." + (f" {detail}" if detail else ""), kind="not_found", status=status)
    if status == 429:
        return NeonAPIError("Neon API rate limit reached. Try again shortly.", kind="rate_limited", status=status)
    if status == 400 and "org_id" in detail.lower():
        return NeonAPIError(
            "Neon requires an organization ID to list projects.",
            kind="org_required",
            status=status,
            hint="Set NEON_ORG_ID in backend/.env (Neon Console -> Organization settings).",
        )
    return NeonAPIError(f"Neon API error (HTTP {status}). {detail}".strip(), status=status)


# --------------------------------------------------------------------------- #
# Domain helpers
# --------------------------------------------------------------------------- #


def normalize_project(p: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": p.get("id"),
        "name": p.get("name"),
        "region": p.get("region_id"),
        "pg_version": p.get("pg_version"),
        "created_at": p.get("created_at"),
        "updated_at": p.get("updated_at"),
        "org_id": p.get("org_id"),
        "metadata": {
            "platform_id": p.get("platform_id"),
            "provisioner": p.get("provisioner"),
            "creation_source": p.get("creation_source"),
            "history_retention_seconds": p.get("history_retention_seconds"),
            "branch_logical_size_limit_mb": p.get("branch_logical_size_limit"),
            "owner_id": p.get("owner_id"),
        },
    }


async def list_projects(org_id: str | None = None, page_size: int = 100, max_pages: int = 20) -> list[dict[str, Any]]:
    """All projects the API key can access (follows pagination cursors)."""
    settings = get_settings()
    org = org_id or settings.neon_org_id or None
    projects: list[dict[str, Any]] = []
    cursor: str | None = None
    for _ in range(max_pages):
        params: dict[str, Any] = {"limit": page_size}
        if cursor:
            params["cursor"] = cursor
        if org:
            params["org_id"] = org
        data = await neon_get("/projects", params)
        batch = data.get("projects", []) if isinstance(data, dict) else []
        projects.extend(normalize_project(p) for p in batch)
        cursor = (data.get("pagination") or {}).get("cursor") if isinstance(data, dict) else None
        if not cursor or len(batch) < page_size:
            break
    return projects


def validate_project_id(project_id: str) -> str:
    if not isinstance(project_id, str) or not PROJECT_ID_RE.match(project_id):
        raise NeonAPIError("Invalid project ID format.", kind="invalid_input")
    return project_id
