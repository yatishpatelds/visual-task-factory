"use client";

import { type FormEvent, useEffect, useState } from "react";
import { useCan } from "@/components/ConsoleContext";
import { Check, Field, Input } from "@/components/form";
import { Alert, Badge, Button, Card, PageHeader, Select, Skeleton, Spinner } from "@/components/ui";
import { capi, useLoad } from "@/lib/console";

type SsoConfig = {
  issuer: string;
  client_id: string;
  domains: string[];
  auto_join: boolean;
  default_role: "viewer" | "member";
  required: boolean;
  enabled: boolean;
  updated_at: string;
};
type SsoSettings = { callback_url: string; sign_in_url: string; config: SsoConfig | null };

const EMPTY = { issuer: "", client_id: "", client_secret: "", domains: "", auto_join: false, default_role: "viewer",
  required: false, enabled: true };

export default function SecurityPage() {
  const isOwner = useCan("owner");
  const { data, error, reload } = useLoad<SsoSettings>("/org/sso");
  const [f, setF] = useState(EMPTY);
  const [note, setNote] = useState<{ tone: "info" | "warn" | "bad"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const cfg = data?.config ?? null;

  useEffect(() => {
    if (cfg) setF({ ...cfg, client_secret: "", domains: cfg.domains.join(", ") });
  }, [cfg]);

  const set = <K extends keyof typeof EMPTY>(k: K) => (v: (typeof EMPTY)[K]) => setF((x) => ({ ...x, [k]: v }));

  async function save(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setNote(null);
    try {
      await capi("/org/sso", {
        method: "PUT",
        body: { ...f, client_secret: f.client_secret || null, domains: f.domains.split(/[\s,]+/).filter(Boolean) },
      });
      setNote({ tone: "info", text: "Saved. Sign in from a private window to try it before requiring it." });
      await reload();
    } catch (err) {
      setNote({ tone: "bad", text: err instanceof Error ? err.message : String(err) });
    } finally {
      setBusy(false);
    }
  }

  async function test() {
    setNote(null);
    const out = await capi<{ ok: boolean; error?: string; keys?: number }>("/org/sso/test", { method: "POST" });
    setNote(out.ok ? { tone: "info", text: `The provider answered and publishes ${out.keys} signing key(s).` }
      : { tone: "warn", text: out.error ?? "The provider could not be reached." });
  }

  async function remove() {
    if (!confirm("Remove single sign-on? People who signed in with it are signed out, and must use a password.")) return;
    await capi("/org/sso", { method: "DELETE" });
    setF(EMPTY);
    await reload();
  }

  return (
    <>
      <PageHeader eyebrow="Console" title="Security">
        How long browser sessions last here, and single sign-on through your identity provider. Changes are recorded in
        the audit log.
      </PageHeader>
      <div className="mb-6"><SessionPolicy canEdit={isOwner} /></div>
      <h2 className="mb-1 text-lg font-semibold text-slate-900">Single sign-on</h2>
      <p className="mb-4 text-sm text-slate-600">
        Let people sign in through your identity provider (Okta, Microsoft Entra ID, Google Workspace, Keycloak or any
        OpenID Connect provider). A browser signed in this way reaches this organisation only.
      </p>
      {error && <Alert>{error}</Alert>}
      {!data ? <Skeleton className="h-64" /> : (
        <div className="grid gap-6 lg:grid-cols-[1fr_380px]">
          <Card title="Identity provider" action={cfg && (cfg.enabled ? <Badge tone="good">On</Badge> : <Badge>Off</Badge>)}>
            <form onSubmit={save} className="space-y-4">
              <fieldset disabled={!isOwner} className="space-y-4">
                <Field label="Issuer" hint="The provider's issuer address; its /.well-known/openid-configuration must answer.">
                  <Input type="url" value={f.issuer} onChange={(e) => set("issuer")(e.target.value)} placeholder="https://login.example.com" required />
                </Field>
                <div className="grid gap-4 sm:grid-cols-2">
                  <Field label="Client ID"><Input value={f.client_id} onChange={(e) => set("client_id")(e.target.value)} required /></Field>
                  <Field label="Client secret" hint={cfg ? "Leave blank to keep the current one." : "Kept encrypted, never shown again."}>
                    <Input type="password" autoComplete="off" value={f.client_secret} onChange={(e) => set("client_secret")(e.target.value)} required={!cfg} />
                  </Field>
                </div>
                <Field label="Email domains" hint="Only these addresses may sign in through the provider, e.g. example.com.">
                  <Input value={f.domains} onChange={(e) => set("domains")(e.target.value)} placeholder="example.com" required />
                </Field>
                <Check label="Add new people automatically" sub="Anyone the provider signs in with one of these domains joins this organisation."
                  checked={f.auto_join} onChange={set("auto_join")} />
                {f.auto_join && (
                  <Select id="sso-role" label="Role for people who join this way" value={f.default_role} onChange={set("default_role")}>
                    <option value="viewer">Viewer</option>
                    <option value="member">Member</option>
                  </Select>
                )}
                <Check label="Require single sign-on" sub="Members, viewers and admins can no longer sign in here with a password. Owners can, so a broken provider cannot lock everyone out."
                  checked={f.required} onChange={set("required")} />
                <Check label="On" sub="Off keeps the settings but stops single sign-on." checked={f.enabled} onChange={set("enabled")} />
              </fieldset>
              {note && <Alert tone={note.tone}>{note.text}</Alert>}
              {isOwner ? (
                <div className="flex flex-wrap gap-2">
                  <Button type="submit" disabled={busy}>{busy && <Spinner />} Save</Button>
                  {cfg && <Button variant="secondary" onClick={() => void test()}>Test the provider</Button>}
                  {cfg && <Button variant="ghost" onClick={() => void remove()}>Remove</Button>}
                </div>
              ) : <p className="text-xs text-slate-500">Only an owner can change single sign-on.</p>}
            </form>
          </Card>
          <div className="space-y-6">
            <Card title="In your identity provider">
              <p className="mb-2 text-sm text-slate-600">
                Register a web application (OpenID Connect, authorization code flow) with this redirect address, and give
                it the <code>openid</code>, <code>email</code> and <code>profile</code> scopes.
              </p>
              <Field label="Redirect address"><Input readOnly value={data.callback_url} onFocus={(e) => e.target.select()} /></Field>
            </Card>
            <Card title="Sign-in link">
              <p className="mb-2 text-sm text-slate-600">
                People can also enter their work email on the sign-in page. This link goes straight to your provider.
              </p>
              <Input readOnly value={data.sign_in_url} onFocus={(e) => e.target.select()} />
            </Card>
          </div>
        </div>
      )}
    </>
  );
}

type Policy = { session_idle_minutes: number | null; session_max_hours: number | null };

function SessionPolicy({ canEdit }: { canEdit: boolean }) {
  const { data, reload } = useLoad<Policy>("/org/security");
  const [idle, setIdle] = useState("");
  const [max, setMax] = useState("");
  const [note, setNote] = useState<{ tone: "info" | "bad"; text: string } | null>(null);
  useEffect(() => {
    if (data) {
      setIdle(data.session_idle_minutes ? String(data.session_idle_minutes) : "");
      setMax(data.session_max_hours ? String(data.session_max_hours) : "");
    }
  }, [data]);

  async function save(e: FormEvent) {
    e.preventDefault();
    setNote(null);
    try {
      await capi("/org/security", { method: "PUT", body: {
        session_idle_minutes: idle ? Number(idle) : null, session_max_hours: max ? Number(max) : null } });
      setNote({ tone: "info", text: "Saved. It applies to sessions already open, too." });
      await reload();
    } catch (err) {
      setNote({ tone: "bad", text: err instanceof Error ? err.message : String(err) });
    }
  }

  return (
    <Card title="Session policy">
      <form onSubmit={save} className="space-y-4">
        <fieldset disabled={!canEdit} className="grid gap-4 sm:grid-cols-2">
          <Field label="Sign out after inactivity (minutes)" hint="15 to 10080. Blank: no limit.">
            <Input type="number" min={15} max={10080} value={idle} onChange={(e) => setIdle(e.target.value)} placeholder="e.g. 60" />
          </Field>
          <Field label="Longest session (hours)" hint="1 to 336. Blank: 14 days.">
            <Input type="number" min={1} max={336} value={max} onChange={(e) => setMax(e.target.value)} placeholder="e.g. 12" />
          </Field>
        </fieldset>
        {note && <Alert tone={note.tone}>{note.text}</Alert>}
        {canEdit ? <Button type="submit">Save policy</Button> : <p className="text-xs text-slate-500">Only an owner can change the policy.</p>}
        <p className="text-xs text-slate-500">
          Each person can see and end their own sessions under Your account; admins can sign a member out under Members.
          API tokens are not affected.
        </p>
      </form>
    </Card>
  );
}
