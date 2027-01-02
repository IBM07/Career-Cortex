import { useEffect, useRef, useState } from "react";
import { JobRow } from "../shared/JobRow";
import type { JobSource, JobStatus } from "../shared/types";
import { fillApplications, MOST_AT_ONCE, useExtension } from "./extension";
import { Pager } from "./MatchesView";
import { LoadError, Notice } from "./Notice";
import { useLoad, type Patch } from "./state";

interface Props {
  source: JobSource;
  skills: string[];
  /** Changes when a job is saved, applied to or removed. */
  rev: number;
  params: URLSearchParams;
  set: (p: Patch, replace?: boolean) => void;
  onKeep: (id: number, status: JobStatus | null) => void;
  keepError: string | null;
  onFind: () => void;
  onSetUp: () => void;
}

const LISTS: { status: JobStatus; name: string; title: string; text: string }[] = [
  { status: "saved", name: "Saved", title: "Nothing saved yet.", text: "Choose Save next to a job in your matches, and it waits here until you're ready to apply." },
  { status: "applied", name: "Applied", title: "No applications yet.", text: "After you apply for a job, open it here or in your matches and choose Mark as applied." },
];

export function SavedView({ source, skills, rev, params, set, onKeep, keepError, onFind, onSetUp }: Props) {
  const list = LISTS.find((l) => l.status === params.get("list")) ?? LISTS[0]!;
  const wanted = Math.max(1, parseInt(params.get("page") ?? "", 10) || 1);
  const jobs = useLoad(`${rev} ${list.status} ${wanted} ${skills.join()}`, (signal) => source.tracked(list.status, skills, wanted, signal));
  const top = useRef<HTMLHeadingElement>(null);
  const extension = useExtension();
  const [picked, setPicked] = useState<number[]>([]);
  const [filling, setFilling] = useState<string | null>(null);
  useEffect(() => setPicked([]), [list]);
  // The extension marks jobs as applied in another tab.
  const { retry } = jobs;
  useEffect(() => {
    addEventListener("focus", retry);
    return () => removeEventListener("focus", retry);
  }, [retry]);
  const fillIn = async () => {
    setFilling(null);
    const problem = await fillApplications(picked);
    if (problem) setFilling(problem);
    else setPicked([]);
  };
  const open = (jobs.data?.jobs ?? []).filter((j) => !j.closed).map((j) => j.id);
  const all = open.slice(0, MOST_AT_ONCE);
  const allTicked = all.length > 0 && all.every((id) => picked.includes(id));
  const canFill = list.status === "saved" && !!jobs.data?.jobs.some((j) => !j.closed);
  const page = jobs.data?.pagination;
  const count = jobs.data?.tracked;
  const go = (n: number) => {
    set({ page: n > 1 ? String(n) : null });
    top.current?.focus({ preventScroll: true });
    scrollTo({ top: 0 });
  };
  return (
    <main className="saved wrap" id="main">
      <h1 className="d2" tabIndex={-1} ref={top}>Your jobs</h1>
      <div className="saved-lists" role="group" aria-label="Which jobs to show">
        {LISTS.map((l) => (
          <button key={l.status} type="button" aria-pressed={l === list} onClick={() => set({ list: l.status === "saved" ? null : l.status, page: null })}>
            {l.name}{count && <span> {count[l.status].toLocaleString()}</span>}
          </button>
        ))}
      </div>
      <section className="job-list" aria-label={list.name} aria-busy={jobs.loading}>
        {canFill && extension !== null && (
          <div className="fill-bar">
            {extension ? (
              <>
                <p role="status">{picked.length === MOST_AT_ONCE && open.length > MOST_AT_ONCE ? `${MOST_AT_ONCE} jobs ticked, the most at once. Do the others after these.` : picked.length ? `${picked.length} ${picked.length === 1 ? "job" : "jobs"} ticked.` : "Tick jobs to have their application forms filled in. You check each one and press Submit."}</p>
                <div className="fill-do">
                  <button type="button" className="btn btn-quiet" onClick={() => setPicked(allTicked ? [] : all)}>{allTicked ? "Clear all" : "Select all"}</button>
                  <button type="button" className="btn btn-red" disabled={!picked.length} onClick={fillIn}>Fill in applications</button>
                </div>
              </>
            ) : <p>Application forms can be filled in for you. <button type="button" className="link" onClick={onSetUp}>Set it up on the Resume page</button></p>}
          </div>
        )}
        {filling && <p className="progress is-bad" role="alert">{filling}</p>}
        {keepError && <p className="progress is-bad" role="alert">{keepError}</p>}
        {jobs.error && <LoadError error={jobs.error} retry={jobs.retry} />}
        {jobs.data && (
          <div className={jobs.loading ? "is-stale" : ""}>
            {jobs.data.jobs.map((j) => <JobRow key={j.id} job={j} onOpen={() => set({ job: String(j.id) })} onKeep={(s) => { onKeep(j.id, s); top.current?.focus({ preventScroll: true }); }} {...(extension && canFill ? { picked: picked.includes(j.id), onPick: (on: boolean) => setPicked(on ? [...picked, j.id].slice(0, MOST_AT_ONCE) : picked.filter((x) => x !== j.id)) } : {})} />)}
          </div>
        )}
        {page?.total_jobs === 0 && !jobs.loading && (
          <Notice title={list.title} action={<button type="button" className="btn btn-quiet" onClick={onFind}>See your matches</button>}><p>{list.text}</p></Notice>
        )}
        {page && page.total_jobs > 0 && !jobs.data!.jobs.length && (
          <Notice title="That page is past the end." action={<button type="button" className="btn btn-quiet" onClick={() => go(1)}>Go to page 1</button>} />
        )}
        {page && page.total_pages > 1 && jobs.data!.jobs.length > 0 && <Pager page={page} go={go} />}
      </section>
    </main>
  );
}
