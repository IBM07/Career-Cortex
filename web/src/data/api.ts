import { SourceError, type JobSource, type Resume, type ResumeRead } from "../shared/types";

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    // no-store: browsers queue identical cacheable requests one behind another.
    res = await fetch(url, { cache: "no-store", ...init });
  } catch (e) {
    if (e instanceof DOMException && e.name === "AbortError") throw e;
    throw new SourceError("offline", "The Career Cortex server isn't answering.");
  }
  const body = await res.json().catch(() => null);
  if (!res.ok || !body) {
    // The dev proxy answers 500 with no JSON when Flask is down.
    const code = body?.error ?? (body ? "server" : "offline");
    throw new SourceError(code, body?.message ?? "The Career Cortex server isn't answering.");
  }
  return body as T;
}

const send = <T,>(url: string, body: object, method = "POST", signal?: AbortSignal) =>
  request<T>(url, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), signal });

/** Where the main resume or a job's copy lives. Add ".pdf" for the file. */
export const resumeUrl = (jobId: number | null) => (jobId === null ? "/resume" : `/jobs/${jobId}/resume`);

export const apiSource: JobSource = {
  search(q, signal) {
    const p = new URLSearchParams({ sort: q.sort, page: String(q.page), per_page: "20" });
    if (q.skills.length) p.set("skills", q.skills.join(","));
    if (q.search) p.set("search", q.search);
    if (q.location) p.set("location", q.location);
    if (q.jobType) p.set("job_type", q.jobType);
    if (q.remoteOnly) p.set("remote_only", "true");
    if (q.minScore) p.set("min_score", String(q.minScore));
    if (q.country) p.set("country", q.country);
    if (q.years) p.set("years", q.years);
    return request(`/jobs?${p}`, { signal });
  },
  job: (id, skills, signal) =>
    request(`/jobs/${id}?${new URLSearchParams({ skills: skills.join(",") })}`, { signal }),
  tracked: (status, skills, page, signal) =>
    request(`/jobs?${new URLSearchParams({ status, page: String(page), per_page: "20", skills: skills.join(",") })}`, { signal }),
  setStatus: (id, status) => send(`/jobs/${id}/status`, { status }, "PUT"),
  options: (signal) => request("/filters/options", { signal }),
  health: (signal) => request("/health", { signal }),
  searchStatus: () => request("/search"),
  startSearch: (query, country, years) => send("/search", query === null ? { read_only: true } : { query, country, years: years ? Number(years) : null }),
  cancelSearch: () => send("/search/cancel", {}),
  resume: async (jobId, signal) => (await request<{ resume: Resume | null }>(resumeUrl(jobId), { signal })).resume,
  saveResume: async (jobId, blocks) => (await send<{ resume: Resume }>(resumeUrl(jobId), { blocks }, "PUT")).resume,
  deleteResume: () => request("/resume", { method: "DELETE" }),
  details: (signal) => request("/details", { signal }),
  saveDetails: (details) => send("/details", { details }, "PUT"),
  editAnswer: (id, value) => send(`/answers/${id}`, { value }, "PUT"),
  deleteAnswer: (id) => request(`/answers/${id}`, { method: "DELETE" }),
  suggest: (jobId, skills, signal) => send(`${resumeUrl(jobId)}/suggest`, { skills }, "POST", signal),
  acceptChanges: async (jobId, skills, lines) => (await send<{ resume: Resume }>(`${resumeUrl(jobId)}/changes`, { skills, lines })).resume,
  lastRead: async (signal) => (await request<{ read: ResumeRead | null }>("/resume/read", { signal })).read,
  parseResume(file, keep, signal) {
    const body = new FormData();
    if (keep) body.set("keep", "1");
    body.set("resume", file);
    return request("/resume/parse", { method: "POST", body, signal });
  },
};
