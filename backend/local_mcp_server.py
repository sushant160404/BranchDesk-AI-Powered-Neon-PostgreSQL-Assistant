"""BranchDesk local MCP server (FastMCP, stdio transport).

Exposes four custom tools:
  1. neon_cli                  - allowlisted Neon CLI (neonctl) commands via subprocess
  2. neon_rest_get             - allowlisted, authenticated GET requests to the Neon REST API
  3. list_neon_projects        - all projects accessible to the configured API key
  4. get_neon_project_summary  - structured summary of one project (branches, databases, compute)

IMPORTANT: this process speaks MCP over stdout, so never print() to stdout here.
Every tool returns a structured dict: {"ok": true, ...} or {"ok": false, "error_type": ..., "message": ...}.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import subprocess
from typing import Any

from fastmcp import FastMCP

import guards
from config import get_settings
from neon_api import (
    NeonAPIError,
    list_projects,
    neon_get,
    normalize_project,
    redact,
    redact_text,
    validate_project_id,
)

mcp = FastMCP(
    name="branchdesk-neon-tools",
    instructions=(
        "Read-only helpers for inspecting Neon projects: CLI, REST GET, project listing and project summaries. "
        "Never returns credentials."
    ),
)

CLI_TIMEOUT_SECONDS = 30
MAX_OUTPUT_CHARS = 20_000
_BRANCH_RE = re.compile(r"^[A-Za-z0-9_./-]{1,100}$")

# command -> (argv tokens, how the project id is passed)
#   "flag"       : --project-id <id>
#   "positional" : <id> after the command
#   None         : no project needed
ALLOWED_CLI_COMMANDS: dict[str, tuple[list[str], str | None]] = {
    "me": (["me"], None),
    "projects list": (["projects", "list"], None),
    "projects get": (["projects", "get"], "positional"),
    "branches list": (["branches", "list"], "flag"),
    "databases list": (["databases", "list"], "flag"),
    "roles list": (["roles", "list"], "flag"),
    "operations list": (["operations", "list"], "flag"),
}

_AUTH_HINTS = ("unauthorized", "unauthenticated", "not authenticated", "invalid token", "invalid api key", "api key", "401", "403", "authentication")


def _find_cli() -> str | None:
    override = os.environ.get("NEON_CLI_PATH")
    if override and shutil.which(override):
        return shutil.which(override)
    return shutil.which("neonctl") or shutil.which("neon")


def _cli_env(api_key: str) -> dict[str, str]:
    keep = ("PATH", "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "TMPDIR", "TEMP", "TMP", "SYSTEMROOT", "LANG", "LC_ALL")
    env = {k: v for k, v in os.environ.items() if k in keep}
    env["NEON_API_KEY"] = api_key
    env["CI"] = "1"  # never open a browser / prompt interactively
    return env


def _run_cli_sync(argv: list[str], env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    # argv is a list and shell=False: no shell is ever involved.
    return subprocess.run(  # noqa: S603
        argv,
        env=env,
        capture_output=True,
        text=True,
        timeout=CLI_TIMEOUT_SECONDS,
        shell=False,
        stdin=subprocess.DEVNULL,
    )


@mcp.tool(
    description=(
        "Run a read-only Neon CLI (neonctl) command. Allowed commands: "
        + ", ".join(sorted(ALLOWED_CLI_COMMANDS))
        + ". Pass project_id for every command except 'me' and 'projects list'. "
        "'branch' (branch ID or name) is optional for 'databases list' and 'roles list'. "
        "Any other command is rejected. Returns structured JSON."
    )
)
async def neon_cli(command: str, project_id: str | None = None, branch: str | None = None) -> dict[str, Any]:
    settings = get_settings()
    spec = ALLOWED_CLI_COMMANDS.get(" ".join(str(command).split()).lower())
    if spec is None:
        return {
            "ok": False,
            "error_type": "command_not_allowed",
            "message": f"Command {str(command)[:60]!r} is not allowed.",
            "allowed_commands": sorted(ALLOWED_CLI_COMMANDS),
        }
    tokens, project_mode = spec

    if project_mode and not project_id:
        return {"ok": False, "error_type": "invalid_input", "message": f"'{command}' requires project_id."}
    if project_id:
        try:
            validate_project_id(project_id)
        except NeonAPIError as exc:
            return exc.to_dict()
    if branch and not _BRANCH_RE.match(branch):
        return {"ok": False, "error_type": "invalid_input", "message": "Invalid branch value."}

    if not settings.neon_api_key:
        return NeonAPIError(
            "NEON_API_KEY is not configured on the server.",
            kind="auth_error",
            hint="Set NEON_API_KEY in backend/.env.",
        ).to_dict()

    cli = _find_cli()
    if not cli:
        return {
            "ok": False,
            "error_type": "cli_not_installed",
            "message": "The Neon CLI (neonctl) is not installed or not on PATH.",
            "hint": "Install it with `npm install -g neonctl`, or use neon_rest_get instead.",
        }

    argv = [cli, *tokens]
    if project_mode == "positional" and project_id:
        argv.append(project_id)
    elif project_mode == "flag" and project_id:
        argv += ["--project-id", project_id]
    if branch and tokens[0] in ("databases", "roles"):
        argv += ["--branch", branch]
    if tokens == ["projects", "list"] and settings.neon_org_id:
        argv += ["--org-id", settings.neon_org_id]
    argv += ["--output", "json", "--no-color", "--no-analytics"]

    try:
        proc = await asyncio.to_thread(_run_cli_sync, argv, _cli_env(settings.neon_api_key))
    except subprocess.TimeoutExpired:
        return {"ok": False, "error_type": "timeout", "message": f"Neon CLI timed out after {CLI_TIMEOUT_SECONDS}s."}
    except FileNotFoundError:
        return {"ok": False, "error_type": "cli_not_installed", "message": "The Neon CLI executable could not be started."}
    except OSError as exc:
        return {"ok": False, "error_type": "cli_error", "message": f"Could not run the Neon CLI ({type(exc).__name__})."}

    stdout = redact_text(proc.stdout or "")
    stderr = redact_text((proc.stderr or "").strip())[:1000]
    if proc.returncode != 0:
        low = stderr.lower()
        kind = "auth_error" if any(h in low for h in _AUTH_HINTS) else "cli_error"
        out: dict[str, Any] = {
            "ok": False,
            "error_type": kind,
            "message": stderr or f"Neon CLI exited with code {proc.returncode}.",
            "exit_code": proc.returncode,
        }
        if kind == "auth_error":
            out["hint"] = "Check that NEON_API_KEY is valid."
        return out

    truncated = len(stdout) > MAX_OUTPUT_CHARS
    stdout = stdout[:MAX_OUTPUT_CHARS]
    try:
        data: Any = redact(json.loads(stdout))
    except ValueError:
        data = stdout
    result: dict[str, Any] = {"ok": True, "command": " ".join(tokens), "data": data}
    if truncated:
        result["truncated"] = True
    if stderr:
        result["stderr"] = stderr
    return result


@mcp.tool(
    description=(
        "Make an authenticated, read-only GET request to the Neon REST API (v2). "
        "`path` must be one of: " + "; ".join(guards.REST_ALLOWED_DESCRIPTIONS) + ". "
        "`params` are optional query parameters (e.g. {\"limit\": 10}). Credentials are never returned."
    )
)
async def neon_rest_get(path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    reason = guards.check_rest_path(path) or guards.check_rest_params(params)
    if reason:
        return {"ok": False, "error_type": "path_not_allowed", "message": reason}
    try:
        data = await neon_get(path, params)
    except NeonAPIError as exc:
        return exc.to_dict()
    return {"ok": True, "path": path, "data": redact(data)}


@mcp.tool(
    description=(
        "List all Neon projects accessible to the configured API key. "
        "Returns project id, name, region, Postgres version and metadata. `org_id` is optional."
    )
)
async def list_neon_projects(org_id: str | None = None) -> dict[str, Any]:
    try:
        projects = await list_projects(org_id)
    except NeonAPIError as exc:
        return exc.to_dict()
    return {"ok": True, "count": len(projects), "projects": redact(projects)}


def _branch_summary(b: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": b.get("id"),
        "name": b.get("name"),
        "default": bool(b.get("default") or b.get("primary")),
        "state": b.get("current_state"),
        "parent_id": b.get("parent_id"),
        "created_at": b.get("created_at"),
        "logical_size_bytes": b.get("logical_size"),
    }


@mcp.tool(
    description=(
        "Return a structured summary of one Neon project: project info, branches, databases of the default "
        "branch, compute endpoints and the compute status reported by Neon. Sections that cannot be fetched "
        "are reported in `warnings` instead of failing the whole call."
    )
)
async def get_neon_project_summary(project_id: str) -> dict[str, Any]:
    try:
        validate_project_id(project_id)
        project_data = await neon_get(f"/projects/{project_id}")
    except NeonAPIError as exc:
        return exc.to_dict()

    project = normalize_project(project_data.get("project", {}))
    warnings: list[str] = []

    branches_res, endpoints_res = await asyncio.gather(
        neon_get(f"/projects/{project_id}/branches"),
        neon_get(f"/projects/{project_id}/endpoints"),
        return_exceptions=True,
    )

    branches: list[dict[str, Any]] = []
    if isinstance(branches_res, NeonAPIError):
        warnings.append(f"Branches unavailable: {branches_res.message}")
    elif isinstance(branches_res, Exception):
        warnings.append("Branches unavailable.")
    else:
        branches = [_branch_summary(b) for b in branches_res.get("branches", [])]

    endpoints: list[dict[str, Any]] = []
    if isinstance(endpoints_res, NeonAPIError):
        warnings.append(f"Compute endpoints unavailable: {endpoints_res.message}")
    elif isinstance(endpoints_res, Exception):
        warnings.append("Compute endpoints unavailable.")
    else:
        endpoints = [
            {
                "id": e.get("id"),
                "branch_id": e.get("branch_id"),
                "type": e.get("type"),
                "state": e.get("current_state"),
                "min_cu": e.get("autoscaling_limit_min_cu"),
                "max_cu": e.get("autoscaling_limit_max_cu"),
                "suspend_timeout_seconds": e.get("suspend_timeout_seconds"),
            }
            for e in endpoints_res.get("endpoints", [])
        ]

    databases: list[dict[str, Any]] = []
    default_branch = next((b for b in branches if b["default"]), branches[0] if branches else None)
    if default_branch and default_branch.get("id"):
        try:
            dbs = await neon_get(f"/projects/{project_id}/branches/{default_branch['id']}/databases")
            databases = [{"name": d.get("name"), "owner": d.get("owner_name")} for d in dbs.get("databases", [])]
        except NeonAPIError as exc:
            warnings.append(f"Databases unavailable: {exc.message}")

    if any(e["state"] == "active" for e in endpoints):
        status = "active"
    elif endpoints:
        status = "idle"
    else:
        status = "unknown"

    return redact(
        {
            "ok": True,
            "project": project,
            "branches": {"count": len(branches), "items": branches},
            "databases": {
                "branch": default_branch["name"] if default_branch else None,
                "count": len(databases),
                "items": databases,
            },
            "compute": {"count": len(endpoints), "items": endpoints},
            "connection_status": {
                "status": status,
                "note": "Compute state as reported by the Neon API (idle = scaled to zero). Not a live connection test.",
            },
            "warnings": warnings,
        }
    )


if __name__ == "__main__":
    mcp.run(transport="stdio", show_banner=False)
