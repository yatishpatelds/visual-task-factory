import type { ReactNode } from "react";
import { cx } from "./ui";

const INPUT =
  "w-full rounded-lg border-0 bg-white px-3 py-2 text-sm text-slate-900 shadow-sm ring-1 ring-inset ring-slate-300 placeholder:text-slate-400 focus:ring-2 focus:ring-brand";

export function Field({ label, hint, children }: { label: string; hint?: ReactNode; children: ReactNode }) {
  return (
    <label className="block">
      <span className="mb-1.5 block text-xs font-medium text-slate-600">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-xs text-slate-500">{hint}</span>}
    </label>
  );
}

export function Input(props: React.InputHTMLAttributes<HTMLInputElement>) {
  return <input {...props} className={cx(INPUT, props.className)} />;
}

export function Check({ label, checked, onChange, sub }: {
  label: ReactNode;
  checked: boolean;
  onChange: (v: boolean) => void;
  sub?: ReactNode;
}) {
  return (
    <label className={cx("flex cursor-pointer items-start gap-2.5 rounded-lg px-3 py-2 ring-1 ring-inset transition",
      checked ? "bg-brand-soft ring-blue-200" : "ring-slate-200 hover:bg-slate-50")}>
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)}
        className="mt-0.5 h-4 w-4 rounded border-slate-300 accent-[var(--color-brand)]" />
      <span className="text-sm">
        <span className="font-medium text-slate-900">{label}</span>
        {sub && <span className="block text-xs text-slate-500">{sub}</span>}
      </span>
    </label>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="py-8 text-center text-sm text-slate-500">{children}</p>;
}
