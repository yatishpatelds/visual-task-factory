// The client platform API (/api/v1, api/platform.py), used by the console.
"use client";

import { useCallback, useEffect, useState } from "react";
import type { ByModel, Summary } from "./api";

export class ApiError extends Error {
  constructor(message: string, public status: number) {
    super(message);
  }
}

type Options = { method?: string; body?: unknown };

/** The session cookie goes with every request; the CSRF header marks it as ours. */
export async function capi<T>(path: string, opts: Options = {}): Promise<T> {
  const res = await fetch(`/api/v1${path}`, {
    method: opts.method ?? (opts.body === undefined ? "GET" : "POST"),
    headers: { "content-type": "application/json", "x-vtf-csrf": "1" },
    credentials: "same-origin",
    body: opts.body === undefined ? undefined : JSON.stringify(opts.body),
  });
  if (!res.ok) {
    let message = `${res.status} ${res.statusText}`;
    try {
      const data = await res.json();
      if (typeof data?.detail === "string") message = data.detail;
      else if (Array.isArray(data?.detail))
        message = data.detail.map((d: { loc?: string[]; msg: string }) => `${d.loc?.slice(-1)[0] ?? ""}: ${d.msg}`).join("; ");
    } catch {
      /* not JSON */
    }
    if (res.status === 401 && !path.startsWith("/auth/")) window.dispatchEvent(new Event("vtf-signed-out"));
    throw new ApiError(message, res.status);
  }
  return res.status === 204 ? (undefined as T) : ((await res.json()) as T);
}

/** Download a file through the session (keeps the filename). */
export async function download(path: string, filename: string) {
  const res = await fetch(`/api/v1${path}`, { credentials: "same-origin" });
  if (!res.ok) throw new ApiError(`${res.status} ${res.statusText}`, res.status);
  const url = URL.createObjectURL(await res.blob());
  const a = Object.assign(document.createElement("a"), { href: url, download: filename });
  a.click();
  URL.revokeObjectURL(url);
}

export type Role = "viewer" | "member" | "admin" | "owner";
export const ROLES: Role[] = ["viewer", "member", "admin", "owner"];
export const ROLE_LABEL: Record<Role, string> = { viewer: "Viewer", member: "Member", admin: "Admin", owner: "Owner" };
export const ROLE_BLURB: Record<Role, string> = {
  viewer: "Sees task sets, runs and results",
  member: "Also builds task sets, starts runs and tests connections",
  admin: "Also manages connections, members, API tokens and the audit log",
  owner: "Also manages admins and owners, and renames the organisation",
};
export const atLeast = (role: Role | undefined, needed: Role) => !!role && ROLES.indexOf(role) >= ROLES.indexOf(needed);

export type Me = {
  org: { id: number; name: string };
  role: Role;
  via: "session" | "token" | "admin";
  mail_enabled: boolean;
  user: { id: number; email: string; name: string; sso?: boolean; orgs: { id: number; name: string; role: Role }[] } | null;
};

export type Member = {
  user_id: number;
  email: string;
  name: string;
  role: Role;
  joined_at: string;
  last_login_at: string | null;
  is_you: boolean;
};

export type Link = {
  id: number;
  kind: "invite" | "reset";
  email: string;
  role: Role;
  created_at: string;
  expires_at: string;
  url?: string;
  emailed?: boolean;
  email_error?: string | null;
};

/** What to tell the admin about a link just created: emailed, or copy it. */
export function linkNote(link: Link, validity: string): string {
  if (link.emailed) return `Emailed to ${link.email}. ${validity} You can also copy it; it is not shown again.`;
  if (link.email_error) return `Not emailed: ${link.email_error}. Copy it and send it yourself. ${validity}`;
  return `${validity} Send it to them privately; it is not shown again.`;
}

export type ApiTokenRow = { id: number; name: string; prefix: string; role: Role; created_at: string; last_used_at: string | null; token?: string };

export type AuditRow = { id: number; actor: string; action: string; target: string | null; ip: string | null; created_at: string };

/** Load once, reload on demand, and every `pollMs` while `poll` is true. */
export function useLoad<T>(path: string | null, poll = false, pollMs = 2500) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const reload = useCallback(async () => {
    if (!path) return;
    try {
      setData(await capi<T>(path));
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }, [path]);
  useEffect(() => {
    void reload();
  }, [reload]);
  useEffect(() => {
    if (!poll) return;
    const t = setInterval(() => void reload(), pollMs);
    return () => clearInterval(t);
  }, [poll, pollMs, reload]);
  return { data, error, reload };
}

export type Connection = {
  id: number;
  name: string;
  endpoint: string;
  model: string;
  key_hint: string;
  input_price_per_mtok: number | null;
  output_price_per_mtok: number | null;
  last_test_ok: boolean | null;
  last_test_detail: string | null;
  last_tested_at: string | null;
  created_at: string;
};

export type TaskSet = {
  id: number;
  name: string;
  set_seed: number;
  generator: number;
  profile: "standard" | "hard";
  /** a SweepInfo id, or null for a mixed set */
  sweep: string | null;
  sweep_label: string | null;
  families: string[];
  kinds: string[];
  per_family: number;
  status: "building" | "ready" | "failed";
  tasks: number;
  checked: number;
  rejected: number;
  error: string | null;
  created_at: string;
};

export type SetTask = { family: string; index: number; kind: string; task_id: string; image_url: string };

export type Estimate = {
  requests: number;
  input_tokens: number;
  output_tokens: number;
  cost: number | null;
  per_model: { connection_id: number; model: string; requests: number; cost: number | null }[];
};

export type RunStatus = "queued" | "running" | "completed" | "cancelled" | "budget_stopped" | "failed";

export type Run = {
  id: number;
  name: string;
  task_set_id: number;
  status: RunStatus;
  connections: { id: number; name: string }[];
  total: number;
  done: number;
  correct: number;
  errors: number;
  accuracy: number | null;
  input_tokens: number;
  output_tokens: number;
  max_input_tokens: number | null;
  repeats: number;
  /** null: the provider's default */
  temperature: number | null;
  estimate: Estimate;
  grader: number;
  schedule_id: number | null;
  checks: RunChecks | null;
  cancel_requested: boolean;
  error: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
};

/** Per model, over tasks asked more than once: how many it got right every time, at least once, mostly, and how many got the same answer every time. */
export type Consistency = Record<string, { tasks: number; all_correct: number; any_correct: number; majority_correct: number; same_answer: number }>;

/** Per level of a sweep run. vs_first (paired sweeps): per model, tasks right at the first level and wrong here (worse), the reverse (better), and the exact McNemar p-value. */
export type SweepSummary = {
  id: string; family: string; dial: string; label: string; unit: string; paired: boolean;
  levels: { level: number; value: number | boolean; results: ByModel;
    vs_first?: Record<string, { pairs: number; worse: number; better: number; p: number }> }[];
};

export type RunSummary = Omit<Summary, "tasks"> & { run: Run; overall: ByModel; consistency?: Consistency; sweep?: SweepSummary };

export type ResultRow = {
  task_id: string;
  family: string;
  kind: string;
  model: string;
  /** 0 for the first ask of a task, 1 for the second... */
  attempt: number;
  /** in a sweep run: the dial and its level, e.g. "blur 1.2" */
  level?: string;
  question: string;
  answer: string | number;
  reply: string;
  parsed: string | number | null;
  correct: boolean;
  error: string | null;
  seconds: number;
  input_tokens: number | null;
  output_tokens: number | null;
  image_url: string;
};

export type Page<T> = { total: number; offset: number; items: T[] };

export const isActive = (s: RunStatus) => s === "queued" || s === "running";

export const RUN_STATUS: Record<RunStatus, { label: string; tone: "neutral" | "brand" | "good" | "bad" | "warn" }> = {
  queued: { label: "Queued", tone: "neutral" },
  running: { label: "Running", tone: "brand" },
  completed: { label: "Completed", tone: "good" },
  cancelled: { label: "Cancelled", tone: "warn" },
  budget_stopped: { label: "Budget reached", tone: "warn" },
  failed: { label: "Failed", tone: "bad" },
};

export const when = (iso: string | null) =>
  iso ? new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "—";

export const num = (n: number) => n.toLocaleString();

export type RunChecks = { passed: boolean; checks: { name: string; passed: boolean; detail: string }[];
  baseline_run_id: number | null };

export type Schedule = {
  id: number; name: string; task_set: { id: number; name: string | null };
  connections: { id: number; name: string }[]; repeats: number; temperature: number | null;
  max_input_tokens: number | null; every: "hour" | "day" | "week"; minute: number; hour: number; weekday: number;
  /** e.g. "every day at 03:00 UTC" */
  when: string; min_accuracy: number | null; max_drop: number | null; enabled: boolean;
  next_run_at: string | null; last_run: Run | null; last_error: string | null; created_at: string;
};

export type Webhook = {
  id: number; name: string; url_hint: string; events: string[]; format: "json" | "slack"; enabled: boolean;
  last_status: "delivered" | "failed" | null; last_error: string | null; last_delivery_at: string | null;
  created_at: string;
  /** only when created or its secret rotated */
  secret?: string;
};

export type Delivery = {
  id: number; event: string; status: "pending" | "delivered" | "failed"; attempts: number;
  response_code: number | null; error: string | null; created_at: string; delivered_at: string | null;
  next_attempt_at: string | null;
};
