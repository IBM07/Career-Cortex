export interface Job {
  id: number;
  title: string;
  company: string | null;
  location: string | null;
  is_remote: boolean;
  job_type: string | null;
  seniority: string | null;
  match_score_int: number;
  required_skills: string[];
  skills_matched: string[];
  skills_missing: string[];
  apply_url: string | null;
  source: string;
  posted_date: string | null;
}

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
  sort: Sort;
  page: number;
}

export type Sort = "match_desc" | "date" | "company";

export interface JobsPage {
  jobs: Job[];
  pagination: { current_page: number; total_jobs: number; total_pages: number; has_next: boolean; has_prev: boolean };
}

export interface FilterOptions {
  locations: string[];
  job_types: string[];
}

export interface Health {
  database: { ok: boolean; jobs: number; keyword_only: number };
  ollama: { ok: boolean; model: string; model_ready: boolean };
}

export interface ParsedResume {
  skills: string[];
  job_titles: string[];
  method: "ollama" | "keywords";
}

export interface SearchStatus {
  stage: "idle" | "collecting" | "reading" | "done" | "failed" | "cancelled";
  running: boolean;
  query: string | null;
  source: string | null;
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
  options(signal?: AbortSignal): Promise<FilterOptions>;
  health(signal?: AbortSignal): Promise<Health>;
  searchStatus(): Promise<SearchStatus>;
  /** Collects jobs for a title. With null, Ollama re-reads the jobs already stored. */
  startSearch(query: string | null): Promise<SearchStatus>;
  cancelSearch(): Promise<SearchStatus>;
  parseResume(file: File, signal?: AbortSignal): Promise<ParsedResume>;
}

export class SourceError extends Error {
  constructor(public code: string, message: string) {
    super(message);
  }
}
