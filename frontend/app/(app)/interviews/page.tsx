import type { Metadata } from "next";
import { Suspense } from "react";

import { InterviewsView } from "@/components/interviews/interviews-view";

export const metadata: Metadata = { title: "Mock interviews" };

export default function Page() {
  return (
    <Suspense>
      <InterviewsView />
    </Suspense>
  );
}
