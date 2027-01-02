import { useEffect, useRef, useState } from "react";
import { JobRow } from "../shared/JobRow";
import type { FilterOptions, Health, JobQuery, JobSource, JobsPage, JobStatus } from "../shared/types";
import { FindJobs, SearchProgress } from "./FindJobs";
import { LoadError, Notice } from "./Notice";
import { useLoad, type Find, type Patch } from "./state";

const RESET: Patch = { q: null, location: null, type: null, remote: null, min: null, sort: null, page: null };

/** Text that updates the URL shortly after typing stops. */
function DelayedField({ label, value, onCommit, list, placeholder }: { label: string; value: string; onCommit: (v: string) => void; list?: string[]; placeholder?: string }) {
  const [draft, setDraft] = useState(value);
  const commit = useRef(onCommit);
  commit.current = onCommit;
  useEffect(() => setDraft(value), [value]);
  useEffect(() => {
    if (draft === value) return;
    const t = setTimeout(() => commit.current(draft), 350);
    return () => clearTimeout(t);
  }, [draft, value]);
  return (
    <label>
      <span className="field-label">{label}</span>
      <input className="field" type="search" value={draft} placeholder={placeholder} list={list ? "locations" : undefined} onChange={(e) => setDraft(e.target.value)} />
      {list && <datalist id="locations">{list.map((v) => <option key={v} value={v} />)}</datalist>}
    </label>
  );
}

function MinScore({ value, onCommit }: { value: number; onCommit: (v: number) => void }) {
  const [draft, setDraft] = useState(value);
  useEffect(() => setDraft(value), [value]);
  useEffect(() => {
    if (draft === value) return;
    const t = setTimeout(() => onCommit(draft), 200);
    return () => clearTimeout(t);
  });
  return (
    <label>
      <span className="field-label range-label">Minimum match <output>{draft}%</output></span>
      <input type="range" min={0} max={100} step={5} value={draft} style={{ "--v": `${draft}%` } as React.CSSProperties} onChange={(e) => setDraft(+e.target.value)} />
    </label>
  );
}

function Filters({ q, options, set }: { q: JobQuery; options: FilterOptions | null; set: (p: Patch, replace?: boolean) => void }) {
  const change = (p: Patch) => set({ page: null, ...p }, true);
  const active = q.search || q.location || q.jobType || q.remoteOnly || q.minScore || q.sort !== "match_desc";
  return (
    <div className="filters">
      <DelayedField label="Title or company" value={q.search} onCommit={(v) => change({ q: v.trim() || null })} />
      <label>
        <span className="field-label">Sort by</span>
        <select className="field" value={q.sort} onChange={(e) => change({ sort: e.target.value === "match_desc" ? null : e.target.value })}>
          <option value="match_desc">Best match</option>
          <option value="date">Newest</option>
          <option value="company">Company, A to Z</option>
        </select>
      </label>
      <MinScore value={q.minScore} onCommit={(v) => change({ min: v ? String(v) : null })} />
      <label className="check">
        <input type="checkbox" checked={q.remoteOnly} onChange={(e) => change({ remote: e.target.checked ? "1" : null })} />
        Remote only
      </label>
      <DelayedField label="Location" value={q.location} list={options?.locations ?? []} onCommit={(v) => change({ location: v.trim() || null })} />
      <label>
        <span className="field-label">Job type</span>
        <select className="field" value={q.jobType} onChange={(e) => change({ type: e.target.value || null })}>
          <option value="">Any</option>
          {[...new Set([...(options?.job_types ?? []), ...(q.jobType ? [q.jobType] : [])])].map((t) => <option key={t}>{t}</option>)}
        </select>
      </label>
      {active && <button type="button" className="link" onClick={() => set(RESET)}>Clear filters</button>}
    </div>
  );
}

export function Pager({ page, go }: { page: JobsPage["pagination"]; go: (n: number) => void }) {
  return (
    <nav className="pager" aria-label="Pages">
      <button type="button" className="btn btn-quiet" disabled={!page.has_prev} onClick={() => go(page.current_page - 1)}>Previous</button>
      <span>Page {page.current_page} of {page.total_pages}</span>
      <button type="button" className="btn btn-quiet" disabled={!page.has_next} onClick={() => go(page.current_page + 1)}>Next</button>
    </nav>
  );
}

interface Props {
  source: JobSource;
  health: Health | null;
  find: Find;
  /** Changes when a search adds jobs. */
  rev: string;
  onKeep: (id: number, status: JobStatus | null) => void;
  keepError: string | null;
  query: JobQuery;
  set: (p: Patch, replace?: boolean) => void;
}

export function MatchesView({ source, health, find, rev, onKeep, keepError, query, set }: Props) {
  const jobs = useLoad(`${rev} ${JSON.stringify(query)}`, (signal) => source.search(query, signal));
  const options = useLoad(`options ${rev}`, (signal) => source.options(signal));
  const [narrow] = useState(() => matchMedia("(max-width: 60rem)").matches);
  const top = useRef<HTMLHeadingElement>(null);
  const page = jobs.data?.pagination;
  const hidden = jobs.data?.hidden_by_experience ?? 0;
  const filtered = !!(query.search || query.location || query.jobType || query.remoteOnly || query.minScore);
  const go = (n: number) => {
    set({ page: n > 1 ? String(n) : null });
    top.current?.focus({ preventScroll: true });
    scrollTo({ top: 0 });
  };

  let heading = "Comparing";
  if (jobs.error) heading = "No results";
  else if (page) {
    const n = `${page.total_jobs.toLocaleString()} ${page.total_jobs === 1 ? "job" : "jobs"}`;
    heading = !page.total_jobs && !filtered ? "Nothing to compare" : filtered ? `${n} left after filters` : `${n} compared`;
  }

  return (
    <main className="matches wrap" id="main">
      <header className="matches-head">
        <div>
        <h1 className="d2" tabIndex={-1} ref={top} aria-live="polite">{heading}</h1>
        <p className="matches-skills">
          {query.skills.length ? <>Against {query.skills.length} {query.skills.length === 1 ? "skill" : "skills"}: {query.skills.slice(0, 8).join(", ")}{query.skills.length > 8 && ` and ${query.skills.length - 8} more`}. </> : "Without your skills, every job scores 0%. "}
          <button type="button" className="link" onClick={() => set({ view: null })}>{query.skills.length ? "Edit skills" : "Add skills"}</button>
          {query.country && <> Showing only jobs open to people in {query.country}.</>}
          {hidden > 0 && <> {hidden.toLocaleString()} {hidden === 1 ? "job is" : "jobs are"} hidden, because {hidden === 1 ? "it is" : "they are"} too far from your experience.</>}
        </p>
        </div>
        <FindJobs {...find} />
      </header>
      <details className="filter-rail" open={!narrow}>
        <summary>Filters</summary>
        <Filters q={query} options={options.data} set={set} />
      </details>
      <section className="job-list" aria-label="Jobs" aria-busy={jobs.loading}>
        <SearchProgress search={find.search} />
        {health?.ollama.model_ready && health.database.keyword_only > 0 && !find.search.running && (
          <div className="progress">
            <p>{health.database.keyword_only.toLocaleString()} {health.database.keyword_only === 1 ? "job was" : "jobs were"} read by simple keyword matching. Ollama can read them more accurately.</p>
            <button type="button" className="link" onClick={() => void find.search.start(null)}>Read with Ollama</button>
          </div>
        )}
        {keepError && <p className="progress is-bad" role="alert">{keepError}</p>}
        {jobs.error && <LoadError error={jobs.error} retry={jobs.retry} />}
        {!jobs.data && !jobs.error && Array.from({ length: 5 }, (_, i) => (
          <div className="job-row ghost" key={i} aria-hidden="true"><i /><div><i /><i /><i /></div></div>
        ))}
        {jobs.data && (
          <div className={jobs.loading ? "is-stale" : ""}>
            {jobs.data.jobs.map((j) => <JobRow key={j.id} job={j} onOpen={() => set({ job: String(j.id) })} onKeep={(s) => onKeep(j.id, s)} />)}
          </div>
        )}
        {page?.total_jobs === 0 && (filtered ? (
          <Notice title="Nothing fits those filters." action={<button type="button" className="btn btn-quiet" onClick={() => set(RESET)}>Clear filters</button>}>
            <p>Try a lower minimum match, or a wider location.</p>
          </Notice>
        ) : (
          !find.search.running && (
            <Notice title={health?.database.jobs ? "None of the jobs collected so far fit you." : "No jobs collected yet."}>
              <p>Enter a job title above and choose Find jobs. It takes about half a minute.</p>
            </Notice>
          )
        ))}
        {page && page.total_jobs > 0 && !jobs.data!.jobs.length && (
          <Notice title="That page is past the end." action={<button type="button" className="btn btn-quiet" onClick={() => go(1)}>Go to page 1</button>} />
        )}
        {page && page.total_pages > 1 && jobs.data!.jobs.length > 0 && (
          <Pager page={page} go={go} />
        )}
      </section>
    </main>
  );
}
