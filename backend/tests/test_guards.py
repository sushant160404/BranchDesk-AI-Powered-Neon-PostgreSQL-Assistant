import pytest

import guards
from neon_api import redact, redact_text


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM users LIMIT 10",
        "select count(*) from orders;",
        "WITH t AS (SELECT 1) SELECT * FROM t",
        "EXPLAIN SELECT * FROM users",
        "SHOW search_path",
        "SELECT comment, created_at, deleted_at FROM posts",  # column names that resemble keywords
        "SELECT 'DROP TABLE x; DELETE FROM y' AS note",  # keywords inside a string literal
        "SELECT \"update\" FROM t -- INSERT INTO nope",
        "/* DELETE */ SELECT 1",
    ],
)
def test_sql_allowed(sql):
    assert guards.check_sql_readonly(sql) is None


@pytest.mark.parametrize(
    "sql",
    [
        "DROP TABLE users",
        "DELETE FROM users",
        "INSERT INTO users VALUES (1)",
        "UPDATE users SET x = 1",
        "SELECT 1; DROP TABLE users",
        "SELECT * INTO backup FROM users",
        "WITH d AS (DELETE FROM users RETURNING *) SELECT * FROM d",
        "SELECT * FROM users FOR UPDATE",
        "CREATE TABLE t (id int)",
        "TRUNCATE users",
        "COPY users TO '/tmp/x'",
        "SELECT pg_terminate_backend(123)",
        "SELECT set_config('a','b',false)",
        "",
        "   ",
    ],
)
def test_sql_blocked(sql):
    assert guards.check_sql_readonly(sql) is not None


@pytest.mark.parametrize(
    "path",
    ["/projects", "/projects/proj-a-1", "/projects/proj-a-1/branches", "/projects/proj-a-1/branches/br-1/databases",
     "/projects/proj-a-1/branches/br-1/roles", "/projects/proj-a-1/endpoints/"],
)
def test_rest_path_allowed(path):
    assert guards.check_rest_path(path) is None


@pytest.mark.parametrize(
    "path",
    ["/projects/p-1/branches/b-1/roles/neondb_owner/reveal_password", "/api_keys", "/users/me", "projects",
     "/projects/../etc", "/projects/p-1?x=1", "/projects/p-1/connection_uri", "/projects/p-1/delete", "/projects//p"],
)
def test_rest_path_blocked(path):
    assert guards.check_rest_path(path) is not None


def test_rest_params():
    assert guards.check_rest_params({"limit": 10, "cursor": "abc"}) is None
    assert guards.check_rest_params({"Bad-Key": 1}) is not None
    assert guards.check_rest_params({"k": {"nested": 1}}) is not None


@pytest.mark.parametrize("name", ["run_sql_transaction", "create_branch", "delete_project", "call_api", "get_connection_string", "list_projects"])
def test_tools_denied(name):
    assert not guards.is_tool_allowed(name)


@pytest.mark.parametrize("name", ["run_sql", "inspect_database", "explain_sql_statement", "neon_cli", "neon_rest_get", "get_neon_project_summary"])
def test_tools_allowed(name):
    assert guards.is_tool_allowed(name)


def test_redaction():
    text = "key napi_abcdefghijklmnop uri postgresql://user:pw@host/db Bearer abcdefghijklmnopqrstuv"
    out = redact_text(text)
    assert "napi_" not in out and "pw@host" not in out and "abcdefghijklmnopqrstuv" not in out
    data = redact({"password": "x", "nested": [{"connection_uri": "y", "ok": "fine"}]})
    assert data["password"] == "[redacted]"
    assert data["nested"][0] == {"connection_uri": "[redacted]", "ok": "fine"}
