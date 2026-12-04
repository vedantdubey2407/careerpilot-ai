import { cn } from "@/lib/utils";

export const PARTS = [
  { key: "skills", label: "Skills", note: "required and preferred skills found in your resume" },
  { key: "experience", label: "Experience", note: "level, years, internships and projects" },
  { key: "semantic", label: "Semantic fit", note: "embedding similarity of profile and posting" },
  { key: "location", label: "Location", note: "city, remote and hybrid compatibility" },
  { key: "preference", label: "Preferences", note: "role, job type and your feedback" },
] as const;

export type Weights = Record<(typeof PARTS)[number]["key"], number>;

export const DEFAULT_WEIGHTS: Weights = {
  skills: 0.3,
  experience: 0.25,
  semantic: 0.2,
  location: 0.15,
  preference: 0.1,
};

/** One colour per component, in PARTS order. Skills (largest) carries the amber signal. */
export const SHADES = [
  "bg-signal",
  "bg-[#14213d] dark:bg-[#c9d3e6]",
  "bg-[#3b5288]",
  "bg-[#7a8db5]",
  "bg-[#b8c4dc]",
] as const;

/** The real match-score formula as a proportional bar. Skills (largest) carries the amber signal. */
export function WeightBar({
  weights,
  className,
  compact = false,
}: {
  weights: Weights;
  className?: string;
  compact?: boolean;
}) {
  const shades = SHADES;
  return (
    <figure className={cn("w-full", className)}>
      <div
        className="flex h-4 w-full overflow-hidden rounded-sm"
        role="img"
        aria-label={PARTS.map((p) => `${p.label} ${Math.round(weights[p.key] * 100)}%`).join(", ")}
      >
        {PARTS.map((p, i) => (
          <div
            key={p.key}
            className={cn(shades[i], "h-full border-r-2 border-background last:border-r-0")}
            style={{ width: `${weights[p.key] * 100}%` }}
          />
        ))}
      </div>
      {compact ? (
        <dl className="mt-4 grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-5">
          {PARTS.map((p, i) => (
            <div key={p.key} className="min-w-0">
              <dt className="flex items-center gap-1.5 text-sm text-muted-foreground">
                <span className={cn("size-2 shrink-0 rounded-[2px]", shades[i])} aria-hidden />
                {p.label}
              </dt>
              <dd className="tabular font-display text-3xl font-semibold">{Math.round(weights[p.key] * 100)}%</dd>
            </div>
          ))}
        </dl>
      ) : (
        <dl className="mt-5 divide-y border-t">
          {PARTS.map((p, i) => (
            <div key={p.key} className="grid grid-cols-[3.5rem_1fr] items-baseline gap-x-3 py-2.5">
              <dd className="tabular font-display text-3xl leading-none font-semibold">
                {Math.round(weights[p.key] * 100)}%
              </dd>
              <div className="min-w-0">
                <dt className="flex items-center gap-1.5 text-sm font-medium">
                  <span className={cn("size-2 shrink-0 rounded-[2px]", shades[i])} aria-hidden />
                  {p.label}
                </dt>
                <dd className="text-sm text-muted-foreground">{p.note}</dd>
              </div>
            </div>
          ))}
        </dl>
      )}
    </figure>
  );
}
