"use client";

import { Menu, Settings as SettingsIcon } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { Button } from "@/components/ui/button";
import {
  ApiError,
  getHealth,
  getProjects,
  sendChat,
  type HealthInfo,
  type NeonProject,
} from "@/lib/api";
import {
  loadConversations,
  loadSelectedProject,
  saveConversations,
  saveSelectedProject,
  type ChatMessage,
  type Conversation,
} from "@/lib/storage";
import { cn, newId } from "@/lib/utils";
import { ChatWindow } from "./ChatWindow";
import { ProjectSelector } from "./ProjectSelector";
import { SettingsDialog } from "./SettingsDialog";
import { Sidebar } from "./Sidebar";
import { ThemeToggle } from "./ThemeToggle";

type Status = { label: string; tone: "ok" | "warn" | "bad" };

function describeError(err: unknown): { message: string; hint?: string; kind?: string } {
  if (err instanceof ApiError) return { message: err.message, hint: err.hint, kind: err.kind };
  return { message: "Something went wrong. Please try again." };
}

/** Renders nothing on the server, then the real app on the client, so localStorage can be read safely. */
export default function BranchDeskApp() {
  const isClient = useSyncExternalStore(
    () => () => {},
    () => true,
    () => false,
  );
  if (!isClient) {
    return (
      <div className="flex h-dvh items-center justify-center bg-background text-sm text-muted-foreground" role="status">
        Loading BranchDesk…
      </div>
    );
  }
  return <AppInner />;
}

function AppInner() {
  const [conversations, setConversations] = useState<Conversation[]>(() => loadConversations());
  const [activeId, setActiveId] = useState<string | null>(null);
  const [draftId, setDraftId] = useState<string>(() => newId());

  const [projects, setProjects] = useState<NeonProject[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [projectsLoading, setProjectsLoading] = useState(true);
  const [projectsError, setProjectsError] = useState<string | null>(null);

  const [health, setHealth] = useState<HealthInfo | null>(null);
  const [backendDown, setBackendDown] = useState(false);

  const [loadingConvId, setLoadingConvId] = useState<string | null>(null);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [dialog, setDialog] = useState<null | "settings" | "api">(null);
  const [savedSelection] = useState<string | null>(() => loadSelectedProject());

  useEffect(() => {
    saveConversations(conversations);
  }, [conversations]);

  // ---- projects
  const applyProjects = useCallback(
    (list: NeonProject[]) => {
      setProjectsError(null);
      setProjects(list);
      setSelectedId((cur) => {
        if (cur && list.some((p) => p.id === cur)) return cur;
        if (savedSelection && list.some((p) => p.id === savedSelection)) return savedSelection;
        return list[0]?.id ?? null;
      });
      setProjectsLoading(false);
    },
    [savedSelection],
  );

  const applyProjectsError = useCallback((err: unknown) => {
    const e = describeError(err);
    setProjectsError(e.hint ? `${e.message} ${e.hint}` : e.message);
    setProjectsLoading(false);
  }, []);

  const refreshProjects = useCallback(() => {
    setProjectsLoading(true);
    return getProjects().then(applyProjects, applyProjectsError);
  }, [applyProjects, applyProjectsError]);

  useEffect(() => {
    void getProjects().then(applyProjects, applyProjectsError);
  }, [applyProjects, applyProjectsError]);

  // ---- health polling
  const wasDown = useRef(false);
  useEffect(() => {
    let alive = true;
    async function poll() {
      try {
        const h = await getHealth();
        if (!alive) return;
        setHealth(h);
        setBackendDown(false);
        if (wasDown.current) {
          wasDown.current = false;
          void refreshProjects();
        }
      } catch {
        if (!alive) return;
        setBackendDown(true);
        wasDown.current = true;
      }
    }
    void poll();
    const t = setInterval(poll, 30_000);
    return () => {
      alive = false;
      clearInterval(t);
    };
  }, [refreshProjects]);

  const selected = useMemo(() => projects.find((p) => p.id === selectedId) ?? null, [projects, selectedId]);
  const active = useMemo(() => conversations.find((c) => c.id === activeId) ?? null, [conversations, activeId]);
  const messages = active?.messages ?? [];

  const status: Status = backendDown
    ? { label: "Backend offline", tone: "bad" }
    : !health
      ? { label: "Connecting…", tone: "warn" }
      : !health.neon_configured || !health.gemini_configured
        ? { label: "Setup needed", tone: "warn" }
        : projectsError
          ? { label: "Neon error", tone: "bad" }
          : { label: "Connected", tone: "ok" };

  // ---- conversation helpers
  const updateConversation = useCallback((id: string, fn: (c: Conversation) => Conversation) => {
    setConversations((list) => list.map((c) => (c.id === id ? fn(c) : c)));
  }, []);

  const runChat = useCallback(
    async (convId: string, project: NeonProject, text: string) => {
      setLoadingConvId(convId);
      try {
        const res = await sendChat({
          message: text,
          project_id: project.id,
          project_name: project.name,
          conversation_id: convId,
        });
        const reply: ChatMessage = {
          id: newId(),
          role: "assistant",
          content: res.response,
          createdAt: Date.now(),
          toolCalls: res.tool_calls,
          warnings: res.warnings,
        };
        updateConversation(convId, (c) => ({ ...c, messages: [...c.messages, reply], updatedAt: Date.now() }));
      } catch (err) {
        const reply: ChatMessage = {
          id: newId(),
          role: "assistant",
          content: "",
          createdAt: Date.now(),
          error: describeError(err),
        };
        updateConversation(convId, (c) => ({ ...c, messages: [...c.messages, reply], updatedAt: Date.now() }));
        if (err instanceof ApiError && err.kind === "network") setBackendDown(true);
      } finally {
        setLoadingConvId((cur) => (cur === convId ? null : cur));
      }
    },
    [updateConversation],
  );

  const handleSend = useCallback(
    (text: string) => {
      if (!selected || loadingConvId) return;
      const userMsg: ChatMessage = { id: newId(), role: "user", content: text, createdAt: Date.now() };
      let convId = activeId;
      if (!convId) {
        convId = draftId;
        const conv: Conversation = {
          id: convId,
          title: text.length > 48 ? `${text.slice(0, 48)}…` : text,
          projectId: selected.id,
          projectName: selected.name,
          messages: [userMsg],
          updatedAt: Date.now(),
        };
        setConversations((list) => [conv, ...list]);
        setActiveId(convId);
        setDraftId(newId());
      } else {
        updateConversation(convId, (c) => ({ ...c, messages: [...c.messages, userMsg], updatedAt: Date.now() }));
      }
      void runChat(convId, selected, text);
    },
    [selected, loadingConvId, activeId, draftId, runChat, updateConversation],
  );

  const handleRetry = useCallback(() => {
    if (!active || !selected || loadingConvId) return;
    const msgs = active.messages;
    const last = msgs[msgs.length - 1];
    const lastUser = [...msgs].reverse().find((m) => m.role === "user");
    if (!last?.error || !lastUser) return;
    updateConversation(active.id, (c) => ({ ...c, messages: c.messages.slice(0, -1) }));
    void runChat(active.id, selected, lastUser.content);
  }, [active, selected, loadingConvId, runChat, updateConversation]);

  const handleNew = useCallback(() => {
    setActiveId(null);
  }, []);

  const handleSelectConversation = useCallback((id: string) => {
    setActiveId(id);
    const conv = conversations.find((c) => c.id === id);
    if (conv) {
      setSelectedId(conv.projectId);
      saveSelectedProject(conv.projectId);
    }
  }, [conversations]);

  const handleDelete = useCallback(
    (id: string) => {
      setConversations((list) => list.filter((c) => c.id !== id));
      setActiveId((cur) => (cur === id ? null : cur));
    },
    [],
  );

  const handleSelectProject = useCallback(
    (p: NeonProject) => {
      setSelectedId(p.id);
      saveSelectedProject(p.id);
      // A conversation belongs to exactly one project: switching starts a fresh chat so context never leaks.
      setActiveId((cur) => {
        const conv = conversations.find((c) => c.id === cur);
        return conv && conv.projectId !== p.id ? null : cur;
      });
    },
    [conversations],
  );

  const projectMismatch = active && selected && active.projectId !== selected.id;
  const busy = loadingConvId !== null;
  const showPending = activeId !== null && loadingConvId === activeId;

  return (
    <div className="flex h-dvh overflow-hidden bg-background">
      {/* desktop sidebar */}
      <div className="hidden md:block">
        <Sidebar
          conversations={conversations}
          activeId={activeId}
          onNew={handleNew}
          onSelect={handleSelectConversation}
          onDelete={handleDelete}
          onOpenSettings={() => setDialog("settings")}
          onOpenApi={() => setDialog("api")}
        />
      </div>

      {/* mobile drawer */}
      {sidebarOpen && (
        <div className="fixed inset-0 z-40 md:hidden">
          <div className="absolute inset-0 bg-black/50" onClick={() => setSidebarOpen(false)} />
          <div className="absolute inset-y-0 left-0 shadow-xl">
            <Sidebar
              conversations={conversations}
              activeId={activeId}
              onNew={handleNew}
              onSelect={handleSelectConversation}
              onDelete={handleDelete}
              onOpenSettings={() => setDialog("settings")}
              onOpenApi={() => setDialog("api")}
              onNavigate={() => setSidebarOpen(false)}
            />
          </div>
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-14 shrink-0 items-center gap-2 border-b bg-background/80 px-3 backdrop-blur sm:px-4">
          <Button variant="ghost" size="icon" className="md:hidden" aria-label="Open sidebar" onClick={() => setSidebarOpen(true)}>
            <Menu className="size-5" />
          </Button>
          <ProjectSelector
            projects={projects}
            selected={selected}
            loading={projectsLoading}
            error={projectsError}
            onSelect={handleSelectProject}
            onRefresh={refreshProjects}
          />
          {selected && (
            <span className="hidden truncate font-mono text-xs text-muted-foreground lg:inline" title={selected.id}>
              {selected.id}
            </span>
          )}
          <div className="ml-auto flex items-center gap-1.5">
            <span
              role="status"
              className={cn(
                "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium",
                status.tone === "ok" && "border-accent/30 bg-accent-soft text-accent",
                status.tone === "warn" && "border-warn/30 bg-warn-soft text-warn",
                status.tone === "bad" && "border-danger/30 bg-danger-soft text-danger",
              )}
            >
              <span
                className={cn(
                  "size-1.5 rounded-full",
                  status.tone === "ok" && "bg-accent",
                  status.tone === "warn" && "bg-warn",
                  status.tone === "bad" && "bg-danger",
                )}
              />
              <span className="hidden sm:inline">{status.label}</span>
              <span className="sr-only sm:hidden">{status.label}</span>
            </span>
            <ThemeToggle />
            <Button variant="ghost" size="icon" aria-label="Settings" onClick={() => setDialog("settings")}>
              <SettingsIcon className="size-4" />
            </Button>
          </div>
        </header>

        {!backendDown && health && (!health.neon_configured || !health.gemini_configured) && (
          <div role="alert" className="border-b border-warn/30 bg-warn-soft px-4 py-2 text-center text-sm text-warn">
            {!health.neon_configured && "NEON_API_KEY is missing. "}
            {!health.gemini_configured && "GEMINI_API_KEY is missing. "}
            Add it to <code className="font-mono">backend/.env</code> and restart the backend.
          </div>
        )}
        {backendDown && (
          <div role="alert" className="border-b border-danger/30 bg-danger-soft px-4 py-2 text-center text-sm text-danger">
            Can&apos;t reach the BranchDesk backend. Start it with <code className="font-mono">uvicorn main:app --reload --port 8000</code>.
          </div>
        )}
        {projectMismatch && (
          <div className="border-b bg-muted px-4 py-1.5 text-center text-xs text-muted-foreground">
            This conversation belongs to {active.projectName}. Messages are sent to that project.
          </div>
        )}

        <ChatWindow
          key={activeId ?? "draft"}
          messages={messages}
          busy={busy}
          showPending={showPending}
          project={projectMismatch && active ? { id: active.projectId, name: active.projectName, region: null, pg_version: null } : selected}
          noBackend={backendDown}
          onSend={handleSend}
          onRetry={handleRetry}
        />
      </div>

      <SettingsDialog
        open={dialog !== null}
        section={dialog ?? "settings"}
        health={health}
        backendDown={backendDown}
        onClose={() => setDialog(null)}
        onClearHistory={() => {
          setConversations([]);
          setActiveId(null);
        }}
      />
    </div>
  );
}
