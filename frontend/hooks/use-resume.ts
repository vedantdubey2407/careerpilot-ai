"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api/client";
import { useAuth } from "@/lib/auth";
import type { SkillEntry } from "@/types/api";
import type {
  AnalysisReport,
  CandidateProfile,
  Improvement,
  Resume,
  UploadResponse,
  VersionDetail,
} from "@/types/resume";

export const resumesKey = ["resumes"] as const;

function anyPending(list?: Resume[]) {
  return !!list?.some((r) => r.status === "uploaded" || r.status === "processing");
}

export function useResumes() {
  const { status } = useAuth();
  return useQuery({
    queryKey: resumesKey,
    queryFn: () => api<Resume[]>("/resume"),
    enabled: status === "authenticated",
    // Poll while a resume is being processed by the background worker.
    refetchInterval: (q) => (anyPending(q.state.data) ? 2000 : false),
  });
}

export function useVersion(resumeId?: string, versionId?: string) {
  return useQuery({
    queryKey: ["resume-version", resumeId, versionId],
    queryFn: () => api<VersionDetail>(`/resume/${resumeId}/versions/${versionId}`),
    enabled: !!resumeId && !!versionId,
  });
}

function useInvalidateResumeData() {
  const qc = useQueryClient();
  return () => {
    qc.invalidateQueries({ queryKey: resumesKey });
    qc.invalidateQueries({ queryKey: ["resume-version"] });
    qc.invalidateQueries({ queryKey: ["profile"] });
    qc.invalidateQueries({ queryKey: ["candidate"] });
  };
}

export function useUploadResume() {
  const invalidate = useInvalidateResumeData();
  return useMutation({
    mutationFn: (file: File) => {
      const fd = new FormData();
      fd.append("file", file);
      return api<UploadResponse>("/resume/upload", { method: "POST", body: fd });
    },
    onSuccess: invalidate,
  });
}

export function useResumeAction() {
  const invalidate = useInvalidateResumeData();
  return useMutation({
    mutationFn: ({ id, action }: { id: string; action: "primary" | "reprocess" | "delete" }) =>
      action === "delete"
        ? api(`/resume/${id}`, { method: "DELETE" })
        : api<Resume>(`/resume/${id}/${action}`, { method: "POST" }),
    onSuccess: invalidate,
  });
}

export function useAnalyze() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { resume_id: string; version_id?: string; target_role?: string | null }) =>
      api<{ version_id: string; report: AnalysisReport }>("/resume/analyze", { method: "POST", body }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["resume-version"] });
      qc.invalidateQueries({ queryKey: resumesKey });
    },
  });
}

export function useImprove() {
  return useMutation({
    mutationFn: (body: { resume_id: string; kind: Improvement["kind"]; text: string; target_role?: string | null }) =>
      api<Improvement>("/resume/improve", { method: "POST", body }),
  });
}

export function useOptimize() {
  const invalidate = useInvalidateResumeData();
  return useMutation({
    mutationFn: (body: { resume_id: string; target_role: string }) =>
      api<VersionDetail>("/resume/optimize", { method: "POST", body }),
    onSuccess: invalidate,
  });
}

export function useCandidate() {
  const { status } = useAuth();
  return useQuery({
    queryKey: ["candidate"],
    queryFn: () => api<CandidateProfile>("/profile/candidate"),
    enabled: status === "authenticated",
    retry: false,
  });
}

export function useUpdateCandidate() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (
      body: Partial<Omit<CandidateProfile, "extraction_confidence" | "missing_fields">> & { skills?: string[] },
    ) => api<CandidateProfile>("/profile/candidate", { method: "PATCH", body }),
    onSuccess: (data) => {
      qc.setQueryData(["candidate"], data);
      qc.invalidateQueries({ queryKey: ["profile", "skills"] });
    },
  });
}

export type { SkillEntry };
