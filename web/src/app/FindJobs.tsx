import { useId } from "react";
import type { Find, Search } from "./state";

const jobs = (n: number) => `${n.toLocaleString()} ${n === 1 ? "job" : "jobs"}`;

export function FindJobs({ search, title, setTitle, suggestions, country, setCountry, countries, years, setYears, onStart }: Find & { onStart?: () => void }) {
  const id = useId();
  const others = suggestions.filter((s) => s !== title);
  return (
    <form
      className="find"
      onSubmit={(e) => {
        e.preventDefault();
        if (!title.trim()) return;
        void search.start(title.trim(), country, years);
        onStart?.();
      }}
    >
      {countries.length > 0 && (
        <div className="find-who">
        <label>
          <span className="field-label">Your experience</span>
          <select className="field" value={years} onChange={(e) => setYears(e.target.value)}>
            <option value="">Not set</option>
            <option value="0">Under 1 year</option>
            {Array.from({ length: 9 }, (_, i) => <option key={i} value={i + 1}>{i + 1} {i ? "years" : "year"}</option>)}
            <option value="10">10 years or more</option>
          </select>
        </label>
        <label>
          <span className="field-label">Where can you work from?</span>
          <select className="field" value={country} onChange={(e) => setCountry(e.target.value)}>
            <option value="">Any country</option>
            {countries.map((c) => <option key={c}>{c}</option>)}
          </select>
        </label>
        </div>
      )}
      <label className="field-label" htmlFor={id}>Job title to look for</label>
      <div className="skill-add">
        <input id={id} className="field" value={title} maxLength={100} placeholder="Backend engineer" onChange={(e) => setTitle(e.target.value)} />
        <button className="btn btn-red" disabled={!title.trim() || search.running}>Find jobs</button>
      </div>
      {others.length > 0 && (
        <p className="find-more">Or try {others.map((s, i) => <span key={s}>{i > 0 && ", "}<button type="button" className="link" onClick={() => setTitle(s)}>{s}</button></span>)}</p>
      )}
    </form>
  );
}

export function SearchProgress({ search }: { search: Search }) {
  const { status: s, error } = search;
  if (error) return <p className="progress is-bad" role="alert">{error}</p>;
  if (!s || s.stage === "idle") return null;
  const missed = s.failed_sources.length > 0 && ` ${s.failed_sources.join(" and ").replace("Company sites", "company job pages").replace(/^c/, "C")} couldn't be reached.`;
  const text = {
    collecting: `${s.progress ? `Checking company job pages for "${s.query}": ${s.progress}.` : `Looking on ${s.source === "Company sites" ? "company job pages" : s.source ?? "job sites"} for "${s.query}".`} ${jobs(s.added)} added so far.`,
    reading: `Ollama is reading postings: ${s.read} of ${s.to_read}. Scores get more accurate as it goes.`,
    done: !s.query ? `Ollama has read ${jobs(s.read)}.` : s.found ? `Found ${jobs(s.found)} for "${s.query}", ${s.added ? `${s.added.toLocaleString()} of them new` : "none of them new"}.` : `Nothing found for "${s.query}". Try a shorter or more common title.`,
    cancelled: `Stopped. ${jobs(s.added)} added.`,
    failed: s.failed_sources.length ? "The search didn't finish. Check your internet connection and try again." : "The search didn't finish. The terminal running the app shows why.",
  }[s.stage];
  return (
    <div className="progress">
      {s.running && <div className="reading-line" aria-hidden="true" />}
      <p role="status">{text}{s.stage !== "failed" && missed}{!s.running && s.closed > 0 && ` Removed ${jobs(s.closed)} that closed.`}{s.ollama_stopped && " Ollama stopped giving usable answers, so the other jobs keep their keyword scores."}</p>
      {s.running && <button type="button" className="link" onClick={() => void search.cancel()}>Stop</button>}
    </div>
  );
}
