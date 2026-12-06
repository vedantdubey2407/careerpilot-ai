"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api/client";
import { useAuth } from "@/lib/auth";
import type { Evaluation, InterviewSession, QuestionCategory } from "@/types/interviews";

export function useInterviewHistory() {
  const { status } = useAuth();
  return useQuery({
    queryKey: ["interviews"],
    queryFn: () => api<InterviewSession[]>("/interviews/history"),
    enabled: status === "authenticated",
  });
}

export function useInterview(id: string | null) {
  const { status } = useAuth();
  return useQuery({
    queryKey: ["interviews", id],
    queryFn: () => api<InterviewSession>(`/interviews/${id}`),
    enabled: status === "authenticated" && !!id,
  });
}

export function useStartInterview() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (b: { role?: string; job_id?: string; count?: number; categories?: QuestionCategory[] }) =>
      api<InterviewSession>("/interviews/start", { method: "POST", body: b }),
    onSuccess: (s) => {
      qc.setQueryData(["interviews", s.id], s);
      qc.invalidateQueries({ queryKey: ["interviews"], exact: true });
    },
  });
}

export function useAnswer(sessionId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (b: { question_id: string; answer: string }) =>
      api<{ evaluation: Evaluation; session: InterviewSession }>("/interviews/answer", {
        method: "POST",
        body: { session_id: sessionId, ...b },
      }),
    onSuccess: (r) => qc.setQueryData(["interviews", sessionId], r.session),
  });
}

export function useFinishInterview(sessionId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () =>
      api<InterviewSession>("/interviews/evaluate", { method: "POST", body: { session_id: sessionId } }),
    onSuccess: (s) => {
      qc.setQueryData(["interviews", sessionId], s);
      qc.invalidateQueries({ queryKey: ["interviews"], exact: true });
    },
  });
}

export function useDeleteInterview() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api(`/interviews/${id}`, { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["interviews"] }),
  });
}
