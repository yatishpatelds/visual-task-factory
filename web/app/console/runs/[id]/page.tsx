"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { AccuracyChart } from "@/components/AccuracyChart";
import { useCan } from "@/components/ConsoleContext";
import { Empty } from "@/components/form";
import { Alert, Badge, Button, Card, PageHeader, Select, Skeleton, Stat, cx, scoreTone } from "@/components/ui";
import { FAMILY_LABEL, interval, kindLabel, levelLabel, modelName, pct } from "@/lib/api";
import {
  type Consistency, type Page, type SweepSummary, type ResultRow, type Run, type RunSummary, RUN_STATUS, capi, download, isActive, num, useLoad, when,
} from "@/lib/console";

export default function RunPage() {
  const { id } = useParams<{ id: string }>();
  const [polling, setPolling] = useState(true);
  const run = useLoad<Run>(`/runs/${id}`, polling, 2000);
  const r = run.data;
  const active = r ? isActive(r.status) : true;
  // The summary is heavier: refreshed less often while the run goes, and once when it ends.
  const summary = useLoad<RunSummary>(r ? `/runs/${id}/summary` : null, active, 6000);
  const isMember = useCan("member");
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  useEffect(() => {
    if (r && !isActive(r.status) && polling) {
      setPolling(false);
      void summary.reload();
    }
  }, [r, polling, summary]);

  async function act(path: string, body?: unknown) {
    setBusy(true);
    setActionError(null);
    try {
      await capi(`/runs/${id}${path}`, { method: body === undefined ? "POST" : "PATCH", body });
      setPolling(true);
      await run.reload();
    } catch (e) {
      setActionError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  if (run.error && !r) return <Alert>{run.error}</Alert>;
  if (!r) return <Skeleton className="h-64" />;

  const models = summary.data?.models ?? [];
  const progress = r.total ? Math.round((100 * r.done) / r.total) : 0;
  const status = RUN_STATUS[r.status];
  const overBudget = r.max_input_tokens !== null && r.input_tokens >= r.max_input_tokens;

  return (
    <>
      <p className="mb-3 text-sm"><Link href="/console" className="text-slate-500 hover:text-slate-800">← All runs</Link></p>
      <PageHeader eyebrow={`Run #${r.id}`} title={r.name}>
        {r.connections.map((c) => c.name).join(" vs ")} · task set #{r.task_set_id} · grader {r.grader}
        {r.repeats > 1 && <> · each task asked {r.repeats} times</>}
        {" "}· temperature {r.temperature === null ? "provider default" : r.temperature} · started {when(r.started_at)}
      </PageHeader>

      <Card className="mb-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <Badge tone={status.tone}>{status.label}</Badge>
            <span className="text-sm text-slate-600">{num(r.done)} of {num(r.total)} replies · {progress}%</span>
            {r.cancel_requested && isActive(r.status) && <span className="text-xs text-slate-500">stopping…</span>}
          </div>
          <div className="flex flex-wrap gap-2">
            {isMember && isActive(r.status) && <Button variant="secondary" disabled={busy || r.cancel_requested} onClick={() => act("/cancel")}>Cancel</Button>}
            {isMember && (r.status === "cancelled" || r.status === "failed" || (r.status === "budget_stopped" && !overBudget)) && (
              <Button disabled={busy} onClick={() => act("/resume")}>Resume</Button>
            )}
            {isMember && r.status === "budget_stopped" && overBudget && (
              <Button variant="secondary" disabled={busy} onClick={() => {
                const v = prompt("New input token budget (blank: no limit)", String((r.max_input_tokens ?? 0) * 2));
                if (v !== null) void act("", { max_input_tokens: v.trim() ? Number(v) : null });
              }}>Raise budget</Button>
            )}
            {isMember && !isActive(r.status) && r.errors > 0 && (
              <Button variant="secondary" disabled={busy} onClick={() => act("/retry-errors")}>Retry {r.errors} failed</Button>
            )}
            <Button variant="secondary" disabled={r.done === 0} onClick={() => void download(`/runs/${id}/export.csv`, `run-${id}.csv`)}>
              Download CSV
            </Button>
          </div>
        </div>
        <div className="mt-4 h-2 overflow-hidden rounded-full bg-slate-100" role="progressbar" aria-valuenow={progress} aria-valuemin={0} aria-valuemax={100}>
          <div className={cx("h-full rounded-full transition-all", r.status === "failed" ? "bg-rose-500" : "bg-brand")} style={{ width: `${progress}%` }} />
        </div>
        {r.error && <div className="mt-4"><Alert>{r.error}</Alert></div>}
        {actionError && <div className="mt-4"><Alert>{actionError}</Alert></div>}
      </Card>

      {r.checks && (
        <Card title={r.checks.passed ? "Schedule checks passed" : "Schedule checks failed"} className="mb-6">
          <ul className="space-y-1.5 text-sm">
            {r.checks.checks.map((c) => (
              <li key={c.name} className="flex gap-2">
                <Badge tone={c.passed ? "good" : "bad"}>{c.passed ? "pass" : "fail"}</Badge>
                <span><span className="font-medium text-slate-900">{c.name}</span>{" "}
                  <span className="text-slate-600">{c.detail}</span></span>
              </li>
            ))}
          </ul>
          {r.checks.baseline_run_id && (
            <p className="mt-3 text-xs text-slate-500">
              Compared with <Link href={`/console/runs/${r.checks.baseline_run_id}`} className="text-brand hover:underline">
                run #{r.checks.baseline_run_id}</Link>, the schedule&apos;s previous completed run.
            </p>
          )}
        </Card>
      )}

      <div className="mb-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="Accuracy" value={r.accuracy === null ? "—" : `${Math.round(r.accuracy * 100)}%`} sub={`${num(r.correct)} correct`} />
        <Stat label="Failed requests" value={num(r.errors)} sub="counted as wrong" />
        <Stat label="Input tokens" value={num(r.input_tokens)}
          sub={r.max_input_tokens ? `budget ${num(r.max_input_tokens)}` : `estimate ${num(r.estimate.input_tokens ?? 0)}`} />
        <Stat label="Output tokens" value={num(r.output_tokens)}
          sub={r.estimate.cost !== null && r.estimate.cost !== undefined ? `estimated cost $${r.estimate.cost.toFixed(2)}` : undefined} />
      </div>

      {summary.data && summary.data.replies > 0 && (
        <div className="mb-6 grid gap-6 lg:grid-cols-2">
          <Card title="Accuracy by family">
            <AccuracyChart models={models} height={280}
              groups={[{ name: "All", results: summary.data.overall },
                ...summary.data.by_family.map((f) => ({ name: f.label, results: f.results }))]} />
          </Card>
          <Card title="Accuracy by question type">
            <div className="max-h-[300px] overflow-y-auto">
              <table className="w-full text-sm">
                <thead className="sticky top-0 bg-white text-left text-xs text-slate-500">
                  <tr><th className="py-1.5 font-medium">Question type</th>
                    {models.map((m) => <th key={m} className="py-1.5 text-right font-medium">{modelName(m)}</th>)}</tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {summary.data.by_kind.map((k) => (
                    <tr key={k.kind}>
                      <td className="py-1.5 text-slate-700">{kindLabel(k.kind)}</td>
                      {models.map((m) => (
                        <td key={m} className="py-1.5 text-right">
                          {k.results[m] ? (
                            <span title={`95% interval: ${interval(k.results[m])} (${k.results[m].correct} of ${k.results[m].total})`}>
                              <Badge tone={scoreTone(pct(k.results[m]))}>{pct(k.results[m])}%</Badge>
                            </span>
                          ) : "—"}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
          <Card title="How sure are these numbers?" className="lg:col-span-2">
            <p className="mb-3 text-sm text-slate-600">
              Each accuracy is measured on a sample of tasks. The range is where the model&apos;s true accuracy on
              tasks like these lies, with 95% confidence. When two models&apos; ranges overlap, this run does not
              show which is better: use more tasks.
            </p>
            <div className="flex flex-wrap gap-x-8 gap-y-2 text-sm">
              {models.map((m) => (
                <span key={m}>
                  <span className="font-medium text-slate-900">{modelName(m)}</span>{" "}
                  <span className="text-slate-700">{pct(summary.data!.overall[m])}%</span>{" "}
                  <span className="text-slate-500">(range {interval(summary.data!.overall[m])})</span>
                </span>
              ))}
            </div>
          </Card>
          {summary.data.sweep && <SweepCard sweep={summary.data.sweep} models={models} />}
          {summary.data.consistency && <ConsistencyCard data={summary.data.consistency} models={models} repeats={r.repeats} />}
        </div>
      )}

      <Results runId={id} models={models} live={isActive(r.status)} />
    </>
  );
}

function Results({ runId, models, live }: { runId: string; models: string[]; live: boolean }) {
  const [model, setModel] = useState("");
  const [family, setFamily] = useState("");
  const [outcome, setOutcome] = useState("");
  const [offset, setOffset] = useState(0);
  const [open, setOpen] = useState<string | null>(null);
  const query = useMemo(() => {
    const p = new URLSearchParams({ offset: String(offset), limit: "25" });
    if (model) p.set("model", model);
    if (family) p.set("family", family);
    if (outcome) p.set("outcome", outcome);
    return `/runs/${runId}/results?${p}`;
  }, [runId, model, family, outcome, offset]);
  const { data } = useLoad<Page<ResultRow>>(query, live, 5000);
  const filter = (set: (v: string) => void) => (v: string) => { set(v); setOffset(0); };

  return (
    <Card title="Replies">
      <div className="mb-4 grid gap-3 sm:grid-cols-3">
        <Select id="f-model" label="Model" value={model} onChange={filter(setModel)}>
          <option value="">All models</option>
          {models.map((m) => <option key={m} value={m}>{modelName(m)}</option>)}
        </Select>
        <Select id="f-family" label="Family" value={family} onChange={filter(setFamily)}>
          <option value="">All families</option>
          {Object.entries(FAMILY_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </Select>
        <Select id="f-outcome" label="Outcome" value={outcome} onChange={filter(setOutcome)}>
          <option value="">All</option>
          <option value="correct">Correct</option>
          <option value="wrong">Wrong</option>
          <option value="error">Failed request</option>
        </Select>
      </div>
      {!data ? <Skeleton className="h-40" /> : data.items.length === 0 ? <Empty>No replies match.</Empty> : (
        <>
          <ul className="divide-y divide-slate-100">
            {data.items.map((x) => {
              const key = `${x.task_id}-${x.model}-${x.attempt}`;
              return (
                <li key={key} className="py-3">
                  <button className="flex w-full items-start justify-between gap-4 text-left" onClick={() => setOpen(open === key ? null : key)}>
                    <span className="min-w-0">
                      <span className="text-sm font-medium text-slate-900">{x.task_id}</span>
                      <span className="ml-2 text-xs text-slate-500">{modelName(x.model)}</span>
                      {x.level && <span className="ml-2 rounded bg-slate-100 px-1.5 py-0.5 text-xs text-slate-600">{x.level}</span>}
                      {x.attempt > 0 && <span className="ml-2 text-xs text-slate-400">ask {x.attempt + 1}</span>}
                      <span className="block truncate text-sm text-slate-600">{x.question}</span>
                    </span>
                    <span className="shrink-0">
                      {x.error ? <Badge tone="warn">Failed</Badge> : x.correct ? <Badge tone="good">Correct</Badge> : <Badge tone="bad">Wrong</Badge>}
                    </span>
                  </button>
                  {open === key && (
                    <div className="mt-3 grid gap-4 md:grid-cols-2">
                      {/* eslint-disable-next-line @next/next/no-img-element */}
                      <img src={x.image_url} alt={x.task_id} className="w-full rounded-lg bg-white ring-1 ring-slate-200" />
                      <dl className="space-y-2 text-sm">
                        <div><dt className="text-xs text-slate-500">Correct answer</dt><dd className="font-medium">{String(x.answer)}</dd></div>
                        <div><dt className="text-xs text-slate-500">Read from the reply</dt><dd>{x.parsed === null ? "—" : String(x.parsed)}</dd></div>
                        <div><dt className="text-xs text-slate-500">{x.error ? "Error" : "Reply"}</dt>
                          <dd className="max-h-48 overflow-y-auto whitespace-pre-wrap rounded-lg bg-slate-50 p-2 text-xs text-slate-700">{x.error ?? x.reply}</dd></div>
                        <div className="text-xs text-slate-500">{kindLabel(x.kind)} · {x.seconds.toFixed(1)}s · {x.input_tokens ?? "?"} in / {x.output_tokens ?? "?"} out</div>
                      </dl>
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
          <div className="mt-3 flex items-center justify-between text-xs text-slate-500">
            <span>{offset + 1}–{offset + data.items.length} of {data.total}</span>
            <div className="flex gap-2">
              <Button variant="secondary" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - 25))}>Previous</Button>
              <Button variant="secondary" disabled={offset + 25 >= data.total} onClick={() => setOffset(offset + 25)}>Next</Button>
            </div>
          </div>
        </>
      )}
    </Card>
  );
}

function ConsistencyCard({ data, models, repeats }: { data: Consistency; models: string[]; repeats: number }) {
  const rows: [string, keyof Consistency[string], string][] = [
    ["Right every time", "all_correct", `${repeats === 2 ? "both" : `all ${repeats}`} asks graded correct`],
    ["Right most times", "majority_correct", "more than half the asks correct"],
    ["Right at least once", "any_correct", "the model can do it, but not reliably"],
    ["Same answer every time", "same_answer", "right or wrong; a task with a failed request does not count"],
  ];
  return (
    <Card title={`Consistency over ${repeats} asks`} className="lg:col-span-2">
      <table className="w-full text-sm">
        <thead className="text-left text-xs text-slate-500">
          <tr><th className="py-1.5 font-medium">Of the tasks…</th>
            {models.map((m) => <th key={m} className="py-1.5 text-right font-medium">{modelName(m)}</th>)}</tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {rows.map(([label, field, hint]) => (
            <tr key={field}>
              <td className="py-1.5 text-slate-700">{label} <span className="text-xs text-slate-400">· {hint}</span></td>
              {models.map((m) => {
                const c = data[m];
                return (
                  <td key={m} className="py-1.5 text-right text-slate-700">
                    {c && c.tasks ? <>{Math.round((100 * c[field]) / c.tasks)}% <span className="text-xs text-slate-400">({num(c[field])}/{num(c.tasks)})</span></> : "—"}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </Card>
  );
}

function SweepCard({ sweep, models }: { sweep: SweepSummary; models: string[] }) {
  const later = sweep.levels.filter((lv) => lv.vs_first);
  const first = sweep.levels[0];
  return (
    <Card title={`Accuracy by ${sweep.label.toLowerCase()}`} className="lg:col-span-2">
      <p className="mb-3 text-sm text-slate-600">
        {sweep.paired
          ? "The same tasks at every level: only this setting changes. Each bar's line is its 95% range."
          : "This setting changes the content itself, so each level has different tasks from the same seeds. Each bar's line is its 95% range."}
      </p>
      <AccuracyChart models={models} height={280}
        groups={sweep.levels.map((lv) => ({ name: levelLabel(lv.value, sweep.unit), results: lv.results }))} />
      {later.length > 0 && first && (
        <table className="mt-4 w-full text-sm">
          <thead className="text-left text-xs text-slate-500">
            <tr><th className="py-1.5 font-medium">Compared with {levelLabel(first.value, sweep.unit)}, task by task</th>
              {models.map((m) => <th key={m} className="py-1.5 text-right font-medium">{modelName(m)}</th>)}</tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {later.map((lv) => (
              <tr key={lv.level}>
                <td className="py-1.5 text-slate-700">{levelLabel(lv.value, sweep.unit)}</td>
                {models.map((m) => {
                  const c = lv.vs_first?.[m];
                  if (!c) return <td key={m} className="py-1.5 text-right">—</td>;
                  const real = c.p < 0.05;
                  return (
                    <td key={m} className="py-1.5 text-right text-slate-700"
                      title={`McNemar exact test, p = ${c.p}: ${real ? "unlikely to be chance" : "could be chance"}`}>
                      {c.worse} worse, {c.better} better{" "}
                      {real ? <Badge tone={c.worse > c.better ? "bad" : "good"}>real change</Badge>
                        : <span className="text-xs text-slate-400">could be chance</span>}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Card>
  );
}
