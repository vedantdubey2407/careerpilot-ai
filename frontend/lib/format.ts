import type { Salary } from "@/types/jobs";

export function relativeDate(iso: string | null): string | null {
  if (!iso) return null;
  const days = Math.floor((Date.now() - new Date(iso).getTime()) / 86_400_000);
  if (days <= 0) return "today";
  if (days === 1) return "yesterday";
  if (days < 30) return `${days} days ago`;
  const months = Math.floor(days / 30);
  return months === 1 ? "a month ago" : `${months} months ago`;
}

function money(n: number, currency: string | null) {
  if (currency === "INR") {
    if (n >= 100_000) return `₹${(n / 100_000).toFixed(n % 100_000 ? 1 : 0)}L`;
    return `₹${Math.round(n / 1000)}k`;
  }
  const sym = currency === "USD" ? "$" : currency === "EUR" ? "€" : currency === "GBP" ? "£" : "";
  const v = n >= 1000 ? `${Math.round(n / 1000)}k` : `${n}`;
  return sym ? `${sym}${v}` : `${v} ${currency ?? ""}`.trim();
}

export function formatSalary(s: Salary | null): string | null {
  if (!s || (s.min == null && s.max == null)) return null;
  const range =
    s.min != null && s.max != null && s.min !== s.max
      ? `${money(s.min, s.currency)}–${money(s.max, s.currency)}`
      : money((s.min ?? s.max) as number, s.currency);
  const per =
    s.period === "month" ? " a month" : s.period === "hour" ? " an hour" : s.period === "year" ? " a year" : "";
  return `${range}${per}`;
}

/** "5 Dec 2026" */
export function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
}
