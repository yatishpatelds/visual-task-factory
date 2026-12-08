"use client";

import { useState } from "react";
import { Alert, Button } from "./ui";

/** A secret shown once (a link or a token), with a copy button. */
export function ShowOnce({ label, value, note, tone = "info" }: { label: string; value: string; note: string; tone?: "info" | "warn" }) {
  const [copied, setCopied] = useState(false);
  return (
    <Alert tone={tone}>
      <p className="mb-2 font-medium">{label}</p>
      <div className="flex gap-2">
        <input readOnly value={value} onFocus={(e) => e.target.select()} aria-label={label}
          className="min-w-0 flex-1 rounded-lg border-0 bg-white px-3 py-2 font-mono text-xs ring-1 ring-inset ring-slate-300" />
        <Button variant="secondary" onClick={() => {
          void navigator.clipboard.writeText(value).then(() => setCopied(true));
        }}>
          {copied ? "Copied" : "Copy"}
        </Button>
      </div>
      <p className="mt-2 text-xs text-slate-600">{note}</p>
    </Alert>
  );
}

export const absolute = (path: string) => (typeof window === "undefined" ? path : `${window.location.origin}${path}`);
