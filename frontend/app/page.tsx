"use client";

import Link from "next/link";

import { Logo } from "@/components/brand/logo";
import { DEFAULT_WEIGHTS, WeightBar } from "@/components/dashboard/weight-bar";
import { ThemeToggle } from "@/components/layout/theme-toggle";
import { Button } from "@/components/ui/button";
import { useSystemStatus } from "@/hooks/use-profile";
import { useAuth } from "@/lib/auth";

const CAPABILITIES = [
  {
    title: "Resume you can check",
    body: "Your PDF or DOCX becomes a structured profile. Each skill is linked to the project or role that shows it, and you can correct anything the parser got wrong.",
  },
  {
    title: "Real postings only",
    body: "Jobs come from Adzuna, Remotive, Arbeitnow and public Greenhouse and Lever boards, and every card links back to the original posting.",
  },
  {
    title: "Search by meaning and keyword",
    body: "Vector and full-text search run together, so 'FastAPI internship' also finds the posting that only says 'Python web APIs'.",
  },
  {
    title: "Gaps become a plan",
    body: "The skills you're missing turn into milestones, projects and mock interview questions, all based on the jobs you actually want.",
  },
];

const PROMISES = [
  "No made-up jobs. If no job source is connected, you see an empty list and the reason why.",
  "Nothing gets added to your resume. Rewrites only rephrase what you've already done.",
  "No placement-chance percentages. A score shows fit against one posting, not your odds of getting hired.",
  "'Not on your resume' and 'you don't know it' are treated as different things.",
];

export default function LandingPage() {
  const { status } = useAuth();
  const system = useSystemStatus();
  const authed = status === "authenticated";

  return (
    <div className="min-h-dvh">
      <header className="mx-auto flex max-w-6xl items-center justify-between px-6 py-5">
        <Logo />
        <nav className="flex items-center gap-2" aria-label="Account">
          <ThemeToggle />
          {authed ? (
            <Button asChild>
              <Link href="/dashboard">Open dashboard</Link>
            </Button>
          ) : (
            <>
              <Button asChild variant="ghost" className="hidden sm:inline-flex">
                <Link href="/login">Sign in</Link>
              </Button>
              <Button asChild>
                <Link href="/register">Create account</Link>
              </Button>
            </>
          )}
        </nav>
      </header>

      <main>
        <section className="mx-auto grid max-w-6xl gap-14 px-6 pt-14 pb-20 lg:grid-cols-[minmax(0,6fr)_minmax(0,5fr)] lg:items-end lg:pt-24">
          <div className="space-y-7">
            <h1 className="text-6xl leading-[0.95] font-semibold sm:text-7xl lg:text-8xl">
              Know why a job fits before you apply.
            </h1>
            <p className="max-w-xl text-lg text-muted-foreground">
              CareerPilot reads your resume, compares it with real job postings, and shows the skills that matched, the
              ones that didn&apos;t, and what to learn next. Built for students and early-career engineers.
            </p>
            <div className="flex flex-wrap gap-3">
              <Button asChild size="lg">
                <Link href={authed ? "/dashboard" : "/register"}>
                  {authed ? "Open dashboard" : "Create a free account"}
                </Link>
              </Button>
              {!authed && (
                <Button asChild size="lg" variant="outline">
                  <Link href="/login">Sign in</Link>
                </Button>
              )}
            </div>
          </div>

          <div className="rounded-lg border bg-card p-6 sm:p-8">
            <p className="font-display text-2xl font-semibold">The match score, in full</p>
            <p className="mt-1 mb-6 text-sm text-muted-foreground">
              No black box. Each score is these five parts added up, and you can open any match to see all of them.
            </p>
            <WeightBar weights={system.data?.scoring_weights ?? DEFAULT_WEIGHTS} />
          </div>
        </section>

        <section className="border-t bg-card">
          <div className="mx-auto grid max-w-6xl gap-x-12 gap-y-10 px-6 py-16 md:grid-cols-2">
            {CAPABILITIES.map((c) => (
              <div key={c.title} className="max-w-lg space-y-2">
                <h2 className="text-3xl font-semibold">{c.title}</h2>
                <p className="text-muted-foreground">{c.body}</p>
              </div>
            ))}
          </div>
        </section>

        <section className="bg-sidebar text-sidebar-foreground">
          <div className="mx-auto grid max-w-6xl gap-10 px-6 py-16 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
            <h2 className="text-4xl font-semibold text-white">What CareerPilot won&apos;t do</h2>
            <ul className="divide-y divide-sidebar-border border-y border-sidebar-border">
              {PROMISES.map((p) => (
                <li key={p} className="py-4">
                  {p}
                </li>
              ))}
            </ul>
          </div>
        </section>
      </main>

      <footer className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-6 py-8 text-sm text-muted-foreground">
        <Logo />
        <span>Open source on GitHub. Your resume stays private to your account.</span>
      </footer>
    </div>
  );
}
