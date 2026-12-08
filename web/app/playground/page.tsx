"use client";

import Link from "next/link";
import { Suspense, useEffect, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Alert, Badge, Button, Card, Factors, PageHeader, Select, Skeleton, Spinner, TaskImage, cx } from "@/components/ui";
import {
  api, errorMessage, kindLabel, modelColor, modelName, orderModels,
  type AskResult, type Meta, type Task,
} from "@/lib/api";
import {
  type HistoryEntry, addToHistory, clearHistory, historyCsv, loadHistory, removeFromHistory, taskLink,
} from "@/lib/history";

export default function PlaygroundPage() {
  return (
    <Suspense fallback={<Skeleton className="h-[600px]" />}>
      <Playground />
    </Suspense>
  );
}

function Playground() {
  const router = useRouter();
  const params = useSearchParams();
  const [meta, setMeta] = useState<Meta | null>(null);
  const [family, setFamily] = useState(params.get("family") ?? params.get("f") ?? "charts");
  const [kind, setKind] = useState("any");
  const [seed, setSeed] = useState(2026);
  const [profile, setProfile] = useState(params.get("p") === "hard" ? "hard" : "standard");
  const [task, setTask] = useState<Task | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [revealed, setRevealed] = useState(false);
  const [copied, setCopied] = useState(false);
  const [chosen, setChosen] = useState<string[]>([]);
  const [password, setPassword] = useState("");
  const [asking, setAsking] = useState(false);
  const [result, setResult] = useState<AskResult | null>(null);
  const [askError, setAskError] = useState<string | null>(null);
  const [history, setHistory] = useState<HistoryEntry[]>([]);
  const [savedAt, setSavedAt] = useState<string | null>(null); // the shown answers come from the history
  const started = useRef(false);

  function show(t: Task) {
    setTask(t);
    setRevealed(false);
    setResult(null);
    setSavedAt(null);
    setAskError(null);
  }

  async function openEntry(e: HistoryEntry) {
    setLoading(true);
    setError(null);
    try {
      const p = e.profile === "hard" ? "?profile=hard" : "";
      const t = await api<Task>(`/api/tasks/${encodeURIComponent(e.family)}/${e.set_seed}/${e.index}${p}`);
      show(t);
      setFamily(t.family);
      setSeed(t.set_seed);
      setProfile(t.profile);
      setResult(e.result);
      setSavedAt(e.at);
      router.replace(taskLink(e), { scroll: false });
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }

  function downloadHistory() {
    const url = URL.createObjectURL(new Blob([historyCsv(history)], { type: "text/csv" }));
    const a = Object.assign(document.createElement("a"), { href: url, download: "playground-history.csv" });
    a.click();
    URL.revokeObjectURL(url);
  }

  async function generate(f = family, k = kind, s = seed, p = profile) {
    setLoading(true);
    setError(null);
    try {
      const t = await api<Task>("/api/tasks", { body: { family: f, kind: k, set_seed: s, profile: p } });
      show(t);
      const hard = t.profile === "hard" ? "&p=hard" : "";
      router.replace(`/playground?f=${t.family}&s=${t.set_seed}&i=${t.index}${hard}`, { scroll: false });
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (started.current) return;
    started.current = true;
    setHistory(loadHistory());
    api<Meta>("/api/meta")
      .then((m) => {
        setMeta(m);
        setChosen(orderModels(m.models.map((x) => x.name)));
      })
      .catch((e) => setError(errorMessage(e)));
    const f = params.get("f"), s = params.get("s"), i = params.get("i");
    if (f && s && i) {
      setLoading(true);
      const p = params.get("p") === "hard" ? "?profile=hard" : "";
      api<Task>(`/api/tasks/${encodeURIComponent(f)}/${Number(s)}/${Number(i)}${p}`)
        .then((t) => { show(t); setFamily(t.family); setSeed(t.set_seed); })
        .catch((e) => setError(errorMessage(e)))
        .finally(() => setLoading(false));
    } else {
      generate(family, "any", seed);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function ask() {
    if (!task) return;
    setAsking(true);
    setAskError(null);
    setResult(null);
    setSavedAt(null);
    try {
      const r = await api<AskResult>("/api/ask", {
        body: { family: task.family, set_seed: task.set_seed, index: task.index, profile: task.profile, models: chosen },
        headers: password ? { "x-demo-password": password } : {},
      });
      r.replies = orderModels(r.replies.map((x) => x.model)).map((m) => r.replies.find((x) => x.model === m)!);
      setResult(r);
      setHistory(addToHistory(task, r));
    } catch (e) {
      setAskError(errorMessage(e));
    } finally {
      setAsking(false);
    }
  }

  async function copyLink() {
    await navigator.clipboard.writeText(window.location.href);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  }

  const families = meta?.families ?? [];
  const kinds = families.find((f) => f.id === family)?.kinds ?? [];
  const models = orderModels(meta?.models.map((m) => m.name) ?? []);

  return (
    <>
      <PageHeader eyebrow="Playground" title="Generate a task, then test a model on it">
        Each task is drawn from data the generator chose, so its answer is known before any model sees the image.
        Every link below is reproducible: the same family, seed and index always rebuild the same task.
      </PageHeader>

      <div className="grid gap-6 lg:grid-cols-12">
        {/* Controls */}
        <aside className="lg:col-span-3">
          <Card className="lg:sticky lg:top-24">
            <div className="space-y-5">
              <div>
                <span className="mb-1.5 block text-xs font-medium text-slate-600">Image family</span>
                <div className="space-y-2">
                  {(families.length ? families : [{ id: "charts", label: "Charts", blurb: "", kinds: [] }]).map((f) => (
                    <button key={f.id} onClick={() => { setFamily(f.id); setKind("any"); }}
                      className={cx("w-full rounded-xl px-3 py-2.5 text-left ring-1 ring-inset transition",
                        family === f.id ? "bg-brand-soft ring-brand" : "bg-white ring-slate-200 hover:bg-slate-50")}>
                      <span className={cx("block text-sm font-semibold", family === f.id ? "text-brand" : "text-slate-900")}>{f.label}</span>
                      {f.blurb && <span className="block text-xs text-slate-500">{f.blurb}</span>}
                    </button>
                  ))}
                </div>
              </div>
              <Select id="kind" label="Question type" value={kind} onChange={setKind}>
                <option value="any">Any question type</option>
                {kinds.map((k) => <option key={k} value={k}>{kindLabel(k)}</option>)}
              </Select>
              <div>
                <span className="mb-1.5 block text-xs font-medium text-slate-600">Difficulty</span>
                <div className="grid grid-cols-2 gap-1 rounded-lg bg-slate-100 p-1" role="radiogroup" aria-label="Difficulty">
                  {[["standard", "Standard"], ["hard", "Hard"]].map(([id, label]) => (
                    <button key={id} role="radio" aria-checked={profile === id} onClick={() => setProfile(id)}
                      className={cx("rounded-md px-3 py-1.5 text-sm font-medium transition",
                        profile === id ? "bg-white text-slate-900 shadow-sm" : "text-slate-600 hover:text-slate-900")}>
                      {label}
                    </button>
                  ))}
                </div>
                <p className="mt-1 text-xs text-slate-500">
                  {profile === "hard" ? "More rows, tilt and noise; crowded scenes; close values and colours." : "The rules of the submitted set."}
                </p>
              </div>
              <label className="block" htmlFor="seed">
                <span className="mb-1.5 block text-xs font-medium text-slate-600">Set seed</span>
                <input id="seed" type="number" min={0} value={seed}
                  onChange={(e) => setSeed(Math.max(0, Number(e.target.value) || 0))}
                  className="w-full rounded-lg border-0 px-3 py-2 text-sm shadow-sm ring-1 ring-inset ring-slate-300 focus:ring-2 focus:ring-brand" />
              </label>
              <Button onClick={() => generate()} disabled={loading} className="w-full">
                {loading ? <><Spinner /> Drawing…</> : "Generate task"}
              </Button>
              {task && (
                <Button variant="secondary" onClick={copyLink} className="w-full">
                  {copied ? "Link copied" : "Copy link to this task"}
                </Button>
              )}
            </div>
          </Card>
        </aside>

        {/* Task */}
        <div className="space-y-6 lg:col-span-9">
          {error && <Alert>{error}</Alert>}
          {!task ? (
            <Skeleton className="h-[480px]" />
          ) : (
            <>
              <Card title={<span className="font-mono text-xs text-slate-500">{task.id} · seed {task.seed}</span>}
                action={<Badge tone="brand">{task.family_label}</Badge>}>
                <div className={cx("grid gap-6 xl:grid-cols-5", loading && "opacity-60")}>
                  <div className="xl:col-span-3"><TaskImage src={task.image_url} alt={task.question} /></div>
                  <div className="space-y-5 xl:col-span-2">
                    <div>
                      <p className="text-xs font-medium uppercase tracking-wide text-slate-500">{kindLabel(task.kind)}</p>
                      <p className="mt-1.5 text-lg font-medium leading-snug text-slate-900">{task.question}</p>
                      {task.options.length > 0 && (
                        <div className="mt-3 flex flex-wrap gap-1.5">
                          {task.options.map((o) => <Badge key={o}>{o}</Badge>)}
                        </div>
                      )}
                    </div>
                    <div>
                      <p className="mb-2 text-xs font-medium text-slate-500">Difficulty settings recorded for this task</p>
                      <Factors factors={task.factors} />
                    </div>
                    <div className="rounded-xl bg-slate-50 p-4 ring-1 ring-inset ring-slate-200">
                      <div className="flex items-center justify-between">
                        <p className="text-xs font-medium text-slate-500">Correct answer</p>
                        <button className="text-xs font-semibold text-brand hover:underline" onClick={() => setRevealed(!revealed)}>
                          {revealed ? "Hide" : "Reveal"}
                        </button>
                      </div>
                      <p className={cx("mt-1 font-mono text-2xl font-semibold text-slate-900 transition", !revealed && "select-none blur-md")}>
                        {String(task.answer)}
                      </p>
                      <p className="mt-1 text-xs text-slate-500">
                        {task.answer_type}{task.tolerance ? `, accepted within ±${task.tolerance}` : ""}
                      </p>
                    </div>
                  </div>
                </div>
              </Card>

              <div className="grid gap-6 xl:grid-cols-2">
                <Card title="Deterministic checks"
                  action={<Badge tone={task.checks.every((c) => c.passed) ? "good" : "bad"}>
                    {task.checks.filter((c) => c.passed).length} of {task.checks.length} pass</Badge>}>
                  <ul className="space-y-3">
                    {task.checks.map((c) => (
                      <li key={c.name} className="flex gap-3">
                        <span className={cx("mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-xs font-bold text-white",
                          c.passed ? "bg-emerald-500" : "bg-rose-500")}>{c.passed ? "✓" : "✕"}</span>
                        <div>
                          <p className="text-sm font-medium text-slate-800">{c.label}</p>
                          <p className="text-xs text-slate-500">{c.detail}</p>
                        </div>
                      </li>
                    ))}
                  </ul>
                </Card>

                <Card title="Exact prompt sent to the model">
                  <pre className="whitespace-pre-wrap rounded-xl bg-ink p-4 font-mono text-xs leading-relaxed text-slate-100">{task.prompt}</pre>
                  <p className="mt-3 text-xs text-slate-500">
                    The image goes with it. Replies are graded by code: the final line first, then the whole reply.
                  </p>
                </Card>
              </div>

              <Card title="Ask a model"
                action={meta?.ask_enabled ? <span className="text-xs text-slate-500">Up to {meta.max_model_calls_per_hour} requests per hour</span> : null}>
                {!meta ? <Skeleton className="h-24" /> : !meta.ask_enabled ? (
                  <Alert tone="info">No model is configured on this server, so this step is off. Everything else works without credentials.</Alert>
                ) : (
                  <div className="space-y-5">
                    <div className="flex flex-wrap items-end gap-4">
                      <div>
                        <span className="mb-1.5 block text-xs font-medium text-slate-600">Models</span>
                        <div className="flex flex-wrap gap-2">
                          {models.map((m) => {
                            const on = chosen.includes(m);
                            return (
                              <button key={m} onClick={() => setChosen(on ? chosen.filter((x) => x !== m) : [...chosen, m])}
                                className={cx("flex items-center gap-2 rounded-lg px-3 py-2 text-sm font-medium ring-1 ring-inset transition",
                                  on ? "bg-white ring-slate-400 text-slate-900" : "bg-slate-50 text-slate-400 ring-slate-200")}>
                                <span className="h-2.5 w-2.5 rounded-full" style={{ background: on ? modelColor(m, models) : "#cbd5e1" }} />
                                {modelName(m)}
                              </button>
                            );
                          })}
                        </div>
                      </div>
                      {meta.password_required && (
                        <label className="block" htmlFor="pw">
                          <span className="mb-1.5 block text-xs font-medium text-slate-600">Demo password</span>
                          <input id="pw" type="password" value={password} onChange={(e) => setPassword(e.target.value)}
                            className="rounded-lg border-0 px-3 py-2 text-sm shadow-sm ring-1 ring-inset ring-slate-300 focus:ring-2 focus:ring-brand" />
                        </label>
                      )}
                      <Button onClick={ask} disabled={asking || !chosen.length || (meta.password_required && !password)}>
                        {asking ? <><Spinner /> Asking…</> : `Ask ${chosen.length === 1 ? modelName(chosen[0]) : `${chosen.length} models`}`}
                      </Button>
                    </div>
                    {askError && <Alert>{askError}</Alert>}
                    {result && (
                      <div className="grid gap-4 md:grid-cols-2">
                        {result.replies.map((r) => (
                          <div key={r.model} className={cx("rounded-xl p-4 ring-1 ring-inset",
                            r.correct ? "bg-emerald-50/60 ring-emerald-200" : "bg-rose-50/60 ring-rose-200")}>
                            <div className="flex items-center justify-between">
                              <p className="flex items-center gap-2 text-sm font-semibold text-slate-900">
                                <span className="h-2.5 w-2.5 rounded-full" style={{ background: modelColor(r.model, models) }} />
                                {modelName(r.model)}
                              </p>
                              <Badge tone={r.correct ? "good" : "bad"}>{r.correct ? "Correct" : "Wrong"}</Badge>
                            </div>
                            {r.error ? (
                              <p className="mt-3 text-sm text-rose-700">{r.error}</p>
                            ) : (
                              <>
                                <pre className="mt-3 max-h-40 overflow-auto whitespace-pre-wrap rounded-lg bg-white p-3 font-mono text-xs text-slate-800 ring-1 ring-inset ring-slate-200">{r.reply.trim()}</pre>
                                <dl className="mt-3 grid grid-cols-2 gap-2 text-xs">
                                  <div><dt className="text-slate-500">Read from reply</dt><dd className="font-mono font-semibold text-slate-900">{r.parsed === null ? "nothing" : String(r.parsed)}</dd></div>
                                  <div><dt className="text-slate-500">Expected</dt><dd className="font-mono font-semibold text-slate-900">{String(result.answer)}</dd></div>
                                  <div><dt className="text-slate-500">Time</dt><dd className="text-slate-800">{r.seconds} s</dd></div>
                                  <div><dt className="text-slate-500">Tokens in / out</dt><dd className="text-slate-800">{r.input_tokens ?? "–"} / {r.output_tokens ?? "–"}</dd></div>
                                </dl>
                              </>
                            )}
                          </div>
                        ))}
                      </div>
                    )}
                    {result && (savedAt ? (
                      <p className="text-xs text-slate-500">Saved answers from {new Date(savedAt).toLocaleString()}: not asked again.</p>
                    ) : (
                      <p className="text-xs text-slate-500">{result.remaining_this_hour} model requests left this hour.</p>
                    ))}
                  </div>
                )}
                <div className="mt-5 rounded-lg bg-slate-50 px-4 py-3 text-xs leading-relaxed text-slate-600 ring-1 ring-inset ring-slate-200">
                  <span className="font-semibold text-slate-700">Answers here are not saved on the server.</span> They do not
                  appear under Results or Explorer, which show the fixed benchmark runs. Your recent asks are kept in this
                  browser, under History below. To save results for your team, with accuracy by family and question type
                  and a CSV export, run a task set in the{" "}
                  <Link href="/console" className="font-medium text-brand hover:underline">Console</Link>.
                </div>
              </Card>

              <History entries={history} models={models} onOpen={(e) => void openEntry(e)}
                onRemove={(id) => setHistory(removeFromHistory(id))} onDownload={downloadHistory}
                onClear={() => { if (confirm("Clear the Playground history in this browser?")) setHistory(clearHistory()); }} />
            </>
          )}
        </div>
      </div>
    </>
  );
}

function History({ entries, models, onOpen, onRemove, onClear, onDownload }: {
  entries: HistoryEntry[];
  models: string[];
  onOpen: (e: HistoryEntry) => void;
  onRemove: (id: string) => void;
  onClear: () => void;
  onDownload: () => void;
}) {
  const tally: Record<string, { correct: number; total: number }> = {};
  for (const e of entries)
    for (const r of e.result.replies) {
      const t = (tally[r.model] ??= { correct: 0, total: 0 });
      t.total += 1;
      t.correct += r.correct ? 1 : 0;
    }
  const all = orderModels(Object.keys(tally));

  return (
    <Card title="History" action={entries.length > 0 && (
      <div className="flex gap-2">
        <Button variant="ghost" onClick={onDownload}>Download CSV</Button>
        <Button variant="ghost" onClick={onClear}>Clear</Button>
      </div>
    )}>
      {entries.length === 0 ? (
        <p className="text-sm text-slate-500">Your asks will be listed here, in this browser only (the last 50).</p>
      ) : (
        <>
          <div className="mb-4 flex flex-wrap gap-2 text-xs">
            <span className="text-slate-500">{entries.length} ask{entries.length === 1 ? "" : "s"}:</span>
            {all.map((m) => (
              <span key={m} className="flex items-center gap-1.5 rounded-full bg-slate-100 px-2.5 py-1 text-slate-700">
                <span className="h-2 w-2 rounded-full" style={{ background: modelColor(m, models.length ? models : all) }} />
                {modelName(m)} {tally[m].correct}/{tally[m].total} correct
              </span>
            ))}
          </div>
          <ul className="divide-y divide-slate-100">
            {entries.map((e) => (
              <li key={e.id} className="flex flex-wrap items-center justify-between gap-3 py-3 first:pt-0 last:pb-0">
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm text-slate-900">{e.question}</p>
                  <p className="text-xs text-slate-500">
                    {new Date(e.at).toLocaleString()} · {e.family_label} · {kindLabel(e.kind)}
                    {e.profile === "hard" && " · hard"} · <span className="font-mono">{e.result.task_id}</span>
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-1.5">
                  {orderModels(e.result.replies.map((r) => r.model)).map((m) => {
                    const r = e.result.replies.find((x) => x.model === m)!;
                    return (
                      <Badge key={m} tone={r.correct ? "good" : "bad"}>
                        {modelName(m)}: {r.error ? "error" : r.correct ? "right" : "wrong"}
                      </Badge>
                    );
                  })}
                  <Button variant="secondary" onClick={() => onOpen(e)}>Open</Button>
                  <Button variant="ghost" onClick={() => onRemove(e.id)}>Remove</Button>
                </div>
              </li>
            ))}
          </ul>
        </>
      )}
    </Card>
  );
}
