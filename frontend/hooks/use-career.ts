"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api/client";
import { useAuth } from "@/lib/auth";
import type {
  MarketInsights,
  Milestone,
  Reassessment,
  Roadmap,
  RoadmapCreate,
  RolesResponse,
  SelfStatus,
  SkillGapResponse,
} from "@/types/career";

function qs(params: Record<string, string | undefined | null>) {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v) p.set(k, v);
  const s = p.toString();
  return s ? `?${s}` : "";
}

export function useRoles(location?: string) {
  const { status } = useAuth();
  return useQuery({
    queryKey: ["career", "roles", location ?? ""],
    queryFn: () => api<RolesResponse>(`/career/roles${qs({ location })}`),
    enabled: status === "authenticated",
  });
}

export interface GapTarget {
  role?: string;
  jobId?: string;
  location?: string;
}

export function useSkillGaps(t: GapTarget, enabled = true) {
  const { status } = useAuth();
  return useQuery({
    queryKey: ["career", "gaps", t.role ?? "", t.jobId ?? "", t.location ?? ""],
    queryFn: () =>
      api<SkillGapResponse>(`/career/skill-gaps${qs({ role: t.role, job_id: t.jobId, location: t.location })}`),
    enabled: status === "authenticated" && enabled,
    retry: false,
  });
}

export function useMarket(role?: string, location?: string, enabled = true) {
  const { status } = useAuth();
  return useQuery({
    queryKey: ["career", "market", role ?? "", location ?? ""],
    queryFn: () => api<MarketInsights>(`/career/market${qs({ role, location })}`),
    enabled: status === "authenticated" && enabled,
  });
}

export function useSetSkillStatus() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (b: { skill: string; status: SelfStatus }) => api(`/career/skills/status`, { method: "PUT", body: b }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["career", "gaps"] });
      qc.invalidateQueries({ queryKey: ["profile"] });
      qc.invalidateQueries({ queryKey: ["recommendations"] });
    },
  });
}

export function useRoadmaps() {
  const { status } = useAuth();
  return useQuery({
    queryKey: ["career", "roadmaps"],
    queryFn: () => api<Roadmap[]>(`/career/roadmap`),
    enabled: status === "authenticated",
  });
}

function useRoadmapCache() {
  const qc = useQueryClient();
  return (rm: Roadmap) => {
    qc.setQueryData<Roadmap[]>(["career", "roadmaps"], (old) => {
      if (!old) return [rm];
      return old.some((r) => r.id === rm.id) ? old.map((r) => (r.id === rm.id ? rm : r)) : [rm, ...old];
    });
    qc.invalidateQueries({ queryKey: ["career", "reassess", rm.id] });
  };
}

export function useCreateRoadmap() {
  const put = useRoadmapCache();
  return useMutation({
    mutationFn: (b: RoadmapCreate) => api<Roadmap>(`/career/roadmap`, { method: "POST", body: b }),
    onSuccess: put,
  });
}

export function useUpdateRoadmap(id: string) {
  const put = useRoadmapCache();
  return useMutation({
    mutationFn: (b: Partial<Pick<Roadmap, "title" | "deadline" | "weekly_hours" | "status">>) =>
      api<Roadmap>(`/career/roadmap/${id}`, { method: "PATCH", body: b }),
    onSuccess: put,
  });
}

export function useDeleteRoadmap() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api(`/career/roadmap/${id}`, { method: "DELETE" }),
    onSuccess: (_d, id) =>
      qc.setQueryData<Roadmap[]>(["career", "roadmaps"], (old) => (old ?? []).filter((r) => r.id !== id)),
  });
}

export type MilestonePatch = Partial<
  Pick<Milestone, "title" | "objective" | "topics" | "project" | "estimated_hours" | "target_date" | "notes" | "status">
>;

export function useUpdateMilestone(roadmapId: string) {
  const put = useRoadmapCache();
  return useMutation({
    mutationFn: ({ id, ...b }: MilestonePatch & { id: string }) =>
      api<Roadmap>(`/career/roadmap/${roadmapId}/milestones/${id}`, { method: "PATCH", body: b }),
    onSuccess: put,
  });
}

export function useAddMilestone(roadmapId: string) {
  const put = useRoadmapCache();
  return useMutation({
    mutationFn: (b: { title?: string; skill?: string; estimated_hours?: number }) =>
      api<Roadmap>(`/career/roadmap/${roadmapId}/milestones`, { method: "POST", body: b }),
    onSuccess: put,
  });
}

export function useDeleteMilestone(roadmapId: string) {
  const put = useRoadmapCache();
  return useMutation({
    mutationFn: (id: string) => api<Roadmap>(`/career/roadmap/${roadmapId}/milestones/${id}`, { method: "DELETE" }),
    onSuccess: put,
  });
}

export function useReorderMilestones(roadmapId: string) {
  const put = useRoadmapCache();
  return useMutation({
    mutationFn: (ids: string[]) => api<Roadmap>(`/career/roadmap/${roadmapId}/order`, { method: "PUT", body: { ids } }),
    onSuccess: put,
  });
}

export function useReassess(roadmapId: string, enabled: boolean) {
  return useQuery({
    queryKey: ["career", "reassess", roadmapId],
    queryFn: () => api<Reassessment>(`/career/roadmap/${roadmapId}/reassess`),
    enabled,
  });
}
