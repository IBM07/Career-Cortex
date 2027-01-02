import { score } from "../shared/score";
import { SourceError, type Job, type JobDetail, type JobSource, type JobStatus, type SearchStatus } from "../shared/types";

/** Invented postings from invented companies. Used by the public demo and `npm run dev:sample`. */
type Row = Pick<Job, "id" | "title" | "company" | "location" | "is_remote" | "job_type" | "seniority" | "required_skills" | "posted_date"> & {
  description: string;
};

export const SAMPLE_SKILLS = ["Python", "Flask", "SQL", "Docker", "Git", "Pandas"];

export const SAMPLE_ROWS: Row[] = [
  {
    id: 1, title: "Backend Engineer, Bookings", company: "Tidewater Ferries", location: "Remote", is_remote: true,
    job_type: "Full-time", seniority: "Mid-level", posted_date: "2026-12-18",
    required_skills: ["Python", "Flask", "SQL", "Docker", "Redis"],
    description: "You will own the booking service that sells every seat on our boats. It is a Python and Flask application backed by SQL, shipped in Docker. Peak season is the hard part, so experience with Redis or another cache will be useful from week one. You will work with two other engineers and talk to the harbour teams who use what you build.",
  },
  {
    id: 2, title: "Data Analyst", company: "Orchard & Pell Grocers", location: "Leeds, UK", is_remote: false,
    job_type: "Full-time", seniority: "Entry-level", posted_date: "2026-12-20",
    required_skills: ["SQL", "Pandas", "Python", "Tableau"],
    description: "Help our buyers order the right amount of fruit. You will write SQL against sales data, explore it in Python with Pandas, and publish Tableau dashboards that shop managers open every morning.",
  },
  {
    id: 3, title: "Platform Engineer", company: "Halden Survey Office", location: "Oslo + Remote", is_remote: true,
    job_type: "Contract", seniority: "Senior", posted_date: "2026-12-11",
    required_skills: ["Kubernetes", "Terraform", "AWS", "Docker", "Python", "Git", "Go"],
    description: "We render maps, a lot of them. The platform runs on Kubernetes in AWS, described in Terraform. Day to day you will package jobs with Docker, write tooling in Python and Go, and review changes in Git.",
  },
  {
    id: 4, title: "Machine Learning Engineer", company: "Fennimore Acoustics", location: "Remote", is_remote: true,
    job_type: "Full-time", seniority: "Mid-level", posted_date: "2026-12-22",
    required_skills: ["Python", "PyTorch", "Docker", "Pandas", "AWS", "Git"],
    description: "Our microphones listen for failing bearings. You will train models in PyTorch, prepare recordings with Python and Pandas, and ship them in Docker to AWS. All work is reviewed in Git.",
  },
  {
    id: 5, title: "Full Stack Developer", company: "Kestrel Lane Tickets", location: "Toronto, Canada", is_remote: false,
    job_type: "Full-time", seniority: "Mid-level", posted_date: "2026-12-05",
    required_skills: ["TypeScript", "React", "Python", "SQL", "Git"],
    description: "Small team, whole product. The front end is TypeScript and React, the back end is Python and SQL. You should be comfortable owning a change from the first Git commit to the box office.",
  },
  {
    id: 6, title: "Data Engineer", company: "Marlow Tram Authority", location: "Remote", is_remote: true,
    job_type: "Full-time", seniority: "Senior", posted_date: "2026-12-15",
    required_skills: ["Python", "SQL", "Airflow", "Spark", "AWS", "Docker"],
    description: "Every tram reports its position each second. You will move that data with Airflow and Spark on AWS, model it in SQL, and keep the Python jobs tidy and shipped in Docker.",
  },
];

const kept = new Map<number, JobStatus>();

const toJob = ({ description: _, ...row }: Row, skills: string[]): Job => {
  const s = score(row.required_skills, skills);
  return { ...row, match_score_int: s.value, skills_matched: s.matched, skills_missing: s.missing, apply_url: null, source: "Sample data", status: kept.get(row.id) ?? null, status_date: kept.has(row.id) ? "2027-01-02" : null };
};

/** Mirrors the ranking in api.py: fewer than three skills count as three. */
const rank = (j: Job) => j.skills_matched.length / Math.max(j.required_skills.length, 3);

export const rankSample = (skills: string[]) =>
  SAMPLE_ROWS.map((r) => toJob(r, skills)).sort((a, b) => rank(b) - rank(a) || a.id - b.id);

const idle: SearchStatus = { stage: "idle", running: false, query: null, source: null, progress: null, closed: 0, found: 0, added: 0, read: 0, to_read: 0, ollama_stopped: false, failed_sources: [] };
const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));

const noResume = (): never => {
  throw new SourceError("no_resume", "The sample data has no resume.");
};

export const sampleSource: JobSource = {
  async search(q) {
    await wait(250);
    const has = (v: string | null, needle: string) => (v ?? "").toLowerCase().includes(needle.toLowerCase());
    const jobs = rankSample(q.skills).filter(
      (j) =>
        (!q.search || has(j.title, q.search) || has(j.company, q.search)) &&
        (!q.location || has(j.location, q.location)) &&
        (!q.jobType || j.job_type === q.jobType) &&
        (!q.remoteOnly || j.is_remote) &&
        j.match_score_int >= q.minScore,
    );
    if (q.sort === "date") jobs.sort((a, b) => (b.posted_date ?? "").localeCompare(a.posted_date ?? ""));
    if (q.sort === "company") jobs.sort((a, b) => (a.company ?? "").localeCompare(b.company ?? ""));
    return { jobs, pagination: { current_page: 1, total_jobs: jobs.length, total_pages: 1, has_next: false, has_prev: false } };
  },
  async job(id, skills): Promise<JobDetail> {
    const row = SAMPLE_ROWS.find((r) => r.id === id);
    if (!row) throw new SourceError("not_found", "That job is no longer in the list.");
    return { ...toJob(row, skills), description: row.description };
  },
  async tracked(status, skills) {
    const jobs = rankSample(skills).filter((j) => j.status === status);
    const n = (s: JobStatus) => [...kept.values()].filter((v) => v === s).length;
    return { jobs, tracked: { saved: n("saved"), applied: n("applied") }, pagination: { current_page: 1, total_jobs: jobs.length, total_pages: 1, has_next: false, has_prev: false } };
  },
  async setStatus(id, status) {
    if (status) kept.set(id, status);
    else kept.delete(id);
  },
  async options() {
    return {
      locations: [...new Set(SAMPLE_ROWS.map((r) => r.location!))].sort(),
      job_types: [...new Set(SAMPLE_ROWS.map((r) => r.job_type!))].sort(),
      countries: [],
    };
  },
  async health() {
    return {
      database: { ok: true, jobs: SAMPLE_ROWS.length, keyword_only: 0 },
      ollama: { ok: true, model: "sample data", model_ready: true },
    };
  },
  searchStatus: async () => idle,
  startSearch: async (query) => ({ ...idle, stage: "done", query, found: SAMPLE_ROWS.length }),
  cancelSearch: async () => idle,
  resume: async () => null,
  saveResume: async () => noResume(),
  deleteResume: async () => {},
  details: async () => ({ details: null, suggested: {}, answers: [] }),
  saveDetails: async () => {},
  editAnswer: async () => {},
  deleteAnswer: async () => {},
  suggest: async () => noResume(),
  acceptChanges: async () => noResume(),
  lastRead: async () => null,
  async parseResume() {
    await wait(1500);
    return { skills: SAMPLE_SKILLS, job_titles: ["Backend Engineer", "Data Analyst"], months: null, method: "ollama", stamp: "sample" };
  },
};
