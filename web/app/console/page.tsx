"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useEffect, useState } from "react";
import { useCan } from "@/components/ConsoleContext";
import { Check, Empty, Field, Input } from "@/components/form";
import { Alert, Badge, Button, Card, PageHeader, Select, Skeleton, Spinner } from "@/components/ui";
import {
  type Connection, type Estimate, type Run, RUN_STATUS, type TaskSet, capi, isActive, num, useLoad, when,
} from "@/lib/console";

export default function RunsPage() {
  const [polling, setPolling] = useState(false);
  const { data, error } = useLoad<Run[]>("/runs", polling);
  useEffect(() => setPolling(!!data?.some((r) => isActive(r.status))), [data]);
  const isMember = useCan("member");

  return (
    <>
      <PageHeader eyebrow="Console" title="Evaluation runs">
        Every task of a set asked of every chosen model, graded by code. Runs carry on after a restart, can be cancelled,
        and stop at a token budget if you set one.
      </PageHeader>
      <div className={isMember ? "grid gap-6 lg:grid-cols-[1fr_380px]" : ""}>
        <Card title="Runs">
          {error && <Alert>{error}</Alert>}
          {!data ? <Skeleton className="h-32" /> : data.length === 0 ? <Empty>No runs yet.</Empty> : (
            <div className="-mx-5 -my-5 overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="bg-slate-50 text-left text-xs text-slate-500">
                  <tr>
                    <th className="px-5 py-2.5 font-medium">Run</th>
                    <th className="px-3 py-2.5 font-medium">Status</th>
                    <th className="px-3 py-2.5 font-medium">Progress</th>
                    <th className="px-3 py-2.5 text-right font-medium">Accuracy</th>
                    <th className="px-5 py-2.5 font-medium">Started</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {data.map((r) => (
                    <tr key={r.id} className="hover:bg-slate-50">
                      <td className="px-5 py-3">
                        <Link href={`/console/runs/${r.id}`} className="font-medium text-brand hover:underline">{r.name}</Link>
                        <p className="text-xs text-slate-500">{r.connections.map((c) => c.name).join(" vs ")}</p>
                      </td>
                      <td className="px-3 py-3"><Badge tone={RUN_STATUS[r.status].tone}>{RUN_STATUS[r.status].label}</Badge></td>
                      <td className="px-3 py-3 text-slate-600">{num(r.done)} / {num(r.total)}</td>
                      <td className="px-3 py-3 text-right font-medium">{r.accuracy === null ? "—" : `${Math.round(r.accuracy * 100)}%`}</td>
                      <td className="px-5 py-3 text-slate-500">{when(r.started_at ?? r.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
        {isMember && <NewRun />}
      </div>
    </>
  );
}

function NewRun() {
  const router = useRouter();
  const sets = useLoad<TaskSet[]>("/task-sets").data?.filter((s) => s.status === "ready") ?? [];
  const conns = useLoad<Connection[]>("/connections").data ?? [];
  const [setId, setSetId] = useState("");
  const [chosen, setChosen] = useState<number[]>([]);
  const [name, setName] = useState("");
  const [budget, setBudget] = useState("");
  const [repeats, setRepeats] = useState("1");
  const [temperature, setTemperature] = useState("0");
  const [estimate, setEstimate] = useState<Estimate | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const effectiveSet = setId || (sets[0] ? String(sets[0].id) : "");

  useEffect(() => {
    setEstimate(null);
    if (!effectiveSet || chosen.length === 0) return;
    capi<Estimate>("/runs/estimate", {
      body: { task_set_id: Number(effectiveSet), connection_ids: chosen, repeats: Number(repeats) },
    }).then(setEstimate).catch(() => setEstimate(null));
  }, [effectiveSet, chosen, repeats]);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const run = await capi<Run>("/runs", {
        body: { task_set_id: Number(effectiveSet), connection_ids: chosen, name,
          max_input_tokens: budget ? Number(budget) : null, repeats: Number(repeats),
          temperature: temperature === "default" ? null : Number(temperature) },
      });
      router.push(`/console/runs/${run.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  }

  if (sets.length === 0 || conns.length === 0)
    return (
      <Card title="New run">
        <p className="text-sm text-slate-600">
          A run needs a ready <Link href="/console/task-sets" className="text-brand hover:underline">task set</Link> and at
          least one <Link href="/console/connections" className="text-brand hover:underline">model connection</Link>.
        </p>
      </Card>
    );

  return (
    <Card title="New run">
      <form onSubmit={submit} className="space-y-4">
        <Select id="run-set" label="Task set" value={effectiveSet} onChange={setSetId}>
          {sets.map((s) => <option key={s.id} value={s.id}>{s.name} ({s.tasks} tasks)</option>)}
        </Select>
        <div>
          <span className="mb-1.5 block text-xs font-medium text-slate-600">Models</span>
          <div className="space-y-2">
            {conns.map((c) => (
              <Check key={c.id} label={c.name} sub={c.model} checked={chosen.includes(c.id)}
                onChange={(on) => setChosen(on ? [...chosen, c.id] : chosen.filter((x) => x !== c.id))} />
            ))}
          </div>
        </div>
        <Field label="Name"><Input value={name} onChange={(e) => setName(e.target.value)} placeholder="optional" /></Field>
        <Field label="Input token budget" hint="The run stops when it has used this many input tokens. Blank: no limit.">
          <Input type="number" min="1" value={budget} onChange={(e) => setBudget(e.target.value)} placeholder="no limit" />
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Select id="run-repeats" label="Asks per task" value={repeats} onChange={setRepeats}>
            {[1, 2, 3, 4, 5].map((n) => <option key={n} value={n}>{n === 1 ? "1 (once)" : `${n} times`}</option>)}
          </Select>
          <Select id="run-temperature" label="Temperature" value={temperature} onChange={setTemperature}>
            <option value="0">0 (most repeatable)</option>
            <option value="0.7">0.7</option>
            <option value="1">1</option>
            <option value="default">Provider default</option>
          </Select>
        </div>
        <p className="-mt-2 text-xs text-slate-500">
          Asking each task several times shows how consistent a model is. With temperature 0 most models give the
          same answer every time; use a higher temperature or the provider default to see how much answers vary.
        </p>
        {estimate && (
          <div className="rounded-lg bg-slate-50 px-3 py-2.5 text-xs text-slate-600 ring-1 ring-inset ring-slate-200">
            About <b>{num(estimate.requests)}</b> requests, {num(estimate.input_tokens)} input and{" "}
            {num(estimate.output_tokens)} output tokens
            {estimate.cost !== null ? <>, about <b>${estimate.cost.toFixed(2)}</b>.</> : ". Add prices to the connections to see the cost."}
          </div>
        )}
        {error && <Alert>{error}</Alert>}
        <Button type="submit" disabled={busy || chosen.length === 0} className="w-full">{busy && <Spinner />} Start run</Button>
      </form>
    </Card>
  );
}
