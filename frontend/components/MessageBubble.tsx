"use client";

import { AlertCircle, Check, Copy, Database, Info, RotateCw, User } from "lucide-react";
import { memo, useState, type ReactNode } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type { ChatMessage } from "@/lib/storage";
import { cn } from "@/lib/utils";
import { CodeBlock } from "./CodeBlock";
import { ToolExecution, ToolRunningIndicator } from "./ToolExecution";

function textOf(node: ReactNode): string {
  if (typeof node === "string") return node;
  if (Array.isArray(node)) return node.map(textOf).join("");
  return "";
}

function Markdown({ children }: { children: string }) {
  return (
    <div className="prose-bd">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          pre: ({ children }) => <>{children}</>,
          code({ className, children }) {
            const text = textOf(children).replace(/\n$/, "");
            const match = /language-(\w+)/.exec(className ?? "");
            if (!match && !text.includes("\n")) return <code>{children}</code>;
            return <CodeBlock code={text} language={match?.[1]} className="my-3" />;
          },
          table: ({ children }) => (
            <div className="table-wrap">
              <table>{children}</table>
            </div>
          ),
          a: ({ href, children }) => (
            <a href={href} target="_blank" rel="noopener noreferrer">
              {children}
            </a>
          ),
        }}
      >
        {children}
      </ReactMarkdown>
    </div>
  );
}

function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <button
      type="button"
      aria-label="Copy response"
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text);
          setCopied(true);
          setTimeout(() => setCopied(false), 1500);
        } catch {
          /* clipboard unavailable */
        }
      }}
      className="inline-flex items-center gap-1 rounded-md px-1.5 py-1 text-xs text-muted-foreground hover:bg-muted hover:text-foreground"
    >
      {copied ? <Check className="size-3.5 text-accent" /> : <Copy className="size-3.5" />}
      {copied ? "Copied" : "Copy"}
    </button>
  );
}

function MessageBubbleImpl({ message, onRetry }: { message: ChatMessage; onRetry?: () => void }) {
  if (message.role === "user") {
    return (
      <div className="bd-fade-in flex justify-end gap-3">
        <div className="max-w-[85%] whitespace-pre-wrap break-words rounded-2xl rounded-tr-md bg-foreground px-4 py-2.5 text-[0.9375rem] text-background shadow-card">
          {message.content}
        </div>
        <span className="mt-1 hidden size-7 shrink-0 items-center justify-center rounded-full border bg-card sm:flex">
          <User className="size-4 text-muted-foreground" />
        </span>
      </div>
    );
  }

  return (
    <div className="bd-fade-in flex gap-3">
      <span className="mt-1 hidden size-7 shrink-0 items-center justify-center rounded-full bg-accent text-accent-foreground sm:flex">
        <Database className="size-4" />
      </span>
      <div className="min-w-0 flex-1">
        {message.toolCalls && <ToolExecution calls={message.toolCalls} />}
        {message.warnings?.map((w) => (
          <p key={w} className="mb-2 flex items-start gap-2 rounded-lg border border-warn/30 bg-warn-soft px-3 py-2 text-xs text-warn">
            <Info className="mt-0.5 size-3.5 shrink-0" />
            {w}
          </p>
        ))}
        {message.error ? (
          <div role="alert" className="rounded-xl border border-danger/30 bg-danger-soft px-4 py-3 text-sm">
            <p className="flex items-start gap-2 font-medium text-danger">
              <AlertCircle className="mt-0.5 size-4 shrink-0" />
              {message.error.message}
            </p>
            {message.error.hint && <p className="mt-1 pl-6 text-muted-foreground">{message.error.hint}</p>}
            {onRetry && (
              <button
                type="button"
                onClick={onRetry}
                className="mt-2 ml-6 inline-flex items-center gap-1.5 rounded-md border bg-card px-2.5 py-1 text-xs font-medium hover:bg-muted"
              >
                <RotateCw className="size-3.5" /> Retry
              </button>
            )}
          </div>
        ) : (
          <>
            <Markdown>{message.content}</Markdown>
            <div className={cn("mt-1.5 -ml-1.5 flex items-center")}>
              <CopyButton text={message.content} />
            </div>
          </>
        )}
      </div>
    </div>
  );
}

export const MessageBubble = memo(MessageBubbleImpl);

export function PendingBubble() {
  return (
    <div className="bd-fade-in flex gap-3">
      <span className="mt-1 hidden size-7 shrink-0 items-center justify-center rounded-full bg-accent text-accent-foreground sm:flex">
        <Database className="size-4" />
      </span>
      <div className="flex-1 pt-1.5">
        <ToolRunningIndicator />
      </div>
    </div>
  );
}
