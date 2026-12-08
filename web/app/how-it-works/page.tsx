import type { Metadata } from "next";
import { Card, PageHeader } from "@/components/ui";
import { REPO_URL } from "@/lib/site";

export const metadata: Metadata = { title: "How it works" };

const STEPS = [
  { cmd: "vtf generate", title: "Generate",
    text: "Each task's seed comes from the set seed, the family and the task index. The family draws image.png from data it chose and writes task.json: the question, the answer, how to grade it, the data, and every difficulty setting." },
  { cmd: "vtf validate", title: "Validate",
    text: "Five deterministic checks run on every task before any model sees it. A failure is reported with its reason, never hidden." },
  { cmd: "vtf evaluate", title: "Evaluate",
    text: "Each model gets the image and the question with the answer format, through any OpenAI-compatible endpoint. Runs are parallel and resume where they stopped; a failed request is recorded and counted as wrong." },
  { cmd: "vtf report", title: "Report",
    text: "Accuracy by model, family, question type and difficulty setting, with charts and examples of wrong answers. No model takes part." },
];

const CHECKS = [
  ["Rebuilds identically", "The seed rebuilds the same pixels and the same question and answer."],
  ["Answer derived from data", "The answer, worked out again from the stored data by code, equals the stored answer."],
  ["Answer well formed", "The answer has the declared type; a label answer is one of at least two options."],
  ["Answer not in question", "The question does not give the answer away."],
  ["Image usable", "The image has a sensible size and is not blank."],
];

const GRADING = [
  ["Numbers", "within a stated tolerance; \"8 × 10²\" and \"8e2\" read as 800"],
  ["Whole numbers", "exactly"],
  ["Dates", "in any clear form: 2025-04-20, 20 April 2025, Apr 20, 2025"],
  ["Options", "exactly one of the listed options; naming two is no answer"],
  ["Text", "exactly, apart from spacing and case"],
];

const LAYERS = [
  ["Next.js web app", "Overview, Playground, Results and Explorer pages (React, TypeScript, Tailwind, Recharts)"],
  ["FastAPI service", "Rebuilds tasks from family, seed and index; runs the checks; asks models with a per-client rate limit and optional password"],
  ["vtf pipeline", "Generators, checks and grading: the same code the command line uses"],
  ["Vision models", "Any OpenAI-compatible endpoint; the submitted run used Claude Sonnet 5.5 and Claude Haiku 4.5"],
];

export default function HowItWorks() {
  return (
    <>
      <PageHeader eyebrow="How it works" title="Answers known by construction, graded by code">
        Business documents are read by vision models every day: charts in reports, totals on invoices, links in
        diagrams. A misread value comes back as a confident wrong number. This pipeline measures which conditions
        cause that, with every difficulty set on purpose and recorded.
      </PageHeader>

      <div className="space-y-6">
        <ol className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
          {STEPS.map((s, i) => (
            <li key={s.cmd} className="rounded-2xl bg-white p-5 shadow-sm ring-1 ring-slate-200">
              <div className="flex items-center gap-3">
                <span className="flex h-8 w-8 items-center justify-center rounded-full bg-brand-soft text-sm font-semibold text-brand">{i + 1}</span>
                <h2 className="font-semibold text-slate-900">{s.title}</h2>
              </div>
              <code className="mt-3 inline-block rounded-md bg-slate-100 px-2 py-1 font-mono text-xs text-slate-700">{s.cmd}</code>
              <p className="mt-3 text-sm leading-relaxed text-slate-600">{s.text}</p>
            </li>
          ))}
        </ol>

        <div className="grid gap-6 lg:grid-cols-2">
          <Card title="The five checks">
            <ul className="space-y-3">
              {CHECKS.map(([t, d]) => (
                <li key={t} className="flex gap-3">
                  <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-emerald-500 text-xs font-bold text-white">✓</span>
                  <div><p className="text-sm font-medium text-slate-800">{t}</p><p className="text-sm text-slate-500">{d}</p></div>
                </li>
              ))}
            </ul>
          </Card>
          <Card title="How replies are graded">
            <p className="mb-4 text-sm text-slate-600">
              The reply&apos;s final line is read first, since models that reason put the answer last; the whole reply
              only if the final line holds no answer of the right kind.
            </p>
            <dl className="divide-y divide-slate-100">
              {GRADING.map(([t, d]) => (
                <div key={t} className="flex gap-4 py-2.5 text-sm">
                  <dt className="w-32 shrink-0 font-medium text-slate-800">{t}</dt>
                  <dd className="text-slate-600">{d}</dd>
                </div>
              ))}
            </dl>
          </Card>
        </div>

        <Card title="Architecture of this app">
          <div className="grid gap-3 md:grid-cols-4">
            {LAYERS.map(([t, d], i) => (
              <div key={t} className="relative rounded-xl bg-slate-50 p-4 ring-1 ring-inset ring-slate-200">
                <p className="text-sm font-semibold text-brand">{t}</p>
                <p className="mt-1 text-sm text-slate-600">{d}</p>
                {i < LAYERS.length - 1 && (
                  <span className="absolute -right-3 top-1/2 z-10 hidden -translate-y-1/2 text-lg text-slate-400 md:block">→</span>
                )}
              </div>
            ))}
          </div>
          <p className="mt-4 text-sm text-slate-600">
            Source code, the 300-task set, every graded reply and the findings are on{" "}
            <a href={REPO_URL} className="font-medium text-brand hover:underline" target="_blank" rel="noreferrer">GitHub</a>.
          </p>
        </Card>
      </div>
    </>
  );
}
