import { PARTS, SHADES } from "@/components/dashboard/weight-bar";
import { cn } from "@/lib/utils";
import type { ComponentKey, ComponentScore } from "@/types/recommendations";

/** The match score as built: each segment is the points one component contributed (out of 100). */
export function ScoreBar({
  components,
  score,
  className,
}: {
  components: Record<ComponentKey, ComponentScore>;
  score: number;
  className?: string;
}) {
  const label = PARTS.map((p) => {
    const c = components[p.key];
    return c.score == null ? `${p.label} unavailable` : `${p.label} ${c.contribution.toFixed(1)} points`;
  }).join(", ");
  return (
    <div
      className={cn("flex h-2.5 w-full overflow-hidden rounded-sm bg-muted", className)}
      role="img"
      aria-label={`${Math.round(score)} of 100: ${label}`}
    >
      {PARTS.map((p, i) => (
        <div
          key={p.key}
          className={cn(SHADES[i], "h-full border-r border-background last:border-r-0")}
          style={{ width: `${Math.max(0, components[p.key].contribution)}%` }}
        />
      ))}
    </div>
  );
}

export function band(score: number): { word: string; tone: string } {
  if (score >= 75) return { word: "Strong", tone: "text-moss" };
  if (score >= 60) return { word: "Good", tone: "text-foreground" };
  if (score >= 45) return { word: "Partial", tone: "text-muted-foreground" };
  return { word: "Weak", tone: "text-rust" };
}
