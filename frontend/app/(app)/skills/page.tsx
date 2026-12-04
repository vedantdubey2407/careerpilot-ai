import type { Metadata } from "next";

import { PlannedFeature } from "@/components/common/planned-feature";
import { NAV } from "@/lib/nav";

export const metadata: Metadata = { title: "Skill gaps" };

export default function Page() {
  return <PlannedFeature item={NAV.find((n) => n.href === "/skills")!} />;
}
