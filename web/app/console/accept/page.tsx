"use client";

import { useSearchParams } from "next/navigation";
import { type FormEvent, Suspense, useEffect, useState } from "react";
import { Field, Input } from "@/components/form";
import { Alert, Button, Card, Skeleton, Spinner } from "@/components/ui";
import { ROLE_LABEL, type Role, capi } from "@/lib/console";

type LinkInfo = { kind: "invite" | "reset"; email: string; org: string; role: Role; has_account: boolean };

export default function AcceptPage() {
  return (
    <Suspense fallback={<Skeleton className="mx-auto h-64 max-w-md" />}>
      <Accept />
    </Suspense>
  );
}

function Accept() {
  const token = useSearchParams().get("token") ?? "";
  const [info, setInfo] = useState<LinkInfo | null>(null);
  const [linkError, setLinkError] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!token) {
      setLinkError("This link is incomplete.");
      return;
    }
    capi<LinkInfo>(`/auth/links/${encodeURIComponent(token)}`).then(setInfo)
      .catch((e) => setLinkError(e instanceof Error ? e.message : String(e)));
  }, [token]);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const out = await capi<{ sso_required?: boolean; sso_org_id?: number }>("/auth/links/accept", { body: { token, name, password } });
      // An organisation that requires single sign-on is entered through it.
      window.location.assign(out.sso_required ? `/console?sso=${out.sso_org_id}` : "/console");
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  }

  if (linkError) return <div className="mx-auto max-w-md py-10"><Alert>{linkError}</Alert></div>;
  if (!info) return <Skeleton className="mx-auto h-64 max-w-md" />;

  const newAccount = info.kind === "invite" && !info.has_account;
  const title = info.kind === "reset" ? "Set a new password" : `Join ${info.org}`;

  return (
    <div className="mx-auto max-w-md py-10">
      <Card title={title}>
        <form onSubmit={submit} className="space-y-4">
          <p className="text-sm text-slate-600">
            {info.kind === "reset" ? <>For <b>{info.email}</b>.</> : (
              <>You are invited to <b>{info.org}</b> as <b>{ROLE_LABEL[info.role]}</b>, as <b>{info.email}</b>.
                {info.has_account && " Enter your existing password to accept."}</>
            )}
          </p>
          {newAccount && (
            <Field label="Your name"><Input value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" required /></Field>
          )}
          <Field label={info.has_account && info.kind === "invite" ? "Your password" : "New password"}
            hint={info.has_account && info.kind === "invite" ? undefined : "At least 10 characters."}>
            <Input type="password" value={password} onChange={(e) => setPassword(e.target.value)} required
              minLength={info.has_account && info.kind === "invite" ? undefined : 10}
              autoComplete={info.has_account && info.kind === "invite" ? "current-password" : "new-password"} />
          </Field>
          {error && <Alert>{error}</Alert>}
          <Button type="submit" disabled={busy} className="w-full">
            {busy && <Spinner />} {info.kind === "reset" ? "Set password" : newAccount ? "Create account and join" : "Join"}
          </Button>
        </form>
      </Card>
    </div>
  );
}
