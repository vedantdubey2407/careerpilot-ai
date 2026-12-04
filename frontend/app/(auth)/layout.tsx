import Link from "next/link";

import { RedirectIfAuthed } from "@/components/common/route-guard";
import { Logo } from "@/components/brand/logo";

export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <RedirectIfAuthed>
      <div className="grid min-h-dvh lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
        <aside className="relative hidden overflow-hidden bg-sidebar p-10 text-sidebar-foreground lg:flex lg:flex-col">
          <Link href="/" aria-label="CareerPilot home">
            <Logo inverted />
          </Link>
          <div className="mt-auto max-w-md space-y-4">
            <p className="font-display text-4xl leading-tight font-semibold text-white">
              Every match score shows its working.
            </p>
            <p className="text-sidebar-foreground">
              CareerPilot compares your resume with real postings and tells you which skills matched, which are missing,
              and how each part of the score was weighted.
            </p>
          </div>
          {/* Course-line motif: a dashed heading track ending at an amber marker */}
          <svg
            aria-hidden
            className="pointer-events-none absolute -top-10 -right-24 h-[120%] w-auto opacity-40"
            viewBox="0 0 300 600"
            fill="none"
          >
            <path
              d="M260 600 C 120 470, 260 300, 120 160 S 40 40, 90 0"
              stroke="#3b5288"
              strokeWidth="2"
              strokeDasharray="6 10"
            />
            <circle cx="120" cy="160" r="6" fill="#F2A900" />
          </svg>
        </aside>
        <div className="flex flex-col px-6 py-8 sm:px-10">
          <Link href="/" className="lg:hidden" aria-label="CareerPilot home">
            <Logo />
          </Link>
          <div className="mx-auto flex w-full max-w-sm flex-1 flex-col justify-center py-10">{children}</div>
        </div>
      </div>
    </RedirectIfAuthed>
  );
}
