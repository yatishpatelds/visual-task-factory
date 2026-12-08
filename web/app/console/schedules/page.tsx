"use client";

import Link from "next/link";
import { type FormEvent, useState } from "react";
import { useCan } from "@/components/ConsoleContext";
import { Check, Empty, Field, Input } from "@/components/form";
import { Alert, Badge, Button, Card, PageHeader, Select, Skeleton, Spinner } from "@/components/ui";
import { type Connection, RUN_STATUS, type Schedule, type TaskSet, capi, useLoad, when } from "@/lib/console";

const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

export default function SchedulesPage() {
  const isMember = useCan("member");
  const { data, error, reload } = useLoad<Schedule[]>("/schedules", true, 15000);
  const [actionError, setActionError] = useState<string | null>(null);

  async function act(path: string, method: "POST" | "PATCH" | "DELETE", body?: unknown) {
    setActionError(null);
    try {
      await capi(path, { method, body });
      await reload();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : String(err));
    }
  }

  return (
    <>
      <PageHeader eyebrow="Console" title="Schedules">
        Run a task set on your models at fixed times, and check each run: a minimum accuracy, and the largest drop
        allowed from the schedule&apos;s previous run. Times are in UTC. Add a{" "}
        <Link href="/console/webhooks" className="text-brand hover:underline">webhook</Link> to hear about results.
      </PageHeader>
      <div className={isMember ? "grid gap-6 lg:grid-cols-[1fr_380px]" : ""}>
        <Card title="Schedules">
          {(error || actionError) && <div className="mb-3"><Alert>{error ?? actionError}</Alert></div>}
          {!data ? <Skeleton className="h-32" /> : data.length === 0 ? <Empty>No schedules yet.</Empty> : (
            <ul className="divide-y divide-slate-100">
              {data.map((sc) => {
                const last = sc.last_run;
                return (
                  <li key={sc.id} className="py-4 first:pt-0 last:pb-0">
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div className="min-w-0">
                        <p className="font-medium text-slate-900">
                          {sc.name} {!sc.enabled && <Badge tone="neutral">Paused</Badge>}
                        </p>
                        <p className="text-sm text-slate-600">
                          {sc.when} · {sc.task_set.name ?? `task set #${sc.task_set.id}`} ·{" "}
                          {sc.connections.map((c) => c.name).join(", ")}
                          {sc.repeats > 1 && ` · ${sc.repeats} asks`}
                        </p>
                        <p className="mt-1 text-xs text-slate-500">
                          {sc.enabled && <>Next {when(sc.next_run_at)} · </>}
                          {sc.min_accuracy !== null && <>at least {Math.round(sc.min_accuracy * 100)}% · </>}
                          {sc.max_drop !== null && <>drop of at most {+(sc.max_drop * 100).toFixed(1)} pts · </>}
                          {last ? (
                            <>
                              last:{" "}
                              <Link href={`/console/runs/${last.id}`} className="text-brand hover:underline">run #{last.id}</Link>{" "}
                              {RUN_STATUS[last.status].label.toLowerCase()}
                              {last.accuracy !== null && `, ${Math.round(last.accuracy * 100)}%`}
                              {last.checks && (
                                <> <Badge tone={last.checks.passed ? "good" : "bad"}>{last.checks.passed ? "checks passed" : "checks failed"}</Badge></>
                              )}
                            </>
                          ) : "no run yet"}
                        </p>
                        {sc.last_error && <p className="mt-1 text-xs text-amber-700">Last start skipped: {sc.last_error}</p>}
                      </div>
                      {isMember && (
                        <div className="flex flex-wrap gap-2">
                          <Button variant="secondary" onClick={() => void act(`/schedules/${sc.id}/run-now`, "POST")}>Run now</Button>
                          <Button variant="ghost" onClick={() => void act(`/schedules/${sc.id}`, "PATCH", { enabled: !sc.enabled })}>
                            {sc.enabled ? "Pause" : "Resume"}
                          </Button>
                          <Button variant="ghost" onClick={() => {
                            if (confirm(`Remove the schedule "${sc.name}"? Its runs are kept.`)) void act(`/schedules/${sc.id}`, "DELETE");
                          }}>Remove</Button>
                        </div>
                      )}
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </Card>
        {isMember && <NewSchedule onCreated={reload} />}
      </div>
    </>
  );
}

function NewSchedule({ onCreated }: { onCreated: () => Promise<void> }) {
  const sets = useLoad<TaskSet[]>("/task-sets").data?.filter((s) => s.status === "ready") ?? [];
  const conns = useLoad<Connection[]>("/connections").data ?? [];
  const [name, setName] = useState("");
  const [setId, setSetId] = useState("");
  const [chosen, setChosen] = useState<number[]>([]);
  const [every, setEvery] = useState("day");
  const [weekday, setWeekday] = useState("0");
  const [time, setTime] = useState("03:00");
  const [repeats, setRepeats] = useState("1");
  const [minAccuracy, setMinAccuracy] = useState("");
  const [maxDrop, setMaxDrop] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const effectiveSet = setId || (sets[0] ? String(sets[0].id) : "");

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    const [hour, minute] = time.split(":").map(Number);
    try {
      await capi("/schedules", {
        body: {
          name, task_set_id: Number(effectiveSet), connection_ids: chosen, every, hour, minute,
          weekday: Number(weekday), repeats: Number(repeats),
          min_accuracy: minAccuracy === "" ? null : Number(minAccuracy) / 100,
          max_drop: maxDrop === "" ? null : Number(maxDrop) / 100,
        },
      });
      setName("");
      await onCreated();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  if (sets.length === 0 || conns.length === 0)
    return (
      <Card title="New schedule">
        <p className="text-sm text-slate-600">A schedule needs a ready task set and at least one model connection.</p>
      </Card>
    );

  return (
    <Card title="New schedule">
      <form onSubmit={submit} className="space-y-4">
        <Field label="Name"><Input value={name} onChange={(e) => setName(e.target.value)} placeholder="Nightly check" required /></Field>
        <Select id="sc-set" label="Task set" value={effectiveSet} onChange={setSetId}>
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
        <div className="grid grid-cols-2 gap-3">
          <Select id="sc-every" label="How often" value={every} onChange={setEvery}>
            <option value="hour">Every hour</option>
            <option value="day">Every day</option>
            <option value="week">Every week</option>
          </Select>
          {every === "week" ? (
            <Select id="sc-weekday" label="Day" value={weekday} onChange={setWeekday}>
              {WEEKDAYS.map((d, i) => <option key={d} value={i}>{d}</option>)}
            </Select>
          ) : <div />}
        </div>
        <div className="grid grid-cols-2 gap-3">
          <Field label={every === "hour" ? "Minute past the hour" : "Time (UTC)"}>
            <Input type="time" value={time} onChange={(e) => setTime(e.target.value)} required />
          </Field>
          <Select id="sc-repeats" label="Asks per task" value={repeats} onChange={setRepeats}>
            {[1, 2, 3, 4, 5].map((n) => <option key={n} value={n}>{n}</option>)}
          </Select>
        </div>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Minimum accuracy %" hint="Blank: no minimum">
            <Input type="number" min="0" max="100" step="0.1" value={minAccuracy} onChange={(e) => setMinAccuracy(e.target.value)} placeholder="e.g. 90" />
          </Field>
          <Field label="Largest drop (pts)" hint="From the previous run">
            <Input type="number" min="0" max="100" step="0.1" value={maxDrop} onChange={(e) => setMaxDrop(e.target.value)} placeholder="e.g. 3" />
          </Field>
        </div>
        {error && <Alert>{error}</Alert>}
        <Button type="submit" disabled={busy || chosen.length === 0} className="w-full">{busy && <Spinner />} Create schedule</Button>
      </form>
    </Card>
  );
}
