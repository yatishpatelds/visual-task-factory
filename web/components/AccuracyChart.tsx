"use client";

import { Bar, BarChart, CartesianGrid, ErrorBar, LabelList, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { interval, modelColor, modelName, type ByModel, pct } from "@/lib/api";

export type Group = { name: string; results: ByModel };

/** Grouped bars: one group per category, one bar per model, accuracy in percent. */
export function AccuracyChart({ groups, models, height = 300 }: { groups: Group[]; models: string[]; height?: number }) {
  const data = groups.map((g) => {
    const row: Record<string, string | number> = { name: g.name };
    for (const m of models) {
      row[m] = pct(g.results[m]);
      row[`${m}__n`] = g.results[m]?.total ?? 0;
      row[`${m}__ci`] = interval(g.results[m]);
      const t = g.results[m];
      // Error bars: the 95% interval, as distances below and above the bar.
      if (t?.total && t.low !== undefined && t.high !== undefined)
        (row as Record<string, unknown>)[`${m}__err`] = [
          Math.max(0, (100 * t.correct) / t.total - 100 * t.low), Math.max(0, 100 * t.high - (100 * t.correct) / t.total)];
    }
    return row;
  });
  return (
    <div style={{ height }} className="w-full">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 24, right: 8, bottom: 4, left: -16 }} barGap={4} barCategoryGap="22%">
          <CartesianGrid vertical={false} stroke="#e8ecf1" />
          <XAxis dataKey="name" tickLine={false} axisLine={{ stroke: "#cbd5e1" }} tick={{ fill: "#334155", fontSize: 12 }} />
          <YAxis domain={[0, 100]} ticks={[0, 25, 50, 75, 100]} tickLine={false} axisLine={false}
            tick={{ fill: "#94a3b8", fontSize: 11 }} unit="%" />
          <Tooltip cursor={{ fill: "#f1f5f9" }}
            formatter={(value, name, item) => {
              const row = item?.payload as Record<string, number | string> | undefined;
              const n = row?.[`${name}__n`];
              const ci = row?.[`${name}__ci`];
              return [`${value}%${n ? ` of ${n}` : ""}${ci ? ` (95%: ${ci})` : ""}`, modelName(String(name))];
            }}
            contentStyle={{ borderRadius: 12, border: "1px solid #e2e8f0", fontSize: 12 }} />
          <Legend formatter={(v) => <span className="text-xs text-slate-700">{modelName(String(v))}</span>}
            itemSorter={(item) => models.indexOf(String(item.dataKey))} iconType="circle" iconSize={8} />
          {models.map((m) => (
            <Bar key={m} dataKey={m} fill={modelColor(m, models)} radius={[6, 6, 0, 0]} maxBarSize={48}>
              {/* The value sits inside the bar, clear of the interval's whisker; short bars have it above. */}
              <LabelList dataKey={m} position="insideBottom" formatter={(v) => (Number(v) >= 20 ? `${v}%` : "")}
                style={{ fill: "#ffffff", fontSize: 11, fontWeight: 600 }} />
              <LabelList dataKey={m} position="top" formatter={(v) => (Number(v) < 20 ? `${v}%` : "")}
                style={{ fill: "#334155", fontSize: 11, fontWeight: 600 }} />
              <ErrorBar dataKey={`${m}__err`} width={4} strokeWidth={1} stroke="#475569" direction="y" />
            </Bar>
          ))}
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
