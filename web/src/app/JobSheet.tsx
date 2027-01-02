import { useLayoutEffect, useMemo, useRef } from "react";
import { CopyButton } from "../shared/CopyButton";
import { companyOf, formatDate, isThin, jobFacts, Kept, onCompanySite, OnlyFor, Score } from "../shared/JobRow";
import { SkillMark } from "../shared/skills";
import type { JobDetail, JobSource, JobStatus } from "../shared/types";
import { openingJob } from "./extension";
import { LoadError } from "./Notice";
import { ResumeUpdate } from "./ResumeUpdate";
import { useLoad } from "./state";

const esc = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** Underlines your skills and strikes your gaps where they appear in the posting. */
function Posting({ job }: { job: JobDetail }) {
  const parts = useMemo(() => {
    const all = [...job.skills_matched, ...job.skills_missing].filter(Boolean).sort((a, b) => b.length - a.length);
    if (!all.length) return [job.description];
    return job.description.split(new RegExp(`(?<![\\p{L}\\p{N}])(${all.map(esc).join("|")})(?![\\p{L}\\p{N}+#])`, "giu"));
  }, [job]);
  const have = new Set(job.skills_matched.map((s) => s.toLowerCase()));
  return (
    <p className="posting">
      {parts.map((t, i) => (i % 2 ? <mark key={i} className={have.has(t.toLowerCase()) ? "in-have" : "struck"}>{t}</mark> : t))}
    </p>
  );
}

interface Shared {
  source: JobSource;
  keepError: string | null;
  /** The person confirmed these skills and has a resume copy for this job. */
  onUpdated: (skills: string[]) => void;
  onAddResume: () => void;
}

function Body({ job, source, onKeep, keepError, onUpdated, onAddResume }: Shared & { job: JobDetail; onKeep: (status: JobStatus | null) => void }) {
  const done = job.status === "applied" || job.closed;
  const n = job.required_skills.length ? job.skills_matched.length + job.skills_missing.length : 0;
  const url = job.apply_url && /^https?:\/\//i.test(job.apply_url) ? job.apply_url : null;
  const date = formatDate(job.posted_date);
  const summary = [
    `${job.title} at ${companyOf(job)}`,
    n ? `${job.match_score_int}% match (${job.skills_matched.length} of ${n} skills)` : null,
    job.skills_missing.length ? `Missing: ${job.skills_missing.join(", ")}` : null,
    url,
  ].filter(Boolean).join("\n");
  return (
    <>
      <h2 className="sheet-title" id="sheet-title">{job.title}</h2>
      <p className="row-meta"><strong>{companyOf(job)}</strong><Kept job={job} /><OnlyFor job={job} />{jobFacts(job).map((f) => <span key={f}>{f}</span>)}{date && <span>Posted {date}</span>}<span>Found on {onCompanySite(job) ? "the company's job page" : job.source}</span></p>
      <div className="sheet-score">
        <Score job={job} large />
        <p>{n ? <>You have <strong>{job.skills_matched.length} of the {n}</strong> {n === 1 ? "skill" : "skills"} found in this posting.{isThin(job) && " That's too few to be sure, so read it yourself."}</> : "No required skills were found in this posting, so there's nothing to score."}</p>
      </div>
      <div className="sheet-actions">
        {url && <a className={`btn ${done ? "btn-quiet" : "btn-red"}`} href={url} target="_blank" rel="noreferrer noopener" onClick={() => openingJob(job.id)} onAuxClick={() => openingJob(job.id)}>{done ? "Open the posting" : <>Apply on {onCompanySite(job) ? "the company's site" : job.source}</>}<span className="sr-only"> (opens in a new tab)</span></a>}
        <button type="button" className="btn btn-quiet" onClick={() => onKeep(job.status === "applied" ? "saved" : "applied")}>{job.status === "applied" ? "I haven't applied" : "Mark as applied"}</button>
        {job.status !== "applied" && <button type="button" className="btn btn-quiet" onClick={() => onKeep(job.status ? null : "saved")}>{job.status ? "Remove from saved" : "Save"}</button>}
        <CopyButton text={summary} label="Copy summary" />
      </div>
      <p className="sheet-kept" role="status">{job.closed ? "This job has closed. It stays in your list until you remove it." : job.status === "applied" ? "In your applied list." : job.status === "saved" ? "In your saved list." : ""}</p>
      {keepError && <p className="progress is-bad" role="alert">{keepError}</p>}
      {job.skills_matched.length > 0 && (
        <section className="sheet-skills">
          <h3>You have</h3>
          <ul>{job.skills_matched.map((s, i) => <li key={s}><SkillMark skill={s} have index={i} /></li>)}</ul>
        </section>
      )}
      {job.skills_missing.length > 0 && (
        <section className="sheet-skills">
          <h3>Missing</h3>
          <ul>{job.skills_missing.map((s, i) => <li key={s}><SkillMark skill={s} have={false} index={i + job.skills_matched.length} /></li>)}</ul>
        </section>
      )}
      <ResumeUpdate job={job} source={source} onSaved={onUpdated} onAddResume={onAddResume} />
      <section className="sheet-posting">
        <h3>The posting</h3>
        {job.description ? <Posting job={job} /> : <p className="muted">No text was saved for this job.</p>}
      </section>
    </>
  );
}

export function JobSheet({ id, skills, rev, onKeep, onClose, ...shared }: Shared & { id: number; skills: string[]; rev: number; onKeep: (id: number, status: JobStatus | null) => void; onClose: () => void }) {
  const { source } = shared;
  const ref = useRef<HTMLDialogElement>(null);
  const job = useLoad(`${rev}|${id}|${skills.join()}`, (signal) => source.job(id, skills, signal));
  // Layout effect: the dialog must close while still in the page, or focus is not handed back to the job.
  useLayoutEffect(() => {
    const d = ref.current!;
    if (!d.open) d.showModal();
    document.documentElement.classList.add("is-locked");
    return () => {
      document.documentElement.classList.remove("is-locked");
      d.close();
    };
  }, []);
  return (
    <dialog
      ref={ref} className="sheet" aria-labelledby={job.data ? "sheet-title" : undefined} aria-label={job.data ? undefined : "Job"}
      onCancel={(e) => { e.preventDefault(); if (e.target === e.currentTarget) onClose(); }}
      onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}
    >
      <div className="sheet-in">
        <button type="button" className="link sheet-close" onClick={onClose}>Close</button>
        {job.error ? <LoadError error={job.error} retry={job.retry} /> : job.data ? <Body job={job.data} onKeep={(s) => onKeep(id, s)} {...shared} /> : <p className="muted" role="status">Opening the job</p>}
      </div>
    </dialog>
  );
}
