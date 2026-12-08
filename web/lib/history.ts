// Playground history: recent asks, kept in this browser only (localStorage).
// The Playground is public and has no accounts, so nothing is stored on the
// server; saved results for a team are what the Console's runs are for.

import type { AskResult, Task } from "@/lib/api";

const KEY = "vtf-playground-history-v1";
const MAX_ENTRIES = 50;
const MAX_REPLY = 2000; // characters of each reply kept, so the history stays small

export type HistoryEntry = {
  id: string;
  at: string; // ISO time of the ask
  family: string;
  family_label: string;
  kind: string;
  set_seed: number;
  index: number;
  profile: "standard" | "hard";
  question: string;
  result: AskResult;
};

export function loadHistory(): HistoryEntry[] {
  if (typeof window === "undefined") return [];
  try {
    const raw = JSON.parse(window.localStorage.getItem(KEY) ?? "[]");
    return Array.isArray(raw) ? raw.filter((e) => e && e.result && Array.isArray(e.result.replies)) : [];
  } catch {
    return [];
  }
}

function save(entries: HistoryEntry[]): HistoryEntry[] {
  let kept = entries.slice(0, MAX_ENTRIES);
  while (kept.length) {
    try {
      window.localStorage.setItem(KEY, JSON.stringify(kept));
      break;
    } catch {
      kept = kept.slice(0, Math.floor(kept.length / 2)); // storage full: keep the newest half
    }
  }
  return kept;
}

export function addToHistory(task: Task, result: AskResult): HistoryEntry[] {
  const entry: HistoryEntry = {
    id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
    at: new Date().toISOString(),
    family: task.family,
    family_label: task.family_label,
    kind: task.kind,
    set_seed: task.set_seed,
    index: task.index,
    profile: task.profile,
    question: task.question,
    result: { ...result, replies: result.replies.map((r) => ({ ...r, reply: r.reply.slice(0, MAX_REPLY) })) },
  };
  return save([entry, ...loadHistory()]);
}

export function removeFromHistory(id: string): HistoryEntry[] {
  return save(loadHistory().filter((e) => e.id !== id));
}

export function clearHistory(): HistoryEntry[] {
  if (typeof window !== "undefined") window.localStorage.removeItem(KEY);
  return [];
}

export function taskLink(e: Pick<HistoryEntry, "family" | "set_seed" | "index" | "profile">): string {
  return `/playground?f=${e.family}&s=${e.set_seed}&i=${e.index}${e.profile === "hard" ? "&p=hard" : ""}`;
}

/** The history as CSV: one row per model reply. */
export function historyCsv(entries: HistoryEntry[]): string {
  const cell = (v: unknown) => {
    let s = v === null || v === undefined ? "" : String(v);
    if (/^[=+\-@\t\r]/.test(s)) s = `'${s}`; // never a spreadsheet formula
    return /[",\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  const rows = [["asked_at", "task", "link", "family", "kind", "profile", "question", "expected", "model", "correct",
    "parsed", "error", "seconds", "input_tokens", "output_tokens"]];
  for (const e of entries)
    for (const r of e.result.replies)
      rows.push([e.at, e.result.task_id, taskLink(e), e.family, e.kind, e.profile, e.question, String(e.result.answer),
        r.model, String(r.correct), r.parsed === null ? "" : String(r.parsed), r.error ?? "", String(r.seconds),
        String(r.input_tokens ?? ""), String(r.output_tokens ?? "")]);
  return rows.map((row) => row.map(cell).join(",")).join("\n") + "\n";
}
