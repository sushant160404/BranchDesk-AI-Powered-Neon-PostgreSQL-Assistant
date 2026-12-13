import type { ToolCall } from "./api";

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  createdAt: number;
  toolCalls?: ToolCall[];
  warnings?: string[];
  error?: { message: string; hint?: string; kind?: string };
}

export interface Conversation {
  id: string;
  title: string;
  projectId: string;
  projectName: string;
  messages: ChatMessage[];
  updatedAt: number;
}

const KEY = "branchdesk.conversations.v1";
const SELECTED_KEY = "branchdesk.selectedProject.v1";
const MAX_CONVERSATIONS = 50;

export function loadConversations(): Conversation[] {
  try {
    const raw = localStorage.getItem(KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? (parsed as Conversation[]) : [];
  } catch {
    return [];
  }
}

export function saveConversations(items: Conversation[]): void {
  const trimmed = [...items]
    .sort((a, b) => b.updatedAt - a.updatedAt)
    .slice(0, MAX_CONVERSATIONS)
    .map((c) => ({
      ...c,
      messages: c.messages.map((m) =>
        m.toolCalls
          ? { ...m, toolCalls: m.toolCalls.map((t) => ({ ...t, result_preview: t.result_preview.slice(0, 600) })) }
          : m,
      ),
    }));
  try {
    localStorage.setItem(KEY, JSON.stringify(trimmed));
  } catch {
    /* storage full or unavailable: history just won't persist */
  }
}

export function loadSelectedProject(): string | null {
  try {
    return localStorage.getItem(SELECTED_KEY);
  } catch {
    return null;
  }
}

export function saveSelectedProject(id: string): void {
  try {
    localStorage.setItem(SELECTED_KEY, id);
  } catch {
    /* ignore */
  }
}
