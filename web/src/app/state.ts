import { useCallback, useEffect, useRef, useState } from "react";
import { SourceError, type JobQuery, type JobSource, type SearchStatus, type Sort } from "../shared/types";

/** State kept in the browser between visits. */
export function useStored<T>(key: string, initial: T, valid: (v: unknown) => v is T = (v): v is T => typeof v === typeof initial) {
  const [value, setValue] = useState<T>(() => {
    try {
      const v: unknown = JSON.parse(localStorage.getItem(key) ?? "null");
      return valid(v) ? v : initial;
    } catch {
      return initial;
    }
  });
  useEffect(() => {
    try {
      localStorage.setItem(key, JSON.stringify(value));
    } catch {
      /* Storage can be blocked. The value still works for this visit. */
    }
  }, [key, value]);
  return [value, setValue] as const;
}

const isStrings = (v: unknown): v is string[] => Array.isArray(v) && v.every((s) => typeof s === "string");
export const useSkills = () => useStored<string[]>("career-cortex.skills", [], isStrings);

/** Follows the background search, and calls `onChange` when jobs were added or it finished. */
export function useSearch(source: JobSource, onChange: () => void) {
  const [status, setStatus] = useState<SearchStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const last = useRef<SearchStatus | null>(null);
  const changed = useRef(onChange);
  changed.current = onChange;

  const take = useCallback((next: SearchStatus) => {
    const before = last.current;
    last.current = next;
    setStatus(next);
    if (before && (before.added !== next.added || before.running !== next.running)) changed.current();
  }, []);
  const call = useCallback(async (action: () => Promise<SearchStatus>) => {
    setError(null);
    try {
      take(await action());
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }, [take]);

  useEffect(() => {
    source.searchStatus().then(take, () => {}); // The page already reports a server that is offline.
  }, [source, take]);
  const running = !!status?.running;
  useEffect(() => {
    if (!running) return;
    const t = setInterval(() => source.searchStatus().then(take, () => {}), 1200);
    return () => clearInterval(t);
  }, [running, source, take]);

  return {
    status, error, running,
    start: useCallback((query: string | null, country = "", years = "") => call(() => source.startSearch(query, country, years)), [call, source]),
    cancel: useCallback(() => call(() => source.cancelSearch()), [call, source]),
  };
}
export type Search = ReturnType<typeof useSearch>;

/** What the "Find jobs" form needs, wherever it is shown. */
export interface Find {
  search: Search;
  title: string;
  setTitle: (t: string) => void;
  suggestions: string[];
  country: string;
  setCountry: (c: string) => void;
  countries: string[];
  years: string;
  setYears: (y: string) => void;
}

export type Patch = Record<string, string | null>;

/** The URL holds the view, the filters and the open job, so refresh and Back work. */
export function useUrl() {
  const [params, setParams] = useState(() => new URLSearchParams(location.search));
  useEffect(() => {
    const sync = () => setParams(new URLSearchParams(location.search));
    addEventListener("popstate", sync);
    return () => removeEventListener("popstate", sync);
  }, []);
  const update = useCallback((patch: Patch, replace = false) => {
    const next = new URLSearchParams(location.search);
    for (const [k, v] of Object.entries(patch)) v ? next.set(k, v) : next.delete(k);
    const qs = next.toString();
    history[replace ? "replaceState" : "pushState"](null, "", qs ? `?${qs}` : location.pathname);
    setParams(next);
  }, []);
  return [params, update] as const;
}

const SORTS: Sort[] = ["match_desc", "date", "company"];
export function readQuery(p: URLSearchParams, skills: string[], country: string, years: string): JobQuery {
  const sort = p.get("sort") as Sort;
  const int = (k: string, lo: number, hi: number) => Math.min(hi, Math.max(lo, parseInt(p.get(k) ?? "", 10) || lo));
  return {
    skills,
    search: p.get("q") ?? "",
    location: p.get("location") ?? "",
    jobType: p.get("type") ?? "",
    remoteOnly: p.get("remote") === "1",
    minScore: int("min", 0, 100),
    country,
    years,
    sort: SORTS.includes(sort) ? sort : "match_desc",
    page: int("page", 1, 1e6),
  };
}

export interface Loaded<T> {
  data: T | null;
  error: SourceError | null;
  loading: boolean;
  retry: () => void;
}

/** Loads when `key` changes and keeps the last result on screen while the next one arrives. */
export function useLoad<T>(key: string | null, load: (signal: AbortSignal) => Promise<T>): Loaded<T> {
  const [state, set] = useState<{ data: T | null; error: SourceError | null; loading: boolean }>({ data: null, error: null, loading: key !== null });
  const [tick, setTick] = useState(0);
  useEffect(() => {
    if (key === null) return;
    const ctl = new AbortController();
    set((s) => ({ ...s, loading: true }));
    load(ctl.signal).then(
      (data) => !ctl.signal.aborted && set({ data, error: null, loading: false }),
      (e) => !ctl.signal.aborted && set({ data: null, error: e instanceof SourceError ? e : new SourceError("unknown", String(e)), loading: false }),
    );
    return () => ctl.abort();
    // `load` is rebuilt every render; `key` names everything it depends on.
  }, [key, tick]);
  return { ...state, retry: useCallback(() => setTick((t) => t + 1), []) };
}
