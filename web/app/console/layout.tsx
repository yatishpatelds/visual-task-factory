"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { type FormEvent, type ReactNode, useCallback, useEffect, useState } from "react";
import { ConsoleContext } from "@/components/ConsoleContext";
import { Field, Input } from "@/components/form";
import { Alert, Button, Card, Spinner, cx } from "@/components/ui";
import { type Me, ROLE_LABEL, type Role, atLeast, capi } from "@/lib/console";

const TABS: { href: string; label: string; role: Role }[] = [
  { href: "/console", label: "Runs", role: "viewer" },
  { href: "/console/task-sets", label: "Task sets", role: "viewer" },
  { href: "/console/connections", label: "Model connections", role: "viewer" },
  { href: "/console/schedules", label: "Schedules", role: "viewer" },
  { href: "/console/webhooks", label: "Webhooks", role: "admin" },
  { href: "/console/members", label: "Members", role: "viewer" },
  { href: "/console/api-tokens", label: "API tokens", role: "admin" },
  { href: "/console/security", label: "Security", role: "admin" },
  { href: "/console/usage", label: "Usage", role: "admin" },
  { href: "/console/audit", label: "Audit log", role: "admin" },
];

type State = { kind: "checking" } | { kind: "setup"; possible: boolean } | { kind: "out" } | { kind: "in"; me: Me };

export default function ConsoleLayout({ children }: { children: ReactNode }) {
  const path = usePathname();
  const [state, setState] = useState<State>({ kind: "checking" });

  const refresh = useCallback(async () => {
    try {
      setState({ kind: "in", me: await capi<Me>("/me") });
    } catch {
      const status = await capi<{ needs_setup: boolean; setup_possible: boolean }>("/auth/status").catch(() => null);
      setState(status?.needs_setup ? { kind: "setup", possible: status.setup_possible } : { kind: "out" });
    }
  }, []);

  useEffect(() => {
    if (path.startsWith("/console/accept")) return;
    const signOut = () => setState({ kind: "out" });
    window.addEventListener("vtf-signed-out", signOut);
    void refresh();
    return () => window.removeEventListener("vtf-signed-out", signOut);
  }, [refresh, path]);

  // Invitation and reset links work without signing in.
  if (path.startsWith("/console/accept")) return <>{children}</>;
  if (state.kind === "checking") return null;
  if (state.kind === "setup") return <Setup possible={state.possible} onDone={refresh} />;
  if (state.kind === "out") return <SignIn onDone={refresh} />;

  const me = state.me;
  const active = (href: string) =>
    href === "/console" ? path === "/console" || path.startsWith("/console/runs") : path.startsWith(href);

  async function switchOrg(orgId: number) {
    await capi("/auth/switch-org", { body: { org_id: orgId } });
    window.location.assign("/console");
  }

  async function signOut() {
    await capi("/auth/logout", { method: "POST" }).catch(() => undefined);
    setState({ kind: "out" });
  }

  return (
    <ConsoleContext.Provider value={{ me, refresh }}>
      <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2 text-sm">
          {me.user && me.user.orgs.length > 1 ? (
            <select aria-label="Organisation" value={me.org.id} onChange={(e) => void switchOrg(Number(e.target.value))}
              className="rounded-lg border-0 bg-white py-1.5 pl-3 pr-8 text-sm font-semibold text-slate-900 shadow-sm ring-1 ring-inset ring-slate-300">
              {me.user.orgs.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
            </select>
          ) : (
            <span className="font-semibold text-slate-900">{me.org.name}</span>
          )}
          <span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs text-slate-600">{ROLE_LABEL[me.role]}</span>
        </div>
        <div className="flex items-center gap-4 text-sm text-slate-500">
          {me.user ? (
            <Link href="/console/account" className="hover:text-slate-800">{me.user.name}</Link>
          ) : (
            <span>{me.via === "admin" ? "Admin token" : "API token"}</span>
          )}
          <button className="hover:text-slate-800" onClick={() => void signOut()}>Sign out</button>
        </div>
      </div>
      <nav className="-mb-px mb-8 flex gap-1 overflow-x-auto border-b border-slate-200" aria-label="Console">
        {TABS.filter((t) => atLeast(me.role, t.role)).map((t) => (
          <Link key={t.href} href={t.href}
            className={cx("whitespace-nowrap border-b-2 px-3 py-2.5 text-sm font-medium transition",
              active(t.href) ? "border-brand text-brand" : "border-transparent text-slate-600 hover:text-slate-900")}>
            {t.label}
          </Link>
        ))}
      </nav>
      {children}
    </ConsoleContext.Provider>
  );
}

function useSubmit(action: () => Promise<void>) {
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }
  return { submit, error, busy };
}

async function startSso(body: { email?: string; org_id?: number }) {
  const { url } = await capi<{ url: string }>("/auth/sso/start", { body });
  window.location.assign(url);
}

function SignIn({ onDone }: { onDone: () => Promise<void> }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [mode, setMode] = useState<"password" | "sso">("password");
  const [ssoError, setSsoError] = useState<string | null>(null);
  const { submit, error, busy } = useSubmit(async () => {
    if (mode === "sso") return startSso({ email });
    await capi("/auth/login", { body: { email, password } });
    await onDone();
  });

  // /console?sso=<organisation> starts that organisation's single sign-on;
  // ?sso_error=... is a failed one coming back.
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const failed = params.get("sso_error");
    const org = Number(params.get("sso"));
    if (failed || org) window.history.replaceState(null, "", "/console");
    if (failed) {
      setMode("sso");
      setSsoError(failed);
    } else if (org) {
      setMode("sso");
      startSso({ org_id: org }).catch((err) => setSsoError(err instanceof Error ? err.message : String(err)));
    }
  }, []);

  if (mode === "sso")
    return (
      <div className="mx-auto max-w-md py-10">
        <Card title="Sign in with single sign-on">
          <form onSubmit={submit} className="space-y-4">
            <p className="text-sm text-slate-600">Enter your work email: you will continue at your organisation&apos;s sign-in page.</p>
            <Field label="Work email"><Input type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} required /></Field>
            {(error || ssoError) && <Alert>{error ?? ssoError}</Alert>}
            <Button type="submit" disabled={busy} className="w-full">{busy && <Spinner />} Continue</Button>
            <button type="button" className="text-xs text-slate-500 hover:text-slate-800" onClick={() => { setMode("password"); setSsoError(null); }}>
              Sign in with a password instead
            </button>
          </form>
        </Card>
      </div>
    );

  return (
    <div className="mx-auto max-w-md py-10">
      <Card title="Sign in">
        <form onSubmit={submit} className="space-y-4">
          <Field label="Email"><Input type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} required /></Field>
          <Field label="Password">
            <Input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
          </Field>
          {error && <Alert>{error}</Alert>}
          <Button type="submit" disabled={busy} className="w-full">{busy && <Spinner />} Sign in</Button>
          <Button type="button" variant="secondary" className="w-full" onClick={() => setMode("sso")}>Sign in with single sign-on</Button>
          <p className="text-xs text-slate-500">Forgot your password? Ask an admin of your organisation for a reset link.</p>
        </form>
      </Card>
    </div>
  );
}

function Setup({ possible, onDone }: { possible: boolean; onDone: () => Promise<void> }) {
  const [f, setF] = useState({ setup_token: "", org_name: "", name: "", email: "", password: "" });
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value });
  const { submit, error, busy } = useSubmit(async () => {
    await capi("/auth/setup", { body: f });
    await onDone();
  });
  return (
    <div className="mx-auto max-w-md py-10">
      <Card title="Create the first account">
        {!possible ? (
          <Alert tone="warn">Setup needs VTF_ADMIN_TOKEN to be set on the server.</Alert>
        ) : (
          <form onSubmit={submit} className="space-y-4">
            <p className="text-sm text-slate-600">
              This account will own the organisation and can invite everyone else. The setup token is the server&apos;s
              VTF_ADMIN_TOKEN.
            </p>
            <Field label="Setup token"><Input type="password" value={f.setup_token} onChange={set("setup_token")} required /></Field>
            <Field label="Organisation name"><Input value={f.org_name} onChange={set("org_name")} required /></Field>
            <Field label="Your name"><Input value={f.name} onChange={set("name")} autoComplete="name" required /></Field>
            <Field label="Email"><Input type="email" value={f.email} onChange={set("email")} autoComplete="email" required /></Field>
            <Field label="Password" hint="At least 10 characters.">
              <Input type="password" minLength={10} value={f.password} onChange={set("password")} autoComplete="new-password" required />
            </Field>
            {error && <Alert>{error}</Alert>}
            <Button type="submit" disabled={busy} className="w-full">{busy && <Spinner />} Create account</Button>
          </form>
        )}
      </Card>
    </div>
  );
}
