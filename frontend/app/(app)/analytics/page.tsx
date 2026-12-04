import type { Metadata } from "next";

import { PlannedFeature } from "@/components/common/planned-feature";
import { NAV } from "@/lib/nav";

export const metadata: Metadata = { title: "Analytics" };

export default function Page() {
  return <PlannedFeature item={NAV.find((n) => n.href === "/analytics")!} />;
}
