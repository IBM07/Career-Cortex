import { useCallback, useEffect, useState } from "react";

const ID = "jpjdfjloppboaclmaepfpndeogibklli"; // Set by the key in extension/manifest.json.
export const MOST_AT_ONCE = 10;

type Runtime = { sendMessage(id: string, message: object, reply: (r?: { version?: string; opened?: number; error?: string }) => void): void; lastError?: unknown };

function send(message: object) {
  return new Promise<{ version?: string; opened?: number; error?: string } | null>((done) => {
    const runtime = (window as { chrome?: { runtime?: Runtime } }).chrome?.runtime;
    if (!runtime?.sendMessage) return done(null);
    try {
      runtime.sendMessage(ID, message, (reply) => done((runtime.lastError, reply ?? null)));
    } catch {
      done(null);
    }
  });
}

/** Opens these jobs in tabs, where the extension fills in their forms. Returns what went wrong, if anything. */
export async function fillApplications(jobs: number[]) {
  const reply = await send({ type: "open", jobs });
  if (!reply) return "The extension didn't answer. Reload this page and try again.";
  return reply.error ?? (reply.opened ? null : "None of those jobs could be opened.");
}

/** Whether the extension is in this browser. Null while that isn't known yet. */
export function useExtension() {
  const [there, setThere] = useState<boolean | null>(null);
  const check = useCallback(() => void send({ type: "ping" }).then((r) => setThere(!!r?.version)), []);
  useEffect(() => {
    check();
    addEventListener("focus", check);
    return () => removeEventListener("focus", check);
  }, [check]);
  return there;
}
