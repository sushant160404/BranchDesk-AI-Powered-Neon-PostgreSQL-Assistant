export const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

export interface NeonProject {
  id: string;
  name: string;
  region: string | null;
  pg_version: number | null;
  created_at?: string | null;
  updated_at?: string | null;
}

export interface ToolCall {
  id: string;
  name: string;
  server: string;
  args: Record<string, unknown>;
  status: "success" | "error";
  duration_ms: number | null;
  result_preview: string;
  error: string | null;
}

export interface ChatResult {
  response: string;
  conversation_id: string;
  project_id: string;
  project_name: string;
  tool_calls: ToolCall[];
  warnings: string[];
}

export interface HealthInfo {
  status: string;
  neon_configured: boolean;
  gemini_configured: boolean;
  gemini_model: string;
  agent: { local_mcp_connected: boolean; project_agents_loaded: number };
}

export class ApiError extends Error {
  kind: string;
  hint?: string;
  status: number;
  constructor(message: string, kind: string, status: number, hint?: string) {
    super(message);
    this.name = "ApiError";
    this.kind = kind;
    this.status = status;
    this.hint = hint;
  }
}

async function request<T>(path: string, init: RequestInit & { timeoutMs?: number } = {}): Promise<T> {
  const { timeoutMs = 20_000, ...rest } = init;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, { ...rest, signal: controller.signal, cache: "no-store" });
  } catch (err) {
    if ((err as Error).name === "AbortError") {
      throw new ApiError("The request timed out.", "timeout", 0);
    }
    throw new ApiError(
      `Cannot reach the BranchDesk backend at ${API_URL}.`,
      "network",
      0,
      "Start it with `uvicorn main:app --reload --port 8000` in the backend folder.",
    );
  } finally {
    clearTimeout(timer);
  }

  if (!res.ok) {
    let kind = "http_error";
    let message = `Request failed (HTTP ${res.status}).`;
    let hint: string | undefined;
    try {
      const body = await res.json();
      const d = body?.detail;
      if (d && typeof d === "object") {
        kind = d.error_type ?? kind;
        message = d.message ?? message;
        hint = d.hint;
      } else if (typeof d === "string") {
        message = d;
      }
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(message, kind, res.status, hint);
  }
  return (await res.json()) as T;
}

export function getHealth(): Promise<HealthInfo> {
  return request<HealthInfo>("/health", { timeoutMs: 6_000 });
}

export async function getProjects(): Promise<NeonProject[]> {
  const data = await request<{ projects: NeonProject[] }>("/projects", { timeoutMs: 30_000 });
  return data.projects;
}

export function sendChat(body: {
  message: string;
  project_id: string;
  project_name: string;
  conversation_id: string;
}): Promise<ChatResult> {
  return request<ChatResult>("/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    timeoutMs: 150_000,
  });
}
