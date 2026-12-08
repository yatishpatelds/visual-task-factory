"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { AccuracyChart } from "@/components/AccuracyChart";
import { ReleasePicker, useRelease } from "@/components/ReleasePicker";
import { Alert, Badge, Card, PageHeader, Select, Skeleton, Stat, cx, scoreTone } from "@/components/ui";
import {
  FAMILY_LABEL, api, dialLabel, errorMessage, kindLabel, modelColor, modelName, orderModels, pct, type Summary,
} from "@/lib/api";

export default function ResultsPage() {
  const [s, setS] = useState<Summary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [dialFamily, setDialFamily] = useState("charts");
  const [dial, setDial] = useState("");

  const release = useRelease();
  useEffect(() => {
    setS(null);
    api<Summary>(`/api/results/summary?set=${release.set}`).then(setS).catch((e) => setError(errorMessage(e)));
  }, [release.set]);

  const models = useMemo(() => (s ? orderModels(s.models) : []), [s]);
  const dials = useMemo(() => s?.dials.filter((d) => d.family === dialFamily) ?? [], [s, dialFamily]);
  const current = dials.find((d) => d.factor === dial) ?? dials[0];

  if (error) return <Alert>{error}</Alert>;

  return (
    <>
      <PageHeader eyebrow="Results" title="Where the models were right and wrong">
        {release.set === "v1" ? "The submitted run" : `The ${release.set} run`}: every task asked once per model, every
        reply graded by code against the value the image was drawn from. A failed request counts as wrong
        {s ? (s.errors ? `; ${s.errors} failed.` : "; none failed.") : "."}
      </PageHeader>
      <p className="-mt-3 mb-6 text-xs text-slate-500">
        These are the fixed benchmark runs. Answers you get in the{" "}
        <Link href="/playground" className="text-brand hover:underline">Playground</Link> are kept in its History, in your
        browser; runs you start in the <Link href="/console" className="text-brand hover:underline">Console</Link> are saved
        on their run pages.
      </p>
      <ReleasePicker {...release} />
      {release.current && release.set !== "v1" && <p className="-mt-3 mb-6 text-sm text-slate-600">{release.current.blurb}</p>}

      {!s ? (
        <div className="grid gap-4 md:grid-cols-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-28" />)}</div>
      ) : (
        <div className="space-y-6">
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {models.map((m) => (
              <Stat key={m} label={modelName(m)} value={`${pct(s.overall[m])}%`} color={modelColor(m, models)}
                sub={`${s.overall[m].correct} of ${s.overall[m].total} correct`} />
            ))}
            <Stat label="Tasks" value={s.tasks} sub={`${Math.round(s.tasks / 3)} per family, all passing 5 checks`} />
            <Stat label="Replies graded" value={s.replies} sub={`${s.errors} failed requests`} />
          </div>

          <Card title="Accuracy by image family">
            <AccuracyChart models={models} height={320}
              groups={[{ name: "All tasks", results: s.overall }, ...s.by_family.map((f) => ({ name: f.label, results: f.results }))]} />
          </Card>

          <Card title="How difficulty changes accuracy"
            action={<span className="hidden text-xs text-slate-500 sm:inline">Each bar shows how many tasks had that setting on hover</span>}>
            <div className="mb-5 flex flex-wrap items-end gap-4">
              <div className="flex gap-1 rounded-xl bg-slate-100 p-1">
                {["charts", "documents", "diagrams"].map((f) => (
                  <button key={f} onClick={() => { setDialFamily(f); setDial(""); }}
                    className={cx("rounded-lg px-3 py-1.5 text-sm font-medium transition",
                      dialFamily === f ? "bg-white text-slate-900 shadow-sm" : "text-slate-600 hover:text-slate-900")}>
                    {FAMILY_LABEL[f]}
                  </button>
                ))}
              </div>
              <div className="w-56">
                <Select id="dial" label="Difficulty dial" value={current?.factor ?? ""} onChange={setDial}>
                  {dials.map((d) => <option key={d.factor} value={d.factor}>{dialLabel(d.factor)}</option>)}
                </Select>
              </div>
            </div>
            {current && (
              <AccuracyChart models={models} height={300}
                groups={current.bands.map((b) => ({ name: b.band, results: b.results }))} />
            )}
            <p className="mt-3 text-xs text-slate-500">
              Some groups are small (for example, only 10 log-scale charts), so read exact percentages in small groups
              as estimates. The dials are drawn at random per task, so a row mixes question types.
            </p>
          </Card>

          <Card title="Accuracy by question type">
            <div className="overflow-x-auto">
              <table className="min-w-full text-sm">
                <thead>
                  <tr className="border-b border-slate-200 text-left text-xs uppercase tracking-wide text-slate-500">
                    <th className="py-2 pr-4 font-medium">Question type</th>
                    <th className="py-2 pr-4 font-medium">Family</th>
                    {models.map((m) => <th key={m} className="py-2 pr-4 font-medium">{modelName(m)}</th>)}
                  </tr>
                </thead>
                <tbody>
                  {[...s.by_kind]
                    .sort((a, b) => a.family.localeCompare(b.family) || a.kind.localeCompare(b.kind))
                    .map((k) => (
                      <tr key={k.kind} className="border-b border-slate-100 last:border-0">
                        <td className="py-2.5 pr-4 font-medium text-slate-800">{kindLabel(k.kind)}</td>
                        <td className="py-2.5 pr-4 text-slate-500">{FAMILY_LABEL[k.family]}</td>
                        {models.map((m) => {
                          const t = k.results[m];
                          const p = pct(t);
                          return (
                            <td key={m} className="py-2.5 pr-4">
                              <Badge tone={scoreTone(p)}>{p}%</Badge>
                              <span className="ml-2 text-xs text-slate-400">{t?.correct}/{t?.total}</span>
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                </tbody>
              </table>
            </div>
          </Card>
        </div>
      )}
    </>
  );
}
