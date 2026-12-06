import { cn } from "@/lib/utils";
import type { Criterion, Evaluation } from "@/types/interviews";

export const CRITERIA: { key: Criterion; label: string }[] = [
  { key: "technical_correctness", label: "Technical correctness" },
  { key: "conceptual_understanding", label: "Conceptual understanding" },
  { key: "clarity", label: "Clarity" },
  { key: "relevance", label: "Relevance" },
  { key: "depth", label: "Depth" },
  { key: "communication", label: "Communication" },
];

/** A 1–5 score as five steps. */
export function Steps({ score, label }: { score: number | null; label: string }) {
  if (score == null) return <span className="text-xs text-muted-foreground">Not applicable</span>;
  return (
    <span className="inline-flex items-center gap-2" role="img" aria-label={`${label}: ${score} of 5`}>
      <span className="flex gap-0.5" aria-hidden>
        {[1, 2, 3, 4, 5].map((i) => (
          <span
            key={i}
            className={cn(
              "h-2 w-4 rounded-sm",
              i <= Math.round(score) ? (score >= 4 ? "bg-moss" : score >= 3 ? "bg-signal" : "bg-rust") : "bg-muted",
            )}
          />
        ))}
      </span>
      <span className="tabular text-sm font-medium">{score}</span>
    </span>
  );
}

export function EvaluationPanel({ ev }: { ev: Evaluation }) {
  const ai = ev.method === "ai_rubric";
  return (
    <section aria-label="Evaluation" className="space-y-4 rounded-lg border bg-card p-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="font-sans text-base font-semibold">{ai ? "How this answer scored" : "Basic checks"}</h3>
        {ev.average != null && (
          <span className="text-sm text-muted-foreground">
            Average <span className="tabular font-display text-2xl font-semibold text-foreground">{ev.average}</span> /
            5
          </span>
        )}
      </div>
      {ev.feedback && <p>{ev.feedback}</p>}
      {ev.subjective && ai && (
        <p className="text-xs text-muted-foreground">
          There&apos;s no single right answer to this kind of question. The scores judge structure, specifics and
          relevance, and each one says why.
        </p>
      )}
      {ai && (
        <table className="w-full text-sm">
          <caption className="sr-only">Rubric scores</caption>
          <tbody>
            {CRITERIA.map((c) => {
              const s = ev.scores[c.key];
              if (!s) return null;
              return (
                <tr key={c.key} className="border-t align-top">
                  <th scope="row" className="w-48 py-2 pr-3 text-left font-medium">
                    {c.label}
                  </th>
                  <td className="w-40 py-2">
                    <Steps score={s.score} label={c.label} />
                  </td>
                  <td className="py-2 text-muted-foreground">{s.score != null ? s.reason : ""}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
      <div className="grid gap-4 sm:grid-cols-2">
        {ev.strengths.length > 0 && (
          <div>
            <h4 className="text-sm font-semibold">What worked</h4>
            <ul className="mt-1 list-disc space-y-0.5 pl-5 text-sm">
              {ev.strengths.map((s) => (
                <li key={s}>{s}</li>
              ))}
            </ul>
          </div>
        )}
        {ev.improvements.length > 0 && (
          <div>
            <h4 className="text-sm font-semibold">To improve</h4>
            <ul className="mt-1 list-disc space-y-0.5 pl-5 text-sm">
              {ev.improvements.map((s) => (
                <li key={s}>{s}</li>
              ))}
            </ul>
          </div>
        )}
      </div>
      {ev.improved_answer && (
        <div>
          <h4 className="text-sm font-semibold">A stronger version, using only what you said</h4>
          <p className="mt-1 rounded-md bg-muted p-3 text-sm">{ev.improved_answer}</p>
        </div>
      )}
      {ev.improved_answer_withheld.length > 0 && (
        <p className="text-xs text-muted-foreground">
          A rewritten answer was held back because it added things you didn&apos;t say:{" "}
          {ev.improved_answer_withheld.join(" ")}
        </p>
      )}
    </section>
  );
}
