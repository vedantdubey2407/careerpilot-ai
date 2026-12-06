import type { Metadata } from "next";
import { Suspense } from "react";

import { RoadmapView } from "@/components/career/roadmap-view";

export const metadata: Metadata = { title: "Roadmap" };

export default function Page() {
  return (
    <Suspense>
      <RoadmapView />
    </Suspense>
  );
}
