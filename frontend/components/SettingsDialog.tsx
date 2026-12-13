"use client";

import { CheckCircle2, KeyRound, Trash2, X, XCircle } from "lucide-react";
import { useTheme } from "next-themes";
import { useEffect, useRef } from "react";
import { Button } from "@/components/ui/button";
import { API_URL, type HealthInfo } from "@/lib/api";
import { cn } from "@/lib/utils";

function Row({ ok, label, detail }: { ok: boolean | null; label: string; detail?: string }) {
  return (
    <li className="flex items-start gap-2.5 py-2 text-sm">
      {ok === null ? (
        <span className="mt-1 size-3.5 rounded-full bg-muted" />
      ) : ok ? (
        <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-accent" />
      ) : (
        <XCircle className="mt-0.5 size-4 shrink-0 text-danger" />
      )}
      <div>
        <p className="font-medium">{label}</p>
        {detail && <p className="text-xs text-muted-foreground">{detail}</p>}
      </div>
    </li>
  );
}

export function SettingsDialog({
  open,
  section,
  health,
  backendDown,
  onClose,
  onClearHistory,
}: {
  open: boolean;
  section: "settings" | "api";
  health: HealthInfo | null;
  backendDown: boolean;
  onClose: () => void;
  onClearHistory: () => void;
}) {
  const { theme, setTheme } = useTheme();
  const panel = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    panel.current?.focus();
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;
  const known = !backendDown && health;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4" onMouseDown={onClose}>
      <div
        ref={panel}
        tabIndex={-1}
        role="dialog"
        aria-modal="true"
        aria-label={section === "api" ? "API configuration" : "Settings"}
        onMouseDown={(e) => e.stopPropagation()}
        className="bd-fade-in max-h-[90vh] w-full max-w-lg overflow-y-auto rounded-2xl border bg-card p-6 shadow-xl outline-none"
      >
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-lg font-semibold">{section === "api" ? "API configuration" : "Settings"}</h2>
          <Button variant="ghost" size="icon-sm" aria-label="Close" onClick={onClose}>
            <X className="size-4" />
          </Button>
        </div>

        <section>
          <h3 className="mb-2 text-sm font-semibold">Appearance</h3>
          <div className="grid grid-cols-3 gap-2">
            {["light", "dark", "system"].map((t) => (
              <button
                key={t}
                type="button"
                onClick={() => setTheme(t)}
                aria-pressed={theme === t}
                className={cn("rounded-lg border px-3 py-2 text-sm capitalize hover:bg-muted", theme === t && "border-accent bg-accent-soft")}
              >
                {t}
              </button>
            ))}
          </div>
          <h3 className="mb-2 mt-5 text-sm font-semibold">Chat history</h3>
          <p className="mb-2 text-xs text-muted-foreground">Conversations are stored only in this browser.</p>
          <Button variant="outline" size="sm" onClick={onClearHistory}>
            <Trash2 className="size-3.5" /> Clear all conversations
          </Button>
        </section>

        <section className="mt-6 border-t pt-5">
          <h3 className="mb-1 text-sm font-semibold">Backend connection</h3>
          <p className="mb-2 break-all font-mono text-xs text-muted-foreground">{API_URL}</p>
          <ul className="divide-y">
            <Row
              ok={backendDown ? false : health ? true : null}
              label={backendDown ? "Backend unreachable" : "Backend reachable"}
              detail={backendDown ? "Start it: uvicorn main:app --reload --port 8000" : undefined}
            />
            <Row
              ok={known ? health.neon_configured : null}
              label="Neon API key configured"
              detail={known && !health.neon_configured ? "Set NEON_API_KEY in backend/.env and restart the backend." : undefined}
            />
            <Row
              ok={known ? health.gemini_configured : null}
              label="Gemini API key configured"
              detail={known ? `Model: ${health.gemini_model}` : undefined}
            />
            <Row
              ok={known ? health.agent.local_mcp_connected || health.agent.project_agents_loaded === 0 : null}
              label="Local MCP tool server"
              detail={known ? "Starts automatically on the first chat message." : undefined}
            />
          </ul>
          <p className="mt-3 flex items-start gap-2 rounded-lg bg-muted px-3 py-2 text-xs text-muted-foreground">
            <KeyRound className="mt-0.5 size-3.5 shrink-0" />
            <span>
              API keys are kept server-side in <code className="font-mono">backend/.env</code> and are never sent to or stored in your
              browser. To change the backend URL, set <code className="font-mono">NEXT_PUBLIC_API_URL</code> in{" "}
              <code className="font-mono">frontend/.env.local</code>.
            </span>
          </p>
        </section>
      </div>
    </div>
  );
}
