"use client";

import { Database, MessageSquare, Plus, Settings, SlidersHorizontal, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import type { Conversation } from "@/lib/storage";
import { cn, timeAgo } from "@/lib/utils";

export function Sidebar({
  conversations,
  activeId,
  onNew,
  onSelect,
  onDelete,
  onOpenSettings,
  onOpenApi,
  onNavigate,
}: {
  conversations: Conversation[];
  activeId: string | null;
  onNew: () => void;
  onSelect: (id: string) => void;
  onDelete: (id: string) => void;
  onOpenSettings: () => void;
  onOpenApi: () => void;
  onNavigate?: () => void;
}) {
  const sorted = [...conversations].sort((a, b) => b.updatedAt - a.updatedAt);
  const after = (fn: () => void) => () => {
    fn();
    onNavigate?.();
  };

  return (
    <aside className="flex h-full w-72 shrink-0 flex-col border-r bg-card">
      <div className="flex items-center gap-2.5 px-4 py-4">
        <span className="flex size-8 items-center justify-center rounded-lg bg-accent text-accent-foreground">
          <Database className="size-4.5" />
        </span>
        <div className="leading-tight">
          <p className="text-[0.95rem] font-semibold tracking-tight">BranchDesk</p>
          <p className="text-[11px] text-muted-foreground">Neon Postgres assistant</p>
        </div>
      </div>

      <div className="px-3">
        <Button variant="outline" className="w-full justify-start" onClick={after(onNew)}>
          <Plus className="size-4" /> New chat
        </Button>
      </div>

      <p className="px-4 pb-1.5 pt-5 text-[11px] font-medium uppercase tracking-wide text-muted-foreground">Recent conversations</p>
      <nav aria-label="Conversation history" className="min-h-0 flex-1 overflow-y-auto px-2 pb-2">
        {sorted.length === 0 ? (
          <p className="px-3 py-6 text-center text-sm text-muted-foreground">No conversations yet. Ask your first question.</p>
        ) : (
          <ul className="space-y-0.5">
            {sorted.map((c) => (
              <li key={c.id} className="group relative">
                <button
                  type="button"
                  onClick={after(() => onSelect(c.id))}
                  aria-current={c.id === activeId ? "page" : undefined}
                  className={cn(
                    "flex w-full items-start gap-2.5 rounded-lg px-3 py-2 pr-9 text-left text-sm hover:bg-muted",
                    c.id === activeId && "bg-muted",
                  )}
                >
                  <MessageSquare className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
                  <span className="min-w-0">
                    <span className="block truncate">{c.title}</span>
                    <span className="block truncate text-xs text-muted-foreground">
                      {c.projectName} · {timeAgo(c.updatedAt)}
                    </span>
                  </span>
                </button>
                <button
                  type="button"
                  aria-label={`Delete conversation ${c.title}`}
                  onClick={() => onDelete(c.id)}
                  className="absolute right-1.5 top-2 rounded-md p-1 text-muted-foreground opacity-0 hover:bg-card hover:text-danger focus-visible:opacity-100 group-hover:opacity-100"
                >
                  <Trash2 className="size-3.5" />
                </button>
              </li>
            ))}
          </ul>
        )}
      </nav>

      <div className="space-y-0.5 border-t p-2">
        <Button variant="ghost" className="w-full justify-start" onClick={after(onOpenSettings)}>
          <Settings className="size-4" /> Settings
        </Button>
        <Button variant="ghost" className="w-full justify-start" onClick={after(onOpenApi)}>
          <SlidersHorizontal className="size-4" /> API configuration
        </Button>
      </div>
    </aside>
  );
}
