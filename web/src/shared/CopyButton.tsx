import { useEffect, useRef, useState } from "react";

export function CopyButton({ text, label, className = "btn btn-quiet" }: { text: string; label: string; className?: string }) {
  const [state, set] = useState<"idle" | "done" | "failed">("idle");
  const timer = useRef(0);
  useEffect(() => () => clearTimeout(timer.current), []);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      set("done");
    } catch {
      set("failed");
    }
    clearTimeout(timer.current);
    timer.current = window.setTimeout(() => set("idle"), 2200);
  };
  return (
    <button type="button" className={className} onClick={copy}>
      <span aria-live="polite">{state === "done" ? "Copied" : state === "failed" ? "Couldn't copy" : label}</span>
    </button>
  );
}
