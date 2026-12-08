"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Badge, Card, Skeleton, scoreTone } from "@/components/ui";
import { api, modelColor, modelName, orderModels, pct, type Summary } from "@/lib/api";

const FAMILIES = [
  { id: "charts", label: "Charts", sample: "charts-0001", text: "Bar, line and pie charts: a bar's value, the highest category, a difference, a line's peak, a slice's share." },
  { id: "documents", label: "Invoices", sample: "documents-0000", text: "Totals, dates, invoice numbers and line items, on upright or tilted pages with blur, noise and faded ink." },
  { id: "diagrams", label: "Diagrams", sample: "diagrams-0001", text: "Shape scenes and node-link graphs: count shapes, name a colour, a node's degree, whether two nodes link." },
  { id: "tables", label: "Tables", image: "/api/tasks/tables/2026/1/image.png", text: "Data tables with and without rules: a cell, the highest or lowest row, a column's total, a count above a threshold." },
];

const STEPS = [
  { title: "Generate", text: "Draw each image from data the generator chose, with every difficulty setting recorded." },
  { title: "Validate", text: "Five deterministic checks on every task before any model sees it." },
  { title: "Evaluate", text: "Ask each model through any OpenAI-compatible endpoint; grade every reply by code." },
  { title: "Report", text: "Accuracy by model, family, question type and difficulty dial." },
];

export default function Overview() {
  const [summary, setSummary] = useState<Summary | null>(null);
  useEffect(() => {
    api<Summary>("/api/results/summary").then(setSummary).catch(() => setSummary(null));
  }, []);
  const models = summary ? orderModels(summary.models) : [];

  return (
    <div className="space-y-16">
      <section className="grid items-center gap-10 lg:grid-cols-2">
        <div>
          <Badge tone="accent">Innodata AI Hackathon · Challenge 02</Badge>
          <h1 className="mt-5 text-4xl font-semibold leading-tight tracking-tight text-slate-900 sm:text-5xl">
            Find where vision models <span className="text-brand">misread images</span>.
          </h1>
          <p className="mt-5 text-lg leading-relaxed text-slate-600">
            Visual Task Factory generates questions about charts, invoices, diagrams and tables whose correct answer is
            <strong className="font-semibold text-slate-900"> known by construction</strong>. Every task is checked by
            code, every reply is graded by code, and every difficulty setting is recorded, so you see exactly which
            conditions break a model.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Link href="/playground" className="rounded-lg bg-brand px-5 py-2.5 text-sm font-semibold text-white shadow-sm hover:bg-brand-dark">
              Try the playground
            </Link>
            <Link href="/results" className="rounded-lg bg-white px-5 py-2.5 text-sm font-semibold text-slate-800 ring-1 ring-inset ring-slate-300 hover:bg-slate-50">
              See the results
            </Link>
          </div>
        </div>
        <Card>
          <p className="text-sm font-medium text-slate-500">Submitted run</p>
          {summary ? (
            <>
              <div className="mt-2 grid grid-cols-3 gap-4 border-b border-slate-100 pb-5">
                <div><p className="text-3xl font-semibold">{summary.tasks}</p><p className="text-xs text-slate-500">tasks, all checks passed</p></div>
                <div><p className="text-3xl font-semibold">{summary.replies}</p><p className="text-xs text-slate-500">replies graded by code</p></div>
                <div><p className="text-3xl font-semibold">{summary.errors}</p><p className="text-xs text-slate-500">failed requests</p></div>
              </div>
              <div className="mt-5 space-y-4">
                {models.map((m) => {
                  const p = pct(summary.overall[m]);
                  return (
                    <div key={m}>
                      <div className="mb-1.5 flex items-center justify-between text-sm">
                        <span className="font-medium text-slate-800">{modelName(m)}</span>
                        <Badge tone={scoreTone(p)}>{p}% correct</Badge>
                      </div>
                      <div className="h-2.5 rounded-full bg-slate-100">
                        <div className="h-2.5 rounded-full" style={{ width: `${p}%`, background: modelColor(m, models) }} />
                      </div>
                    </div>
                  );
                })}
              </div>
            </>
          ) : (
            <div className="mt-3 space-y-3"><Skeleton className="h-16" /><Skeleton className="h-6" /><Skeleton className="h-6" /></div>
          )}
        </Card>
      </section>

      <section>
        <h2 className="text-xl font-semibold text-slate-900">Four image families</h2>
        <p className="mt-1 text-slate-600">27 question types, each with recorded difficulty dials, all drawn and checked by code.</p>
        <div className="mt-6 grid gap-6 sm:grid-cols-2 lg:grid-cols-4">
          {FAMILIES.map((f) => (
            <Link key={f.id} href={`/playground?family=${f.id}`}
              className="group overflow-hidden rounded-2xl bg-white shadow-sm ring-1 ring-slate-200 transition hover:-translate-y-0.5 hover:shadow-md">
              <div className="flex h-44 items-center justify-center border-b border-slate-100 bg-white p-3">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={f.image ?? `/api/results/tasks/${f.sample}/image.png`} alt={`Example ${f.label.toLowerCase()} task`}
                  className="max-h-full object-contain" />
              </div>
              <div className="p-5">
                <h3 className="font-semibold text-slate-900 group-hover:text-brand">{f.label}</h3>
                <p className="mt-1.5 text-sm leading-relaxed text-slate-600">{f.text}</p>
              </div>
            </Link>
          ))}
        </div>
      </section>

      <section>
        <h2 className="text-xl font-semibold text-slate-900">How it works</h2>
        <ol className="mt-6 grid gap-4 md:grid-cols-4">
          {STEPS.map((s, i) => (
            <li key={s.title} className="rounded-2xl bg-white p-5 shadow-sm ring-1 ring-slate-200">
              <span className="flex h-8 w-8 items-center justify-center rounded-full bg-brand-soft text-sm font-semibold text-brand">{i + 1}</span>
              <h3 className="mt-3 font-semibold text-slate-900">{s.title}</h3>
              <p className="mt-1 text-sm leading-relaxed text-slate-600">{s.text}</p>
            </li>
          ))}
        </ol>
      </section>

      <section className="rounded-2xl bg-ink p-8 text-white sm:p-10">
        <h2 className="text-xl font-semibold">What the submitted run found</h2>
        <div className="mt-6 grid gap-6 md:grid-cols-3">
          <div><p className="text-3xl font-semibold text-accent">21%</p><p className="mt-1 text-sm text-slate-300">Haiku 4.5 on &ldquo;how many shapes in total&rdquo;. Every wrong count is too high.</p></div>
          <div><p className="text-3xl font-semibold text-accent">1 of 9</p><p className="mt-1 text-sm text-slate-300">tilted invoices where Haiku 4.5 names the priciest item, against 10 of 11 upright.</p></div>
          <div><p className="text-3xl font-semibold text-accent">3 errors</p><p className="mt-1 text-sm text-slate-300">for Sonnet 5.5 in 300 tasks, all on tilted or noisy invoices.</p></div>
        </div>
        <Link href="/explorer" className="mt-8 inline-block text-sm font-semibold text-white underline decoration-accent underline-offset-4">
          Browse every task and reply →
        </Link>
      </section>
    </div>
  );
}
