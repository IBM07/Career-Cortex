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

/** What the last resume showed. The stamp changes with every read. */
export type ResumeRead = Pick<ParsedResume, "skills" | "job_titles" | "months" | "stamp">;

export interface ParsedResume {
  stamp: string;
  skills: string[];
  job_titles: string[];
  method: "ollama" | "keywords";
  /** Months of work the resume shows, if it has dates. */
  months: number | null;
}

/** One line or paragraph of the resume. Bold is **like this** and a link is [words](address). */
export interface Block {
  id: number;
  kind: "name" | "headline" | "contact" | "heading" | "entry" | "bullet" | "skills" | "text";
  text: string;
  /** What stands on the right, such as dates. */
  right?: string;
  /** The name of a row of skills. */
  label?: string;
}

export interface Resume {
  blocks: Block[];
  file_name: string;
  /** Lines of the PDF that didn't fit anywhere. */
  left_out: string[];
  printed_pages: number;
  /** Letters the PDF can't show. */
  missing_letters: string[];
  /** Edited since it was uploaded. Only the main resume says so. */
  changed?: boolean;
}

export interface LineChange {
  action: "change" | "add";
  /** The line to change, or the job or project to add one to. */
  id: number;
  text: string;
}

export type TextDetail = "first_name" | "last_name" | "preferred_name" | "email" | "phone" | "city" | "linkedin" | "github" | "website" | "employer" | "job_title" | "notice" | "salary" | "heard" | "hours";

/** What the person wants application forms to say. */
export type Details = Partial<Record<TextDetail, string>> & { country?: string; relocate?: "" | "yes" | "no"; work_countries: string[]; days?: string[]; times?: string[] };

export interface DetailsPage {
  /** Null until the person saves them. */
  details: Details | null;
  /** What the resume shows. */
  suggested: Partial<Details>;
  /** Answers kept from forms. */
  answers: { id: number; label: string; value: string }[];
}

export interface Suggestions {
  items: { skill: string; row: number | null; line: (LineChange & { old: string; by: "ollama" | "you" }) | null }[];
  rows: { id: number; label: string }[];
  entries: { id: number; text: string }[];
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
  /** Reads a PDF and keeps it as the main resume. With `keep`, the stored resume stays as it is. */
  /** What was last read, for a browser that hasn't seen it. Null if there is nothing. */
  lastRead(signal?: AbortSignal): Promise<ResumeRead | null>;
  parseResume(file: File, keep: boolean, signal?: AbortSignal): Promise<ParsedResume>;
  /** The main resume, or with a job id the copy made for that job. */
  resume(jobId: number | null, signal?: AbortSignal): Promise<Resume | null>;
  saveResume(jobId: number | null, blocks: Block[]): Promise<Resume>;
  /** Deletes the resume, its copies, the person's details and the answers they kept. */
  deleteResume(): Promise<unknown>;
  details(signal?: AbortSignal): Promise<DetailsPage>;
  saveDetails(details: Details): Promise<unknown>;
  editAnswer(id: number, value: string): Promise<unknown>;
  deleteAnswer(id: number): Promise<unknown>;
  suggest(jobId: number, skills: { skill: string; note: string }[], signal?: AbortSignal): Promise<Suggestions>;
  acceptChanges(jobId: number, skills: { skill: string; row: number | null }[], lines: LineChange[]): Promise<Resume>;
}

export class SourceError extends Error {
  constructor(public code: string, message: string) {
    super(message);
  }
}
