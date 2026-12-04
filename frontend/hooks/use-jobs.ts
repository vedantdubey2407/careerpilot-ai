"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api/client";
import { useAuth } from "@/lib/auth";
import type { JobDetail, SearchCriteria, SearchResponse, SourceStatus } from "@/types/jobs";

export interface SearchParams {
  query: string;
  criteria: SearchCriteria | null;
  page: number;
}

export function useJobSearch(params: SearchParams) {
  const { status } = useAuth();
  return useQuery({
    queryKey: ["job-search", params],
    queryFn: () =>
      api<SearchResponse>("/jobs/search", {
        method: "POST",
        body: { query: params.query, criteria: params.criteria, page: params.page, page_size: 20 },
      }),
    enabled: status === "authenticated",
    placeholderData: keepPreviousData,
  });
}

export function useJob(id: string) {
  const { status } = useAuth();
  return useQuery({
    queryKey: ["job", id],
    queryFn: () => api<JobDetail>(`/jobs/${id}`),
    enabled: status === "authenticated" && !!id,
  });
}

export function useJobSources() {
  const { status } = useAuth();
  return useQuery({
    queryKey: ["job-sources"],
    queryFn: () => api<SourceStatus[]>("/jobs/sources"),
    enabled: status === "authenticated",
    staleTime: 60_000,
  });
}
