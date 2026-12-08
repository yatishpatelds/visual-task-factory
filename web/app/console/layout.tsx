"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { type FormEvent, type ReactNode, useEffect, useState } from "react";
import { Alert, Button, Card, cx } from "@/components/ui";
import { capi, clearToken, getToken, setToken } from "@/lib/console";

const TABS = [
  { href: "/console", label: "Runs" },
  { href: "/console/task-sets", label: "Task sets" },
  { href: "/console/connections", label: "Model connections" },
];

export default function ConsoleLayout({ children }: { children: ReactNode }) {
  const path = usePathname();
  const [state, setState] = useState<"checking" | "out" | "in">("checking");

  useEffect(() => {
    const signOut = () => setState("out");
    window.addEventListener("vtf-signed-out", signOut);
    if (!getToken()) setState("out");
    else capi("/me").then(() => setState("in")).catch(() => setState("out"));
    return () => window.removeEventListener("vtf-signed-out", signOut);
  }, []);

  if (state === "checking") return null;
  if (state === "out") return <SignIn onDone={() => setState("in")} />;

  const active = (href: string) => (href === "/console" ? path === "/console" || path.startsWith("/console/runs") : path.startsWith(href));
  return (
    <>
      <div className="mb-8 flex flex-wrap items-center justify-between gap-4 border-b border-slate-200">
        <nav className="-mb-px flex gap-1" aria-label="Console">
          {TABS.map((t) => (
            <Link key={t.href} href={t.href}
              className={cx("border-b-2 px-3 py-2.5 text-sm font-medium transition",
                active(t.href) ? "border-brand text-brand" : "border-transparent text-slate-600 hover:text-slate-900")}>
              {t.label}
            </Link>
          ))}
        </nav>
        <button className="pb-2 text-sm text-slate-500 hover:text-slate-800"
          onClick={() => { clearToken(); setState("out"); }}>
          Sign out
        </button>
      </div>
      {children}
    </>
  );
}

function SignIn({ onDone }: { onDone: () => void }) {
  const [token, setValue] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await capi("/me", { token: token.trim() });
      setToken(token.trim());
      onDone();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-md py-10">
      <Card title="Sign in to the console">
        <form onSubmit={submit} className="space-y-4">
          <p className="text-sm text-slate-600">
            Enter the access token for this server (VTF_ADMIN_TOKEN). It is kept in this browser only.
          </p>
          <input type="password" autoComplete="current-password" value={token} onChange={(e) => setValue(e.target.value)}
            placeholder="Access token" aria-label="Access token" required
            className="w-full rounded-lg border-0 px-3 py-2 text-sm shadow-sm ring-1 ring-inset ring-slate-300 focus:ring-2 focus:ring-brand" />
          {error && <Alert>{error}</Alert>}
          <Button type="submit" disabled={busy || !token.trim()} className="w-full">Sign in</Button>
        </form>
      </Card>
    </div>
  );
}
