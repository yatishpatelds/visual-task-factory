"use client";

import { type FormEvent, useState } from "react";
import { ShowOnce } from "@/components/CopyLink";
import { Check, Empty, Field, Input } from "@/components/form";
import { Alert, Badge, Button, Card, PageHeader, Select, Skeleton, Spinner } from "@/components/ui";
import { type Delivery, type Webhook, capi, useLoad, when } from "@/lib/console";

type EventInfo = { id: string; description: string };

export default function WebhooksPage() {
  const { data, error, reload } = useLoad<Webhook[]>("/webhooks", true, 15000);
  const [secret, setSecret] = useState<{ name: string; value: string } | null>(null);
  const [note, setNote] = useState<{ tone: "info" | "warn"; text: string } | null>(null);
  const [open, setOpen] = useState<number | null>(null);

  async function act(h: Webhook, path: string, method: "POST" | "PATCH" | "DELETE" = "POST", body?: unknown) {
    setNote(null);
    try {
      const out = await capi<Record<string, unknown> | null>(`/webhooks/${h.id}${path}`, { method, body });
      if (path === "/test" && out) {
        setNote(out.ok ? { tone: "info", text: `"${h.name}" answered ${out.response_code}: the test was delivered.` }
          : { tone: "warn", text: `"${h.name}" did not accept the test: ${out.error}` });
      }
      if (path === "/rotate-secret" && out?.secret) setSecret({ name: h.name, value: String(out.secret) });
      await reload();
    } catch (err) {
      setNote({ tone: "warn", text: err instanceof Error ? err.message : String(err) });
    }
  }

  return (
    <>
      <PageHeader eyebrow="Console" title="Webhooks">
        Send events to your own systems or a chat channel: when a run finishes, when a scheduled run fails its checks,
        and when a task set is built. Each request is signed with the webhook&apos;s secret.
      </PageHeader>
      {secret && (
        <div className="mb-6">
          <ShowOnce label={`Signing secret for "${secret.name}"`} value={secret.value}
            note="Copy it now: it is not shown again. Check X-VTF-Signature with it (see below)." />
        </div>
      )}
      {note && <div className="mb-6"><Alert tone={note.tone}>{note.text}</Alert></div>}
      <div className="grid gap-6 lg:grid-cols-[1fr_380px]">
        <div className="space-y-6">
          <Card title="Webhooks">
            {error && <Alert>{error}</Alert>}
            {!data ? <Skeleton className="h-24" /> : data.length === 0 ? <Empty>No webhooks yet.</Empty> : (
              <ul className="divide-y divide-slate-100">
                {data.map((h) => (
                  <li key={h.id} className="py-4 first:pt-0 last:pb-0">
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div className="min-w-0">
                        <p className="font-medium text-slate-900">
                          {h.name} {h.format === "slack" && <Badge>Slack</Badge>} {!h.enabled && <Badge tone="neutral">Paused</Badge>}
                        </p>
                        <p className="truncate font-mono text-xs text-slate-600">{h.url_hint}</p>
                        <p className="mt-1 text-xs text-slate-500">
                          {h.events.join(", ")} · last delivery {when(h.last_delivery_at)}
                          {h.last_status && <> <Badge tone={h.last_status === "delivered" ? "good" : "bad"}>{h.last_status}</Badge></>}
                        </p>
                        {h.last_status === "failed" && h.last_error && <p className="mt-1 text-xs text-rose-700">{h.last_error}</p>}
                      </div>
                      <div className="flex flex-wrap gap-2">
                        <Button variant="secondary" onClick={() => void act(h, "/test")}>Send test</Button>
                        <Button variant="ghost" onClick={() => setOpen(open === h.id ? null : h.id)}>{open === h.id ? "Hide" : "Deliveries"}</Button>
                        <Button variant="ghost" onClick={() => void act(h, "", "PATCH", { enabled: !h.enabled })}>{h.enabled ? "Pause" : "Resume"}</Button>
                        <Button variant="ghost" onClick={() => {
                          if (confirm(`New secret for "${h.name}"? The old one stops working at once.`)) void act(h, "/rotate-secret");
                        }}>New secret</Button>
                        <Button variant="ghost" onClick={() => {
                          if (confirm(`Remove the webhook "${h.name}"?`)) void act(h, "", "DELETE");
                        }}>Remove</Button>
                      </div>
                    </div>
                    {open === h.id && <Deliveries hook={h} />}
                  </li>
                ))}
              </ul>
            )}
          </Card>
          <Card title="Checking the signature">
            <p className="mb-3 text-sm text-slate-600">
              Each request carries <code>X-VTF-Timestamp</code> and <code>X-VTF-Signature</code>: the HMAC-SHA256 of the
              timestamp, a dot and the raw body, with the webhook&apos;s secret. Refuse requests whose signature does not match
              or whose timestamp is more than 5 minutes old. <code>X-VTF-Delivery</code> stays the same on retries, so it
              can be used to ignore repeats.
            </p>
            <pre className="overflow-x-auto rounded-lg bg-slate-900 p-3 text-xs text-slate-100">{`import hashlib, hmac, time

def verified(secret: str, headers, body: bytes) -> bool:
    ts = headers["X-VTF-Timestamp"]
    mac = hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256)
    return (abs(time.time() - int(ts)) < 300 and
            hmac.compare_digest("sha256=" + mac.hexdigest(), headers["X-VTF-Signature"]))`}</pre>
          </Card>
        </div>
        <NewWebhook onCreated={async (h) => { setSecret({ name: h.name, value: h.secret ?? "" }); await reload(); }} />
      </div>
    </>
  );
}

function Deliveries({ hook }: { hook: Webhook }) {
  const { data, reload } = useLoad<Delivery[]>(`/webhooks/${hook.id}/deliveries`, true, 10000);
  if (!data) return <Skeleton className="mt-3 h-16" />;
  if (data.length === 0) return <p className="mt-3 text-xs text-slate-500">No deliveries yet.</p>;
  return (
    <table className="mt-3 w-full text-xs">
      <thead className="text-left text-slate-500">
        <tr><th className="py-1 font-medium">Event</th><th className="py-1 font-medium">When</th><th className="py-1 font-medium">Result</th><th /></tr>
      </thead>
      <tbody className="divide-y divide-slate-100">
        {data.map((d) => (
          <tr key={d.id}>
            <td className="py-1.5 font-mono">{d.event}</td>
            <td className="py-1.5">{when(d.created_at)}</td>
            <td className="py-1.5">
              <Badge tone={d.status === "delivered" ? "good" : d.status === "failed" ? "bad" : "warn"}>{d.status}</Badge>{" "}
              {d.response_code && <span className="text-slate-500">HTTP {d.response_code}</span>}
              {d.status === "pending" && d.attempts > 0 && <span className="text-slate-500"> · retry {when(d.next_attempt_at)}</span>}
              {d.error && d.status !== "delivered" && <span className="block text-rose-700">{d.error}</span>}
            </td>
            <td className="py-1.5 text-right">
              {d.status === "failed" && (
                <Button variant="ghost" onClick={async () => {
                  await capi(`/webhooks/${hook.id}/deliveries/${d.id}/retry`, { method: "POST" });
                  await reload();
                }}>Retry</Button>
              )}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function NewWebhook({ onCreated }: { onCreated: (h: Webhook) => Promise<void> }) {
  const events = useLoad<EventInfo[]>("/webhooks/events").data ?? [];
  const [name, setName] = useState("");
  const [url, setUrl] = useState("");
  const [chosen, setChosen] = useState<string[]>(["run.finished", "run.checks_failed"]);
  const [format, setFormat] = useState("json");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const h = await capi<Webhook>("/webhooks", { body: { name, url, events: chosen, format } });
      setName("");
      setUrl("");
      await onCreated(h);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card title="New webhook">
      <form onSubmit={submit} className="space-y-4">
        <Field label="Name"><Input value={name} onChange={(e) => setName(e.target.value)} placeholder="Team channel" required /></Field>
        <Field label="Address" hint="https:// only. Shown afterwards without its path, which may be a secret.">
          <Input type="url" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://hooks.example.com/vtf" required />
        </Field>
        <Select id="wh-format" label="Format" value={format} onChange={setFormat}>
          <option value="json">JSON: the full event, signed</option>
          <option value="slack">Slack: a one-line message (incoming webhook)</option>
        </Select>
        <div>
          <span className="mb-1.5 block text-xs font-medium text-slate-600">Events</span>
          <div className="space-y-2">
            {events.map((ev) => (
              <Check key={ev.id} label={ev.id} sub={ev.description} checked={chosen.includes(ev.id)}
                onChange={(on) => setChosen(on ? [...chosen, ev.id] : chosen.filter((x) => x !== ev.id))} />
            ))}
          </div>
        </div>
        {error && <Alert>{error}</Alert>}
        <Button type="submit" disabled={busy || chosen.length === 0} className="w-full">{busy && <Spinner />} Add webhook</Button>
      </form>
    </Card>
  );
}
