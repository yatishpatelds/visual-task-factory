import type { ReactNode } from "react";

export function cx(...parts: (string | false | null | undefined)[]) {
  return parts.filter(Boolean).join(" ");
}

export function Card({ children, className, title, action }: {
  children: ReactNode;
  className?: string;
  title?: ReactNode;
  action?: ReactNode;
}) {
  return (
    <section className={cx("rounded-2xl bg-white shadow-sm ring-1 ring-slate-200", className)}>
      {(title || action) && (
        <header className="flex items-center justify-between gap-4 border-b border-slate-100 px-5 py-3.5">
          <h2 className="text-sm font-semibold text-slate-900">{title}</h2>
          {action}
        </header>
      )}
      <div className="p-5">{children}</div>
    </section>
  );
}

export function PageHeader({ eyebrow, title, children }: { eyebrow?: string; title: string; children?: ReactNode }) {
  return (
    <div className="mb-8">
      {eyebrow && <p className="mb-2 text-xs font-semibold uppercase tracking-wider text-accent">{eyebrow}</p>}
      <h1 className="text-3xl font-semibold tracking-tight text-slate-900 sm:text-4xl">{title}</h1>
      {children && <div className="mt-3 max-w-3xl text-base leading-relaxed text-slate-600">{children}</div>}
    </div>
  );
}

type Tone = "neutral" | "brand" | "accent" | "good" | "bad" | "warn";

const TONES: Record<Tone, string> = {
  neutral: "bg-slate-100 text-slate-700 ring-slate-200",
  brand: "bg-brand-soft text-brand ring-blue-200",
  accent: "bg-accent-soft text-accent ring-orange-200",
  good: "bg-emerald-50 text-emerald-700 ring-emerald-200",
  bad: "bg-rose-50 text-rose-700 ring-rose-200",
  warn: "bg-amber-50 text-amber-800 ring-amber-200",
};

export function Badge({ children, tone = "neutral", className }: { children: ReactNode; tone?: Tone; className?: string }) {
  return (
    <span className={cx("inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-medium ring-1 ring-inset",
      TONES[tone], className)}>
      {children}
    </span>
  );
}

export function scoreTone(p: number): Tone {
  return p >= 90 ? "good" : p >= 70 ? "warn" : "bad";
}

export function Button({ children, onClick, disabled, variant = "primary", type = "button", className }: {
  children: ReactNode;
  onClick?: () => void;
  disabled?: boolean;
  variant?: "primary" | "secondary" | "ghost" | "danger";
  type?: "button" | "submit";
  className?: string;
}) {
  const styles = {
    primary: "bg-brand text-white shadow-sm hover:bg-brand-dark focus-visible:outline-brand",
    secondary: "bg-white text-slate-800 ring-1 ring-inset ring-slate-300 hover:bg-slate-50",
    ghost: "text-slate-600 hover:bg-slate-100 hover:text-slate-900",
    danger: "bg-red-600 text-white shadow-sm hover:bg-red-700 focus-visible:outline-red-600",
  }[variant];
  return (
    <button type={type} onClick={onClick} disabled={disabled}
      className={cx("inline-flex items-center justify-center gap-2 rounded-lg px-4 py-2 text-sm font-semibold transition",
        "focus-visible:outline-2 focus-visible:outline-offset-2 disabled:cursor-not-allowed disabled:opacity-50",
        styles, className)}>
      {children}
    </button>
  );
}

export function Stat({ label, value, sub, color }: { label: string; value: ReactNode; sub?: ReactNode; color?: string }) {
  return (
    <div className="rounded-2xl bg-white p-5 shadow-sm ring-1 ring-slate-200">
      <p className="text-sm text-slate-500">{label}</p>
      <p className="mt-1 text-3xl font-semibold tracking-tight" style={color ? { color } : undefined}>{value}</p>
      {sub && <p className="mt-1 text-xs text-slate-500">{sub}</p>}
    </div>
  );
}

export function Spinner({ className }: { className?: string }) {
  return (
    <svg className={cx("h-4 w-4 animate-spin", className)} viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <circle cx="12" cy="12" r="10" stroke="currentColor" strokeOpacity="0.25" strokeWidth="4" />
      <path d="M22 12a10 10 0 0 0-10-10" stroke="currentColor" strokeWidth="4" strokeLinecap="round" />
    </svg>
  );
}

export function Alert({ children, tone = "bad" }: { children: ReactNode; tone?: "bad" | "warn" | "info" }) {
  const style = {
    bad: "bg-rose-50 text-rose-800 ring-rose-200",
    warn: "bg-amber-50 text-amber-900 ring-amber-200",
    info: "bg-brand-soft text-slate-800 ring-blue-200",
  }[tone];
  return <div className={cx("rounded-xl px-4 py-3 text-sm ring-1 ring-inset", style)}>{children}</div>;
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cx("animate-pulse rounded-xl bg-slate-200/70", className)} />;
}

export function Select({ label, value, onChange, children, id }: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  children: ReactNode;
  id: string;
}) {
  return (
    <label htmlFor={id} className="block">
      <span className="mb-1.5 block text-xs font-medium text-slate-600">{label}</span>
      <select id={id} value={value} onChange={(e) => onChange(e.target.value)}
        className="w-full rounded-lg border-0 bg-white px-3 py-2 text-sm text-slate-900 shadow-sm ring-1 ring-inset ring-slate-300 focus:ring-2 focus:ring-brand">
        {children}
      </select>
    </label>
  );
}

export function Factors({ factors }: { factors: Record<string, string | number | boolean> }) {
  return (
    <div className="flex flex-wrap gap-1.5">
      {Object.entries(factors).map(([k, v]) => (
        <span key={k} className="rounded-md bg-slate-100 px-2 py-1 text-xs text-slate-700">
          <span className="text-slate-500">{k.replace(/_/g, " ")}</span>{" "}
          <span className="font-medium">{String(v)}</span>
        </span>
      ))}
    </div>
  );
}

export function TaskImage({ src, alt }: { src: string; alt: string }) {
  return (
    <div className="flex items-center justify-center overflow-hidden rounded-xl bg-white ring-1 ring-slate-200">
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={src} alt={alt} className="max-h-[480px] w-full object-contain" />
    </div>
  );
}
