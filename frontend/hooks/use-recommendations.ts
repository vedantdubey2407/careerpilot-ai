"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api/client";
import { useAuth } from "@/lib/auth";
import type { FeedbackType } from "@/types/jobs";
import type { GenerateResponse, MatchStatus, RecommendationDetail, RecommendationList } from "@/types/recommendations";

export function useRecommendations(status: MatchStatus, page: number) {
  const { status: auth } = useAuth();
  return useQuery({
    queryKey: ["recommendations", status, page],
    queryFn: () => api<RecommendationList>(`/recommendations?status=${status}&page=${page}&page_size=20`),
    enabled: auth === "authenticated",
    placeholderData: keepPreviousData,
  });
}

export function useRecommendationDetail(id: string, enabled: boolean) {
  return useQuery({
    queryKey: ["recommendation", id],
    queryFn: () => api<RecommendationDetail>(`/recommendations/${id}`),
    enabled,
    staleTime: 60_000,
  });
}

function useInvalidateMatches() {
  const qc = useQueryClient();
  return () => {
    qc.invalidateQueries({ queryKey: ["recommendations"] });
    qc.invalidateQueries({ queryKey: ["recommendation"] });
    qc.invalidateQueries({ queryKey: ["job"] });
    qc.invalidateQueries({ queryKey: ["job-search"] });
  };
}

export function useGenerateMatches() {
  const invalidate = useInvalidateMatches();
  return useMutation({
    mutationFn: () => api<GenerateResponse>("/recommendations/generate", { method: "POST" }),
    onSuccess: invalidate,
  });
}

export function useJobFeedback() {
  const invalidate = useInvalidateMatches();
  return useMutation({
    mutationFn: ({ jobId, feedback }: { jobId: string; feedback: FeedbackType | null }) =>
      feedback
        ? api(`/recommendations/feedback`, { method: "POST", body: { job_id: jobId, feedback } })
        : api(`/recommendations/feedback/${jobId}`, { method: "DELETE" }),
    onSuccess: invalidate,
  });
}
