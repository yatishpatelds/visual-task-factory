import type { Metadata } from "next";
import type { ReactNode } from "react";
import { Nav } from "@/components/Nav";
import { REPO_URL } from "@/lib/site";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "Visual Task Factory", template: "%s · Visual Task Factory" },
  description:
    "Visual questions with answers known by construction, checked and graded by code, to measure where vision models misread charts, invoices, diagrams and tables.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body className="flex min-h-screen flex-col font-sans">
        <Nav />
        <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-10 sm:px-6 lg:px-8">{children}</main>
        <footer className="border-t border-slate-200 bg-white">
          <div className="mx-auto flex max-w-7xl flex-col gap-2 px-4 py-6 text-sm text-slate-500 sm:flex-row sm:items-center sm:justify-between sm:px-6 lg:px-8">
            <p>Visual Task Factory · Innodata AI Hackathon, Challenge 02 · by Yatish Patel</p>
            <a href={REPO_URL} className="hover:text-slate-800" target="_blank" rel="noreferrer">
              Source on GitHub
            </a>
          </div>
        </footer>
      </body>
    </html>
  );
}
