"""Safety guards shared by the local MCP server and the agent.

These are defense in depth. The primary controls are:
  * the hosted Neon MCP connection is opened with `readonly=true` and `projectId=<selected>`
  * the Neon API key is only ever held server-side
The guards below make sure a confused or prompt-injected model still cannot go beyond that.
"""
from __future__ import annotations

import re
from typing import Any

# --------------------------------------------------------------------------- #
# SQL read-only guard
# --------------------------------------------------------------------------- #

_ALLOWED_FIRST_KEYWORDS = {"select", "with", "explain", "show", "values", "table"}
_FORBIDDEN_KEYWORDS = re.compile(
    r"\b(insert|update|delete|merge|into|truncate|drop|alter|create|grant|revoke|copy)\b", re.I
)
_FORBIDDEN_FUNCTIONS = re.compile(
    r"\b(pg_terminate_backend|pg_cancel_backend|pg_sleep\w*|set_config|nextval|setval|"
    r"pg_read_file|pg_read_binary_file|pg_ls_dir|lo_import|lo_export|dblink\w*|pg_reload_conf)\b",
    re.I,
)


def _strip_literals(sql: str) -> str:
    """Remove comments, string literals and quoted identifiers so keyword scans are accurate."""
    out: list[str] = []
    i, n = 0, len(sql)
    while i < n:
        ch = sql[i]
        nxt = sql[i + 1] if i + 1 < n else ""
        if ch == "-" and nxt == "-":  # line comment
            while i < n and sql[i] != "\n":
                i += 1
        elif ch == "/" and nxt == "*":  # block comment
            end = sql.find("*/", i + 2)
            i = n if end == -1 else end + 2
            out.append(" ")
        elif ch == "'":  # string literal ('' escapes)
            i += 1
            while i < n:
                if sql[i] == "'":
                    if i + 1 < n and sql[i + 1] == "'":
                        i += 2
                        continue
                    break
                i += 1
            i += 1
            out.append("''")
        elif ch == '"':  # quoted identifier
            end = sql.find('"', i + 1)
            i = n if end == -1 else end + 1
            out.append('"x"')
        elif ch == "$":  # dollar-quoted string
            m = re.match(r"\$([A-Za-z_]*)\$", sql[i:])
            if m:
                tag = m.group(0)
                end = sql.find(tag, i + len(tag))
                i = n if end == -1 else end + len(tag)
                out.append("''")
            else:
                out.append(ch)
                i += 1
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def check_sql_readonly(sql: str) -> str | None:
    """Return None if the SQL looks read-only, otherwise a short reason string."""
    if not isinstance(sql, str) or not sql.strip():
        return "SQL statement is empty."
    if len(sql) > 20_000:
        return "SQL statement is too long."
    cleaned = _strip_literals(sql).strip()
    body = cleaned.rstrip(";").strip()
    if ";" in body:
        return "Only a single SQL statement is allowed."
    first = re.match(r"[A-Za-z]+", body)
    if not first or first.group(0).lower() not in _ALLOWED_FIRST_KEYWORDS:
        return "Only read-only statements (SELECT / WITH / EXPLAIN / SHOW) are allowed."
    bad = _FORBIDDEN_KEYWORDS.search(body)
    if bad:
        return f"Statement contains a write/DDL keyword ({bad.group(0).upper()}); BranchDesk is read-only."
    bad_fn = _FORBIDDEN_FUNCTIONS.search(body)
    if bad_fn:
        return f"Function {bad_fn.group(0)} is not allowed."
    return None


# --------------------------------------------------------------------------- #
# Tool allow/deny
# --------------------------------------------------------------------------- #

_DENIED_TOOL_NAMES = {
    "run_sql_transaction",
    "get_connection_string",
    "call_api",
    "rotate_credential",
    "get_realtime_secret",
    "list_projects",  # hosted: cross-project listing; the selected project is fixed per chat
    "list_neon_projects",  # local: same reason (the backend serves /projects to the UI directly)
    "neon_rest_get_unscoped",
}
_DENIED_PREFIXES = (
    "create_", "delete_", "update_", "reset_", "rotate_", "prepare_", "complete_",
    "provision_", "remove_", "drop_", "restore_", "set_", "enable_", "disable_",
    "apply_", "deploy_", "revoke_", "grant_", "send_feedback",
)


def is_tool_allowed(name: str) -> bool:
    lowered = name.lower()
    if lowered in _DENIED_TOOL_NAMES:
        return False
    return not lowered.startswith(_DENIED_PREFIXES)


# --------------------------------------------------------------------------- #
# REST path allowlist (neon_rest_get)
# --------------------------------------------------------------------------- #

_ID = r"[A-Za-z0-9_-]{1,64}"
_NAME = r"[A-Za-z0-9_.-]{1,64}"
_REST_ALLOWED = [
    re.compile(rf"^/projects$"),
    re.compile(rf"^/projects/{_ID}$"),
    re.compile(rf"^/projects/{_ID}/(branches|endpoints|operations)$"),
    re.compile(rf"^/projects/{_ID}/branches/{_ID}$"),
    re.compile(rf"^/projects/{_ID}/branches/{_ID}/(databases|roles|endpoints)$"),
    re.compile(rf"^/projects/{_ID}/branches/{_ID}/databases/{_NAME}$"),
    re.compile(rf"^/projects/{_ID}/branches/{_ID}/roles/{_NAME}$"),
]
_REST_DENIED_SUBSTRINGS = ("reveal_password", "connection_uri", "password", "api_keys", "..", "//", "%", "?", "#", "\\")

REST_ALLOWED_DESCRIPTIONS = [
    "/projects",
    "/projects/{project_id}",
    "/projects/{project_id}/branches | /endpoints | /operations",
    "/projects/{project_id}/branches/{branch_id}",
    "/projects/{project_id}/branches/{branch_id}/databases | /roles | /endpoints",
]


def check_rest_path(path: str) -> str | None:
    """Return None if the GET path is on the allowlist, else a reason."""
    if not isinstance(path, str) or not path.startswith("/"):
        return "Path must start with '/'."
    norm = path.rstrip("/") or "/"
    low = norm.lower()
    if any(s in low for s in _REST_DENIED_SUBSTRINGS):
        return "Path contains a disallowed segment."
    if not any(p.match(norm) for p in _REST_ALLOWED):
        return "Path is not on the allowlist of read-only Neon API routes."
    return None


def check_rest_params(params: dict[str, Any] | None) -> str | None:
    if params is None:
        return None
    if not isinstance(params, dict) or len(params) > 10:
        return "params must be an object with at most 10 entries."
    for k, v in params.items():
        if not re.fullmatch(r"[a-z_]{1,32}", str(k)):
            return f"Invalid query parameter name: {k!r}."
        if isinstance(v, bool) or isinstance(v, (int, float)):
            continue
        if not isinstance(v, str) or len(v) > 200:
            return f"Invalid value for query parameter {k!r}."
    return None


def path_project_id(path: str) -> str | None:
    m = re.match(rf"^/projects/({_ID})(?:/|$)", path)
    return m.group(1) if m else None
