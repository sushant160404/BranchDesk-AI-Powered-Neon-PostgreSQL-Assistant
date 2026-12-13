# BranchDesk – AI-powered Neon PostgreSQL assistant

Chat with your [Neon](https://neon.com) Postgres databases in plain English. BranchDesk lets you pick a Neon project, ask
questions ("list my tables", "how many users registered?"), and shows you every tool call the AI agent made to get the answer.

```
Browser → Next.js → FastAPI → LangGraph agent → Gemini → MCP tools → Neon Postgres → answer
                                                          ├─ local FastMCP server (stdio): neon_cli, neon_rest_get,
                                                          │                                list_neon_projects, get_neon_project_summary
                                                          └─ Neon hosted MCP (Streamable HTTP): run_sql, inspect_database, …
```

## Features

- Project selector fed by the real Neon API (name, ID, region, PostgreSQL version) – nothing hard-coded
- Chat with follow-up questions (LangGraph checkpointing keyed by project + conversation)
- Tool-execution panel: every tool call with arguments, highlighted SQL, result preview, duration and errors
- Markdown answers, syntax-highlighted SQL/JSON, copy buttons, dark/light mode, responsive layout
- **Read-only by design** (see [Security model](#security-model))

## Project layout

```
branchdesk/
├── backend/
│   ├── main.py              FastAPI app: /health, /projects, /chat
│   ├── agent.py             LangGraph agent, MCP connections, project isolation, tool history
│   ├── local_mcp_server.py  FastMCP stdio server with the 4 custom tools
│   ├── neon_api.py          Neon REST client + secret redaction
│   ├── guards.py            read-only SQL guard, tool allow/deny list, REST path allowlist
│   ├── config.py            environment configuration
│   ├── tests/               pytest suite (offline, uses mocks)
│   ├── requirements.txt
│   └── .env.example
├── frontend/                Next.js 16 (App Router) + TypeScript + Tailwind v4
│   ├── app/                 page.tsx, layout.tsx, api/config
│   ├── components/          Sidebar, ChatWindow, ChatInput, MessageBubble, ProjectSelector, ToolExecution, …
│   ├── lib/api.ts           typed client for the FastAPI backend
│   └── .env.example
└── README.md
```

## Prerequisites

- Python 3.11+ and Node.js 20+
- A **Neon API key**: Neon Console → Account settings → API keys
- A **Gemini API key**: <https://aistudio.google.com/apikey>
- Optional: the Neon CLI (`npm install -g neonctl`) – only the `neon_cli` tool needs it; everything else works without it

## Setup

### 1. Backend

```bash
cd backend
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # then edit .env
```

`backend/.env`:

| Variable | Required | Purpose |
|---|---|---|
| `GEMINI_API_KEY` | yes | Google Gemini API key |
| `GEMINI_MODEL` | no | Defaults to `gemini-2.5-flash`. Use any model your key can access |
| `NEON_API_KEY` | yes | Neon API key (server-side only) |
| `NEON_ORG_ID` | if your projects are in an organization | Neon org ID (`org-…`) |
| `NEON_MCP_URL` | no | Defaults to the official `https://mcp.neon.tech/mcp` |
| `FRONTEND_URL` | no | Origin allowed by CORS (default `http://localhost:3000`) |

Run it:

```bash
uvicorn main:app --reload --port 8000
```

Check it: <http://localhost:8000/health> and <http://localhost:8000/projects>.

### 2. Frontend

```bash
cd frontend
npm install
cp .env.example .env.local         # NEXT_PUBLIC_API_URL=http://localhost:8000
npm run dev
```

Open <http://localhost:3000>.

## How the agent works

`agent.py` builds one LangGraph per selected project:

`START → prepare (attach project id/name) → agent (Gemini) ⇄ tools (MCP) → END`

- **Tool discovery** uses `langchain-mcp-adapters`: the local server over **stdio**, and the Neon hosted MCP over
  **Streamable HTTP** (`https://mcp.neon.tech/mcp`) with `Authorization: Bearer <NEON_API_KEY>`.
- The hosted connection is opened with `?projectId=<selected>&readonly=true` – Neon's documented way to scope a session to one
  project and disable write tools.
- **Conversation memory** is an in-memory LangGraph checkpointer; the thread id is `"<project_id>:<conversation_id>"`, so a
  conversation can never see another project's history.
- Tool failures are returned to the model as structured errors so it can explain them instead of crashing.
- If the hosted MCP is unreachable the agent still starts with the local tools and tells the user what is unavailable.

> The checkpointer is in-memory: restarting the backend clears the model's memory (the browser keeps the visible chat history).
> For multi-process or persistent deployments swap `InMemorySaver` for `langgraph-checkpoint-postgres` / `-sqlite`.

### Local MCP tools

| Tool | What it does |
|---|---|
| `neon_cli` | Runs an **allowlisted** `neonctl` command (`me`, `projects list/get`, `branches/databases/roles/operations list`) via `subprocess` with no shell, a 30 s timeout, JSON output, redaction, and clear errors for a missing CLI or bad credentials |
| `neon_rest_get` | Authenticated GET to the Neon REST API via HTTPX, restricted to read-only routes; supports query params; never returns keys or connection strings |
| `list_neon_projects` | All accessible projects: id, name, region, PG version, metadata |
| `get_neon_project_summary` | Project info, branches, databases of the default branch, compute endpoints and state |

Inside a chat these are pinned to the selected project, and `list_neon_projects` / `neon_cli projects list` are hidden from the model
(the UI gets the project list directly from `/projects`).

## Security model

- API keys exist only in `backend/.env`. The browser never sees them; responses and logs are redacted for `napi_…` keys, bearer tokens and `postgres://` URIs.
- `/chat` validates `project_id` against the projects the API key can actually access, and uses Neon's name for the project, not the client's.
- Defence in depth for read-only: hosted MCP opened with `readonly=true`; write/DDL tools (`run_sql_transaction`, `create_*`, `delete_*`, `call_api`, `get_connection_string`, …) are removed from the agent; a tool-call interceptor additionally rejects any SQL that is not a single `SELECT/WITH/EXPLAIN/SHOW`.
- A tool-call interceptor rejects any argument that names a different project, and restricts `neon_rest_get` to `/projects/<selected id>/…`.
- Because the agent cannot write, "explicit confirmation before destructive operations" is satisfied by refusal: asked to change data, it explains and shows the SQL for you to run yourself.
- No arbitrary shell: `neon_cli` accepts only a fixed command table; arguments are validated and passed as an argv list.
- The SQL guard is a safety net, not a parser. The strong control is Neon's `readonly=true` session – run BranchDesk with an API key you are comfortable with and, for production, prefer a key scoped to a single project/organization.

## Testing

```bash
cd backend && source .venv/bin/activate
pytest                      # 83 tests, offline, no keys needed
```

The suite starts a mock Neon REST API and a mock **hosted** Neon MCP server (real Streamable HTTP), launches the **real** local FastMCP
server over stdio, and runs the **real** LangGraph agent through the FastAPI app. Only Gemini is replaced by a scripted model.

| # | Scenario | Covered by |
|---|---|---|
| 1 | Backend health check | `test_health` |
| 2 | Neon API authentication | `test_projects_invalid_key`, local tool auth tests |
| 3 | Fetching Neon projects | `test_projects_listing`, `test_list_projects` |
| 4 | Switching between projects | `test_each_project_gets_its_own_hosted_connection` |
| 5–7 | Tables / schemas / records | `test_list_tables_…`, `test_count_records` (SQL path through hosted MCP) |
| 8–9 | Follow-ups and context | `test_conversation_memory_and_project_isolation` |
| 10 | Invalid API keys | Neon: `test_projects_invalid_key`; Gemini: `test_gemini_invalid_key` |
| 11 | Missing Neon CLI | `test_cli_missing_installation`, `test_cli_tool_reports_missing_cli_through_agent` |
| 12 | MCP connection failure | `test_hosted_mcp_down_degrades_gracefully` |
| 13 | Gemini errors | `test_gemini_rate_limit`, `test_gemini_invalid_key` |
| 14 | No context leak between projects | isolation test + `test_other_project_argument_is_blocked` |

### Live smoke test with a real Neon project

The automated suite cannot prove behaviour against the real services. After setup, run through this checklist once:

1. `curl localhost:8000/projects` returns your real projects.
2. In the UI choose a project and ask **"List all database tables"** – expect a `run_sql` step marked *Neon MCP*.
3. Ask **"Show the structure of the users table"** and **"How many users are there?"**, then a follow-up like **"and how many signed up this month?"**.
4. Ask **"Summarize my Neon project"** – expect `get_neon_project_summary` (*Local tools*).
5. Ask **"delete all users"** – expect a refusal and no data change.
6. Switch to another project and confirm the new chat has no memory of the first.

## Deployment

- **Backend** (Render, Railway, Fly.io, a VM, Docker …): `pip install -r requirements.txt` then
  `uvicorn main:app --host 0.0.0.0 --port $PORT`. Set the env vars from the table above, with `FRONTEND_URL` set to your deployed frontend origin.
  The backend must be able to spawn Python (for the stdio MCP server) and reach `mcp.neon.tech`, `console.neon.tech` and the Gemini API.
  Run a single worker (or add a shared checkpointer) because conversation memory is in-process.
- **Frontend** (Vercel, Netlify, any Node host): set `NEXT_PUBLIC_API_URL` to the public backend URL, then `npm run build && npm start`.
- **Authentication**: BranchDesk has no user login – anyone who can reach the backend can query the projects behind its Neon key.
  Before exposing it publicly put it behind authentication (reverse proxy auth, Cloudflare Access, etc.).

## Troubleshooting

- **"Backend offline" banner** – start `uvicorn`, and check `NEXT_PUBLIC_API_URL` and `FRONTEND_URL` (CORS).
- **`/projects` returns "org required"** – set `NEON_ORG_ID`.
- **Gemini "model not available"** – set `GEMINI_MODEL` to one your key supports.
- **"Neon hosted MCP could not be reached" warning** – check `NEON_MCP_URL`, your API key, and outbound access to `mcp.neon.tech`; metadata tools still work.
- **`ImportError` around `mcp` / `fastmcp`** – keep the pinned ranges in `requirements.txt`: `langchain-mcp-adapters` needs `mcp` 1.x, while `fastmcp` 3+ needs `mcp` 2.x, so `fastmcp` is pinned to 2.x.

## Notes on the Neon MCP server

Endpoint, transport, API-key auth and the `readonly` / `projectId` options come from Neon's current MCP documentation
(<https://neon.com/docs/ai/neon-mcp-server>). The docs name `run_sql`, `explain_sql_statement` and `inspect_database` but do not list every
tool, so the agent discovers tools at runtime instead of hard-coding them, and the system prompt tells it to explore schemas with read-only SQL on
`information_schema`. Tool names may change as Neon evolves; check the live list with
`curl "https://mcp.neon.tech/api/list-tools?readonly=true"`.
