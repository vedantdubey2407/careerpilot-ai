import { cn } from "@/lib/utils";

/** Heading-marker mark: an amber pointer on ink, like a course indicator. */
export function LogoMark({ className, inverted = false }: { className?: string; inverted?: boolean }) {
  return (
    <svg viewBox="0 0 32 32" aria-hidden="true" className={cn("size-7", className)}>
      <rect width="32" height="32" rx="7" fill={inverted ? "#24345A" : "#14213D"} />
      <path d="M16 5 L21 22 L16 18.5 L11 22 Z" fill="#F2A900" />
      <circle cx="16" cy="26" r="1.6" fill="#F6F8FB" />
    </svg>
  );
}

export function Logo({ className, inverted = false }: { className?: string; inverted?: boolean }) {
  return (
    <span className={cn("inline-flex items-center gap-2", className)}>
      <LogoMark inverted={inverted} />
      <span
        className={cn("font-display text-xl font-semibold tracking-tight", inverted ? "text-white" : "text-foreground")}
      >
        CareerPilot
      </span>
    </span>
  );
}
