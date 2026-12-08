// The client platform API (/api/v1, api/platform.py), used by the console.
"use client";

import { useCallback, useEffect, useState } from "react";
import type { ByModel, Summary } from "./api";

const TOKEN_KEY = "vtf-console-token";

export const getToken = () => (typeof window === "undefined" ? "" : localStorage.getItem(TOKEN_KEY) ?? "");
export const setToken = (t: string) => localStorage.setItem(TOKEN_KEY, t);
export const clearToken = () => localStorage.removeItem(TOKEN_KEY);

export class ApiError extends Error {
  constructor(message: string, public status: number) {
    super(message);
  }
}

type Options = { method?: string; body?: unknown; token?: string };

export async function capi<T>(path: string, opts: Options = {}): Promise<T> {
  const res = await fetch(`/api/v1${path}`, {
    method: opts.method ?? (opts.body === undefined ? "GET" : "POST"),
    headers: { "content-type": "application/json", authorization: `Bearer ${opts.token ?? getToken()}` },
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
    if (res.status === 401) window.dispatchEvent(new Event("vtf-signed-out"));
    throw new ApiError(message, res.status);
  }
  return res.status === 204 ? (undefined as T) : ((await res.json()) as T);
}

/** Download a file that needs the token (a plain link cannot send it). */
export async function download(path: string, filename: string) {
  const res = await fetch(`/api/v1${path}`, { headers: { authorization: `Bearer ${getToken()}` } });
  if (!res.ok) throw new ApiError(`${res.status} ${res.statusText}`, res.status);
  const url = URL.createObjectURL(await res.blob());
  const a = Object.assign(document.createElement("a"), { href: url, download: filename });
  a.click();
  URL.revokeObjectURL(url);
}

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
  estimate: Estimate;
  grader: number;
  cancel_requested: boolean;
  error: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
};

export type RunSummary = Omit<Summary, "tasks"> & { run: Run; overall: ByModel };

export type ResultRow = {
  task_id: string;
  family: string;
  kind: string;
  model: string;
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
