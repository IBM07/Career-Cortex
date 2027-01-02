import { useLayoutEffect, useMemo, useRef } from "react";
import { CopyButton } from "../shared/CopyButton";
import { companyOf, formatDate, isThin, jobFacts, onCompanySite, OnlyFor, Score } from "../shared/JobRow";
import { SkillMark } from "../shared/skills";
import type { JobDetail, JobSource } from "../shared/types";
import { LoadError } from "./Notice";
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

function Body({ job }: { job: JobDetail }) {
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
      <p className="row-meta"><strong>{companyOf(job)}</strong><OnlyFor job={job} />{jobFacts(job).map((f) => <span key={f}>{f}</span>)}{date && <span>Posted {date}</span>}<span>Found on {onCompanySite(job) ? "the company's job page" : job.source}</span></p>
      <div className="sheet-score">
        <Score job={job} large />
        <p>{n ? <>You have <strong>{job.skills_matched.length} of the {n}</strong> {n === 1 ? "skill" : "skills"} found in this posting.{isThin(job) && " That's too few to be sure, so read it yourself."}</> : "No required skills were found in this posting, so there's nothing to score."}</p>
      </div>
      <div className="sheet-actions">
        {url && <a className="btn btn-red" href={url} target="_blank" rel="noreferrer noopener">Apply on {onCompanySite(job) ? "the company's site" : job.source}<span className="sr-only"> (opens in a new tab)</span></a>}
        <CopyButton text={summary} label="Copy summary" />
      </div>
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
      <section className="sheet-posting">
        <h3>The posting</h3>
        {job.description ? <Posting job={job} /> : <p className="muted">No text was saved for this job.</p>}
      </section>
    </>
  );
}

export function JobSheet({ id, skills, source, onClose }: { id: number; skills: string[]; source: JobSource; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  const job = useLoad(`${id}|${skills.join()}`, (signal) => source.job(id, skills, signal));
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
      onCancel={(e) => { e.preventDefault(); onClose(); }}
      onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}
    >
      <div className="sheet-in">
        <button type="button" className="link sheet-close" onClick={onClose}>Close</button>
        {job.error ? <LoadError error={job.error} retry={job.retry} /> : job.data ? <Body job={job.data} /> : <p className="muted" role="status">Opening the job</p>}
      </div>
    </dialog>
  );
}
