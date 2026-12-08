"use client";

import { useState } from "react";
import { Alert, Button, Card, PageHeader, Skeleton } from "@/components/ui";
import { download, useLoad } from "@/lib/console";

type Totals = Record<string, number>;
type Usage = {
  metrics: Record<string, string>;
  months: ({ month: string } & Totals)[];
  month: string;
  days: ({ day: string } & Totals)[];
};

const COLUMNS = ["model_requests", "model_errors", "input_tokens", "output_tokens", "tasks_built"];
const fmt = (n: number) => n.toLocaleString("en-US");
const monthName = (m: string) =>
  new Date(`${m}-01T00:00:00Z`).toLocaleString("en-US", { month: "long", year: "numeric", timeZone: "UTC" });

export default function UsagePage() {
  const [month, setMonth] = useState<string | null>(null);
  const { data, error } = useLoad<Usage>(`/org/usage?months=12${month ? `&month=${month}` : ""}`);
  const [dlError, setDlError] = useState<string | null>(null);

  async function csv(m: string) {
    setDlError(null);
    const [y, mo] = m.split("-").map(Number);
    const last = new Date(Date.UTC(y, mo, 0)).toISOString().slice(0, 10);
    try {
      await download(`/org/usage.csv?since=${m}-01&until=${last}`, `usage-${m}.csv`);
    } catch (err) {
      setDlError(err instanceof Error ? err.message : String(err));
    }
  }

  const peak = Math.max(1, ...(data?.days ?? []).map((d) => d.model_requests));

  return (
    <>
      <PageHeader eyebrow="Console" title="Usage">
        What this organisation used, per month and day (UTC): model requests and tokens from runs, and tasks built into
        task sets. Totals are kept after runs are deleted.
      </PageHeader>
      {(error || dlError) && <div className="mb-4"><Alert>{error ?? dlError}</Alert></div>}
      {!data ? <Skeleton className="h-64" /> : (
        <div className="space-y-6">
          <Card title="By month">
            <div className="-mx-5 -mt-5 overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="bg-slate-50 text-left text-xs text-slate-500">
                  <tr>
                    <th className="px-5 py-2.5 font-medium">Month</th>
                    {COLUMNS.map((c) => <th key={c} className="px-3 py-2.5 text-right font-medium">{data.metrics[c]}</th>)}
                    <th />
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {data.months.map((m) => (
                    <tr key={m.month} className={m.month === data.month ? "bg-brand-soft/40" : ""}>
                      <td className="px-5 py-2.5">
                        <button className="font-medium text-slate-900 hover:text-brand" onClick={() => setMonth(m.month)}>{monthName(m.month)}</button>
                      </td>
                      {COLUMNS.map((c) => <td key={c} className="px-3 py-2.5 text-right tabular-nums text-slate-700">{fmt(m[c] ?? 0)}</td>)}
                      <td className="px-5 py-2.5 text-right"><Button variant="ghost" onClick={() => void csv(m.month)}>CSV</Button></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
          <Card title={`Model requests per day, ${monthName(data.month)}`}>
            {data.days.length === 0 ? <p className="text-sm text-slate-500">Nothing used this month.</p> : (
              <ul className="space-y-1.5">
                {data.days.map((d) => (
                  <li key={d.day} className="grid grid-cols-[6rem_1fr_6rem] items-center gap-3 text-sm">
                    <span className="tabular-nums text-slate-500">{d.day}</span>
                    <span className="h-3 rounded bg-brand" style={{ width: `${Math.max(1, (100 * d.model_requests) / peak)}%` }} />
                    <span className="text-right tabular-nums text-slate-700">{fmt(d.model_requests)}</span>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
      )}
    </>
  );
}
