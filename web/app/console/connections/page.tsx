"use client";

import { type FormEvent, useState } from "react";
import { useCan } from "@/components/ConsoleContext";
import { Empty, Field, Input } from "@/components/form";
import { Alert, Badge, Button, Card, PageHeader, Skeleton, Spinner } from "@/components/ui";
import { type Connection, capi, useLoad, when } from "@/lib/console";

const BLANK = { name: "", endpoint: "", model: "", api_key: "", input_price: "", output_price: "" };

export default function ConnectionsPage() {
  const { data, error, reload } = useLoad<Connection[]>("/connections");
  const isAdmin = useCan("admin");
  const isMember = useCan("member");
  const [form, setForm] = useState(BLANK);
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState<number | null>(null);

  const set = (k: keyof typeof BLANK) => (e: React.ChangeEvent<HTMLInputElement>) => setForm({ ...form, [k]: e.target.value });

  async function save(e: FormEvent) {
    e.preventDefault();
    setSaving(true);
    setFormError(null);
    try {
      await capi("/connections", {
        body: {
          name: form.name, endpoint: form.endpoint, model: form.model, api_key: form.api_key,
          input_price_per_mtok: form.input_price ? Number(form.input_price) : null,
          output_price_per_mtok: form.output_price ? Number(form.output_price) : null,
        },
      });
      setForm(BLANK);
      await reload();
    } catch (err) {
      setFormError(err instanceof Error ? err.message : String(err));
    } finally {
      setSaving(false);
    }
  }

  async function test(id: number) {
    setTesting(id);
    try {
      await capi(`/connections/${id}/test`, { method: "POST" });
    } catch {
      /* the result is stored on the connection either way */
    } finally {
      setTesting(null);
      await reload();
    }
  }

  async function archive(c: Connection) {
    if (!confirm(`Remove "${c.name}"? Past runs keep their results.`)) return;
    await capi(`/connections/${c.id}`, { method: "DELETE" });
    await reload();
  }

  return (
    <>
      <PageHeader eyebrow="Console" title="Model connections">
        Any vision model behind an OpenAI-compatible endpoint. Keys are encrypted on the server and never shown again;
        only their last four characters are.
      </PageHeader>

      <div className={isAdmin ? "grid gap-6 lg:grid-cols-[1fr_380px]" : ""}>
        <Card title="Connections">
          {error && <Alert>{error}</Alert>}
          {!data ? <Skeleton className="h-32" /> : data.length === 0 ? (
            <Empty>No connections yet. Add one to start a run.</Empty>
          ) : (
            <ul className="divide-y divide-slate-100">
              {data.map((c) => (
                <li key={c.id} className="flex flex-col gap-3 py-4 first:pt-0 last:pb-0 sm:flex-row sm:items-start sm:justify-between">
                  <div className="min-w-0">
                    <p className="font-medium text-slate-900">{c.name}</p>
                    <p className="truncate text-sm text-slate-600">{c.model} · <span className="text-slate-500">{c.endpoint}</span></p>
                    <p className="mt-1 text-xs text-slate-500">
                      Key {c.key_hint}
                      {c.input_price_per_mtok !== null && ` · $${c.input_price_per_mtok} / $${c.output_price_per_mtok} per million tokens in / out`}
                    </p>
                    {c.last_test_ok !== null && (
                      <p className="mt-2 flex flex-wrap items-center gap-2 text-xs text-slate-600">
                        <Badge tone={c.last_test_ok ? "good" : "bad"}>{c.last_test_ok ? "Works" : "Failed"}</Badge>
                        <span className="break-all">{c.last_test_detail}</span>
                        <span className="text-slate-400">{when(c.last_tested_at)}</span>
                      </p>
                    )}
                  </div>
                  <div className="flex shrink-0 gap-2">
                    {isMember && (
                      <Button variant="secondary" onClick={() => test(c.id)} disabled={testing !== null}>
                        {testing === c.id && <Spinner />} Test
                      </Button>
                    )}
                    {isAdmin && <Button variant="ghost" onClick={() => archive(c)}>Remove</Button>}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Card>

        {isAdmin && <Card title="Add a connection">
          <form onSubmit={save} className="space-y-4">
            <Field label="Name"><Input value={form.name} onChange={set("name")} placeholder="Production model" required /></Field>
            <Field label="Endpoint" hint="The base URL; /v1 is added if missing.">
              <Input value={form.endpoint} onChange={set("endpoint")} placeholder="https://gateway.example.com/v1" required />
            </Field>
            <Field label="Model"><Input value={form.model} onChange={set("model")} placeholder="model-id" required /></Field>
            <Field label="API key">
              <Input type="password" autoComplete="off" value={form.api_key} onChange={set("api_key")} required />
            </Field>
            <div className="grid grid-cols-2 gap-3">
              <Field label="Input $ / M tokens">
                <Input type="number" min="0" step="any" value={form.input_price} onChange={set("input_price")} placeholder="optional" />
              </Field>
              <Field label="Output $ / M tokens">
                <Input type="number" min="0" step="any" value={form.output_price} onChange={set("output_price")} placeholder="optional" />
              </Field>
            </div>
            {formError && <Alert>{formError}</Alert>}
            <Button type="submit" disabled={saving} className="w-full">{saving && <Spinner />} Save connection</Button>
          </form>
        </Card>}
      </div>
    </>
  );
}
