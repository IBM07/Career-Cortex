import { useEffect, useRef, useState } from "react";
import { mergeSkills } from "../shared/skills";
import type { Health, JobSource, JobStatus, ResumeRead } from "../shared/types";
import { JobSheet } from "./JobSheet";
import { MatchesView } from "./MatchesView";
import { SavedView } from "./SavedView";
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
  // Skills are kept in each browser. One that hasn't seen the newest resume starts from what was read there.
  const [readStamp, setReadStamp] = useStored("career-cortex.read", "");
  const took = useRef(false);
  const onRead = (r: ResumeRead) => {
    took.current = true;
    setReadStamp(r.stamp);
    setSuggestions(r.job_titles);
    if (r.job_titles[0]) setTitle(r.job_titles[0]);
    if (r.months !== null) setYears(String(Math.min(10, Math.floor(r.months / 12))));
  };
  const lastRead = useLoad("read", (signal) => source.lastRead(signal)).data;
  useEffect(() => {
    if (!lastRead || took.current || lastRead.stamp === readStamp) return;
    took.current = true;
    setReadStamp(lastRead.stamp);
    if (skills.length) return;
    setSkills(lastRead.skills);
    setSuggestions(lastRead.job_titles);
    if (!title && lastRead.job_titles[0]) setTitle(lastRead.job_titles[0]);
    if (!years && lastRead.months !== null) saveYears(String(Math.min(10, Math.floor(lastRead.months / 12))));
  });
  const find = { search, title, setTitle, suggestions, country, setCountry, countries: options.data?.countries ?? [], years, setYears };
  useEffect(() => {
    addEventListener("focus", retry);
    return () => removeEventListener("focus", retry);
  }, [retry]);

  const [keepRev, setKeepRev] = useState(0);
  const [keepError, setKeepError] = useState<string | null>(null);
  const keep = async (id: number, status: JobStatus | null) => {
    setKeepError(null);
    try {
      await source.setStatus(id, status);
    } catch (e) {
      setKeepError(`That wasn't saved. ${e instanceof Error ? e.message : ""}`);
    }
    setKeepRev((n) => n + 1);
  };

  const asked = params.get("view");
  const view = asked === "matches" || asked === "saved" ? asked : "resume";
  const jobId = parseInt(params.get("job") ?? "", 10);
  const go = (v: "matches" | "saved" | null) => {
    setKeepError(null);
    set({ view: v, job: null, page: null });
    scrollTo({ top: 0 });
  };
  useEffect(() => {
    document.title = `${{ matches: "Matches", saved: "Saved", resume: "Resume" }[view]} · Career Cortex`;
  }, [view]);

  return (
    <>
      <a className="skip" href="#main">Skip to content</a>
      <header className="masthead wrap">
        <span className="wordmark">Career Cortex</span>
        <nav aria-label="Main">
          <button type="button" aria-current={view === "resume" ? "page" : undefined} onClick={() => go(null)}>Resume</button>
          <button type="button" aria-current={view === "matches" ? "page" : undefined} onClick={() => go("matches")}>Matches</button>
          <button type="button" aria-current={view === "saved" ? "page" : undefined} onClick={() => go("saved")}>Saved</button>
        </nav>
        <Status health={health.data} offline={!!health.error} />
      </header>
      {view === "resume" ? (
        <ResumeView source={source} health={health.data} recheck={retry} find={find} onRead={onRead} skills={skills} setSkills={setSkills} onCompare={() => go("matches")} />
      ) : view === "saved" ? (
        <SavedView source={source} skills={skills} rev={keepRev} params={params} set={set} onKeep={keep} keepError={keepError} onFind={() => go("matches")} onSetUp={() => { go(null); setTimeout(() => document.getElementById("apply-h")?.scrollIntoView(), 600); }} />
      ) : (
        <MatchesView source={source} health={health.data} find={find} rev={`${rev}.${keepRev}`} onKeep={keep} keepError={keepError} query={readQuery(params, skills, country, years)} set={set} />
      )}
      {jobId > 0 && <JobSheet key={jobId} id={jobId} skills={skills} source={source} rev={keepRev} onKeep={keep} keepError={keepError} onUpdated={(added) => { setSkills(mergeSkills(skills, added)); setKeepRev((n) => n + 1); }} onAddResume={() => go(null)} onClose={() => { setKeepError(null); set({ job: null }); }} />}
    </>
  );
}
