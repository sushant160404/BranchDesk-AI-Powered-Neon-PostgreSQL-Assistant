"use client";

import { ArrowUp, Loader2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";

const MAX_LEN = 4000;

export function ChatInput({
  onSend,
  loading,
  disabled,
  placeholder,
}: {
  onSend: (text: string) => void;
  loading: boolean;
  disabled: boolean;
  placeholder: string;
}) {
  const [value, setValue] = useState("");
  const ref = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`;
  }, [value]);

  function submit() {
    const text = value.trim();
    if (!text || loading || disabled) return;
    onSend(text);
    setValue("");
  }

  return (
    <div className="mx-auto w-full max-w-3xl px-4 pb-4">
      <div className="flex items-end gap-2 rounded-2xl border bg-card p-2 shadow-card focus-within:ring-2 focus-within:ring-accent/40">
        <textarea
          ref={ref}
          value={value}
          rows={1}
          maxLength={MAX_LEN}
          disabled={disabled}
          placeholder={placeholder}
          aria-label="Message"
          onChange={(e) => setValue(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault();
              submit();
            }
          }}
          className="max-h-[200px] min-h-9 flex-1 resize-none bg-transparent px-2 py-1.5 text-[0.9375rem] outline-none placeholder:text-muted-foreground disabled:cursor-not-allowed"
        />
        <Button size="icon" aria-label="Send message" disabled={disabled || loading || !value.trim()} onClick={submit}>
          {loading ? <Loader2 className="size-4 animate-spin" /> : <ArrowUp className="size-4" />}
        </Button>
      </div>
      <p className="mt-2 text-center text-[11px] text-muted-foreground">
        BranchDesk is read-only. Answers come from live tool calls, so check important results.
      </p>
    </div>
  );
}
