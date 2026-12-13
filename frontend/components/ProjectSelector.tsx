"use client";

import { AlertCircle, Check, ChevronsUpDown, Loader2, RefreshCw } from "lucide-react";
import type { NeonProject } from "@/lib/api";
import { cn } from "@/lib/utils";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";

export function ProjectSelector({
  projects,
  selected,
  loading,
  error,
  onSelect,
  onRefresh,
}: {
  projects: NeonProject[];
  selected: NeonProject | null;
  loading: boolean;
  error: string | null;
  onSelect: (p: NeonProject) => void;
  onRefresh: () => void;
}) {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button
          type="button"
          aria-label="Select Neon project"
          className="flex h-9 max-w-[14rem] items-center gap-2 rounded-lg border bg-card px-3 text-sm shadow-card hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/60 sm:max-w-xs"
        >
          {loading ? (
            <Loader2 className="size-4 shrink-0 animate-spin text-muted-foreground" />
          ) : error ? (
            <AlertCircle className="size-4 shrink-0 text-danger" />
          ) : (
            <span className="size-2 shrink-0 rounded-full bg-accent" />
          )}
          <span className="truncate font-medium">
            {selected ? selected.name : loading ? "Loading projects…" : error ? "Projects unavailable" : "Select a project"}
          </span>
          <ChevronsUpDown className="size-3.5 shrink-0 text-muted-foreground" />
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="w-[min(22rem,calc(100vw-2rem))]">
        <DropdownMenuLabel>Neon projects</DropdownMenuLabel>
        {error && (
          <div role="alert" className="mx-1 mb-1 rounded-lg bg-danger-soft px-3 py-2 text-xs text-danger">
            {error}
          </div>
        )}
        {!error && !loading && projects.length === 0 && (
          <p className="px-3 py-4 text-center text-sm text-muted-foreground">No projects found for this API key.</p>
        )}
        {projects.map((p) => {
          const active = selected?.id === p.id;
          return (
            <DropdownMenuItem key={p.id} onSelect={() => onSelect(p)} className="items-start">
              <Check className={cn("mt-0.5 size-4 shrink-0", active ? "text-accent" : "opacity-0")} />
              <div className="min-w-0 flex-1">
                <p className="truncate font-medium">{p.name}</p>
                <p className="truncate font-mono text-xs text-muted-foreground">{p.id}</p>
                <p className="mt-0.5 text-xs text-muted-foreground">
                  {p.region ?? "unknown region"}
                  {p.pg_version ? ` · PostgreSQL ${p.pg_version}` : ""}
                </p>
              </div>
            </DropdownMenuItem>
          );
        })}
        <DropdownMenuSeparator />
        <DropdownMenuItem
          onSelect={(e) => {
            e.preventDefault();
            onRefresh();
          }}
        >
          <RefreshCw className={cn("size-4", loading && "animate-spin")} />
          Refresh projects
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
