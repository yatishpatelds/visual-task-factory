"use client";

import { useState } from "react";
import { Empty, Input } from "@/components/form";
import { Alert, Button, Card, PageHeader, Skeleton } from "@/components/ui";
import { type AuditRow, type Page, download, useLoad, when } from "@/lib/console";

const ACTION_LABEL: Record<string, string> = {
  "account.setup": "Created the first account",
  "auth.login": "Signed in",
  "account.password_changed": "Changed their password",
  "account.password_reset": "Reset their password with a link",
  "member.invited": "Invited",
  "member.joined": "Joined",
  "member.invitation_revoked": "Revoked the invitation of",
  "member.role_changed": "Changed the role of",
  "member.removed": "Removed",
  "member.reset_link_created": "Created a reset link for",
  "api_token.created": "Created API token",
  "api_token.revoked": "Revoked API token",
  "connection.created": "Added connection",
  "connection.removed": "Removed connection",
  "run.started": "Started run",
  "run.cancelled": "Cancelled run",
  "org.created": "Created the organisation",
  "org.renamed": "Renamed the organisation to",
  "auth.sso_login": "Signed in with single sign-on",
  "auth.sso_failed": "Single sign-on failed:",
  "member.joined_sso": "Joined through single sign-on",
  "session.ended": "Signed out",
  "session.ended_others": "Signed out other browsers:",
  "member.signed_out": "Signed out",
  "org.security_policy": "Changed the session policy:",
  "audit.exported": "Exported the audit log:",
  "access_review.exported": "Exported the access review:",
};

function Export() {
  const [since, setSince] = useState("");
  const [until, setUntil] = useState("");
  const [error, setError] = useState<string | null>(null);
  async function get(format: "csv" | "jsonl") {
    setError(null);
    const q = new URLSearchParams({ format, ...(since && { since }), ...(until && { until }) });
    try {
      await download(`/org/audit/export?${q}`, `audit-${since || "start"}-${until || "now"}.${format}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }
  return (
    <Card title="Export">
      <div className="flex flex-wrap items-end gap-3">
        <label className="text-xs text-slate-600">From (UTC)<Input type="date" value={since} onChange={(e) => setSince(e.target.value)} /></label>
        <label className="text-xs text-slate-600">To<Input type="date" value={until} onChange={(e) => setUntil(e.target.value)} /></label>
        <Button variant="secondary" onClick={() => void get("csv")}>CSV</Button>
        <Button variant="secondary" onClick={() => void get("jsonl")}>JSON lines</Button>
      </div>
      <p className="mt-2 text-xs text-slate-500">Oldest first, both days included. Each export is itself recorded here.</p>
      {error && <div className="mt-3"><Alert>{error}</Alert></div>}
    </Card>
  );
}

export default function AuditPage() {
  const [offset, setOffset] = useState(0);
  const { data, error } = useLoad<Page<AuditRow>>(`/org/audit?offset=${offset}&limit=50`);
  return (
    <>
      <PageHeader eyebrow="Console" title="Audit log">
        Sign-ins, membership and role changes, API tokens, connections and runs in this organisation, newest first.
      </PageHeader>
      <div className="mb-6"><Export /></div>
      <Card>
        {error && <Alert>{error}</Alert>}
        {!data ? <Skeleton className="h-40" /> : data.items.length === 0 ? <Empty>Nothing yet.</Empty> : (
          <>
            <div className="-mx-5 -mt-5 overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="bg-slate-50 text-left text-xs text-slate-500">
                  <tr>
                    <th className="px-5 py-2.5 font-medium">When</th>
                    <th className="px-3 py-2.5 font-medium">Who</th>
                    <th className="px-3 py-2.5 font-medium">What</th>
                    <th className="px-5 py-2.5 font-medium">From</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {data.items.map((e) => (
                    <tr key={e.id}>
                      <td className="whitespace-nowrap px-5 py-2.5 text-slate-500">{when(e.created_at)}</td>
                      <td className="px-3 py-2.5 text-slate-900">{e.actor}</td>
                      <td className="px-3 py-2.5 text-slate-700">
                        {ACTION_LABEL[e.action] ?? e.action}{e.target && <span className="text-slate-900"> {e.target}</span>}
                      </td>
                      <td className="px-5 py-2.5 font-mono text-xs text-slate-500">{e.ip ?? "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="mt-4 flex items-center justify-between text-xs text-slate-500">
              <span>{offset + 1}–{offset + data.items.length} of {data.total}</span>
              <div className="flex gap-2">
                <Button variant="secondary" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - 50))}>Newer</Button>
                <Button variant="secondary" disabled={offset + 50 >= data.total} onClick={() => setOffset(offset + 50)}>Older</Button>
              </div>
            </div>
          </>
        )}
      </Card>
    </>
  );
}
