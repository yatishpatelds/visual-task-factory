"use client";

import { type FormEvent, useState } from "react";
import { useCan } from "@/components/ConsoleContext";
import { ShowOnce } from "@/components/CopyLink";
import { Empty, Field, Input } from "@/components/form";
import { Alert, Badge, Button, Card, PageHeader, Select, Skeleton, Spinner } from "@/components/ui";
import { type ApiTokenRow, ROLES, ROLE_LABEL, type Role, capi, useLoad, when } from "@/lib/console";

export default function ApiTokensPage() {
  const isOwner = useCan("owner");
  const { data, error, reload } = useLoad<ApiTokenRow[]>("/org/api-tokens");
  const [created, setCreated] = useState<ApiTokenRow | null>(null);
  const [name, setName] = useState("");
  const [role, setRole] = useState<Role>("member");
  const [formError, setFormError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const grantable = ROLES.filter((r) => isOwner || r === "viewer" || r === "member");

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setFormError(null);
    try {
      setCreated(await capi<ApiTokenRow>("/org/api-tokens", { body: { name, role } }));
      setName("");
      await reload();
    } catch (err) {
      setFormError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  async function revoke(t: ApiTokenRow) {
    if (!confirm(`Revoke "${t.name}"? Scripts using it stop working at once.`)) return;
    try {
      await capi(`/org/api-tokens/${t.id}`, { method: "DELETE" });
      await reload();
    } catch (err) {
      setFormError(err instanceof Error ? err.message : String(err));
    }
  }

  return (
    <>
      <PageHeader eyebrow="Console" title="API tokens">
        For scripts and CI: send <code className="rounded bg-slate-100 px-1 text-sm">Authorization: Bearer vtf_…</code> to
        any <code className="rounded bg-slate-100 px-1 text-sm">/api/v1</code> route (API reference at{" "}
        <a href="/api/docs" className="text-brand hover:underline">/api/docs</a>). A token acts in this organisation with its role.
      </PageHeader>
      {created?.token && (
        <div className="mb-6">
          <ShowOnce label={`Token "${created.name}"`} value={created.token}
            note="Copy it now: only its first characters are kept for display. Store it as a secret in your CI." />
        </div>
      )}
      <div className="grid gap-6 lg:grid-cols-[1fr_380px]">
        <Card title="Active tokens">
          {error && <Alert>{error}</Alert>}
          {!data ? <Skeleton className="h-24" /> : data.length === 0 ? <Empty>No tokens.</Empty> : (
            <ul className="divide-y divide-slate-100">
              {data.map((t) => (
                <li key={t.id} className="flex items-center justify-between gap-3 py-3 first:pt-0 last:pb-0">
                  <div>
                    <p className="font-medium text-slate-900">{t.name} <Badge>{ROLE_LABEL[t.role]}</Badge></p>
                    <p className="text-xs text-slate-500">
                      <span className="font-mono">{t.prefix}…</span> · created {when(t.created_at)} · last used {when(t.last_used_at)}
                    </p>
                  </div>
                  {(isOwner || t.role === "viewer" || t.role === "member") && (
                    <Button variant="ghost" onClick={() => void revoke(t)}>Revoke</Button>
                  )}
                </li>
              ))}
            </ul>
          )}
        </Card>
        <Card title="New token">
          <form onSubmit={submit} className="space-y-4">
            <Field label="Name"><Input value={name} onChange={(e) => setName(e.target.value)} placeholder="Nightly CI" required /></Field>
            <Select id="token-role" label="Role" value={role} onChange={(v) => setRole(v as Role)}>
              {grantable.map((r) => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}
            </Select>
            {formError && <Alert>{formError}</Alert>}
            <Button type="submit" disabled={busy} className="w-full">{busy && <Spinner />} Create token</Button>
          </form>
        </Card>
      </div>
    </>
  );
}
