"use client";

import { type FormEvent, useEffect, useState } from "react";
import { useCan } from "@/components/ConsoleContext";
import { Check, Empty, Field, Input } from "@/components/form";
import { Alert, Badge, Button, Card, PageHeader, Select, Skeleton, Spinner } from "@/components/ui";
import { FAMILY_LABEL, api, kindLabel, levelLabel, type Meta } from "@/lib/api";
import { type Page, type SetTask, type TaskSet, capi, useLoad, when } from "@/lib/console";

export default function TaskSetsPage() {
  const [polling, setPolling] = useState(false);
  const { data, error, reload } = useLoad<TaskSet[]>("/task-sets", polling);
  const [open, setOpen] = useState<number | null>(null);
  const isMember = useCan("member");

  useEffect(() => setPolling(!!data?.some((s) => s.status === "building")), [data]);

  return (
    <>
      <PageHeader eyebrow="Console" title="Task sets">
        A fixed list of generated tasks. Every task is checked five ways before it is kept; a task that fails any check
        is never shown to a model. Runs on the same set are directly comparable.
      </PageHeader>
      <div className={isMember ? "grid gap-6 lg:grid-cols-[1fr_380px]" : ""}>
        <Card title="Task sets">
          {error && <Alert>{error}</Alert>}
          {!data ? <Skeleton className="h-32" /> : data.length === 0 ? <Empty>No task sets yet.</Empty> : (
            <ul className="divide-y divide-slate-100">
              {data.map((s) => (
                <li key={s.id} className="py-4 first:pt-0 last:pb-0">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <p className="font-medium text-slate-900">{s.name}</p>
                      <p className="text-sm text-slate-600">
                        {s.sweep ? `Sweep: ${s.sweep_label ?? s.sweep} · ${s.per_family} base tasks`
                          : `${s.families.map((f) => FAMILY_LABEL[f] ?? f).join(", ")} · ${s.per_family} per family`}
                        {s.kinds.length > 0 && ` · ${s.kinds.length} question types`}
                      </p>
                      <p className="mt-1 text-xs text-slate-500">
                        {s.sweep && <Badge tone="brand" className="mr-1.5">Sweep</Badge>}
                        {s.profile === "hard" && <Badge tone="accent" className="mr-1.5">Hard</Badge>}
                        Seed {s.set_seed} · generator {s.generator} · {when(s.created_at)}
                        {s.status === "ready" && ` · ${s.checked} checked, ${s.rejected} rejected`}
                      </p>
                      {s.error && <p className="mt-1 text-xs text-rose-700">{s.error}</p>}
                    </div>
                    <div className="flex items-center gap-2">
                      {s.status === "building" ? <Badge tone="brand"><Spinner className="h-3 w-3" /> Building</Badge>
                        : s.status === "ready" ? <Badge tone="good">{s.tasks} tasks</Badge> : <Badge tone="bad">Failed</Badge>}
                      {s.status === "ready" && (
                        <Button variant="ghost" onClick={() => setOpen(open === s.id ? null : s.id)}>
                          {open === s.id ? "Hide" : "View"}
                        </Button>
                      )}
                    </div>
                  </div>
                  {open === s.id && <Tasks setId={s.id} />}
                </li>
              ))}
            </ul>
          )}
        </Card>
        {isMember && <NewSet onCreated={() => void reload()} />}
      </div>
    </>
  );
}

function Tasks({ setId }: { setId: number }) {
  const [offset, setOffset] = useState(0);
  const { data } = useLoad<Page<SetTask>>(`/task-sets/${setId}/tasks?offset=${offset}&limit=12`);
  if (!data) return <Skeleton className="mt-4 h-40" />;
  return (
    <div className="mt-4">
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
        {data.items.map((t) => (
          <figure key={t.task_id} className="overflow-hidden rounded-lg ring-1 ring-slate-200">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={t.image_url} alt={t.task_id} loading="lazy" className="aspect-[4/3] w-full bg-white object-contain" />
            <figcaption className="border-t border-slate-100 px-2 py-1.5 text-xs">
              <span className="font-medium text-slate-800">{t.task_id}</span>
              <span className="block truncate text-slate-500">{kindLabel(t.kind)}</span>
            </figcaption>
          </figure>
        ))}
      </div>
      <div className="mt-3 flex items-center justify-between text-xs text-slate-500">
        <span>{offset + 1}–{Math.min(offset + data.items.length, data.total)} of {data.total}</span>
        <div className="flex gap-2">
          <Button variant="secondary" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - 12))}>Previous</Button>
          <Button variant="secondary" disabled={offset + 12 >= data.total} onClick={() => setOffset(offset + 12)}>Next</Button>
        </div>
      </div>
    </div>
  );
}

function NewSet({ onCreated }: { onCreated: () => void }) {
  const [meta, setMeta] = useState<Meta | null>(null);
  const [name, setName] = useState("");
  const [families, setFamilies] = useState<string[]>(["charts", "documents", "diagrams", "tables"]);
  const [kinds, setKinds] = useState<string[]>([]);
  const [perFamily, setPerFamily] = useState("50");
  const [seed, setSeed] = useState("");
  const [profile, setProfile] = useState("standard");
  const [sweepId, setSweepId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api<Meta>("/api/meta").then(setMeta).catch(() => setMeta(null));
  }, []);

  const toggle = (list: string[], v: string, on: boolean) => (on ? [...list, v] : list.filter((x) => x !== v));
  const sweep = meta?.sweeps.find((w) => w.id === sweepId) ?? null;
  const chosenFamilies = sweep ? [sweep.family] : families;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await capi("/task-sets", {
        body: { name, families: chosenFamilies, kinds, per_family: Number(perFamily),
          set_seed: seed === "" ? null : Number(seed), profile, sweep: sweep?.id ?? null },
      });
      setName("");
      onCreated();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card title="New task set">
      <form onSubmit={submit} className="space-y-4">
        <Field label="Name"><Input value={name} onChange={(e) => setName(e.target.value)} placeholder="Q1 benchmark" required /></Field>
        <Select id="set-kind" label="Kind of set" value={sweepId} onChange={(v) => { setSweepId(v); setKinds([]); }}>
          <option value="">Mixed: every dial drawn at random</option>
          {(meta?.sweeps ?? []).map((w) => <option key={w.id} value={w.id}>Sweep: {w.label}</option>)}
        </Select>
        {sweep && (
          <p className="-mt-2 rounded-lg bg-slate-50 px-3 py-2 text-xs text-slate-600 ring-1 ring-inset ring-slate-200">
            Each base task is drawn at every level: {sweep.values.map((v) => levelLabel(v, sweep.unit)).join(", ")}.{" "}
            {sweep.paired
              ? "Only this setting changes between levels: the same content and question, so accuracy compares level by level on identical tasks."
              : "This setting changes the content itself, so the tasks at each level share a seed but not their data."}
          </p>
        )}
        <div className={sweep ? "hidden" : ""}>
          <span className="mb-1.5 block text-xs font-medium text-slate-600">Image families</span>
          <div className="space-y-2">
            {(meta?.families ?? []).map((f) => (
              <Check key={f.id} label={f.label} sub={f.blurb} checked={families.includes(f.id)}
                onChange={(on) => setFamilies(toggle(families, f.id, on))} />
            ))}
          </div>
        </div>
        <details className="rounded-lg ring-1 ring-slate-200">
          <summary className="cursor-pointer px-3 py-2 text-sm text-slate-700">
            Question types <span className="text-slate-500">({kinds.length ? `${kinds.length} chosen` : "all"})</span>
          </summary>
          <div className="max-h-64 space-y-1 overflow-y-auto px-3 pb-3">
            {(meta?.families ?? []).filter((f) => chosenFamilies.includes(f.id)).flatMap((f) => f.kinds).map((k) => (
              <label key={k} className="flex items-center gap-2 text-sm text-slate-700">
                <input type="checkbox" checked={kinds.includes(k)} onChange={(e) => setKinds(toggle(kinds, k, e.target.checked))} />
                {kindLabel(k)}
              </label>
            ))}
          </div>
        </details>
        <Select id="set-profile" label="Difficulty" value={profile} onChange={setProfile}>
          <option value="standard">Standard: the submitted set&apos;s rules</option>
          <option value="hard">Hard: longer charts and invoices, tilt, noise, crowded scenes</option>
        </Select>
        <div className="grid grid-cols-2 gap-3">
          <Field label={sweep ? `Base tasks (× ${sweep.values.length} levels)` : "Tasks per family"}>
            <Input type="number" min="1" max="500" value={perFamily} onChange={(e) => setPerFamily(e.target.value)} required />
          </Field>
          <Field label="Set seed" hint="Blank: random">
            <Input type="number" min="0" value={seed} onChange={(e) => setSeed(e.target.value)} placeholder="random" />
          </Field>
        </div>
        {error && <Alert>{error}</Alert>}
        <Button type="submit" disabled={busy || chosenFamilies.length === 0} className="w-full">
          {busy && <Spinner />} Build task set
        </Button>
      </form>
    </Card>
  );
}
