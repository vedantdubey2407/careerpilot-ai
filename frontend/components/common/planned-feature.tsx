import Link from "next/link";

import { PageHeader } from "@/components/layout/app-shell";
import { Button } from "@/components/ui/button";
import type { NavItem } from "@/lib/nav";

/**
 * Honest placeholder for pages whose backend isn't built yet. Shows no sample data,
 * per the project rule that every visible feature is either working or labelled as planned.
 */
export function PlannedFeature({ item }: { item: NavItem }) {
  const Icon = item.icon;
  return (
    <>
      <PageHeader title={item.label} description={item.description} />
      <section className="px-6 py-10 lg:px-10">
        <div className="flex max-w-xl gap-4 rounded-lg border border-dashed p-6">
          <Icon className="mt-0.5 size-6 shrink-0 text-muted-foreground" aria-hidden />
          <div className="space-y-3">
            <p className="font-medium">This part of CareerPilot isn&apos;t available yet.</p>
            <p className="text-sm text-muted-foreground">
              It ships in build phase {item.phase}. Until then this page stays empty rather than show sample data. Keep
              your goals and preferences up to date so it works for you on day one.
            </p>
            <div className="flex gap-2">
              <Button asChild size="sm">
                <Link href="/settings">Update preferences</Link>
              </Button>
              <Button asChild size="sm" variant="outline">
                <Link href="/dashboard">Back to dashboard</Link>
              </Button>
            </div>
          </div>
        </div>
      </section>
    </>
  );
}
