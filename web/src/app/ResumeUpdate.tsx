import { useEffect, useRef, useState } from "react";
import { SourceError, type JobDetail, type JobSource, type Resume, type Suggestions } from "../shared/types";
import { CantPrint, DownloadPdf, Lines, Pages, ResumeEditor } from "./ResumeEditor";
import { useLoad } from "./state";

type Line = NonNullable<Suggestions["items"][number]["line"]> & { use: boolean | null };
type Item = { skill: string; row: number | null; line: Line | null };
type Step =
  | { at: "closed" }
  | { at: "pick"; error?: string; noResume?: boolean }
  | { at: "working" }
  | { at: "review"; items: Item[]; from: Suggestions; busy?: boolean; error?: string };

interface Props {
  job: JobDetail;
  source: JobSource;
  /** Called after saving, with the skills that the person confirmed. */
  onSaved: (skills: string[]) => void;
  onAddResume: () => void;
}

/** Puts skills the person has, but left off, into a copy of their resume for this job. */
export function ResumeUpdate({ job, source, onSaved, onAddResume }: Props) {
  const [step, setStep] = useState<Step>({ at: "closed" });
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [rev, setRev] = useState(() => Date.now());
  const [editing, setEditing] = useState(false);
  const made = useLoad<Resume | null>(`copy|${job.id}|${rev}`, (signal) => source.resume(job.id, signal));
  const run = useRef<AbortController | null>(null);
  const top = useRef<HTMLHeadingElement>(null);
  const moved = useRef(false);
  useEffect(() => () => run.current?.abort(), []);
  // The button that was pressed is gone after each step, so hand the focus to the new heading.
  useEffect(() => {
    if (moved.current) top.current?.focus();
    moved.current = true;
  }, [step.at]);

  const chosen = job.skills_missing.filter((s) => s in notes);
  const suggest = async () => {
    const ctl = (run.current = new AbortController());
    setStep({ at: "working" });
    try {
      const from = await source.suggest(job.id, chosen.map((skill) => ({ skill, note: notes[skill]!.trim() })), ctl.signal);
      if (ctl.signal.aborted) return;
      setStep({ at: "review", from, items: from.items.map((x) => ({ ...x, line: x.line && { ...x.line, use: null } })) });
    } catch (e) {
      if (ctl.signal.aborted) return;
      setStep({ at: "pick", error: e instanceof Error ? e.message : String(e), noResume: e instanceof SourceError && e.code === "no_resume" });
    }
  };
  const save = async (now: Extract<Step, { at: "review" }>) => {
    setStep({ ...now, busy: true, error: undefined });
    try {
      await source.acceptChanges(job.id, now.items.map(({ skill, row }) => ({ skill, row })), now.items.flatMap(({ line }) => (line?.use && line.text.trim() ? [{ action: line.action, id: line.id, text: line.text }] : [])));
      setNotes({});
      setRev(Date.now());
      setStep({ at: "closed" });
      onSaved(now.items.map((x) => x.skill));
    } catch (e) {
      setStep({ ...now, busy: false, error: `Nothing was saved. ${e instanceof Error ? e.message : ""}` });
    }
  };

  if (step.at === "closed") {
    const more = job.skills_missing.length > 0 && !job.closed && (
      <button type="button" className="btn btn-quiet" onClick={() => setStep({ at: "pick" })}>{made.data ? "Add more skills" : "I have some of these"}</button>
    );
    if (!made.data) return more ? <div className="update-start">{more}</div> : null;
    return (
      <section className="update" aria-labelledby="copy-h">
        <h3 id="copy-h" ref={top} tabIndex={-1}>Your resume for this job</h3>
        <p className="update-lead">It has the skills you confirmed, with the ones this job asks for first.</p>
        <CantPrint letters={made.data.missing_letters} />
        <div className="sheet-actions">
          <DownloadPdf jobId={job.id} main />
          <button type="button" className="btn btn-quiet" onClick={() => setEditing(true)}>Edit</button>
          {more}
        </div>
        <details className="update-preview">
          <summary>Preview</summary>
          <Pages jobId={job.id} resume={made.data} rev={rev} />
        </details>
        {editing && <ResumeEditor source={source} jobId={job.id} resume={made.data} onSaved={() => setRev(Date.now())} onClose={() => setEditing(false)} />}
      </section>
    );
  }

  if (step.at === "pick")
    return (
      <form className="update" aria-labelledby="pick-h" onSubmit={(e) => { e.preventDefault(); void suggest(); }}>
        <h3 id="pick-h" ref={top} tabIndex={-1}>Which of these do you really have?</h3>
        <p className="update-lead">Only tick what you could talk about in an interview.</p>
        <ul className="pick">
          {job.skills_missing.map((s) => (
            <li key={s}>
              <label className="check">
                <input type="checkbox" checked={s in notes} onChange={(e) => setNotes(({ [s]: _, ...rest }) => (e.target.checked ? { ...rest, [s]: "" } : rest))} />
                {s}
              </label>
              {s in notes && (
                <label>
                  <span className="field-label">Where did you use it? <span className="muted">Optional</span></span>
                  <input className="field" value={notes[s]} maxLength={400} placeholder="What you did with it, and at which job or project" onChange={(e) => setNotes({ ...notes, [s]: e.target.value })} />
                </label>
              )}
            </li>
          ))}
        </ul>
        {step.error && <p className="progress is-bad" role="alert">{step.error}</p>}
        <div className="sheet-actions">
          {step.noResume ? <button type="button" className="btn btn-red" onClick={onAddResume}>Go to the Resume page</button> : <button type="submit" className="btn btn-red" disabled={!chosen.length}>Update my resume</button>}
          <button type="button" className="btn btn-quiet" onClick={() => setStep({ at: "closed" })}>Cancel</button>
        </div>
        <p className="next-note">You see every change before it's saved.</p>
      </form>
    );

  if (step.at === "working")
    return (
      <section className="update" aria-labelledby="work-h">
        <h3 id="work-h" ref={top} tabIndex={-1}>Working out the changes</h3>
        <p className="update-lead" role="status">This takes a few seconds for each skill with a note.</p>
        <div className="sheet-actions"><button type="button" className="btn btn-quiet" onClick={() => { run.current?.abort(); setStep({ at: "pick" }); }}>Cancel</button></div>
      </section>
    );

  const set = (i: number, patch: Partial<Item>) => setStep({ ...step, items: step.items.map((x, n) => (n === i ? { ...x, ...patch } : x)) });
  const waiting = step.items.filter((x) => x.line && x.line.use === null).length;
  return (
    <section className="update" aria-labelledby="review-h">
      <h3 id="review-h" ref={top} tabIndex={-1}>Check the changes</h3>
      <p className="update-lead">Nothing is saved yet. Skills go into your main resume and the copy for this job. Changed lines only go into the copy.</p>
      <ul className="review">
        {step.items.map((item, i) => {
          const { line } = item;
          const edit = (patch: Partial<Line>) => set(i, { line: { ...line!, ...patch } });
          return (
            <li key={item.skill}>
              <h4>{item.skill}</h4>
              {step.from.rows.length > 0 ? (
                <label className="review-row">
                  <span className="field-label">Goes into the row</span>
                  <select className="field" value={item.row ?? ""} onChange={(e) => set(i, { row: Number(e.target.value) })}>
                    {step.from.rows.map((r) => <option key={r.id} value={r.id}>{r.label}</option>)}
                  </select>
                </label>
              ) : <p className="muted">Your resume has no skills section, so one is added.</p>}
              {line && (
                <div className={`review-line ${line.use === false ? "is-skipped" : ""}`}>
                  {line.action === "change" ? (
                    <><p className="field-label">Now</p><p className="review-old">{line.old}</p></>
                  ) : (
                    <label className="review-row">
                      <span className="field-label">New line under</span>
                      <select className="field" value={line.id} onChange={(e) => edit({ id: Number(e.target.value) })}>
                        {step.from.entries.map((x) => <option key={x.id} value={x.id}>{x.text}</option>)}
                      </select>
                    </label>
                  )}
                  <p className="field-label">{line.by === "you" ? "Your note, to reword as you like" : "Suggested. Change any word you like"}</p>
                  <Lines label={`Line about ${item.skill}`} value={line.text} onChange={(text) => edit({ text })} />
                  <div className="review-do" role="group" aria-label={`Line about ${item.skill}`}>
                    <button type="button" className="btn btn-quiet" aria-pressed={line.use === true} onClick={() => edit({ use: true })}>Use this line</button>
                    <button type="button" className="btn btn-quiet" aria-pressed={line.use === false} onClick={() => edit({ use: false })}>Skip it</button>
                  </div>
                </div>
              )}
            </li>
          );
        })}
      </ul>
      {step.error && <p className="progress is-bad" role="alert">{step.error}</p>}
      <div className="sheet-actions">
        <button type="button" className="btn btn-red" disabled={waiting > 0 || step.busy} onClick={() => save(step)}>{step.busy ? "Saving" : "Save to my resume"}</button>
        <button type="button" className="btn btn-quiet" disabled={step.busy} onClick={() => setStep({ at: "pick" })}>Back</button>
      </div>
      <p className="next-note" role="status">{waiting ? `Choose "Use this line" or "Skip it" for ${waiting === 1 ? "1 line" : `${waiting} lines`} first.` : ""}</p>
    </section>
  );
}
