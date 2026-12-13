"use client";

import { Check, Copy } from "lucide-react";
import { useEffect, useState } from "react";
import { cn } from "@/lib/utils";

const LANG_ALIASES: Record<string, string> = {
  psql: "sql",
  postgres: "sql",
  postgresql: "sql",
  pgsql: "sql",
  sh: "bash",
  shell: "bash",
  js: "javascript",
  ts: "typescript",
  py: "python",
};
const SUPPORTED = new Set(["sql", "json", "bash", "python", "javascript", "typescript", "yaml", "text"]);

function normalizeLang(lang?: string): string {
  const l = (lang ?? "").toLowerCase();
  const mapped = LANG_ALIASES[l] ?? l;
  return SUPPORTED.has(mapped) ? mapped : "text";
}

export function CodeBlock({ code, language, className }: { code: string; language?: string; className?: string }) {
  const [html, setHtml] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const lang = normalizeLang(language);

  useEffect(() => {
    let cancelled = false;
    import("shiki")
      .then(({ codeToHtml }) =>
        codeToHtml(code, { lang, themes: { light: "github-light", dark: "github-dark" }, defaultColor: false }),
      )
      .then((out) => {
        if (!cancelled) setHtml(out);
      })
      .catch(() => {
        if (!cancelled) setHtml(null);
      });
    return () => {
      cancelled = true;
    };
  }, [code, lang]);

  async function copy() {
    try {
      await navigator.clipboard.writeText(code);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      /* clipboard unavailable */
    }
  }

  return (
    <div className={cn("group relative overflow-hidden rounded-xl border bg-code", className)}>
      <div className="flex items-center justify-between border-b px-3 py-1.5 text-[11px] uppercase tracking-wide text-muted-foreground">
        <span>{language || "text"}</span>
        <button
          type="button"
          onClick={copy}
          className="inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 normal-case hover:bg-muted"
          aria-label="Copy code"
        >
          {copied ? <Check className="size-3.5 text-accent" /> : <Copy className="size-3.5" />}
          {copied ? "Copied" : "Copy"}
        </button>
      </div>
      <div className="overflow-x-auto p-3">
        {html ? (
          <div dangerouslySetInnerHTML={{ __html: html }} />
        ) : (
          <pre className="m-0 font-mono text-[0.8125rem] leading-relaxed">
            <code>{code}</code>
          </pre>
        )}
      </div>
    </div>
  );
}
