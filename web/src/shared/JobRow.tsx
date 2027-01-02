import type { Job, JobStatus } from "./types";
import { Pen } from "./Pen";

const day = new Intl.DateTimeFormat(undefined, { day: "numeric", month: "short", year: "numeric" });
export const formatDate = (iso: string | null) => {
  if (!iso) return null;
  // Date-only strings parse as UTC midnight, which can show the previous day.
  const d = new Date(iso.length === 10 ? `${iso}T00:00` : iso);
  return Number.isNaN(+d) ? null : day.format(d);
};
const known = (v: string | null) => (v && !/^(not specified|unknown)$/i.test(v) ? v : null);
export const onCompanySite = (j: Job) => j.source === "Company sites";
/** "Remote, Spain, Italy, France and 12 more". Remote jobs store every country they accept. */
function place(j: Job) {
  const where = known(j.location);
  if (!where) return j.is_remote ? "Remote" : null;
  // Places from company sites contain commas, so those are separated by semicolons.
  const own = onCompanySite(j);
  const all = own || j.is_remote ? where.split(own ? "; " : ", ") : [where];
  const list = all.length > 4 ? `${all.slice(0, 3).join(own ? "; " : ", ")} and ${all.length - 3} more` : where;
  return j.is_remote && !/remote/i.test(where) ? `Remote, ${list}`.replace("Anywhere", "anywhere") : list;
}
const LEVEL = { entry: "Entry-level", mid: "Mid-level", senior: "Senior", lead: "Lead or above" };
/** What the job asks for. Falls back to the site's label when the server didn't work it out. */
const asks = (j: Job) => {
  const level = j.level ? LEVEL[j.level] : known(j.seniority);
  return j.min_years ? `${level ?? "Experience"}, ${j.min_years}+ ${j.min_years === 1 ? "year" : "years"}` : level;
};
export const jobFacts = (j: Job) => [place(j), asks(j), known(j.job_type)].filter((v): v is string => !!v);
/** Jobs only some people can get, whatever their skills. */
export const OnlyFor = ({ job }: { job: Job }) => (job.nationals ? <span className="only-for">{job.nationals} nationals only</span> : null);
/** Whether it's saved, applied to or closed. */
export const Kept = ({ job }: { job: Job }) => (
  <>
    {job.status && <span className="kept">{job.status === "saved" ? "Saved" : `Applied ${formatDate(job.status_date ?? null) ?? ""}`}</span>}
    {job.closed && <span className="kept is-closed">Closed</span>}
  </>
);
export const companyOf = (j: Job) => known(j.company) ?? "Company not listed";

/** With one or two known skills, even 100% says little. */
export const isThin = (j: Job) => j.required_skills.length < 3;

/** Strong matches (80 and up, on three skills or more) get circled. */
export function Score({ job, large = false }: { job: Job; large?: boolean }) {
  if (!job.required_skills.length)
    return <span className={`score score-none ${large ? "score-lg" : ""}`}><span aria-hidden="true">–</span><span className="sr-only">Not scored</span></span>;
  return (
    <span className={`score ${large ? "score-lg" : ""}`}>
      <span className="score-n">
        {job.match_score_int}
        {job.match_score_int >= 80 && !isThin(job) && <Pen key={job.id} kind="circle" seed={job.id} delay={200} />}
      </span>
      <span className="score-pc">%</span>
    </span>
  );
}

function Skills({ job }: { job: Job }) {
  if (!job.required_skills.length) return <p className="row-skills muted">No required skills found in this posting, so it has no score.</p>;
  const gaps = job.skills_missing.slice(0, 6);
  return (
    <p className="row-skills">
      <span className="row-have">
        <b>Have</b> {job.skills_matched.length ? job.skills_matched.join(", ") : "none yet"}
      </span>
      {gaps.length > 0 && (
        <span className="row-gap">
          <b>Missing</b>{" "}
          {gaps.map((s, i) => (
            <span key={s}>{i > 0 && ", "}<s className="struck">{s}</s></span>
          ))}
          {job.skills_missing.length > gaps.length && ` and ${job.skills_missing.length - gaps.length} more`}
        </span>
      )}
      {isThin(job) && <span className="muted">Few skills found in this posting, so the score is a rough guide and it ranks lower.</span>}
    </p>
  );
}

export function JobRow({ job, onOpen, onKeep, picked, onPick }: { job: Job; onOpen?: () => void; onKeep?: (status: JobStatus | null) => void; picked?: boolean; onPick?: (on: boolean) => void }) {
  const date = formatDate(job.posted_date);
  return (
    <article className="job-row">
      <Score job={job} />
      <div className="row-main">
        <h3 className="row-title">
          {onOpen ? <button type="button" onClick={onOpen}>{job.title}</button> : job.title}
        </h3>
        <p className="row-meta">
          <strong>{companyOf(job)}</strong>
          <Kept job={job} />
          <OnlyFor job={job} />
          {jobFacts(job).map((f) => <span key={f}>{f}</span>)}
        </p>
        <Skills job={job} />
      </div>
      <div className="row-side">
        {date && <time className="row-date" dateTime={job.posted_date!}>{date}</time>}
        {onPick && !job.closed && <label className="check row-pick"><input type="checkbox" checked={!!picked} onChange={(e) => onPick(e.target.checked)} />Fill in<span className="sr-only"> the application for {job.title}</span></label>}
        {onKeep && job.status !== "applied" && (
          <button type="button" className="link" onClick={() => onKeep(job.status ? null : "saved")}>{job.status ? "Remove" : "Save"}<span className="sr-only"> {job.title}</span></button>
        )}
      </div>
    </article>
  );
}
