"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { cx } from "./ui";

export type Release = { id: string; label: string; blurb: string };

/** The frozen set whose results a page shows; kept in the URL as ?set=. */
export function useRelease() {
  const [set, setSet] = useState("v1");
  const [releases, setReleases] = useState<Release[]>([]);
  useEffect(() => {
    const fromUrl = new URLSearchParams(window.location.search).get("set");
    if (fromUrl) setSet(fromUrl);
    api<Release[]>("/api/results/sets").then(setReleases).catch(() => setReleases([]));
  }, []);
  const choose = (id: string) => {
    setSet(id);
    const url = new URL(window.location.href);
    if (id === "v1") url.searchParams.delete("set");
    else url.searchParams.set("set", id);
    window.history.replaceState(null, "", url);
  };
  return { set, releases, choose, current: releases.find((r) => r.id === set) };
}

export function ReleasePicker({ set, releases, choose }: { set: string; releases: Release[]; choose: (id: string) => void }) {
  if (releases.length < 2) return null;
  return (
    <div className="mb-6 inline-flex gap-1 rounded-xl bg-slate-100 p-1" role="tablist" aria-label="Task set">
      {releases.map((r) => (
        <button key={r.id} role="tab" aria-selected={set === r.id} onClick={() => choose(r.id)} title={r.blurb}
          className={cx("rounded-lg px-4 py-1.5 text-sm font-medium transition",
            set === r.id ? "bg-white text-slate-900 shadow-sm" : "text-slate-600 hover:text-slate-900")}>
          {r.label}
        </button>
      ))}
    </div>
  );
}
