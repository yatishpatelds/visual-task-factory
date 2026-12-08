"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { ReleasePicker, useRelease } from "@/components/ReleasePicker";
import { Alert, Badge, Card, Factors, PageHeader, Select, Skeleton, TaskImage, cx } from "@/components/ui";
import {
  FAMILY_LABEL, api, errorMessage, kindLabel, modelColor, modelName, orderModels, type SubmittedTask,
} from "@/lib/api";

export default function ExplorerPage() {
  const [tasks, setTasks] = useState<SubmittedTask[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [family, setFamily] = useState("all");
  const [kind, setKind] = useState("all");
  const [outcome, setOutcome] = useState("all");
  const [selected, setSelected] = useState<string | null>(null);

  const release = useRelease();
  useEffect(() => {
    setTasks(null);
    setSelected(null);
    api<SubmittedTask[]>(`/api/results/tasks?set=${release.set}`).then(setTasks).catch((e) => setError(errorMessage(e)));
  }, [release.set]);

  const models = useMemo(() => orderModels([...new Set((tasks ?? []).flatMap((t) => Object.keys(t.replies)))]), [tasks]);
  const kinds = useMemo(
    () => [...new Set((tasks ?? []).filter((t) => family === "all" || t.family === family).map((t) => t.kind))].sort(),
    [tasks, family]);

  const shown = useMemo(() => (tasks ?? []).filter((t) => {
    if (family !== "all" && t.family !== family) return false;
    if (kind !== "all" && t.kind !== kind) return false;
    const rs = Object.values(t.replies);
    if (outcome === "any-wrong") return rs.some((r) => !r.correct);
    if (outcome === "all-right") return rs.every((r) => r.correct);
    if (outcome.startsWith("wrong:")) return t.replies[outcome.slice(6)]?.correct === false;
    return true;
  }), [tasks, family, kind, outcome]);

  const task = shown.find((t) => t.id === selected) ?? shown[0];

  if (error) return <Alert>{error}</Alert>;

  return (
    <>
      <PageHeader eyebrow="Explorer" title="Every submitted task and every reply">
        Filter the 300 tasks of the submitted set by family, question type and outcome, and read exactly what each
        model answered.
      </PageHeader>
      <p className="-mt-3 mb-6 text-xs text-slate-500">
        These are the fixed benchmark runs. Answers you get in the{" "}
        <Link href="/playground" className="text-brand hover:underline">Playground</Link> are kept in its History, in your
        browser; runs you start in the <Link href="/console" className="text-brand hover:underline">Console</Link> are saved
        on their run pages.
      </p>
      <ReleasePicker {...release} />

      <div className="mb-6 grid gap-4 sm:grid-cols-3">
        <Select id="family" label="Family" value={family} onChange={(v) => { setFamily(v); setKind("all"); setSelected(null); }}>
          <option value="all">All families</option>
          {Object.entries(FAMILY_LABEL).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
        </Select>
        <Select id="kind" label="Question type" value={kind} onChange={(v) => { setKind(v); setSelected(null); }}>
          <option value="all">All question types</option>
          {kinds.map((k) => <option key={k} value={k}>{kindLabel(k)}</option>)}
        </Select>
        <Select id="outcome" label="Outcome" value={outcome} onChange={(v) => { setOutcome(v); setSelected(null); }}>
          <option value="all">All outcomes</option>
          <option value="any-wrong">Any model wrong</option>
          <option value="all-right">All models right</option>
          {models.map((m) => <option key={m} value={`wrong:${m}`}>{modelName(m)} wrong</option>)}
        </Select>
      </div>

      {!tasks ? <Skeleton className="h-[560px]" /> : (
        <div className="grid gap-6 lg:grid-cols-12">
          <Card className="lg:col-span-4" title={`${shown.length} tasks`}>
            <ul className="-mx-2 max-h-[640px] space-y-1 overflow-y-auto pr-1">
              {shown.map((t) => (
                <li key={t.id}>
                  <button onClick={() => setSelected(t.id)}
                    className={cx("flex w-full items-center justify-between gap-3 rounded-lg px-3 py-2 text-left transition",
                      task?.id === t.id ? "bg-brand-soft" : "hover:bg-slate-50")}>
                    <span className="min-w-0">
                      <span className="block font-mono text-xs text-slate-500">{t.id}</span>
                      <span className="block truncate text-sm text-slate-800">{kindLabel(t.kind)}</span>
                    </span>
                    <span className="flex shrink-0 gap-1">
                      {models.map((m) => (
                        <span key={m} title={`${modelName(m)}: ${t.replies[m]?.correct ? "correct" : "wrong"}`}
                          className={cx("flex h-5 w-5 items-center justify-center rounded-full text-[10px] font-bold text-white",
                            t.replies[m]?.correct ? "bg-emerald-500" : "bg-rose-500")}>
                          {modelName(m).split(" ")[1]?.[0] ?? "?"}
                        </span>
                      ))}
                    </span>
                  </button>
                </li>
              ))}
              {!shown.length && <li className="px-3 py-6 text-sm text-slate-500">No task matches these filters.</li>}
            </ul>
          </Card>

          <div className="space-y-6 lg:col-span-8">
            {task && (
              <>
                <Card title={<span className="font-mono text-xs text-slate-500">{task.id}</span>}
                  action={<Badge tone="brand">{FAMILY_LABEL[task.family]}</Badge>}>
                  <TaskImage src={task.image_url} alt={task.question} />
                  <div className="mt-5 grid gap-5 md:grid-cols-2">
                    <div>
                      <p className="text-xs font-medium uppercase tracking-wide text-slate-500">{kindLabel(task.kind)}</p>
                      <p className="mt-1.5 text-lg font-medium leading-snug text-slate-900">{task.question}</p>
                      <p className="mt-3 text-sm text-slate-600">Correct answer:{" "}
                        <span className="font-mono font-semibold text-slate-900">{String(task.answer)}</span></p>
                    </div>
                    <div>
                      <p className="mb-2 text-xs font-medium text-slate-500">Difficulty settings</p>
                      <Factors factors={task.factors} />
                    </div>
                  </div>
                </Card>
                <div className="grid gap-4 md:grid-cols-2">
                  {models.map((m) => {
                    const r = task.replies[m];
                    if (!r) return null;
                    return (
                      <div key={m} className={cx("rounded-2xl p-4 ring-1 ring-inset",
                        r.correct ? "bg-emerald-50/60 ring-emerald-200" : "bg-rose-50/60 ring-rose-200")}>
                        <div className="flex items-center justify-between">
                          <p className="flex items-center gap-2 text-sm font-semibold text-slate-900">
                            <span className="h-2.5 w-2.5 rounded-full" style={{ background: modelColor(m, models) }} />
                            {modelName(m)}
                          </p>
                          <Badge tone={r.correct ? "good" : "bad"}>{r.correct ? "Correct" : "Wrong"}</Badge>
                        </div>
                        <pre className="mt-3 max-h-48 overflow-auto whitespace-pre-wrap rounded-lg bg-white p-3 font-mono text-xs text-slate-800 ring-1 ring-inset ring-slate-200">{(r.error ?? r.reply).trim()}</pre>
                        <p className="mt-2 text-xs text-slate-500">
                          Read from reply: <span className="font-mono font-semibold text-slate-800">{r.parsed === null ? "nothing" : String(r.parsed)}</span> · {r.seconds} s
                        </p>
                      </div>
                    );
                  })}
                </div>
              </>
            )}
          </div>
        </div>
      )}
    </>
  );
}
