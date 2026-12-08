"use client";

import { type FormEvent, useState } from "react";
import { useCan, useMe } from "@/components/ConsoleContext";
import { Field, Input } from "@/components/form";
import { Alert, Button, Card, PageHeader, Spinner } from "@/components/ui";
import { ROLE_LABEL, capi, useLoad, when } from "@/lib/console";

type SessionRow = { id: number; organisation: string | null; ip: string | null; user_agent: string | null;
  signed_in_at: string; last_seen_at: string; sso: boolean; current: boolean };

function useForm(action: () => Promise<string>) {
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setMessage(null);
    try {
      setMessage({ ok: true, text: await action() });
    } catch (err) {
      setMessage({ ok: false, text: err instanceof Error ? err.message : String(err) });
    } finally {
      setBusy(false);
    }
  }
  return { submit, message, busy };
}

export default function AccountPage() {
  const { me, refresh } = useMe();
  const isOwner = useCan("owner");
  const isAdmin = useCan("admin");
  const testMail = useForm(async () => {
    const r = await capi<{ sent_to: string }>("/org/test-email", { method: "POST" });
    return `Test email sent to ${r.sent_to}. Check that inbox (and its spam folder).`;
  });
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [orgName, setOrgName] = useState("");
  const [rename, setRename] = useState(me?.org.name ?? "");

  const pw = useForm(async () => {
    await capi("/auth/password", { body: { current_password: current, password: next } });
    setCurrent("");
    setNext("");
    return "Password changed. Other browsers were signed out.";
  });
  const newOrg = useForm(async () => {
    const org = await capi<{ id: number }>("/orgs", { body: { name: orgName } });
    await capi("/auth/switch-org", { body: { org_id: org.id } });
    window.location.assign("/console");
    return "Created.";
  });
  const [confirmName, setConfirmName] = useState("");
  const deleteOrg = useForm(async () => {
    const r = await capi<{ deleted: string; signed_out: boolean }>("/org", { method: "DELETE", body: { confirm: confirmName } });
    window.location.assign("/console");
    return `${r.deleted} was deleted.`;
  });
  const renameOrg = useForm(async () => {
    await capi("/org", { method: "PATCH", body: { name: rename } });
    await refresh();
    return "Renamed.";
  });

  if (!me?.user) return <Alert tone="info">You are using a token: it has no account settings.</Alert>;

  return (
    <>
      <PageHeader eyebrow="Console" title="Your account">
        {me.user.name} · {me.user.email}
      </PageHeader>
      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="Change password">
          <form onSubmit={pw.submit} className="space-y-4">
            <Field label="Current password">
              <Input type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} required />
            </Field>
            <Field label="New password" hint="At least 10 characters.">
              <Input type="password" autoComplete="new-password" minLength={10} value={next} onChange={(e) => setNext(e.target.value)} required />
            </Field>
            {me.user.sso && (
              <p className="text-xs text-slate-500">
                You signed in through your organisation&apos;s single sign-on, which manages your sign-in there. A password
                is only used for organisations that do not require single sign-on.
              </p>
            )}
            {pw.message && <Alert tone={pw.message.ok ? "info" : "bad"}>{pw.message.text}</Alert>}
            <Button type="submit" disabled={pw.busy}>{pw.busy && <Spinner />} Change password</Button>
          </form>
        </Card>

        <div className="space-y-6">
          <Sessions />
          <Card title="Your organisations">
            <ul className="space-y-1 text-sm">
              {me.user.orgs.map((o) => (
                <li key={o.id} className="flex justify-between">
                  <span className={o.id === me.org.id ? "font-medium text-slate-900" : "text-slate-700"}>{o.name}</span>
                  <span className="text-slate-500">{ROLE_LABEL[o.role]}</span>
                </li>
              ))}
            </ul>
          </Card>
          {isAdmin && (
            <Card title="Email">
              {me.mail_enabled ? (
                <form onSubmit={testMail.submit} className="space-y-3">
                  <p className="text-sm text-slate-600">Invitations and password-reset links are emailed from this server.</p>
                  <Button type="submit" variant="secondary" disabled={testMail.busy}>{testMail.busy && <Spinner />} Send me a test email</Button>
                  {testMail.message && <Alert tone={testMail.message.ok ? "info" : "bad"}>{testMail.message.text}</Alert>}
                </form>
              ) : (
                <p className="text-sm text-slate-600">
                  Email is off: admins copy invitation and reset links by hand. Set SMTP_HOST, SMTP_USER and SMTP_PASSWORD
                  on the server to email them.
                </p>
              )}
            </Card>
          )}
          {isOwner && (
            <Card title={`Rename ${me.org.name}`}>
              <form onSubmit={renameOrg.submit} className="flex gap-2">
                <Input value={rename} onChange={(e) => setRename(e.target.value)} required aria-label="Organisation name" />
                <Button type="submit" variant="secondary" disabled={renameOrg.busy}>Rename</Button>
              </form>
              {renameOrg.message && <div className="mt-3"><Alert tone={renameOrg.message.ok ? "info" : "bad"}>{renameOrg.message.text}</Alert></div>}
            </Card>
          )}
          {isOwner && (
            <Card title={`Delete ${me.org.name}`}>
              <form onSubmit={deleteOrg.submit} className="space-y-3">
                <p className="text-sm text-slate-600">
                  Deletes everything this organisation owns: runs and every reply, task sets, model connections and their
                  keys, API tokens, links and the audit log. Members who belong to no other organisation lose their
                  accounts. Download any results you need first. This cannot be undone.
                </p>
                <Field label={`Type ${me.org.name} to confirm`}>
                  <Input value={confirmName} onChange={(e) => setConfirmName(e.target.value)} autoComplete="off" required />
                </Field>
                <Button type="submit" variant="danger" disabled={deleteOrg.busy || confirmName !== me.org.name}>
                  {deleteOrg.busy && <Spinner />} Delete organisation
                </Button>
                {deleteOrg.message && !deleteOrg.message.ok && <Alert tone="bad">{deleteOrg.message.text}</Alert>}
              </form>
            </Card>
          )}
          <Card title="New organisation">
            <form onSubmit={newOrg.submit} className="flex gap-2">
              <Input value={orgName} onChange={(e) => setOrgName(e.target.value)} placeholder="Name" required aria-label="New organisation name" />
              <Button type="submit" variant="secondary" disabled={newOrg.busy}>Create</Button>
            </form>
            <p className="mt-2 text-xs text-slate-500">You will own it. Its data is separate from every other organisation.</p>
            {newOrg.message && !newOrg.message.ok && <div className="mt-3"><Alert>{newOrg.message.text}</Alert></div>}
          </Card>
        </div>
      </div>
    </>
  );
}

function browserName(ua: string | null) {
  if (!ua) return "Unknown browser";
  const b = /Edg\//.test(ua) ? "Edge" : /Firefox\//.test(ua) ? "Firefox" : /Chrome\//.test(ua) ? "Chrome" : /Safari\//.test(ua) ? "Safari" : "Browser";
  const os = /Windows/.test(ua) ? "Windows" : /Mac OS X/.test(ua) ? "macOS" : /Android/.test(ua) ? "Android" : /iPhone|iPad/.test(ua) ? "iOS" : /Linux/.test(ua) ? "Linux" : "";
  return os ? `${b} on ${os}` : b;
}

function Sessions() {
  const { data, error, reload } = useLoad<SessionRow[]>("/auth/sessions");
  const [note, setNote] = useState<string | null>(null);
  async function act(path: string, method: "POST" | "DELETE") {
    setNote(null);
    try {
      const out = await capi<{ ended?: number } | null>(path, { method });
      if (out?.ended !== undefined) setNote(`Signed out ${out.ended} other browser${out.ended === 1 ? "" : "s"}.`);
      await reload();
    } catch (err) {
      setNote(err instanceof Error ? err.message : String(err));
    }
  }
  const others = (data ?? []).filter((s) => !s.current).length;
  return (
    <Card title="Where you are signed in">
      {error && <Alert>{error}</Alert>}
      <ul className="divide-y divide-slate-100 text-sm">
        {(data ?? []).map((s) => (
          <li key={s.id} className="flex items-center justify-between gap-3 py-2 first:pt-0">
            <div className="min-w-0">
              <p className="text-slate-900">
                {browserName(s.user_agent)} {s.current && <span className="text-xs text-emerald-700">(this browser)</span>}
              </p>
              <p className="truncate text-xs text-slate-500">
                {s.organisation}{s.sso && " · single sign-on"} · {s.ip ?? "unknown address"} · active {when(s.last_seen_at)}
              </p>
            </div>
            {!s.current && <Button variant="ghost" onClick={() => void act(`/auth/sessions/${s.id}`, "DELETE")}>Sign out</Button>}
          </li>
        ))}
      </ul>
      {others > 0 && (
        <div className="mt-3"><Button variant="secondary" onClick={() => void act("/auth/sessions/end-others", "POST")}>Sign out everywhere else</Button></div>
      )}
      {note && <div className="mt-3"><Alert tone="info">{note}</Alert></div>}
    </Card>
  );
}
