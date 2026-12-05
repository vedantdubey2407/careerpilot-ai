"use client";

import { Check, Loader2, TriangleAlert } from "lucide-react";

import { PARTS, SHADES } from "@/components/dashboard/weight-bar";
import { useRecommendationDetail } from "@/hooks/use-recommendations";
import { cn } from "@/lib/utils";
import type { Recommendation } from "@/types/recommendations";

const IMPORTANCE: Record<string, string> = { required: "Required", preferred: "Preferred", mentioned: "Mentioned" };

/** The full calculation for one match. Skill-level rows load on open. */
export function MatchBreakdown({ rec, open }: { rec: Recommendation; open: boolean }) {
  const detail = useRecommendationDetail(rec.id, open);
  const skills = detail.data?.breakdown.components.skills.details.skills ?? [];
  const notes = PARTS.map((p) => detail.data?.breakdown.components[p.key].details)
    .map((d) => (d && typeof d.note === "string" ? d.note : d && typeof d.reason === "string" ? d.reason : null))
    .filter((n): n is string => !!n);
  // Caps are shown in the table and under the score bar; don't repeat them here.
  const concerns = rec.explanation.concerns.filter((c) => !c.startsWith("Score capped at"));
  const total = PARTS.reduce((s, p) => s + rec.components[p.key].contribution, 0);

  return (
    <div className="mt-3 grid gap-6 rounded-md bg-muted/50 p-4 text-sm lg:grid-cols-2">
      <div className="min-w-0">
        <table className="w-full text-left">
          <caption className="sr-only">Score calculation</caption>
          <thead className="text-xs text-muted-foreground">
            <tr>
              <th scope="col" className="pb-2 font-normal">
                Part
              </th>
              <th scope="col" className="pb-2 pl-4 text-right font-normal">
                Score
              </th>
              <th scope="col" className="pb-2 pl-4 text-right font-normal">
                Weight
              </th>
              <th scope="col" className="pb-2 pl-4 text-right font-normal">
                Points
              </th>
            </tr>
          </thead>
          <tbody className="tabular">
            {PARTS.map((p, i) => {
              const c = rec.components[p.key];
              const redistributed = Math.abs(c.effective_weight - c.weight) > 0.0005;
              return (
                <tr key={p.key} className="border-t border-border/70">
                  <th scope="row" className="py-1.5 font-normal">
                    <span className="flex items-center gap-1.5">
                      <span className={cn("size-2 shrink-0 rounded-[2px]", SHADES[i])} aria-hidden />
                      {p.label}
                    </span>
                  </th>
                  <td className="py-1.5 text-right">{c.score == null ? "n/a" : Math.round(c.score)}</td>
                  <td className="py-1.5 text-right" title={redistributed ? `Configured ${c.weight * 100}%` : undefined}>
                    {Math.round(c.effective_weight * 100)}%{redistributed && "*"}
                  </td>
                  <td className="py-1.5 text-right">{c.contribution.toFixed(1)}</td>
                </tr>
              );
            })}
            {rec.caps_applied.length > 0 && (
              <tr className="border-t-2 border-border">
                <th scope="row" className="pt-2 font-normal">
                  Weighted total
                </th>
                <td />
                <td />
                <td className="pt-2 text-right">{total.toFixed(1)}</td>
              </tr>
            )}
            {rec.caps_applied.map((c) => (
              <tr key={c.rule} className="text-rust">
                <th scope="row" className="pt-1 font-normal">
                  Capped: {c.reason}
                </th>
                <td />
                <td />
                <td className="pt-1 text-right">≤ {c.cap}</td>
              </tr>
            ))}
            <tr className="border-t-2 border-border font-medium">
              <th scope="row" className="pt-2 font-medium">
                Match score
              </th>
              <td />
              <td />
              <td className="pt-2 text-right">{rec.score.toFixed(1)}</td>
            </tr>
          </tbody>
        </table>
        {PARTS.some((p) => rec.components[p.key].score == null) && (
          <p className="mt-2 text-xs text-muted-foreground">
            * A part that couldn&apos;t be scored for this posting is left out, and its weight is shared among the
            others.
          </p>
        )}
        {notes.length > 0 && (
          <ul className="mt-3 space-y-1 text-xs text-muted-foreground">
            {notes.map((n) => (
              <li key={n}>{n}</li>
            ))}
          </ul>
        )}
      </div>

      <div className="min-w-0 space-y-4">
        {rec.explanation.positives.length > 0 && (
          <ul className="space-y-1">
            {rec.explanation.positives.map((p) => (
              <li key={p} className="flex gap-2">
                <Check className="mt-0.5 size-4 shrink-0 text-moss" aria-hidden />
                <span>{p}</span>
              </li>
            ))}
          </ul>
        )}
        {concerns.length > 0 && (
          <ul className="space-y-1">
            {concerns.map((c) => (
              <li key={c} className="flex gap-2">
                <TriangleAlert className="mt-0.5 size-4 shrink-0 text-rust" aria-hidden />
                <span>{c}</span>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="min-w-0 lg:col-span-2">
        <h4 className="mb-2 text-xs text-muted-foreground">How each skill in the posting was counted</h4>
        {detail.isPending ? (
          <p className="flex items-center gap-2 text-muted-foreground">
            <Loader2 className="size-4 animate-spin" aria-hidden /> Loading
          </p>
        ) : detail.isError ? (
          <p role="alert" className="text-destructive">
            Couldn&apos;t load the skill details.
          </p>
        ) : skills.length === 0 ? (
          <p className="text-muted-foreground">The posting lists no skills we recognise.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[28rem] text-left">
              <thead className="text-xs text-muted-foreground">
                <tr>
                  <th scope="col" className="pb-1 font-normal">
                    Skill
                  </th>
                  <th scope="col" className="pb-1 font-normal">
                    In the posting
                  </th>
                  <th scope="col" className="pb-1 font-normal">
                    On your profile
                  </th>
                  <th scope="col" className="pb-1 text-right font-normal">
                    Credit
                  </th>
                </tr>
              </thead>
              <tbody>
                {skills.map((s) => (
                  <tr key={s.skill} className="border-t border-border/70">
                    <td className="py-1">{s.skill}</td>
                    <td className="py-1 text-muted-foreground">
                      {IMPORTANCE[s.importance]} (×{s.weight})
                    </td>
                    <td className={cn("py-1", s.strength === 0 ? "text-rust" : "text-foreground")}>{s.basis}</td>
                    <td className="tabular py-1 text-right">{Math.round(s.strength * 100)}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
