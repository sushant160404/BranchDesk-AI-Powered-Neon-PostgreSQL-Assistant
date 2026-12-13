"use client";

import { Boxes, Database, FileSearch, GitFork, Hash, ListTree, Table2 } from "lucide-react";
import { useEffect, useRef } from "react";
import type { NeonProject } from "@/lib/api";
import type { ChatMessage } from "@/lib/storage";
import { ChatInput } from "./ChatInput";
import { MessageBubble, PendingBubble } from "./MessageBubble";

const EXAMPLES = [
  { icon: Table2, text: "List all database tables" },
  { icon: ListTree, text: "Explain my database schema" },
  { icon: Hash, text: "Show the total number of users" },
  { icon: FileSearch, text: "Find the latest records" },
  { icon: Boxes, text: "Summarize my Neon project" },
  { icon: GitFork, text: "Show table relationships" },
];

function Welcome({ project, onPick, disabled }: { project: NeonProject | null; onPick: (t: string) => void; disabled: boolean }) {
  return (
    <div className="mx-auto flex h-full max-w-3xl flex-col items-center justify-center px-4 py-10 text-center">
      <span className="mb-5 flex size-14 items-center justify-center rounded-2xl bg-accent text-accent-foreground shadow-card">
        <Database className="size-7" />
      </span>
      <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">Welcome to BranchDesk</h1>
      <p className="mt-2 max-w-md text-balance text-muted-foreground">
        {project ? (
          <>
            Ask questions about <span className="font-medium text-foreground">{project.name}</span> in plain English. I&apos;ll
            query it with read-only tools and show you every step.
          </>
        ) : (
          "Select a Neon project from the top bar to start chatting with your database."
        )}
      </p>
      <div className="mt-8 grid w-full gap-2.5 sm:grid-cols-2">
        {EXAMPLES.map(({ icon: Icon, text }) => (
          <button
            key={text}
            type="button"
            disabled={disabled}
            onClick={() => onPick(text)}
            className="flex items-center gap-3 rounded-xl border bg-card px-4 py-3 text-left text-sm shadow-card transition hover:border-accent/60 hover:bg-muted disabled:cursor-not-allowed disabled:opacity-50"
          >
            <Icon className="size-4 shrink-0 text-accent" />
            {text}
          </button>
        ))}
      </div>
    </div>
  );
}

export function ChatWindow({
  messages,
  busy,
  showPending,
  project,
  noBackend,
  onSend,
  onRetry,
}: {
  messages: ChatMessage[];
  busy: boolean;
  showPending: boolean;
  project: NeonProject | null;
  noBackend: boolean;
  onSend: (text: string) => void;
  onRetry: () => void;
}) {
  const endRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages.length, showPending]);

  const disabled = !project || noBackend;
  const lastIndex = messages.length - 1;

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="min-h-0 flex-1 overflow-y-auto">
        {messages.length === 0 ? (
          <Welcome project={project} onPick={onSend} disabled={disabled || busy} />
        ) : (
          <div className="mx-auto max-w-3xl space-y-7 px-4 py-8" role="log" aria-live="polite" aria-label="Conversation">
            {messages.map((m, i) => (
              <MessageBubble key={m.id} message={m} onRetry={m.error && i === lastIndex && !busy ? onRetry : undefined} />
            ))}
            {showPending && <PendingBubble />}
            <div ref={endRef} />
          </div>
        )}
      </div>
      <ChatInput
        onSend={onSend}
        loading={busy}
        disabled={disabled}
        placeholder={
          noBackend
            ? "Backend unreachable — start the FastAPI server"
            : project
              ? `Ask about ${project.name}…`
              : "Select a project to start"
        }
      />
    </div>
  );
}
