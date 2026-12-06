import type { Metadata } from "next";
import { Suspense } from "react";

import { SkillsView } from "@/components/career/skills-view";

export const metadata: Metadata = { title: "Skill gaps" };

export default function Page() {
  return (
    <Suspense>
      <SkillsView />
    </Suspense>
  );
}
