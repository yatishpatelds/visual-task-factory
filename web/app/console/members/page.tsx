"use client";

import { type FormEvent, useState } from "react";
import { useCan, useMe } from "@/components/ConsoleContext";
import { ShowOnce, absolute } from "@/components/CopyLink";
import { Field, Input } from "@/components/form";
import { Alert, Badge, Button, Card, PageHeader, Select, Skeleton, Spinner } from "@/components/ui";
import { type Link, type Member, ROLES, ROLE_BLURB, ROLE_LABEL, type Role, capi, useLoad, when } from "@/lib/console";

export default function MembersPage() {
  const { me } = useMe();
  const isAdmin = useCan("admin");
  const isOwner = useCan("owner");
  const members = useLoad<Member[]>("/org/members");
  const invites = useLoad<Link[]>(isAdmin ? "/org/invitations" : null);
  const [shown, setShown] = useState<{ label: string; url: string; note: string } | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Admins manage viewers and members; owners manage everyone.
  const manageable = (role: Role) => isOwner || (isAdmin && (role === "viewer" || role === "member"));
  const grantable = ROLES.filter((r) => isOwner || r === "viewer" || r === "member");

  async function run(action: () => Promise<unknown>) {
    setError(null);
    try {
      await action();
      await members.reload();
      await invites.reload();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  return (
    <>
      <PageHeader eyebrow="Console" title="Members">
        Everyone in {me?.org.name}. Invitations and password resets are links you copy and send yourself.
      </PageHeader>
      {error && <div className="mb-4"><Alert>{error}</Alert></div>}
      {shown && <div className="mb-6"><ShowOnce label={shown.label} value={absolute(shown.url)} note={shown.note} /></div>}

      <div className="grid gap-6 lg:grid-cols-[1fr_380px]">
        <div className="space-y-6">
          <Card title="Members">
            {!members.data ? <Skeleton className="h-32" /> : (
              <ul className="divide-y divide-slate-100">
                {members.data.map((m) => (
                  <li key={m.user_id} className="flex flex-wrap items-center justify-between gap-3 py-3 first:pt-0 last:pb-0">
                    <div>
                      <p className="font-medium text-slate-900">{m.name} {m.is_you && <span className="text-xs font-normal text-slate-500">(you)</span>}</p>
                      <p className="text-sm text-slate-600">{m.email}</p>
                      <p className="text-xs text-slate-500">Last sign-in {when(m.last_login_at)}</p>
                    </div>
                    <div className="flex items-center gap-2">
                      {manageable(m.role) && !m.is_you ? (
                        <>
                          <select aria-label={`Role of ${m.name}`} value={m.role}
                            onChange={(e) => void run(() => capi(`/org/members/${m.user_id}`, { method: "PATCH", body: { role: e.target.value } }))}
                            className="rounded-lg border-0 py-1.5 pl-2 pr-8 text-sm ring-1 ring-inset ring-slate-300">
                            {grantable.map((r) => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}
                          </select>
                          <Button variant="ghost" onClick={() => void run(async () => {
                            const link = await capi<Link>(`/org/members/${m.user_id}/reset-link`, { method: "POST" });
                            setShown({ label: `Password reset link for ${m.email}`, url: link.url!,
                              note: "Valid for 24 hours and works once. Send it to them privately; it is not shown again." });
                          })}>Reset link</Button>
                          <Button variant="ghost" onClick={() => {
                            if (confirm(`Remove ${m.name} from ${me?.org.name}?`))
                              void run(() => capi(`/org/members/${m.user_id}`, { method: "DELETE" }));
                          }}>Remove</Button>
                        </>
                      ) : (
                        <Badge tone={m.role === "owner" ? "brand" : "neutral"}>{ROLE_LABEL[m.role]}</Badge>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </Card>

          {isAdmin && invites.data && invites.data.length > 0 && (
            <Card title="Pending invitations">
              <ul className="divide-y divide-slate-100">
                {invites.data.map((i) => (
                  <li key={i.id} className="flex items-center justify-between gap-3 py-2.5 first:pt-0 last:pb-0">
                    <div>
                      <p className="text-sm text-slate-900">{i.email} <Badge>{ROLE_LABEL[i.role]}</Badge></p>
                      <p className="text-xs text-slate-500">Expires {when(i.expires_at)}</p>
                    </div>
                    {manageable(i.role) && (
                      <Button variant="ghost" onClick={() => void run(() => capi(`/org/invitations/${i.id}`, { method: "DELETE" }))}>
                        Revoke
                      </Button>
                    )}
                  </li>
                ))}
              </ul>
            </Card>
          )}
        </div>

        <div className="space-y-6">
          {isAdmin && <Invite grantable={grantable} onInvited={(url, email) => {
            setShown({ label: `Invitation link for ${email}`, url,
              note: "Valid for 7 days and works once. Send it to them; it is not shown again." });
            void invites.reload();
          }} />}
          <Card title="Roles">
            <dl className="space-y-2.5 text-sm">
              {ROLES.map((r) => (
                <div key={r}><dt className="font-medium text-slate-900">{ROLE_LABEL[r]}</dt><dd className="text-slate-600">{ROLE_BLURB[r]}</dd></div>
              ))}
            </dl>
          </Card>
        </div>
      </div>
    </>
  );
}

function Invite({ grantable, onInvited }: { grantable: Role[]; onInvited: (url: string, email: string) => void }) {
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<Role>("member");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const link = await capi<Link>("/org/invitations", { body: { email, role } });
      onInvited(link.url!, link.email);
      setEmail("");
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card title="Invite someone">
      <form onSubmit={submit} className="space-y-4">
        <Field label="Email"><Input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required /></Field>
        <Select id="invite-role" label="Role" value={role} onChange={(v) => setRole(v as Role)}>
          {grantable.map((r) => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}
        </Select>
        {error && <Alert>{error}</Alert>}
        <Button type="submit" disabled={busy} className="w-full">{busy && <Spinner />} Create invitation link</Button>
      </form>
    </Card>
  );
}
