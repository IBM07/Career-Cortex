import { useEffect, useRef, useState, type DragEvent } from "react";
import { mergeSkills, SkillEditor } from "../shared/skills";
import { SourceError, type Health, type JobSource, type ParsedResume } from "../shared/types";
import { FindJobs, SearchProgress } from "./FindJobs";
import { Command } from "./Notice";
import type { Find } from "./state";

type Upload =
  | { step: "idle" }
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
  const [over, setOver] = useState(false);
  const file = useRef<HTMLInputElement>(null);
  const run = useRef<AbortController | null>(null);
  const latest = useRef(skills);
  latest.current = skills;
  useEffect(() => () => run.current?.abort(), []);

  const read = async (f: File | undefined) => {
    if (!f) return;
    run.current?.abort();
    if (!/\.pdf$/i.test(f.name)) return setUp({ step: "failed", name: f.name, message: "That isn't a PDF. Export your resume as a PDF and try again." });
    if (f.size > MAX_MB * 1024 * 1024) return setUp({ step: "failed", name: f.name, message: `That file is over ${MAX_MB} MB. Try a smaller export.` });
    const ctl = (run.current = new AbortController());
    setUp({ step: "reading", name: f.name, started: Date.now() });
    try {
      const result = await source.parseResume(f, ctl.signal);
      if (ctl.signal.aborted) return;
      setSkills(mergeSkills(latest.current, result.skills));
      onRead(result);
      setUp({ step: "done", name: f.name, result });
    } catch (e) {
      if (ctl.signal.aborted) return;
      setUp({ step: "failed", name: f.name, message: e instanceof SourceError ? e.message : "The resume couldn't be read." });
    }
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
            {up.step === "idle" && <p className="drop-lead">Drop a PDF here. It's read on this computer and never uploaded anywhere.</p>}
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
              <button type="button" className="btn btn-quiet" onClick={() => { run.current?.abort(); setUp({ step: "idle" }); }}>Cancel</button>
            </>
          ) : (
            <button type="button" className={`btn ${skills.length ? "btn-quiet" : "btn-red"}`} onClick={() => file.current?.click()}>
              {up.step === "idle" ? "Choose a PDF" : "Choose another PDF"}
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
