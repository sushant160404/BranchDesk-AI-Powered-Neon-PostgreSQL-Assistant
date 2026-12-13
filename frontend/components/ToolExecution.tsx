"use client";

import { AlertTriangle, CheckCircle2, ChevronDown, Cloud, Terminal, Wrench } from "lucide-react";
import { useState } from "react";
import type { ToolCall } from "@/lib/api";
import { cn } from "@/lib/utils";
import { CodeBlock } from "./CodeBlock";

function serverLabel(server: string) {
  if (server === "neon-mcp") return { label: "Neon MCP", icon: Cloud };
  if (server === "local") return { label: "Local tools", icon: Terminal };
  return { label: server, icon: Wrench };
}

function formatDuration(ms: number | null) {
  if (ms == null) return null;
  return ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`;
}

function prettyResult(raw: string): { text: string; language: string } {
  try {
    return { text: JSON.stringify(JSON.parse(raw), null, 2), language: "json" };
  } catch {
    return { text: raw, language: "text" };
  }
}

function Step({ call }: { call: ToolCall }) {
  const [open, setOpen] = useState(false);
  const failed = call.status === "error";
  const { label, icon: Icon } = serverLabel(call.server);
  const duration = formatDuration(call.duration_ms);
  const sql = typeof call.args.sql === "string" ? call.args.sql : null;
  const otherArgs = Object.fromEntries(Object.entries(call.args).filter(([k]) => k !== "sql"));
  const result = prettyResult(call.result_preview);

  return (
    <li className="rounded-lg border bg-card">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        className="flex w-full items-center gap-2.5 px-3 py-2 text-left text-sm"
      >
        {failed ? (
          <AlertTriangle className="size-4 shrink-0 text-danger" aria-label="Failed" />
        ) : (
          <CheckCircle2 className="size-4 shrink-0 text-accent" aria-label="Succeeded" />
        )}
        <code className="font-mono text-[0.8125rem] font-medium">{call.name}</code>
        <span className="hidden items-center gap-1 rounded-full bg-muted px-2 py-0.5 text-[11px] text-muted-foreground sm:inline-flex">
          <Icon className="size-3" />
          {label}
        </span>
        {duration && <span className="ml-auto text-xs text-muted-foreground">{duration}</span>}
        <ChevronDown className={cn("size-4 shrink-0 text-muted-foreground transition-transform", !duration && "ml-auto", open && "rotate-180")} />
      </button>
      {open && (
        <div className="space-y-2.5 border-t px-3 py-3">
          {failed && call.error && (
            <p className="rounded-md bg-danger-soft px-2.5 py-1.5 text-xs text-danger">{call.error}</p>
          )}
          {sql && <CodeBlock code={sql} language="sql" />}
          {Object.keys(otherArgs).length > 0 && (
            <CodeBlock code={JSON.stringify(otherArgs, null, 2)} language="json" />
          )}
          {call.result_preview && (
            <div>
              <p className="mb-1 text-[11px] font-medium uppercase tracking-wide text-muted-foreground">Result</p>
              <div className="max-h-64 overflow-auto rounded-xl">
                <CodeBlock code={result.text} language={result.language} />
              </div>
            </div>
          )}
        </div>
      )}
    </li>
  );
}

export function ToolExecution({ calls }: { calls: ToolCall[] }) {
  if (!calls.length) return null;
  const failures = calls.filter((c) => c.status === "error").length;
  return (
    <div className="mb-3">
      <p className="mb-1.5 flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
        <Wrench className="size-3.5" />
        {calls.length} tool {calls.length === 1 ? "call" : "calls"}
        {failures > 0 && <span className="text-danger">· {failures} failed</span>}
      </p>
      <ol className="space-y-1.5">
        {calls.map((c) => (
          <Step key={c.id} call={c} />
        ))}
      </ol>
    </div>
  );
}

export function ToolRunningIndicator() {
  return (
    <div className="flex items-center gap-2 text-sm text-muted-foreground" role="status" aria-live="polite">
      <span className="flex gap-1" aria-hidden>
        {[0, 1, 2].map((i) => (
          <span key={i} className="bd-dot size-1.5 rounded-full bg-accent" style={{ animationDelay: `${i * 0.15}s` }} />
        ))}
      </span>
      Querying your Neon project with tools…
    </div>
  );
}
