"use client";

import { useState } from "react";
import { Empty } from "@/components/form";
import { Alert, Button, Card, PageHeader, Skeleton } from "@/components/ui";
import { type AuditRow, type Page, useLoad, when } from "@/lib/console";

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
};

export default function AuditPage() {
  const [offset, setOffset] = useState(0);
  const { data, error } = useLoad<Page<AuditRow>>(`/org/audit?offset=${offset}&limit=50`);
  return (
    <>
      <PageHeader eyebrow="Console" title="Audit log">
        Sign-ins, membership and role changes, API tokens, connections and runs in this organisation, newest first.
      </PageHeader>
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
