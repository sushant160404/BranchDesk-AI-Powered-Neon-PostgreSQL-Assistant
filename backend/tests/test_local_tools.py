"""Unit tests for the four local MCP tools (called directly, no MCP transport)."""
import os
import stat

import pytest

import conftest  # noqa: F401  (starts mock servers, sets env)
import local_mcp_server as srv
from config import get_settings

pytestmark = pytest.mark.asyncio(loop_scope="function")


def _fn(tool):
    return tool.fn


async def test_cli_rejects_unlisted_commands():
    out = await _fn(srv.neon_cli)("projects delete", "proj-alpha-1234")
    assert out["ok"] is False and out["error_type"] == "command_not_allowed"
    out = await _fn(srv.neon_cli)("branches list; rm -rf /", "proj-alpha-1234")
    assert out["error_type"] == "command_not_allowed"


async def test_cli_input_validation():
    assert (await _fn(srv.neon_cli)("branches list"))["error_type"] == "invalid_input"
    assert (await _fn(srv.neon_cli)("branches list", "bad id; ls"))["error_type"] == "invalid_input"
    assert (await _fn(srv.neon_cli)("databases list", "proj-alpha-1234", "br; x"))["error_type"] == "invalid_input"


async def test_cli_missing_installation(monkeypatch, tmp_path):
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.delenv("NEON_CLI_PATH", raising=False)
    out = await _fn(srv.neon_cli)("branches list", "proj-alpha-1234")
    assert out["error_type"] == "cli_not_installed"
    assert "npm install -g neonctl" in out["hint"]


def _fake_cli(tmp_path, body: str):
    path = tmp_path / "neonctl"
    path.write_text("#!/bin/sh\n" + body)
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return path


async def test_cli_success_and_redaction(monkeypatch, tmp_path):
    _fake_cli(tmp_path, 'echo "[{\\"id\\":\\"br-1\\",\\"uri\\":\\"postgresql://u:pw@h/db\\"}]"\n')
    monkeypatch.setenv("PATH", f"{tmp_path}:/bin:/usr/bin")
    out = await _fn(srv.neon_cli)("branches list", "proj-alpha-1234")
    assert out["ok"] is True
    assert out["data"][0]["id"] == "br-1"
    assert "pw@h" not in str(out)


async def test_cli_passes_key_by_env_not_argv(monkeypatch, tmp_path):
    _fake_cli(tmp_path, 'echo "{\\"argv\\":\\"$*\\",\\"has_env\\":\\"${NEON_API_KEY:+yes}\\"}"\n')
    monkeypatch.setenv("PATH", f"{tmp_path}:/bin:/usr/bin")
    out = await _fn(srv.neon_cli)("projects get", "proj-alpha-1234")
    assert out["data"]["has_env"] == "yes"
    assert get_settings().neon_api_key not in out["data"]["argv"]
    assert "proj-alpha-1234" in out["data"]["argv"] and "--output json" in out["data"]["argv"]


async def test_cli_auth_error(monkeypatch, tmp_path):
    _fake_cli(tmp_path, 'echo "ERROR: unauthorized: invalid API key" >&2\nexit 1\n')
    monkeypatch.setenv("PATH", f"{tmp_path}:/bin:/usr/bin")
    out = await _fn(srv.neon_cli)("branches list", "proj-alpha-1234")
    assert out["ok"] is False and out["error_type"] == "auth_error"


async def test_cli_timeout(monkeypatch, tmp_path):
    _fake_cli(tmp_path, "sleep 5\n")
    monkeypatch.setenv("PATH", f"{tmp_path}:/bin:/usr/bin")
    monkeypatch.setattr(srv, "CLI_TIMEOUT_SECONDS", 1)
    out = await _fn(srv.neon_cli)("branches list", "proj-alpha-1234")
    assert out["error_type"] == "timeout"


async def test_rest_get_allowed_and_redacted():
    out = await _fn(srv.neon_rest_get)("/projects/proj-alpha-1234")
    assert out["ok"] is True
    assert out["data"]["project"]["name"] == "Alpha Store"
    assert "secret" not in str(out) and "postgresql://" not in str(out)  # connection_uris redacted
    assert get_settings().neon_api_key not in str(out)


async def test_rest_get_blocked_and_errors(monkeypatch):
    assert (await _fn(srv.neon_rest_get)("/projects/p-1/branches/b-1/roles/x/reveal_password"))["error_type"] == "path_not_allowed"
    out = await _fn(srv.neon_rest_get)("/projects/nope-0000-0000")
    assert out["ok"] is False and out["error_type"] == "not_found"
    monkeypatch.setattr(get_settings(), "neon_api_key", "wrong-key")
    out = await _fn(srv.neon_rest_get)("/projects")
    assert out["error_type"] == "auth_error"


async def test_list_projects():
    out = await _fn(srv.list_neon_projects)()
    assert out["count"] == 2
    first = out["projects"][0]
    assert first["id"] == "proj-alpha-1234" and first["region"] == "aws-us-east-2" and first["pg_version"] == 17


async def test_project_summary():
    out = await _fn(srv.get_neon_project_summary)("proj-alpha-1234")
    assert out["ok"] is True
    assert out["project"]["name"] == "Alpha Store"
    assert out["branches"]["count"] == 2
    assert out["databases"]["items"] == [{"name": "neondb", "owner": "neondb_owner"}]
    assert out["connection_status"]["status"] == "idle"
    assert "ep-1.example" not in str(out)  # compute host omitted
    assert out["warnings"] == []


async def test_project_summary_not_found_and_invalid():
    assert (await _fn(srv.get_neon_project_summary)("missing-0000"))["error_type"] == "not_found"
    assert (await _fn(srv.get_neon_project_summary)("../x"))["error_type"] == "invalid_input"
