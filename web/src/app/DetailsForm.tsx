import { useCallback, useEffect, useState, type FormEvent, type ReactNode } from "react";
import type { Details, DetailsPage, JobSource, TextDetail } from "../shared/types";
import { allowedSites, forgetSite, useExtension } from "./extension";
import { Lines } from "./ResumeEditor";
import { useLoad } from "./state";

const FIELDS: { key: TextDetail; name: string; auto?: string; hint?: string }[] = [
  { key: "first_name", name: "First name", auto: "given-name" }, { key: "last_name", name: "Last name", auto: "family-name" },
  { key: "preferred_name", name: "Name you go by", hint: "If it's different" }, { key: "email", name: "Email", auto: "email" },
  { key: "phone", name: "Phone", auto: "tel", hint: "With the country code, such as +971" }, { key: "city", name: "City", auto: "address-level2" },
  { key: "linkedin", name: "LinkedIn address" }, { key: "github", name: "GitHub address" }, { key: "website", name: "Website or portfolio" },
  { key: "employer", name: "Current or last employer" }, { key: "job_title", name: "Current or last job title" },
  { key: "notice", name: "Notice period", hint: "Such as 1 month" }, { key: "salary", name: "Salary you want", hint: "With currency and period, such as AED 180,000 a year" },
  { key: "heard", name: "How you usually find jobs", hint: "Such as LinkedIn" },
];
const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const TIMES = ["Flexible", "Morning", "Afternoon", "Evening"];

function Ticks({ name, all, chosen, onChange }: { name: string; all: string[]; chosen: string[]; onChange: (next: string[]) => void }) {
  return (
    <fieldset className="ticks">
      <legend className="field-label">{name}</legend>
      {all.map((x) => <label key={x}><input type="checkbox" checked={chosen.includes(x)} onChange={(e) => onChange(all.filter((y) => (y === x ? e.target.checked : chosen.includes(y))))} />{x}</label>)}
    </fieldset>
  );
}

function Sites() {
  const [sites, setSites] = useState<string[]>([]);
  const load = useCallback(() => void allowedSites().then(setSites), []);
  useEffect(() => {
    load();
    addEventListener("focus", load);
    return () => removeEventListener("focus", load);
  }, [load]);
  if (!sites.length) return null;
  return (
    <details className="update-preview">
      <summary>Sites you allowed ({sites.length})</summary>
      <ul className="sites">
        {sites.map((s) => {
          const name = s.replace(/^https:\/\/|\/\*$/g, "");
          return <li key={s}>{name} <button type="button" className="link" onClick={() => void forgetSite(s).then(load)}>Remove<span className="sr-only"> {name}</span></button></li>;
        })}
      </ul>
    </details>
  );
}

function Setup() {
  const there = useExtension();
  if (there === null) return null;
  return (
    <div className="stored-check">
      {there ? (
        <>
          <p><strong>The extension is connected.</strong> Go to Saved, tick the jobs you want and choose Fill in applications.</p>
          <p>On a job site it doesn't know, press its icon next to the address bar. Chrome asks once whether to allow that site.</p>
          <Sites />
        </>
      ) : (
        <>
          <p><strong>Add the extension to Chrome once.</strong> It fills in forms, and you check them and press Submit yourself.</p>
          <ol className="steps">
            <li>Open <code className="mono">chrome://extensions</code> and turn on Developer mode.</li>
            <li>Choose Load unpacked and pick the <code className="mono">extension</code> folder inside the Career Cortex folder.</li>
            <li>Come back here and reload this page.</li>
          </ol>
        </>
      )}
      <p>To help find problems, a report of each form is kept in the <code className="mono">data/forms</code> folder on this computer. It has the questions, not your answers.</p>
      <p>Some job sites upload your resume as soon as it's attached, before you press Submit.</p>
    </div>
  );
}

function Saved({ page, source, onChange }: { page: DetailsPage; source: JobSource; onChange: () => void }) {
  const [draft, setDraft] = useState<Record<number, string>>({});
  const [error, setError] = useState<string | null>(null);
  const run = async (action: Promise<unknown>) => {
    setError(null);
    try {
      await action;
      onChange();
    } catch (e) {
      setError(`That wasn't saved. ${e instanceof Error ? e.message : ""}`);
    }
  };
  if (!page.answers.length) return null;
  return (
    <details className="update-preview">
      <summary>Answers you kept ({page.answers.length})</summary>
      {error && <p className="progress is-bad" role="alert">{error}</p>}
      <ul className="review">
        {page.answers.map((a) => {
          const value = draft[a.id] ?? a.value;
          return (
            <li key={a.id}>
              <p className="field-label">{a.label}</p>
              <Lines label={`Answer to: ${a.label}`} value={value} onChange={(v) => setDraft({ ...draft, [a.id]: v })} />
              <div className="review-do">
                {value !== a.value && value.trim() && <button type="button" className="btn btn-quiet" onClick={() => run(source.editAnswer(a.id, value))}>Save<span className="sr-only"> answer to {a.label}</span></button>}
                <button type="button" className="btn btn-quiet" onClick={() => run(source.deleteAnswer(a.id))}>Delete<span className="sr-only"> answer to {a.label}</span></button>
              </div>
            </li>
          );
        })}
      </ul>
    </details>
  );
}

function Form({ page, countries, source, onChange }: { page: DetailsPage; countries: string[]; source: JobSource; onChange: () => void }) {
  const [now, setNow] = useState<Details>(() => page.details ?? { ...page.suggested, work_countries: [] });
  const [state, setState] = useState<{ busy?: boolean; error?: string; saved?: boolean }>({ saved: !!page.details });
  const edit = (patch: Partial<Details>) => {
    setNow({ ...now, ...patch });
    setState({});
  };
  const save = async (e: FormEvent) => {
    e.preventDefault();
    setState({ busy: true });
    try {
      await source.saveDetails(now);
      setState({ saved: true });
      onChange();
    } catch (err) {
      setState({ error: `That wasn't saved. ${err instanceof Error ? err.message : ""}` });
    }
  };
  const field = (name: string, control: ReactNode, hint?: string) => (
    <label key={name}><span className="field-label">{name}{hint && <span className="muted"> {hint}</span>}</span>{control}</label>
  );
  return (
    <form onSubmit={save}>
      <p className="stored-check">{page.details ? "These go into application forms. Anything you leave empty stays empty on the form." : "These come from your resume. Check them and add the rest. Anything you leave empty stays empty on the form."}</p>
      <div className="details-grid">
        {FIELDS.map((f) => field(f.name, <input className="field" value={now[f.key] ?? ""} maxLength={300} autoComplete={f.auto ?? "off"} onChange={(e) => edit({ [f.key]: e.target.value })} />, f.hint))}
        {field("Country you live in", (
          <select className="field" value={now.country ?? ""} onChange={(e) => edit({ country: e.target.value })}>
            <option value="">Not set</option>
            {countries.map((c) => <option key={c}>{c}</option>)}
          </select>
        ))}
        {field("Would you relocate?", (
          <select className="field" value={now.relocate ?? ""} onChange={(e) => edit({ relocate: e.target.value as Details["relocate"] })}>
            <option value="">Ask me each time</option><option value="yes">Yes</option><option value="no">No</option>
          </select>
        ))}
      </div>
      <fieldset className="work">
        <legend className="field-label">Every country where you can work without sponsorship</legend>
        <p className="muted">{now.work_countries.length ? "For any other country, forms will say that you need sponsorship." : "Until you add one, questions about visas and work permission are left for you."}</p>
        {now.work_countries.length > 0 && (
          <ul className="skill-list">
            {now.work_countries.map((c) => (
              <li key={c}><button type="button" className="skill-chip" aria-label={`Remove ${c}`} onClick={() => edit({ work_countries: now.work_countries.filter((x) => x !== c) })}>{c}<span aria-hidden="true" className="skill-x">×</span></button></li>
            ))}
          </ul>
        )}
        <select className="field" aria-label="Add a country where you can work" value="" onChange={(e) => edit({ work_countries: [...now.work_countries, e.target.value] })}>
          <option value="">Add a country</option>
          {countries.filter((c) => !now.work_countries.includes(c)).map((c) => <option key={c}>{c}</option>)}
        </select>
      </fieldset>
      <fieldset className="work">
        <legend className="field-label">When you can work</legend>
        <p className="muted">Some forms ask for this, mostly for part-time and contract work. Leave it empty to answer each time.</p>
        <label className="hours"><span className="field-label">Hours a week</span><input className="field" type="number" min={1} max={80} inputMode="numeric" value={now.hours ?? ""} onChange={(e) => edit({ hours: e.target.value })} /></label>
        <Ticks name="Days" all={DAYS} chosen={now.days ?? []} onChange={(days) => edit({ days })} />
        <Ticks name="Times of day" all={TIMES} chosen={now.times ?? []} onChange={(times) => edit({ times })} />
      </fieldset>
      {state.error && <p className="progress is-bad" role="alert">{state.error}</p>}
      <div className="sheet-actions"><button className="btn btn-red" disabled={state.busy || state.saved}>{state.busy ? "Saving" : state.saved ? "Saved" : "Save my details"}</button></div>
    </form>
  );
}

/** What application forms ask for, and how to get them filled in. */
export function DetailsForm({ source, countries, rev }: { source: JobSource; countries: string[]; rev: number }) {
  const page = useLoad<DetailsPage>(`details|${rev}`, (signal) => source.details(signal));
  return (
    <section className="stored" aria-labelledby="apply-h">
      <h2 id="apply-h">Apply faster</h2>
      <Setup />
      <h3 className="details-h">Your details</h3>
      {page.data && countries.length > 0 && <Form key={`${rev}|${!!page.data.details}`} page={page.data} countries={countries} source={source} onChange={page.retry} />}
      {page.data && <Saved page={page.data} source={source} onChange={page.retry} />}
      {page.error && <p className="progress is-bad" role="alert">{page.error.message}</p>}
    </section>
  );
}
