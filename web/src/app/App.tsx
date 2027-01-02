import { useEffect, useState } from "react";
import type { Health, JobSource } from "../shared/types";
import { JobSheet } from "./JobSheet";
import { MatchesView } from "./MatchesView";
import { ResumeView } from "./ResumeView";
import { readQuery, useLoad, useSearch, useSkills, useStored, useUrl } from "./state";

function Status({ health, offline }: { health: Health | null; offline: boolean }) {
  if (offline) return <p className="status is-off">Server offline</p>;
  if (!health) return <p className="status">Checking</p>;
  const { ollama, database } = health;
  const ready = ollama.ok && ollama.model_ready;
  return (
    <p className="status">
      <span className={ready ? "" : "is-off"}>{ready ? `Ollama: ${ollama.model}` : ollama.ok ? "Model not installed" : "Ollama offline"}</span>
      <span className={database.ok ? "" : "is-off"}>{database.ok ? `${database.jobs.toLocaleString()} jobs` : "Database offline"}</span>
    </p>
  );
}

export function App({ source }: { source: JobSource }) {
  const [skills, setSkills] = useSkills();
  const [params, set] = useUrl();
  const health = useLoad("health", (signal) => source.health(signal));
  const { retry } = health;
  const [rev, setRev] = useState(0);
  const search = useSearch(source, () => {
    setRev((n) => n + 1);
    retry();
  });
  const [title, setTitle] = useStored("career-cortex.title", "");
  const [suggestions, setSuggestions] = useState<string[]>([]);
  const options = useLoad("countries", (signal) => source.options(signal));
  const [country, saveCountry] = useStored("career-cortex.country", "");
  const setCountry = (c: string) => {
    saveCountry(c);
    set({ page: null }, true);
  };
  const [years, saveYears] = useStored("career-cortex.years", "");
  const setYears = (y: string) => {
    saveYears(y);
    set({ page: null }, true);
  };
  const find = { search, title, setTitle, suggestions, country, setCountry, countries: options.data?.countries ?? [], years, setYears };
  useEffect(() => {
    addEventListener("focus", retry);
    return () => removeEventListener("focus", retry);
  }, [retry]);

  const view = params.get("view") === "matches" ? "matches" : "resume";
  const jobId = parseInt(params.get("job") ?? "", 10);
  const go = (v: "matches" | null) => {
    set({ view: v, job: null });
    scrollTo({ top: 0 });
  };
  useEffect(() => {
    document.title = view === "matches" ? "Matches · Career Cortex" : "Resume · Career Cortex";
  }, [view]);

  return (
    <>
      <a className="skip" href="#main">Skip to content</a>
      <header className="masthead wrap">
        <span className="wordmark">Career Cortex</span>
        <nav aria-label="Main">
          <button type="button" aria-current={view === "resume" ? "page" : undefined} onClick={() => go(null)}>Resume</button>
          <button type="button" aria-current={view === "matches" ? "page" : undefined} onClick={() => go("matches")}>Matches</button>
        </nav>
        <Status health={health.data} offline={!!health.error} />
      </header>
      {view === "resume" ? (
        <ResumeView source={source} health={health.data} recheck={retry} find={find} onRead={(r) => { setSuggestions(r.job_titles); if (r.job_titles[0]) setTitle(r.job_titles[0]); if (r.months !== null) setYears(String(Math.min(10, Math.floor(r.months / 12)))); }} skills={skills} setSkills={setSkills} onCompare={() => go("matches")} />
      ) : (
        <MatchesView source={source} health={health.data} find={find} rev={rev} query={readQuery(params, skills, country, years)} set={set} />
      )}
      {jobId > 0 && <JobSheet key={jobId} id={jobId} skills={skills} source={source} onClose={() => set({ job: null })} />}
    </>
  );
}
