import { useEffect, useRef, useState, type DragEvent } from "react";
import { mergeSkills, SkillEditor } from "../shared/skills";
import { SourceError, type Health, type JobSource, type ParsedResume, type Resume } from "../shared/types";
import { DetailsForm } from "./DetailsForm";
import { FindJobs, SearchProgress } from "./FindJobs";
import { Command } from "./Notice";
import { CantPrint, DownloadPdf, Pages, ResumeEditor } from "./ResumeEditor";
import { useLoad, type Find } from "./state";

type Upload =
  | { step: "idle" }
  | { step: "asking"; file: File }
  | { step: "reading"; name: string; started: number }
  | { step: "done"; name: string; result: ParsedResume }
  | { step: "failed"; name: string; message: string };

const MAX_MB = 10;

function Elapsed({ since }: { since: number }) {
  const [now, setNow] = useState(since);
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);
  return <span className="mono" aria-hidden="true">{Math.max(0, Math.floor((now - since) / 1000))}s</span>;
}

const workTime = (m: number) => (m < 12 ? `${m} ${m === 1 ? "month" : "months"}` : `${Math.floor(m / 12)} ${m < 24 ? "year" : "years"}`);

/** The stored resume: what it looks like as a PDF, and what to do with it. */
function Stored({ source, resume, rev, onChange }: { source: JobSource; resume: Resume; rev: number; onChange: () => void }) {
  const [editing, setEditing] = useState(false);
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const remove = async () => {
    try {
      await source.deleteResume();
      onChange();
    } catch (e) {
      setError(`It wasn't deleted. ${e instanceof Error ? e.message : ""}`);
    }
  };
  return (
    <section className="stored" aria-labelledby="stored-h">
      <h2 id="stored-h">Your resume</h2>
      {!resume.changed && <p className="stored-check"><strong>Check that everything came across.</strong> The app rebuilt {resume.file_name} in its own layout, so compare the two before you send this one.</p>}
      {!resume.changed && resume.left_out.length > 0 && (
        <div className="stored-left">
          <p>These lines didn't fit anywhere. Add them yourself if they matter:</p>
          <ul>{resume.left_out.map((t, i) => <li key={i}>{t}</li>)}</ul>
        </div>
      )}
      <CantPrint letters={resume.missing_letters} />
      <div className="sheet-actions">
        <button type="button" className="btn btn-quiet" onClick={() => setEditing(true)}>Edit</button>
        <DownloadPdf jobId={null} />
        {!asking && <button type="button" className="btn btn-quiet" onClick={() => setAsking(true)}>Delete my resume and details</button>}
      </div>
      {asking && (
        <div className="stored-ask" role="alert">
          <p>Delete your resume, every copy made for a job, your details and the answers you kept? This can't be undone.</p>
          <div className="sheet-actions">
            <button type="button" className="btn btn-red" onClick={remove}>Delete</button>
            <button type="button" className="btn btn-quiet" autoFocus onClick={() => setAsking(false)}>Keep it</button>
          </div>
        </div>
      )}
      {error && <p className="progress is-bad" role="alert">{error}</p>}
      <Pages jobId={null} resume={resume} rev={rev} />
      {editing && <ResumeEditor source={source} jobId={null} resume={resume} onSaved={onChange} onClose={() => setEditing(false)} />}
    </section>
  );
}

interface Props {
  source: JobSource;
  health: Health | null;
  recheck: () => void;
  find: Find;
  onRead: (result: ParsedResume) => void;
  skills: string[];
  setSkills: (s: string[]) => void;
  onCompare: () => void;
}

export function ResumeView({ source, health, recheck, find, onRead, skills, setSkills, onCompare }: Props) {
  const [up, setUp] = useState<Upload>({ step: "idle" });
  const [rev, setRev] = useState(() => Date.now());
  const stored = useLoad<Resume | null>(`resume|${rev}`, (signal) => source.resume(null, signal));
  const [over, setOver] = useState(false);
  const file = useRef<HTMLInputElement>(null);
  const run = useRef<AbortController | null>(null);
  const latest = useRef(skills);
  latest.current = skills;
  useEffect(() => () => run.current?.abort(), []);

  const read = async (f: File | undefined, choice?: "replace" | "keep") => {
    if (!f) return;
    run.current?.abort();
    if (!/\.pdf$/i.test(f.name)) return setUp({ step: "failed", name: f.name, message: "That isn't a PDF. Export your resume as a PDF and try again." });
    if (f.size > MAX_MB * 1024 * 1024) return setUp({ step: "failed", name: f.name, message: `That file is over ${MAX_MB} MB. Try a smaller export.` });
    if (stored.data?.changed && !choice) return setUp({ step: "asking", file: f });
    const ctl = (run.current = new AbortController());
    setUp({ step: "reading", name: f.name, started: Date.now() });
    try {
      const result = await source.parseResume(f, choice === "keep", ctl.signal);
      if (ctl.signal.aborted) return;
      setSkills(mergeSkills(latest.current, result.skills));
      onRead(result);
      setUp({ step: "done", name: f.name, result });
    } catch (e) {
      if (ctl.signal.aborted) return;
      setUp({ step: "failed", name: f.name, message: e instanceof SourceError ? e.message : "The resume couldn't be read." });
    }
    setRev(Date.now());
    recheck();
  };
  const drop = (e: DragEvent) => {
    e.preventDefault();
    setOver(false);
    if (up.step !== "reading") void read(e.dataTransfer.files[0]);
  };

  const ai = health?.ollama;
  return (
    <main className="resume wrap" id="main">
      <section className="resume-in" aria-labelledby="resume-h">
        <h1 id="resume-h" className="d1">Hand over your resume.</h1>
        <div
          className={`drop ${over ? "is-over" : ""}`}
          onDragOver={(e) => { e.preventDefault(); setOver(true); }}
          onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node)) setOver(false); }}
          onDrop={drop}
        >
          <input
            ref={file} type="file" accept="application/pdf,.pdf" className="sr-only" tabIndex={-1} aria-label="Resume PDF"
            onChange={(e) => { void read(e.target.files?.[0]); e.target.value = ""; }}
          />
          <div className="drop-status" role="status">
            {up.step === "idle" && <p className="drop-lead">Drop a PDF here. It stays on this computer and is never uploaded anywhere.</p>}
            {up.step === "asking" && (
              <>
                <p className="drop-lead">Replace your resume with {up.file.name}?</p>
                <p className="muted">Your resume has changes. Replacing it removes them, and the copies made for jobs.</p>
              </>
            )}
            {up.step === "reading" && (
              <>
                <p className="drop-lead">Reading {up.name} <Elapsed since={up.started} /></p>
                <p className="muted">The first read is slower, because the model has to load into memory.</p>
              </>
            )}
            {up.step === "done" && (
              <>
                <p className="drop-lead">Found {up.result.skills.length} skills in {up.name}.</p>
                <p className="muted">{up.result.method === "ollama" ? "Ollama picked these out. Remove anything it got wrong." : "Ollama wasn't available, so this used simple keyword matching. Check the list carefully."}</p>
                <p className="muted">{up.result.months === null ? "No work dates were found, so set your experience below to hide jobs that are out of reach." : `It shows about ${workTime(up.result.months)} of work experience. Jobs that ask for much more will be hidden.`}</p>
              </>
            )}
            {up.step === "failed" && <p className="drop-lead is-bad">{up.message}</p>}
          </div>
          {up.step === "reading" ? (
            <>
              <div className="reading-line" aria-hidden="true" />
              <button type="button" className="btn btn-quiet" onClick={() => { run.current?.abort(); setUp({ step: "idle" }); setRev(Date.now()); }}>Cancel</button>
            </>
          ) : up.step === "asking" ? (
            <div className="sheet-actions">
              <button type="button" className="btn btn-red" onClick={() => void read(up.file, "replace")}>Replace it</button>
              <button type="button" className="btn btn-quiet" onClick={() => void read(up.file, "keep")}>Only read the skills</button>
              <button type="button" className="btn btn-quiet" onClick={() => setUp({ step: "idle" })}>Cancel</button>
            </div>
          ) : (
            <button type="button" className={`btn ${skills.length ? "btn-quiet" : "btn-red"}`} onClick={() => file.current?.click()}>
              {up.step === "idle" && !stored.data ? "Choose a PDF" : "Choose another PDF"}
            </button>
          )}
        </div>
        {ai && !ai.ok && (
          <div className="aside-note">
            <p><strong>Ollama isn't running.</strong> You can still upload, using simpler keyword matching. For a better read, start it first.</p>
            <Command>ollama serve</Command>
          </div>
        )}
        {ai?.ok && !ai.model_ready && (
          <div className="aside-note">
            <p><strong>The model isn't installed yet.</strong> Until it is, uploads use simpler keyword matching.</p>
            <Command>{`ollama pull ${ai.model}`}</Command>
          </div>
        )}
        {stored.data && <Stored source={source} resume={stored.data} rev={rev} onChange={() => setRev(Date.now())} />}
        {stored.data && <DetailsForm source={source} countries={find.countries} rev={rev} />}
      </section>

      <section className="resume-out" aria-labelledby="skills-h">
        <div className="section-head">
          <h2 id="skills-h">Your skills</h2>
          {skills.length > 0 && <button type="button" className="link" onClick={() => { setSkills([]); setUp({ step: "idle" }); }}>Clear all</button>}
        </div>
        {!skills.length && <p className="skills-empty">Nothing here yet. Add a resume, or type your skills below.</p>}
        <SkillEditor skills={skills} onChange={setSkills} />
        <div className="next">
          <h2>Find jobs</h2>
          <FindJobs {...find} onStart={onCompare} />
          <p className="next-note">This searches the job pages of over 100 companies, then Himalayas and Jobicy. Those two are sent the job title, country and experience level. Companies are only asked for their job lists, some of them by country.</p>
          <SearchProgress search={find.search} />
          {health?.database.ok && health.database.jobs > 0 && (
            <button type="button" className="btn btn-quiet compare" onClick={onCompare}>
              See the {health.database.jobs.toLocaleString()} {health.database.jobs === 1 ? "job" : "jobs"} already collected
            </button>
          )}
        </div>
      </section>
    </main>
  );
}
