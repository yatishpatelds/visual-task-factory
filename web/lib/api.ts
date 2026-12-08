// Types and helpers for the FastAPI backend (api/main.py).

export type Scalar = string | number | boolean;

export type Check = { name: string; label: string; passed: boolean; detail: string };

export type Task = {
  id: string;
  family: string;
  family_label: string;
  kind: string;
  set_seed: number;
  index: number;
  seed: number;
  profile: "standard" | "hard";
  question: string;
  options: string[];
  prompt: string;
  answer: string | number;
  answer_type: string;
  tolerance: number;
  factors: Record<string, Scalar>;
  image_url: string;
  checks: Check[];
};

export type Family = { id: string; label: string; blurb: string; kinds: string[] };

/** A controlled sweep: one dial stepped through fixed levels on the same base tasks. */
export type SweepInfo = {
  id: string; family: string; label: string; dial: string; values: (number | boolean)[]; unit: string;
  /** true: the same content at every level, so levels compare task by task */
  paired: boolean;
};

/** A dial value as shown: "45°", "on"/"off". */
export const levelLabel = (v: number | boolean, unit = "") =>
  typeof v === "boolean" ? (v ? "on" : "off") : `${v}${unit}`;

export type Meta = {
  families: Family[];
  sweeps: SweepInfo[];
  models: { name: string; role: string }[];
  ask_enabled: boolean;
  ask_disabled_reason: string | null;
  password_required: boolean;
  max_model_calls_per_hour: number;
  repo_url: string;
};

export type Reply = {
  model: string;
  role: string;
  correct: boolean;
  parsed: string | number | null;
  reply: string;
  error: string | null;
  seconds: number;
  input_tokens: number | null;
  output_tokens: number | null;
};

export type AskResult = { task_id: string; answer: string | number; replies: Reply[]; remaining_this_hour: number };

/** low and high: the 95% Wilson interval for the accuracy, as fractions. */
export type Tally = { correct: number; total: number; low?: number; high?: number };
export type ByModel = Record<string, Tally>;

export type Summary = {
  tasks: number;
  replies: number;
  errors: number;
  models: string[];
  overall: ByModel;
  by_family: { family: string; label: string; results: ByModel }[];
  by_kind: { kind: string; family: string; results: ByModel }[];
  dials: { family: string; factor: string; label: string; bands: { band: string; results: ByModel }[] }[];
};

export type StoredReply = {
  correct: boolean;
  reply: string;
  parsed: string | number | null;
  error: string | null;
  seconds: number;
};

export type SubmittedTask = {
  id: string;
  family: string;
  kind: string;
  question: string;
  options: string[];
  answer: string | number;
  answer_type: string;
  factors: Record<string, Scalar>;
  image_url: string;
  replies: Record<string, StoredReply>;
};

type Options = { method?: string; body?: unknown; headers?: Record<string, string> };

export async function api<T>(path: string, opts: Options = {}): Promise<T> {
  const res = await fetch(path, {
    method: opts.method ?? (opts.body === undefined ? "GET" : "POST"),
    headers: { "content-type": "application/json", ...(opts.headers ?? {}) },
    body: opts.body === undefined ? undefined : JSON.stringify(opts.body),
  });
  if (!res.ok) {
    let message = `${res.status} ${res.statusText}`;
    try {
      const data = await res.json();
      if (data?.detail) message = typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail);
    } catch {
      /* not JSON */
    }
    throw new Error(message);
  }
  return (await res.json()) as T;
}

export const errorMessage = (e: unknown) => (e instanceof Error ? e.message : String(e));

export const pct = (t?: Tally) => (t && t.total ? Math.round((100 * t.correct) / t.total) : 0);
/** "70–80%": where the true accuracy probably lies (95% interval), or "" if unknown. */
export const interval = (t?: Tally) =>
  t && t.total && t.low !== undefined && t.high !== undefined
    ? `${Math.round(100 * t.low)}–${Math.round(100 * t.high)}%` : "";

/** "claude-sonnet-5-5" → "Claude Sonnet 5.5" */
export function modelName(id: string): string {
  const parts = id.split("-");
  if (parts[0] === "claude" && parts.length >= 3) {
    const tier = parts[1].charAt(0).toUpperCase() + parts[1].slice(1);
    return `Claude ${tier} ${parts.slice(2).join(".")}`;
  }
  return id;
}

const PALETTE = ["#0f766e", "#7c3aed", "#be185d", "#475569"];

export function modelColor(id: string, all: string[] = []): string {
  if (id.includes("sonnet")) return "#176eb8";
  if (id.includes("haiku")) return "#dc8335";
  const i = Math.max(0, all.indexOf(id));
  return PALETTE[i % PALETTE.length];
}

/** Order models strongest-first for display: Sonnet before Haiku, others after. */
export function orderModels(ids: string[]): string[] {
  const rank = (m: string) => (m.includes("sonnet") ? 0 : m.includes("haiku") ? 1 : 2);
  return [...ids].sort((a, b) => rank(a) - rank(b) || a.localeCompare(b));
}

export const KIND_LABEL: Record<string, string> = {
  "bar-value": "Value of a bar",
  "bar-max": "Highest bar",
  "bar-min": "Lowest bar",
  "bar-count": "Number of bars",
  "bar-diff": "Difference between two bars",
  "line-peak": "Month of a line's peak",
  "line-value": "Line value at a month",
  "pie-share": "Share of a slice",
  "pie-max": "Largest slice",
  "invoice-total": "Invoice total",
  "invoice-subtotal": "Invoice subtotal",
  "invoice-number": "Invoice number",
  "invoice-date": "Invoice date",
  "invoice-lines": "Number of line items",
  "invoice-qty": "Quantity of an item",
  "invoice-priciest": "Item with the highest total",
  "shapes-count_all": "Count all shapes",
  "shapes-count_kind": "Count shapes of one colour and kind",
  "shapes-leftmost": "Colour of the leftmost shape",
  "graph-degree": "Degree of a node",
  "graph-linked": "Are two nodes linked?",
  "table-cell": "Value of a cell",
  "table-max": "Row with the highest value",
  "table-min": "Row with the lowest value",
  "table-above": "Rows above a threshold",
  "table-sum": "Total of a column",
  "table-rows": "Number of rows",
};

export const kindLabel = (k: string) => KIND_LABEL[k] ?? k;

export const FAMILY_LABEL: Record<string, string> = {
  charts: "Charts", documents: "Invoices", diagrams: "Diagrams", tables: "Tables",
};

export const dialLabel = (f: string) => f.replace(/_/g, " ");
