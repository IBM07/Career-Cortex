export interface Job {
  id: number;
  title: string;
  company: string | null;
  location: string | null;
  is_remote: boolean;
  job_type: string | null;
  seniority: string | null;
  level?: "entry" | "mid" | "senior" | "lead" | null;
  min_years?: number | null;
  /** "UAE" when only UAE nationals can get the job, and so on. */
  nationals?: string | null;
  /** What the person did with it. The date is when. */
  status?: JobStatus | null;
  status_date?: string | null;
  /** No longer accepting applications. Only saved and applied jobs are kept after that. */
  closed?: boolean;
  match_score_int: number;
  required_skills: string[];
  skills_matched: string[];
  skills_missing: string[];
  apply_url: string | null;
  source: string;
  posted_date: string | null;
}

export type JobStatus = "saved" | "applied";

export interface JobDetail extends Job {
  description: string;
}

export interface JobQuery {
  skills: string[];
  search: string;
  location: string;
  jobType: string;
  remoteOnly: boolean;
  minScore: number;
  /** Where the person can work from. Empty means any. */
  country: string;
  /** Years of experience, 0 to 10. Empty means they didn't say. */
  years: string;
  sort: Sort;
  page: number;
}

export type Sort = "match_desc" | "date" | "company";

export interface JobsPage {
  jobs: Job[];
  hidden_by_experience?: number;
  /** How many jobs the person saved and applied to. */
  tracked?: Record<JobStatus, number>;
  pagination: { current_page: number; total_jobs: number; total_pages: number; has_next: boolean; has_prev: boolean };
}

export interface FilterOptions {
  locations: string[];
  job_types: string[];
  countries: string[];
}

export interface Health {
  database: { ok: boolean; jobs: number; keyword_only: number };
  ollama: { ok: boolean; model: string; model_ready: boolean };
}

export interface ParsedResume {
  skills: string[];
  job_titles: string[];
  method: "ollama" | "keywords";
  /** Months of work the resume shows, if it has dates. */
  months: number | null;
}

export interface SearchStatus {
  stage: "idle" | "collecting" | "reading" | "done" | "failed" | "cancelled";
  running: boolean;
  query: string | null;
  source: string | null;
  /** How far the slowest step is, such as "12 of 120" companies. */
  progress: string | null;
  /** Stored jobs removed because they closed. */
  closed: number;
  found: number;
  added: number;
  read: number;
  to_read: number;
  ollama_stopped: boolean;
  failed_sources: string[];
}

export interface JobSource {
  search(q: JobQuery, signal?: AbortSignal): Promise<JobsPage>;
  job(id: number, skills: string[], signal?: AbortSignal): Promise<JobDetail>;
  /** The person's own list, newest first. */
  tracked(status: JobStatus, skills: string[], page: number, signal?: AbortSignal): Promise<JobsPage>;
  setStatus(id: number, status: JobStatus | null): Promise<unknown>;
  options(signal?: AbortSignal): Promise<FilterOptions>;
  health(signal?: AbortSignal): Promise<Health>;
  searchStatus(): Promise<SearchStatus>;
  /** Collects jobs for a title. With null, Ollama re-reads the jobs already stored. */
  startSearch(query: string | null, country: string, years: string): Promise<SearchStatus>;
  cancelSearch(): Promise<SearchStatus>;
  parseResume(file: File, signal?: AbortSignal): Promise<ParsedResume>;
}

export class SourceError extends Error {
  constructor(public code: string, message: string) {
    super(message);
  }
}
