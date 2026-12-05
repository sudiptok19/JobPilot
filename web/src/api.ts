// Typed client for the JobPilot API (jobpilot/api/app.py). Everything goes through /api.

export type JobStatus =
  | "new"
  | "shortlisted"
  | "applied"
  | "rejected"
  | "oa"
  | "interview"
  | "offer"
  | "skipped";

export interface Job {
  id: number;
  source: string;
  company: string;
  title: string;
  location: string | null;
  url: string;
  status: JobStatus;
  posted_at: string | null;
  fetched_at: string;
  applied_at: string | null;
  score: number | null;
  eligible: boolean | null;
  score_why: string | null;
  notes: string | null;
  resume_url: string | null;
}

export interface ParsedJob {
  role: string;
  company: string;
  must_have: string[];
  nice_to_have: string[];
  keywords: string[];
  eligibility_notes: string[];
  grad_years_allowed: number[];
  degree_required: string | null;
  location_type: "onsite" | "remote" | "hybrid" | "unknown";
  stipend: string | null;
}

export interface JobDetail extends Job {
  jd_text: string;
  parsed: ParsedJob | null;
}

export interface JobPage {
  items: Job[];
  total: number;
  limit: number;
  offset: number;
}

export interface TailorResult {
  pdf_url: string;
  pages: number;
  one_page: boolean;
  coverage: { matched: string[]; missing: string[]; not_in_master: string[] };
  warnings: string[];
}

export interface Stats {
  by_status: Record<JobStatus, number>;
  applied_total: number;
  responded: number;
  response_rate: number;
  per_week: { week_start: string; count: number }[];
  funnel: { stage: string; count: number }[];
  followups_due: number;
}

export interface JobQuery {
  status?: JobStatus[];
  min_score?: number;
  eligible?: boolean;
  posted_within_hours?: number;
  sort?: "score" | "posted" | "applied";
  limit?: number;
  offset?: number;
}

const BASE = "/api";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(BASE + path, {
    ...init,
    headers: { "Content-Type": "application/json", ...init?.headers },
  });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const detail = body?.detail;
    const message = typeof detail === "string" ? detail : JSON.stringify(detail ?? body);
    throw new Error(message || `${response.status} ${response.statusText}`);
  }
  return response.json() as Promise<T>;
}

function queryString(query: JobQuery): string {
  const params = new URLSearchParams();
  for (const status of query.status ?? []) params.append("status", status);
  for (const key of ["min_score", "eligible", "posted_within_hours", "sort", "limit", "offset"] as const) {
    if (query[key] !== undefined) params.set(key, String(query[key]));
  }
  const text = params.toString();
  return text ? `?${text}` : "";
}

/** A PDF/file URL from the API, made reachable through the /api prefix. */
export const fileUrl = (path: string) => BASE + path;

export const api = {
  jobs: (query: JobQuery = {}) => request<JobPage>(`/jobs${queryString(query)}`),
  job: (id: number) => request<JobDetail>(`/jobs/${id}`),
  update: (id: number, patch: Partial<Pick<Job, "status" | "notes" | "applied_at">>) =>
    request<Job>(`/jobs/${id}`, { method: "PATCH", body: JSON.stringify(patch) }),
  tailor: (id: number) => request<TailorResult>(`/jobs/${id}/tailor`, { method: "POST" }),
  addManual: (body: {
    jd_text: string;
    url?: string;
    company?: string;
    title?: string;
    location?: string;
  }) => request<JobDetail>("/jobs/manual", { method: "POST", body: JSON.stringify(body) }),
  followups: (days = 7) => request<Job[]>(`/followups?days=${days}`),
  stats: () => request<Stats>("/stats"),
};
