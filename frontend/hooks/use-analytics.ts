"use client";

import { useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api/client";
import { useAuth } from "@/lib/auth";
import type { AIUsage, Analytics } from "@/types/analytics";

export function useAnalytics(weeks: number) {
  const { status } = useAuth();
  return useQuery({
    queryKey: ["analytics", weeks],
    queryFn: () => api<Analytics>(`/analytics?weeks=${weeks}`),
    enabled: status === "authenticated",
    // Numbers must reflect what you just did elsewhere in the app.
    staleTime: 0,
    refetchOnMount: "always",
  });
}

export function useAIUsage(days: number) {
  const { status } = useAuth();
  return useQuery({
    queryKey: ["analytics", "ai", days],
    queryFn: () => api<AIUsage>(`/analytics/ai-usage?days=${days}`),
    enabled: status === "authenticated",
    staleTime: 0,
    refetchOnMount: "always",
  });
}
